/// What happens to tokens when trust or the address changes, and which "401"
/// ends a sign-in. STUB servers over real TLS; no real credentials.
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hifi_bridge/src/api.dart';
import 'package:hifi_bridge/src/controller.dart';
import 'package:hifi_bridge/src/gateway.dart';
import 'package:hifi_bridge/src/model.dart';
import 'package:hifi_bridge/src/store.dart';
import 'package:hifi_bridge/src/trust.dart';

import '../test_support/certs.dart';
import '../test_support/fakes.dart';

/// Answers like `bridge/btbridge/webui/api_v1.py`, or like something in front
/// of it. Records what each request carried.
class Stub {
  late FakeBridge server;
  final seen = <({String path, String? token, String? auth, String body})>[];
  final revoked = <String>[];
  String bridgeId = 'b1';

  /// Replaces the answer to `info` (status, raw body) when set.
  ({int status, String body})? info;

  /// Replaces every answer below `/api/v1`, except `info`.
  ({int status, String? challenge, String type, String body})? answer;

  static Future<Stub> start(
    SecurityContext context, {
    String? ca,
    int port = 0,
  }) async {
    final stub = Stub();
    stub.server = await FakeBridge.start(
      context,
      servedCa: ca,
      handler: stub._handle,
      port: port,
    );
    return stub;
  }

  Future<void> _handle(HttpRequest r) async {
    final res = r.response;
    final token = r.headers.value('X-Bridge-Token');
    final body = await utf8.decoder.bind(r).join();
    seen.add((
      path: '${r.method} ${r.uri.path}',
      token: token,
      auth: r.headers.value('authorization'),
      body: body,
    ));
    void reply(
      int status,
      String text, {
      String type = 'application/json',
      String? challenge,
    }) {
      res.statusCode = status;
      res.headers.set('content-type', type);
      if (challenge != null) res.headers.set('www-authenticate', challenge);
      res.write(text);
    }

    final forced = answer;
    final fixedInfo = info;
    if (r.uri.path == '/api/v1/info') {
      if (fixedInfo != null) {
        reply(fixedInfo.status, fixedInfo.body);
      } else {
        reply(200, jsonEncode({'api': 1, 'bridge_id': bridgeId}));
      }
    } else if (r.uri.path == '/api/v1/tokens' && r.method == 'POST') {
      reply(201, jsonEncode({'token': 'new-${seen.length}'}));
    } else if (forced != null) {
      reply(
        forced.status,
        forced.body,
        type: forced.type,
        challenge: forced.challenge,
      );
    } else if (r.uri.path == '/api/v1/tokens/revoke') {
      revoked.add(token!);
      reply(200, jsonEncode({'ok': true}));
    } else if (r.uri.path == '/api/v1/status') {
      reply(
        200,
        jsonEncode({
          'headline': 'ready',
          'audio_allowed': true,
          'bridge_id': bridgeId,
        }),
      );
    } else {
      reply(404, jsonEncode({'error': 'not_found'}));
    }
    await res.close();
  }

  /// No secret of any kind reached this server.
  void expectNoSecrets() {
    expect(
      seen.where((s) => s.token != null || s.auth != null || s.body.isNotEmpty),
      isEmpty,
    );
  }
}

Bridge _withoutId(Bridge b) =>
    Bridge(id: b.id, name: b.name, host: b.host, port: b.port, pin: b.pin);

const _unauthorized = '{"error": "unauthorized"}';

