/// Token sign-in, proxy login, identity and fallback against a STUB server
/// over real TLS.
library;

import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:hifi_bridge/src/api.dart';
import 'package:hifi_bridge/src/gateway.dart';
import 'package:hifi_bridge/src/model.dart';
import 'package:hifi_bridge/src/store.dart';
import 'package:hifi_bridge/src/trust.dart';

import '../test_support/certs.dart';
import '../test_support/fakes.dart';

Matcher fails(Failure failure, [String? code]) => throwsA(
  isA<BridgeException>()
      .having((e) => e.failure, 'failure', failure)
      .having((e) => e.code, 'code', code),
);

void main() {
  late Directory dir;
  late TestPki pki;
  late FakeBridge server;
  late BridgeStore store;
  late HttpsGateway gateway;
  late Bridge bridge;
  final seen = <Map<String, String?>>[];
  var mode = 'v1';
  var issued = 0;
  var limit = 100;
  final revoked = <String>[];

  Future<void> handle(HttpRequest r) async {
    final res = r.response;
    final path = '${r.method} ${r.uri.path}';
    final body = await utf8.decoder.bind(r).join();
    final token = r.headers.value('X-Bridge-Token');
    seen.add({
      'path': path,
      'token': token,
      'auth': r.headers.value('authorization'),
      'body': body,
    });
    void reply(int status, Object json) {
      res.statusCode = status;
      res.write(jsonEncode(json));
    }

    if (mode == 'proxy' &&
        r.headers.value('authorization') !=
            'Basic ${base64.encode(utf8.encode('li:ldap pw'))}') {
      res.statusCode = 401;
      res.headers.set('www-authenticate', 'Basic realm="home"');
    } else if (mode == 'redirect') {
      res.statusCode = 302;
      res.headers.set('location', 'https://127.0.0.1:1/elsewhere');
    } else if (mode == 'legacy' && r.uri.path.startsWith('/api/v1/')) {
      res.statusCode = 404;
    } else if (path == 'GET /api/v1/info') {
      reply(200, {'api': 1, 'bridge_id': 'b1'});
    } else if (path == 'POST /api/v1/tokens') {
      if (issued >= limit) {
        reply(409, {'error': 'too_many_tokens'});
      } else if ((jsonDecode(body) as Map)['password'] != 'right') {
        reply(403, {'error': 'bad_password'});
      } else {
        reply(201, {'token': 'tok${++issued}'});
      }
    } else if (path == 'POST /api/v1/tokens/revoke') {
      revoked.add(token!);
      reply(200, {'ok': true});
    } else if (path == 'GET /api/v1/status') {
      reply(token == 'tok1' ? 200 : 401, {
        'headline': 'ready',
        'audio_allowed': true,
        'bridge_id': 'b1',
      });
    } else if (path == 'POST /login') {
      res.statusCode = 303;
      res.headers.set('location', '/');
      res.cookies.add(Cookie('bab_session', 'sess'));
    } else if (path == 'GET /') {
      res.statusCode = 303; // unfinished setup: a wizard page without a form
      res.headers.set('location', '/setup/network');
    } else if (path == 'GET /setup/bluetooth') {
      res.write('<input type="hidden" name="csrf" value="c1">');
    } else if (path == 'POST /logout' && body == 'csrf=c1') {
      res.statusCode = 303;
      res.headers.set('location', '/login');
      res.cookies.add(Cookie('bab_session', ''));
    } else if (path == 'GET /api/status') {
      reply(200, {
        'headline': 'playing',
        'version': '0.3.8-dev',
        'bridge': {'audio_permission': 'blocked'},
      });
    } else {
      res.statusCode = 404;
    }
    await res.close();
  }

  setUp(() async {
    dir = Directory.systemTemp.createTempSync('hifi-gw');
    pki = TestPki(dir, 'own');
    server = await FakeBridge.start(
      pki.server(),
      servedCa: pki.caPem,
      handler: handle,
    );
    store = BridgeStore(MemoryStore());
    gateway = HttpsGateway(store);
    mode = 'v1';
    issued = 0;
    limit = 100;
    revoked.clear();
    bridge = Bridge(
      id: '1',
      name: 'n',
      host: '127.0.0.1',
      port: server.port,
      pin: await probe('127.0.0.1', server.port),
    );
    await store.save(bridge);
    seen.clear();
  });

  tearDown(() async {
    await server.close();
    dir.deleteSync(recursive: true);
  });

  test(
    'sign-in makes two tokens with different scopes and keeps no password',
    () async {
      final updated = await gateway.signIn(bridge, 'right', 'Pixel');
      expect(updated.bridgeId, 'b1');
      expect(await store.read(Secret.token, '1'), 'tok1');
      expect(await store.read(Secret.widgetToken, '1'), 'tok2');
      final asked = [
        for (final s in seen)
          if (s['path'] == 'POST /api/v1/tokens')
            (jsonDecode(s['body']!) as Map)['scopes'],
      ];
      expect(asked, [appScopes, widgetScopes]);
      final api = (await gateway.open(updated))!;
      expect(api.canControl, isTrue);
      expect((await api.status()).headline, 'ready');
      expect(await gateway.signOut(updated), isTrue);
      expect(revoked, ['tok2', 'tok1']);
      expect(await gateway.open(updated), isNull);
    },
  );

  test('a sign-in that fails half way leaves no token behind', () async {
    limit = 1;
    await expectLater(
      gateway.signIn(bridge, 'right', 'x'),
      fails(Failure.refused, 'too_many_tokens'),
    );
    expect(revoked, ['tok1']);
    expect(await store.read(Secret.token, '1'), isNull);
  });

  test('signing in again revokes the replaced tokens', () async {
    final updated = await gateway.signIn(bridge, 'right', 'x');
    await gateway.signIn(updated, 'right', 'x');
    expect(revoked, ['tok2', 'tok1']);
    expect(await store.read(Secret.token, '1'), 'tok3');
  });

  test('wrong password and another identity', () async {
    await expectLater(
      gateway.signIn(bridge, 'wrong', 'x'),
      fails(Failure.refused, 'bad_password'),
    );
    seen.clear();
    await expectLater(
      gateway.signIn(bridge.copyWith(bridgeId: 'other'), 'right', 'x'),
      fails(Failure.identityChanged),
    );
    expect(seen.map((s) => s['path']), [
      'GET /api/v1/info',
    ], reason: 'the password must not be sent');
  });

  test(
    'proxy credentials: asked for, sent as Basic beside the token',
    () async {
      mode = 'proxy';
      await expectLater(
        gateway.signIn(bridge, 'right', 'x'),
        fails(Failure.proxyLogin),
      );
      await store.setProxy('1', const ProxyLogin('li', 'ldap pw'));
      final updated = await gateway.signIn(bridge, 'right', 'x');
      seen.clear();
      await (await gateway.open(updated))!.status();
      expect(seen.single['auth'], startsWith('Basic '));
      expect(seen.single['token'], 'tok1');
    },
  );

  test('a redirect is not followed', () async {
    mode = 'redirect';
    await store.setProxy('1', const ProxyLogin('li', 'secret'));
    final transport = Transport(bridge, proxy: await store.proxy('1'));
    final reply = await transport.send(
      'GET',
      '/api/v1/status',
      headers: {tokenHeader: 'tok'},
    );
    expect(reply.status, 302);
    expect(seen, hasLength(1));
    await expectLater(
      TokenApi(transport, 'tok').status(),
      fails(Failure.badResponse),
    );
  });

  test('a bridge without the app API is read through a session', () async {
    mode = 'legacy';
    await gateway.signIn(bridge, 'right', 'x');
    expect(await store.read(Secret.session, '1'), 'sess');
    expect(await store.read(Secret.widgetToken, '1'), isNull);
    final api = (await gateway.open(bridge))!;
    expect(api.canControl, isFalse);
    final status = await api.status();
    expect((status.headline, status.audioAllowed), ('playing', false));
    await expectLater(api.setAudio(true), fails(Failure.unsupported));
    expect(await gateway.signOut(bridge), isTrue);
    expect(await store.read(Secret.session, '1'), isNull);
  });

  test('an answer that is not the status is refused', () async {
    await store.put(Secret.token, '1', 'bad');
    await expectLater(
      (await gateway.open(bridge))!.status(),
      fails(Failure.signedOut),
    );
  });
}