void main() {
  late Directory dir;
  late TestPki own;
  late Stub stub;
  late MemoryStore kv;
  late BridgeStore store;
  late HttpsGateway gateway;
  late FakeWidgets widgets;
  late Bridge bridge;

  Future<void> signedIn(Bridge b) async {
    await store.save(b);
    await store.put(Secret.token, b.id, 'app-token');
    await store.put(Secret.widgetToken, b.id, 'widget-token');
    await store.setProxy(b.id, const ProxyLogin('li', 'proxy pw'));
  }

  Future<List<String?>> tokens() async => [
    await store.read(Secret.token, '1'),
    await store.read(Secret.widgetToken, '1'),
  ];

  BridgeController controller(Bridge b) {
    final c = BridgeController(
      bridge: b,
      gateway: gateway,
      store: store,
      widgets: widgets,
    );
    addTearDown(c.dispose);
    return c;
  }

  setUp(() async {
    dir = Directory.systemTemp.createTempSync('hifi-safe');
    own = TestPki(dir, 'own');
    stub = await Stub.start(own.server(), ca: own.caPem);
    kv = MemoryStore();
    store = BridgeStore(kv);
    gateway = HttpsGateway(store);
    widgets = FakeWidgets();
    bridge = Bridge(
      id: '1',
      name: 'n',
      host: '127.0.0.1',
      port: stub.server.port,
      pin: await probe('127.0.0.1', stub.server.port),
      bridgeId: 'b1',
    );
    await signedIn(bridge);
  });

  tearDown(() async {
    await stub.server.close();
    dir.deleteSync(recursive: true);
  });

  group('accepting another certificate', () {
    test(
      'revokes both tokens over the old pin while it still verifies',
      () async {
        final c = controller(bridge);
        await c.trust(const TrustPin(kind: PinKind.leaf, sha256: 'AA:BB'));
        expect(stub.revoked, ['widget-token', 'app-token']);
        expect(await tokens(), [null, null]);
        expect(await store.proxy('1'), isNull);
        expect((await store.bridges()).single.pin.sha256, 'AA:BB');
        expect(widgets.published.last, contains('"token":null'));
      },
    );

    test('sends nothing to the new certificate', () async {
      final port = stub.server.port;
      await stub.server.close();
      final other = TestPki(dir, 'other');
      stub = await Stub.start(other.server(), ca: other.caPem, port: port);
      final c = controller(bridge);
      await c.trust(await probe('127.0.0.1', port));
      stub.expectNoSecrets();
      expect(await tokens(), [null, null]);
      expect(await store.proxy('1'), isNull);
      expect(widgets.published.last, isNot(contains('app-token')));
      expect(widgets.published.last, isNot(contains('widget-token')));
    });
  });

  test('another identity behind the old address receives no token', () async {
    stub.bridgeId = 'someone-else';
    expect(await gateway.signOut(bridge), isFalse);
    expect(stub.seen.where((s) => s.token != null), isEmpty);
    expect(await tokens(), [null, null]);
  });

  test('an unreachable bridge: not confirmed, everything forgotten', () async {
    await stub.server.close();
    expect(await gateway.signOut(bridge), isFalse);
    expect(await tokens(), [null, null]);
  });

  group('the old identity must be positively confirmed', () {
    // Each: the saved identity or the answer to `info` is unusable. No token
    // may be sent; signing out still forgets the secrets and says "unconfirmed".
    Future<void> expectSilent(Bridge b) async {
      await store.remove('1');
      await signedIn(b);
      expect(await gateway.signOut(b), isFalse);
      expect(stub.seen.where((s) => s.token != null), isEmpty);
      expect(stub.revoked, isEmpty);
      expect(await tokens(), [null, null]);
    }

    test('no saved identity: nothing is sent at all', () async {
      await expectSilent(_withoutId(bridge));
      expect(stub.seen, isEmpty);
    });

    test('an empty saved identity: nothing is sent at all', () async {
      await expectSilent(bridge.copyWith(bridgeId: ''));
      expect(stub.seen, isEmpty);
    });

    final answers = <String, ({int status, String body})>{
      'info without identity': (status: 200, body: '{"api": 1}'),
      'info with an empty identity': (
        status: 200,
        body: '{"api": 1, "bridge_id": ""}',
      ),
      'info with a number as identity': (
        status: 200,
        body: '{"api": 1, "bridge_id": 1}',
      ),
      'info that is not JSON': (status: 200, body: 'ok'),
      'info refused': (status: 403, body: '{"bridge_id": "b1"}'),
    };
    for (final MapEntry(key: name, value: answer) in answers.entries) {
      test(name, () async {
        stub.info = answer;
        await expectSilent(bridge);
      });
    }

    test('a first sign-in over old tokens revokes none of them', () async {
      final fresh = _withoutId(bridge);
      await store.remove('1');
      await signedIn(fresh);
      final saved = await gateway.signIn(fresh, 'pw', 'phone');
      expect(saved.bridgeId, 'b1');
      expect(stub.revoked, isEmpty);
      expect(await tokens(), isNot(contains('app-token')));
    });

    test('a repeated sign-in revokes the tokens it replaces', () async {
      await gateway.signIn(bridge, 'pw', 'phone');
      expect(stub.revoked, ['widget-token', 'app-token']);
    });

    test('a 401 to the revocation is not a confirmation', () async {
      stub.answer = (
        status: 401,
        challenge: null,
        type: 'application/json',
        body: _unauthorized,
      );
      expect(await gateway.signOut(bridge), isFalse);
      expect(await tokens(), [null, null]);
    });

    test('a proxy 401 to the revocation is not a confirmation', () async {
      stub.answer = (
        status: 401,
        challenge: 'Basic realm="x"',
        type: 'text/html',
        body: 'no',
      );
      expect(await gateway.signOut(bridge), isFalse);
      expect(await tokens(), [null, null]);
    });
  });

  group('which 401 ends the sign-in', () {
    const others =
        <String, ({int status, String? challenge, String type, String body})>{
          'proxy Basic': (
            status: 401,
            challenge: 'Basic realm="x"',
            type: 'text/html',
            body: 'no',
          ),
          'proxy Bearer': (
            status: 401,
            challenge: 'Bearer realm="x"',
            type: 'application/json',
            body: _unauthorized,
          ),
          'proxy Digest': (
            status: 401,
            challenge: 'Digest realm="x", nonce="1"',
            type: 'text/html',
            body: 'no',
          ),
          'HTML without challenge': (
            status: 401,
            challenge: null,
            type: 'text/html',
            body: '<h1>401</h1>',
          ),
          'other JSON': (
            status: 401,
            challenge: null,
            type: 'application/json',
            body: '{"message": "Unauthorized"}',
          ),
          'JSON with more': (
            status: 401,
            challenge: null,
            type: 'application/json',
            body: '{"error": "unauthorized", "by": "gw"}',
          ),
          'the bridge words as text': (
            status: 401,
            challenge: null,
            type: 'text/plain',
            body: _unauthorized,
          ),
          'empty': (
            status: 401,
            challenge: null,
            type: 'application/json',
            body: '',
          ),
        };

    for (final MapEntry(key: name, value: answer) in others.entries) {
      test('$name: secrets stay', () async {
        stub.answer = answer;
        final c = controller(bridge);
        await c.start();
        expect(c.error?.failure, Failure.proxyLogin);
        expect(c.signedIn, isTrue);
        expect(await tokens(), ['app-token', 'widget-token']);
        expect(await store.proxy('1'), isNotNull);
        expect(
          stub.seen.map((s) => s.path),
          isNot(contains('POST /api/v1/tokens/revoke')),
        );
      });
    }

    test('a bridge-shaped 401 stops the app but keeps the tokens', () async {
      stub.answer = (
        status: 401,
        challenge: null,
        type: 'application/json',
        body: _unauthorized,
      );
      final c = controller(bridge);
      await c.start();
      expect(c.error?.failure, Failure.signedOut);
      expect(c.signedIn, isFalse);
      // The shape can be copied by a proxy: nothing is deleted or revoked
      // (a proxy could be answering); signing in again or out decides.
      expect(await tokens(), ['app-token', 'widget-token']);
      expect(stub.revoked, isEmpty);
      expect(await store.proxy('1'), isNotNull);
    });
  });

  test(
    'a publicly trusted bridge is only revoked at its old address',
    () async {
      final public = TestPki(dir, 'public', constrained: false);
      SecurityContext.defaultContext.setTrustedCertificatesBytes(
        utf8.encode(public.caPem),
      );
      final old = await Stub.start(public.server(), ca: public.caPem);
      final moved = await Stub.start(public.server(), ca: public.caPem);
      addTearDown(() async {
        await old.server.close();
        await moved.server.close();
      });
      final before = Bridge(
        id: '1',
        name: 'n',
        host: '127.0.0.1',
        port: old.server.port,
        pin: const TrustPin.system(),
        bridgeId: 'b1',
      );
      await store.remove('1');
      await signedIn(before);
      expect(await gateway.signOut(before), isTrue);
      await store.save(before.copyWith(port: moved.server.port));
      expect(old.revoked, ['widget-token', 'app-token']);
      moved.expectNoSecrets();
      expect(await tokens(), [null, null]);
    },
  );

  group('trust() under concurrent and failing use', () {
    const pinA = TrustPin(kind: PinKind.leaf, sha256: 'AA:BB');
    const pinB = TrustPin(kind: PinKind.leaf, sha256: 'CC:DD');

    test('a second call during the first shares its answer, never "true" '
        'without the bridge confirming', () async {
      final gate = _GatedGateway(gateway);
      final c = BridgeController(
        bridge: bridge,
        gateway: gate,
        store: store,
        widgets: widgets,
      );
      addTearDown(c.dispose);
      gate.confirm = false;
      var secondDone = false;
      final first = c.trust(pinA);
      final second = c.trust(pinA).then((v) {
        secondDone = true;
        return v;
      });
      await Future<void>.delayed(const Duration(milliseconds: 20));
      expect(secondDone, isFalse, reason: 'must wait for the revocation');
      expect(gate.signOuts, 1, reason: 'one revocation for one decision');
      gate.release.complete();
      expect(await first, isFalse);
      expect(await second, isFalse);
      expect(c.busy, isEmpty);
      // Afterwards a fresh call runs again, but the earlier unconfirmed
      // revocation is not forgotten until the owner was told.
      gate.confirm = true;
      expect(await c.trust(pinA), isFalse);
      await store.acknowledgeRevocation('1');
      expect(await c.trust(pinA), isTrue);
      expect(gate.signOuts, 3);
    });

    test(
      'a different pin during the first waits and is decided by itself',
      () async {
        final gate = _GatedGateway(gateway)..confirm = false;
        final c = BridgeController(
          bridge: bridge,
          gateway: gate,
          store: store,
          widgets: widgets,
        );
        addTearDown(c.dispose);
        final first = c.trust(pinA);
        final second = c.trust(pinB);
        await Future<void>.delayed(const Duration(milliseconds: 20));
        gate.confirm = true;
        gate.release.complete();
        expect(await first, isFalse);
        // Its own revocation was confirmed, but the first one's tokens are
        // gone and were never confirmed: the advice stays.
        expect(await second, isFalse);
        expect(gate.signOuts, 2);
        expect((await store.bridges()).single.pin.sha256, 'CC:DD');
      },
    );

    test('a failing save: the error reaches the caller, busy is cleared, '
        'a later call works', () async {
      final failing = _FailingKv(kv);
      final failingStore = BridgeStore(failing);
      final c = BridgeController(
        bridge: bridge,
        gateway: HttpsGateway(failingStore),
        store: failingStore,
        widgets: widgets,
      );
      addTearDown(c.dispose);
      failing.failWrites = true;
      await expectLater(c.trust(pinA), throwsA(isA<StateError>()));
      expect(c.busy, isEmpty);
      failing.failWrites = false;
      expect(await c.trust(pinA), isTrue);
      expect(c.busy, isEmpty);
      expect((await store.bridges()).single.pin.sha256, 'AA:BB');
    });

    group('an unconfirmed revocation is not forgotten', () {
      void unconfirmedAnswer() => stub.answer = (
        status: 401,
        challenge: null,
        type: 'application/json',
        body: _unauthorized,
      );

      test('trust: the save fails, the warning and the old pin stay, a retry '
          'without tokens still says unconfirmed', () async {
        final failing = _FailingKv(kv)
          ..failWrites = true
          ..only = {'bridges'};
        final failingStore = BridgeStore(failing);
        final c = BridgeController(
          bridge: bridge,
          gateway: HttpsGateway(failingStore),
          store: failingStore,
          widgets: widgets,
        );
        addTearDown(c.dispose);
        unconfirmedAnswer();
        await expectLater(c.trust(pinA), throwsA(isA<StateError>()));
        // The last saved decision is still the effective one.
        expect(c.bridge.pin.sha256, bridge.pin.sha256);
        expect((await store.bridges()).single.pin.sha256, bridge.pin.sha256);
        expect(await store.revocationUnconfirmed('1'), isTrue);
        expect(await tokens(), [null, null]);
        // Retry: nothing is stored to revoke, nothing is sent anywhere.
        failing.failWrites = false;
        final before = stub.seen.length;
        expect(await c.trust(pinA), isFalse);
        expect(stub.seen.length, before);
        expect(c.bridge.pin.sha256, 'AA:BB');
        expect(await store.revocationUnconfirmed('1'), isTrue);
        await store.acknowledgeRevocation('1');
        expect(await store.revocationUnconfirmed('1'), isFalse);
      });

      test('a confirmed revocation then a failed save keeps the old pin and '
          'claims no warning', () async {
        final failing = _FailingKv(kv)
          ..failWrites = true
          ..only = {'bridges'};
        final failingStore = BridgeStore(failing);
        final c = BridgeController(
          bridge: bridge,
          gateway: HttpsGateway(failingStore),
          store: failingStore,
          widgets: widgets,
        );
        addTearDown(c.dispose);
        await expectLater(c.trust(pinA), throwsA(isA<StateError>()));
        expect(c.bridge.pin.sha256, bridge.pin.sha256);
        expect(await store.revocationUnconfirmed('1'), isFalse);
      });

      test('sign-out and removal: a retry without tokens is still '
          'unconfirmed until acknowledged', () async {
        unconfirmedAnswer();
        expect(await gateway.signOut(bridge), isFalse);
        stub.answer = null;
        final before = stub.seen.length;
        expect(await gateway.signOut(bridge), isFalse);
        expect(stub.seen.length, before);
        await store.remove('1');
        expect(await store.revocationUnconfirmed('1'), isTrue);
        expect(await gateway.signOut(bridge), isFalse);
        await store.acknowledgeRevocation('1');
        expect(await gateway.signOut(bridge), isTrue);
      });

      test('the controller sign-out answers unconfirmed even if the widget '
          'publish fails', () async {
        unconfirmedAnswer();
        final c = BridgeController(
          bridge: bridge,
          gateway: gateway,
          store: store,
          widgets: _BrokenWidgets(),
        );
        addTearDown(c.dispose);
        expect(await c.signOut(), isFalse);
        expect(await c.signOut(), isFalse);
      });
    });

    test('a failing widget publish does not leave trust busy and keeps the '
        'decision', () async {
      final broken = _BrokenWidgets();
      final c = BridgeController(
        bridge: bridge,
        gateway: gateway,
        store: store,
        widgets: broken,
      );
      addTearDown(c.dispose);
      expect(await c.trust(pinA), isTrue);
      expect(broken.attempts, 1);
      expect(c.busy, isEmpty);
      expect(await tokens(), [null, null]);
      expect((await store.bridges()).single.pin.sha256, 'AA:BB');
    });
  });
}

/// Delegates to a real gateway; `signOut` waits for [release].
class _GatedGateway implements BridgeGateway {
  _GatedGateway(this.inner);
  final BridgeGateway inner;
  final release = Completer<void>();
  bool confirm = true;
  int signOuts = 0;

  @override
  Future<TrustPin> probe(String host, int port) => inner.probe(host, port);
  @override
  Future<BridgeApi?> open(Bridge bridge) => inner.open(bridge);
  @override
  Future<Bridge> signIn(Bridge bridge, String password, String label) =>
      inner.signIn(bridge, password, label);
  @override
  Future<void> grantAdmin(Bridge bridge, String password, String label) =>
      inner.grantAdmin(bridge, password, label);
  @override
  Future<bool> revokeAdmin(Bridge bridge) => inner.revokeAdmin(bridge);
  @override
  Future<bool> signOut(Bridge bridge) async {
    signOuts++;
    final answer = confirm; // as it was when this call began
    if (signOuts == 1) await release.future;
    return answer;
  }
}

class _FailingKv implements KeyValueStore {
  _FailingKv(this.inner);
  final KeyValueStore inner;
  bool failWrites = false;

  /// When set, only writes of these keys fail.
  Set<String>? only;
  @override
  Future<String?> read(String key) => inner.read(key);
  @override
  Future<void> write(String key, String value) async {
    if (failWrites && (only == null || only!.contains(key))) {
      throw StateError('disk full');
    }
    await inner.write(key, value);
  }

  @override
  Future<void> delete(String key) => inner.delete(key);
}

class _BrokenWidgets extends FakeWidgets {
  int attempts = 0;
  @override
  Future<void> publish(BridgeStore store) async {
    attempts++;
    throw PlatformException(code: 'widgets');
  }
}
