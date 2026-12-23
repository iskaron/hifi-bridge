// The owner app's management right (gateway, channel, controller, routing; plain tests: the widget binding would answer every
// HTTP request with 400 - the page tests are in manage_pages_test.dart).  (api/v1 scope "admin"): how it is asked for and stored, which token goes where, that it never
// reaches the widgets, revocation, files (update package upload, backup import and export, diagnostics file) and the pages that
// ask for it. The bridge is a STUB over real TLS (pinning, no redirects, real streamed request bodies) or a scripted channel; the
// real server side is tests/unit/test_api_manage.py.
import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:hifi_bridge/src/api.dart';
import 'package:hifi_bridge/src/controller.dart';
import 'package:hifi_bridge/src/gateway.dart';
import 'package:hifi_bridge/src/model.dart';
import 'package:hifi_bridge/src/status_page/download.dart';
import 'package:hifi_bridge/src/status_page/files.dart';
import 'package:hifi_bridge/src/store.dart';
import 'package:hifi_bridge/src/transport.dart';
import 'package:hifi_bridge/src/target/manage_api.dart';
import 'package:hifi_bridge/src/target/target_api.dart';
import 'package:hifi_bridge/src/trust.dart';
import 'package:hifi_bridge/src/widget_sync.dart';

import '../test_support/certs.dart' as stub;
import '../test_support/manage_fakes.dart';
import '../test_support/fakes.dart';

Matcher fails(Failure failure, [String? code]) => throwsA(
  isA<BridgeException>()
      .having((e) => e.failure, 'failure', failure)
      .having((e) => e.code, 'code', code),
);

void main() {
  group('over real TLS', () {
    late Directory dir;
    late stub.TestPki pki;
    late stub.FakeBridge server;
    late BridgeStore store;
    late HttpsGateway gateway;
    late Bridge bridge;
    final seen = <Map<String, Object?>>[];
    var mode = 'v1';
    var adminIssued = 0;
    var signIns = 0;
    final revoked = <String>[];
    var adminScopes = <String>['admin'];
    // How the stub grants: ok | hang (creates the access, answers too late) | error500 (creates it, then a server error).
    var grantMode = 'ok';
    // The bridge does not know the management token any more (revoked in the web UI, password changed).
    var adminDead = false;
    // Whether the stub knows `replaces` (a bridge of this change) and which management tokens it holds (3 places).
    var knowsReplaces = false;
    final held = <String>{};

    Future<void> handle(HttpRequest r) async {
      final res = r.response;
      final path = '${r.method} ${r.uri.path}';
      if (path == 'POST /api/v1/admin/update/upload-stall') {
        // takes nothing from the connection: the phone's socket fills up and its upload has to notice
        await Future<void>.delayed(const Duration(seconds: 6));
        res.statusCode = 408;
        await res.close();
        return;
      }
      final raw = <int>[];
      await for (final c in r) {
        raw.addAll(c);
      }
      final token = r.headers.value('X-Bridge-Token');
      seen.add({
        'path': path,
        'token': token,
        'type': r.headers.contentType?.mimeType,
        'length': r.headers.contentLength,
        'name': r.headers.value('X-File-Name'),
        'body': utf8.decode(raw, allowMalformed: true),
        'bytes': raw.length,
      });
      void reply(int status, Object json) {
        res.statusCode = status;
        res.headers.contentType = ContentType.json;
        res.write(jsonEncode(json));
      }

      final body = raw.isEmpty
          ? <String, dynamic>{}
          : (r.headers.contentType?.mimeType == 'application/json'
                ? jsonDecode(utf8.decode(raw)) as Map<String, dynamic>
                : <String, dynamic>{});
      if (path == 'GET /api/v1/info') {
        reply(200, {'api': 1, 'bridge_id': mode == 'other' ? 'zzz' : 'b1'});
      } else if (path == 'POST /api/v1/tokens/admin') {
        if (mode == 'legacy') {
          reply(404, {'error': 'not_found'});
        } else if (mode == 'legacy-bare') {
          res.statusCode = 404;
        } else if (body['password'] != 'right') {
          reply(403, {'error': 'bad_password'});
        } else if (body['confirm'] != true) {
          reply(400, {'error': 'confirm_required'});
        } else {
          final given = body['replaces'];
          final swap = knowsReplaces && given is String && held.contains(given);
          if (!swap && knowsReplaces && held.length >= 3) {
            reply(409, {'error': 'too_many_tokens'});
          } else {
            if (swap) held.remove(given);
            final issued = 'adm${++adminIssued}';
            held.add(issued);
            if (grantMode == 'hang') {
              await Future<void>.delayed(const Duration(seconds: 3));
            }
            if (grantMode == 'error500') {
              reply(500, {'error': 'internal'});
            } else {
              reply(201, {
                'id': 'x',
                'token': issued,
                'scopes': adminScopes,
                'replaced': swap,
                'bridge_id': 'b1',
              });
            }
          }
        }
      } else if (path == 'POST /api/v1/tokens') {
        reply(201, {'token': 'sign${++signIns}'});
      } else if (path == 'POST /api/v1/tokens/revoke') {
        if (adminDead && token!.startsWith('adm')) {
          reply(401, {'error': 'unauthorized'});
        } else {
          revoked.add(token!);
          reply(200, {'ok': true});
        }
      } else if (path == 'GET /api/v1/status') {
        reply(200, {'headline': 'ready', 'bridge_id': 'b1'});
      } else if (path == 'GET /api/v1/admin/settings/appearance') {
        if (adminDead || (token != 'adm1' && token != 'adm2')) {
          reply(401, {'error': 'unauthorized'});
        } else {
          reply(200, {
            'section': 'appearance',
            'values': {'theme': 'dark'},
          });
        }
      } else if (path == 'POST /api/v1/admin/update/upload') {
        if (token != 'adm1') {
          reply(403, {'error': 'scope', 'required': 'admin'});
        } else {
          reply(200, {'ok': true, 'version': '0.4.0'});
        }
      } else {
        res.statusCode = 404;
      }
      await res.close();
    }

    setUp(() async {
      dir = Directory.systemTemp.createTempSync('hifi-manage');
      pki = stub.TestPki(dir, 'own');
      server = await stub.FakeBridge.start(
        pki.server(),
        servedCa: pki.caPem,
        handler: handle,
      );
      store = BridgeStore(MemoryStore());
      gateway = HttpsGateway(store);
      mode = 'v1';
      adminIssued = 0;
      signIns = 0;
      adminScopes = ['admin'];
      grantMode = 'ok';
      adminDead = false;
      knowsReplaces = false;
      held.clear();
      revoked.clear();
      bridge = Bridge(
        id: '1',
        name: 'n',
        host: '127.0.0.1',
        port: server.port,
        pin: await probe('127.0.0.1', server.port),
        bridgeId: 'b1',
      );
      await store.save(bridge);
      await store.put(Secret.token, '1', 'app-token');
      await store.put(Secret.widgetToken, '1', 'widget-token');
      seen.clear();
    });

    tearDown(() async {
      requestTimeout = const Duration(seconds: 12);
      uploadStall = const Duration(seconds: 30);
      await server.close();
      dir.deleteSync(recursive: true);
    });

    test(
      'the grant sends the password once, with the explicit confirmation, and stores only the admin token',
      () async {
        await gateway.grantAdmin(bridge, 'right', 'Pixel');
        final grant = seen.singleWhere(
          (s) => s['path'] == 'POST /api/v1/tokens/admin',
        );
        expect(jsonDecode(grant['body']! as String), {
          'password': 'right',
          'label': 'Pixel',
          'confirm': true,
        });
        expect(grant['token'], isNull, reason: 'no token rides along');
        expect(await store.read(Secret.adminToken, '1'), 'adm1');
        // the app and widget tokens are untouched
        expect(await store.read(Secret.token, '1'), 'app-token');
        expect(await store.read(Secret.widgetToken, '1'), 'widget-token');
        // the password is stored nowhere
        for (final s in Secret.values) {
          expect(await store.read(s, '1') ?? '', isNot(contains('right')));
        }
        final api = (await gateway.open(bridge))! as TokenApi;
        expect(api.canManage, isTrue);
      },
    );

    test('the widgets never get the management token', () async {
      await gateway.grantAdmin(bridge, 'right', 'Pixel');
      final config = await widgetConfig(store);
      expect(config, contains('widget-token'));
      expect(config, isNot(contains('adm1')));
      expect(config, isNot(contains('app-token')));
      expect(config, isNot(contains('right')));
    });

    test('refusals keep what was there and say why', () async {
      await expectLater(
        gateway.grantAdmin(bridge, 'wrong', 'x'),
        fails(Failure.refused, 'bad_password'),
      );
      expect(await store.read(Secret.adminToken, '1'), isNull);
      expect(((await gateway.open(bridge))! as TokenApi).canManage, isFalse);
    });

    test('another bridge behind the address never sees the password', () async {
      mode = 'other';
      seen.clear();
      await expectLater(
        gateway.grantAdmin(bridge, 'right', 'x'),
        fails(Failure.identityChanged),
      );
      expect(seen.map((s) => s['path']), ['GET /api/v1/info']);
      // and a bridge whose identity was never saved is refused as well
      mode = 'v1';
      seen.clear();
      await expectLater(
        gateway.grantAdmin(
          Bridge(
            id: bridge.id,
            name: bridge.name,
            host: bridge.host,
            port: bridge.port,
            pin: bridge.pin,
          ),
          'right',
          'x',
        ),
        fails(Failure.identityChanged),
      );
      expect(
        seen.where((s) => (s['path'] as String).contains('tokens')),
        isEmpty,
      );
    });

    test('old firmware is told apart from a refusal', () async {
      for (final m in ['legacy', 'legacy-bare']) {
        mode = m;
        await expectLater(
          gateway.grantAdmin(bridge, 'right', 'x'),
          fails(Failure.upgradeRequired),
          reason: m,
        );
      }
      expect(await store.read(Secret.adminToken, '1'), isNull);
    });

    test('a token that is more than the management right is not kept', () async {
      for (final scopes in [
        ['admin', 'control'],
        ['status', 'control', 'manage'],
        <String>[],
      ]) {
        adminScopes = scopes;
        await expectLater(
          gateway.grantAdmin(bridge, 'right', 'x'),
          fails(
            Failure.grantUnknown,
          ), // the bridge made an access the app cannot use: possibly orphaned
        );
      }
      expect(await store.read(Secret.adminToken, '1'), isNull);
    });

    test('a second grant replaces and revokes the first', () async {
      await gateway.grantAdmin(bridge, 'right', 'x');
      await gateway.grantAdmin(bridge, 'right', 'x');
      expect(await store.read(Secret.adminToken, '1'), 'adm2');
      expect(revoked, ['adm1']);
    });

    test(
      'revoking the right keeps the sign-in and forgets the token',
      () async {
        await gateway.grantAdmin(bridge, 'right', 'x');
        expect(await gateway.revokeAdmin(bridge), isTrue);
        expect(revoked, ['adm1']);
        expect(await store.read(Secret.adminToken, '1'), isNull);
        expect(await store.read(Secret.token, '1'), 'app-token');
        expect(await store.revocationUnconfirmed('1'), isFalse);
      },
    );

    test(
      'an unconfirmed revocation keeps the warning, and the token is gone',
      () async {
        await gateway.grantAdmin(bridge, 'right', 'x');
        await server.close();
        expect(await gateway.revokeAdmin(bridge), isFalse);
        expect(await store.read(Secret.adminToken, '1'), isNull);
        expect(await store.revocationUnconfirmed('1'), isTrue);
      },
    );

    test('signing out revokes the management token too', () async {
      await gateway.grantAdmin(bridge, 'right', 'x');
      expect(await gateway.signOut(bridge), isTrue);
      expect(revoked, containsAll(['adm1', 'app-token', 'widget-token']));
      expect(await store.read(Secret.adminToken, '1'), isNull);
    });

    test('the channel sends each call with its own token', () async {
      await gateway.grantAdmin(bridge, 'right', 'x');
      final api = (await gateway.open(bridge))! as TokenApi;
      final channel = api.targetChannel;
      seen.clear();
      expect((await channel.call('status')).status, 200);
      final r = await channel.call('settings/appearance');
      expect(r.status, 200);
      expect(seen.map((s) => '${s['path']} ${s['token']}'), [
        'GET /api/v1/status app-token',
        'GET /api/v1/admin/settings/appearance adm1',
      ]);
    });

    test('without the right a management call sends nothing at all', () async {
      final api = (await gateway.open(bridge))! as TokenApi;
      seen.clear();
      final r = await api.targetChannel.call('settings/appearance');
      expect(r.status, 403);
      expect(jsonDecode(r.body), {'error': 'scope', 'required': 'admin'});
      final up = await (api.targetChannel).upload(
        'update/upload',
        Stream.value([1]),
        1,
      );
      expect(up.status, 403);
      expect(seen, isEmpty);
    });

    test('a 401 for the management token tells the app to drop it', () async {
      await gateway.grantAdmin(bridge, 'right', 'x');
      await store.put(Secret.adminToken, '1', 'revoked-elsewhere');
      final api = (await gateway.open(bridge))! as TokenApi;
      var lost = 0;
      final channel = api.targetChannel..onManageLost = () => lost++;
      expect((await channel.call('settings/appearance')).status, 401);
      expect(lost, 1);
      // the app token's own 401 is not the management token's business
      expect((await channel.call('status')).status, 200);
      expect(lost, 1);
    });

    test(
      'a file is streamed with its length, type and name; progress is reported',
      () async {
        await gateway.grantAdmin(bridge, 'right', 'x');
        final api = (await gateway.open(bridge))! as TokenApi;
        final bytes = List<int>.generate(300000, (i) => 65 + i % 26);
        final progress = <int>[];
        seen.clear();
        final r = await api.targetChannel.upload(
          'update/upload',
          Stream.fromIterable([
            for (var i = 0; i < bytes.length; i += 65536)
              bytes.sublist(i, (i + 65536).clamp(0, bytes.length)),
          ]),
          bytes.length,
          fileName: 'hifi-0.4.0.raucb',
          onProgress: progress.add,
        );
        expect(r.status, 200);
        expect(jsonDecode(r.body), {'ok': true, 'version': '0.4.0'});
        final s = seen.single;
        expect(s['path'], 'POST /api/v1/admin/update/upload');
        expect(s['token'], 'adm1');
        expect(s['type'], 'application/octet-stream');
        expect(s['length'], bytes.length);
        expect(s['bytes'], bytes.length);
        expect(s['name'], 'hifi-0.4.0.raucb');
        expect(progress.last, bytes.length);
        expect(progress, orderedEquals([...progress]..sort()));
      },
    );

    test('a stream that ends early is not a success', () async {
      await gateway.grantAdmin(bridge, 'right', 'x');
      final api = (await gateway.open(bridge))! as TokenApi;
      await expectLater(
        api.targetChannel.upload('update/upload', Stream.value([1, 2, 3]), 100),
        throwsA(isA<TargetError>()),
      );
    });

    test('a new sign-in never carries the management right over', () async {
      await gateway.grantAdmin(bridge, 'right', 'x');
      expect(await store.read(Secret.adminToken, '1'), 'adm1');
      await gateway.signIn(bridge, 'right', 'Pixel');
      expect(await store.read(Secret.adminToken, '1'), isNull);
      expect(await store.read(Secret.token, '1'), 'sign1');
      expect(
        revoked,
        contains('adm1'),
        reason: 'the old right is revoked, not left valid',
      );
    });

    // ---------------------------------------------------------------- fix round r1
    test(
      'a grant that hangs after the POST is "unknown", keeps nothing and says so',
      () async {
        grantMode = 'hang';
        requestTimeout = const Duration(milliseconds: 600);
        await expectLater(
          gateway.grantAdmin(bridge, 'right', 'x'),
          fails(Failure.grantUnknown),
        );
        // the stub did create the access: that is exactly why "nothing was sent" would have been false
        expect(adminIssued, 1);
        expect(held, {'adm1'});
        expect(await store.read(Secret.adminToken, '1'), isNull);
      },
    );

    test(
      'a server error or an unusable 201 after the POST is "unknown" too',
      () async {
        grantMode = 'error500';
        await expectLater(
          gateway.grantAdmin(bridge, 'right', 'x'),
          fails(Failure.grantUnknown),
        );
        grantMode = 'ok';
        adminScopes = ['admin', 'control'];
        await expectLater(
          gateway.grantAdmin(bridge, 'right', 'x'),
          fails(Failure.grantUnknown),
        );
        expect(await store.read(Secret.adminToken, '1'), isNull);
      },
    );

    test(
      'before the POST a timeout stays a plain timeout (nothing sent)',
      () async {
        // the info call hangs: the password was not sent, so the text may say so
        requestTimeout = const Duration(milliseconds: 300);
        await server.close();
        seen.clear();
        Object? failure;
        try {
          await gateway.grantAdmin(bridge, 'right', 'x');
        } on BridgeException catch (e) {
          failure = e;
        }
        expect(failure, isA<BridgeException>());
        final f = (failure! as BridgeException).failure;
        expect(f, anyOf(Failure.unreachable, Failure.timeout));
        expect(seen, isEmpty);
      },
    );

    test(
      'the controller maps the unknown outcome to its own message key and a retry works',
      () async {
        final controller = BridgeController(
          bridge: bridge,
          gateway: gateway,
          store: store,
          widgets: FakeWidgets(),
        );
        addTearDown(controller.dispose);
        await controller.start();
        grantMode = 'hang';
        requestTimeout = const Duration(milliseconds: 600);
        expect(await controller.unlock('right'), 'grantUnknown');
        expect(controller.unlocked, isFalse);
        // the retry after the timeout (same phone) gets its own access; the label tells entries of this phone from others
        grantMode = 'ok';
        requestTimeout = const Duration(seconds: 12);
        expect(await controller.unlock('right'), isNull);
        expect(controller.unlocked, isTrue);
        final labels = seen
            .where((s) => s['path'] == 'POST /api/v1/tokens/admin')
            .map((s) => (jsonDecode(s['body']! as String) as Map)['label'])
            .toList();
        expect(labels, hasLength(2));
        expect(labels.first, labels.last);
        expect(
          labels.first,
          matches(RegExp(r'^Hi-Fi Bridge App [A-HJ-NP-Z2-9]{4}$')),
        );
      },
    );

    test(
      'a grant at the limit replaces only the phone\'s own access, with proof',
      () async {
        knowsReplaces = true;
        held.addAll([
          'other-phone-1',
          'other-phone-2',
        ]); // two other phones fill the places
        await gateway.grantAdmin(bridge, 'right', 'x'); // third place: adm1
        expect(held, {'other-phone-1', 'other-phone-2', 'adm1'});
        await expectLater(
          // a phone without the proof is refused at the limit and displaces nobody
          (() async {
            await store.delete(Secret.adminToken, '1');
            await gateway.grantAdmin(bridge, 'right', 'x');
          })(),
          fails(Failure.refused, 'too_many_tokens'),
        );
        expect(held, {'other-phone-1', 'other-phone-2', 'adm1'});
        // the phone that still has its token swaps it for the new one
        await store.put(Secret.adminToken, '1', 'adm1');
        revoked.clear();
        seen.clear();
        await gateway.grantAdmin(bridge, 'right', 'x');
        final grant = seen.singleWhere(
          (s) => s['path'] == 'POST /api/v1/tokens/admin',
        );
        expect(
          (jsonDecode(grant['body']! as String) as Map)['replaces'],
          'adm1',
        );
        expect(held, {'other-phone-1', 'other-phone-2', 'adm2'});
        expect(await store.read(Secret.adminToken, '1'), 'adm2');
        expect(
          revoked,
          isEmpty,
          reason: 'the bridge swapped it already; nothing is revoked twice',
        );
      },
    );

    test(
      'a first grant sends no proof; a bridge that ignores it still gets the old token revoked',
      () async {
        await gateway.grantAdmin(bridge, 'right', 'x');
        final first = seen.singleWhere(
          (s) => s['path'] == 'POST /api/v1/tokens/admin',
        );
        expect(
          (jsonDecode(first['body']! as String) as Map).containsKey('replaces'),
          isFalse,
        );
        seen.clear();
        await gateway.grantAdmin(
          bridge,
          'right',
          'x',
        ); // stub without `replaces`
        expect(revoked, ['adm1']);
      },
    );

    test(
      'a 401 for the management token is ended with the bridge, not just deleted',
      () async {
        final controller = BridgeController(
          bridge: bridge,
          gateway: gateway,
          store: store,
          widgets: FakeWidgets(),
        );
        addTearDown(controller.dispose);
        await controller.start();
        expect(await controller.unlock('right'), isNull);
        adminDead = true;
        seen.clear();
        final r = await controller.liveChannel!.call('settings/appearance');
        expect(r.status, 401);
        await Future<void>.delayed(const Duration(milliseconds: 200));
        // the identified bridge was asked to end it (and said it does not know it: that is the goal)
        expect(
          seen.map((s) => '${s['path']} ${s['token']}'),
          containsAll([
            'GET /api/v1/info null',
            'POST /api/v1/tokens/revoke adm1',
          ]),
        );
        expect(controller.unlocked, isFalse);
        expect(await store.read(Secret.adminToken, '1'), isNull);
        expect(await store.revocationUnconfirmed('1'), isFalse);
        expect(
          await store.read(Secret.token, '1'),
          isNotNull,
          reason: 'the sign-in stays',
        );
      },
    );

    test(
      'a 401 while another bridge answers sends the token nowhere and keeps the warning',
      () async {
        final controller = BridgeController(
          bridge: bridge,
          gateway: gateway,
          store: store,
          widgets: FakeWidgets(),
        );
        addTearDown(controller.dispose);
        await controller.start();
        expect(await controller.unlock('right'), isNull);
        adminDead = true;
        mode = 'other';
        seen.clear();
        await controller.liveChannel!.call('settings/appearance');
        await Future<void>.delayed(const Duration(milliseconds: 200));
        expect(
          seen.where((s) => (s['path'] as String).contains('revoke')),
          isEmpty,
        );
        expect(await store.read(Secret.adminToken, '1'), isNull);
        expect(await store.revocationUnconfirmed('1'), isTrue);
      },
    );

    test(
      'two bridges: each grant, replacement and revocation stays with its own bridge',
      () async {
        knowsReplaces = true;
        final bodiesB = <Map<String, dynamic>>[];
        final tokensB = <String?>[];
        final revokedB = <String>[];
        final serverB = await stub.FakeBridge.start(
          pki.server(),
          servedCa: pki.caPem,
          handler: (r) async {
            final raw = await utf8.decoder.bind(r).join();
            final path = '${r.method} ${r.uri.path}';
            tokensB.add(r.headers.value('X-Bridge-Token'));
            final res = r.response..headers.contentType = ContentType.json;
            if (path == 'GET /api/v1/info') {
              res.write(jsonEncode({'api': 1, 'bridge_id': 'b2'}));
            } else if (path == 'POST /api/v1/tokens/admin') {
              bodiesB.add(jsonDecode(raw) as Map<String, dynamic>);
              res.statusCode = 201;
              res.write(
                jsonEncode({
                  'id': 'y',
                  'token': 'bB${bodiesB.length}',
                  'scopes': ['admin'],
                  'replaced': false,
                  'bridge_id': 'b2',
                }),
              );
            } else if (path == 'POST /api/v1/tokens/revoke') {
              revokedB.add(r.headers.value('X-Bridge-Token')!);
              res.write(jsonEncode({'ok': true}));
            } else {
              res.statusCode = 404;
            }
            await res.close();
          },
        );
        addTearDown(serverB.close);
        final b = Bridge(
          id: '2',
          name: 'second',
          host: '127.0.0.1',
          port: serverB.port,
          pin: await probe('127.0.0.1', serverB.port),
          bridgeId: 'b2',
        );
        await store.save(b);
        await store.put(Secret.token, '2', 'app-token-b');

        await gateway.grantAdmin(bridge, 'right', 'x'); // A: adm1
        await gateway.grantAdmin(
          b,
          'right',
          'x',
        ); // B: bB1, without any proof of A's
        expect(bodiesB.single.containsKey('replaces'), isFalse);
        expect(await store.read(Secret.adminToken, '1'), 'adm1');
        expect(await store.read(Secret.adminToken, '2'), 'bB1');
        await gateway.grantAdmin(
          bridge,
          'right',
          'x',
        ); // A again: its own proof goes to A only
        await gateway.grantAdmin(
          b,
          'right',
          'x',
        ); // B again: B's proof goes to B only
        expect(bodiesB.last['replaces'], 'bB1');
        expect(
          seen
              .where((s) => s['path'] == 'POST /api/v1/tokens/admin')
              .map(
                (s) => (jsonDecode(s['body']! as String) as Map)['replaces'],
              ),
          [null, 'adm1'],
        );
        expect(tokensB.nonNulls.where((t) => t.startsWith('adm')), isEmpty);
        expect(
          seen.where((s) => '${s['body']}${s['token']}'.contains('bB')),
          isEmpty,
          reason: "B's access never reaches A",
        );
        // ending the right on B revokes B's token at B and leaves A's alone
        revoked.clear();
        expect(await gateway.revokeAdmin(b), isTrue);
        // (this stub of B does not know `replaces`: B's first token was revoked after the second grant - B's own tokens only)
        expect(revokedB, ['bB1', 'bB2']);
        expect(revoked, isEmpty);
        expect(await store.read(Secret.adminToken, '1'), 'adm2');
        expect(await store.read(Secret.adminToken, '2'), isNull);
      },
    );

    test(
      "an address that now answers as another bridge never gets this bridge's access or password",
      () async {
        await gateway.grantAdmin(bridge, 'right', 'x'); // A holds adm1
        // bridge "2" is saved as b2 but its address is where A (b1) answers
        final wrong = Bridge(
          id: '2',
          name: 'second',
          host: bridge.host,
          port: bridge.port,
          pin: bridge.pin,
          bridgeId: 'b2',
        );
        await store.save(wrong);
        await store.put(Secret.token, '2', 'app-token-b');
        await store.put(Secret.adminToken, '2', 'adm-of-b');
        seen.clear();
        await expectLater(
          gateway.grantAdmin(wrong, 'right', 'x'),
          fails(Failure.identityChanged),
        );
        expect(seen.map((s) => s['path']), ['GET /api/v1/info']);
        expect(
          await gateway.revokeAdmin(wrong),
          isFalse,
        ); // not confirmed: nothing was sent to the wrong bridge
        expect(seen.where((s) => s['token'] == 'adm-of-b'), isEmpty);
        expect(await store.read(Secret.adminToken, '1'), 'adm1');
      },
    );

    test('an upload whose network stalls ends within the stall time', () async {
      uploadStall = const Duration(milliseconds: 700);
      final transport = Transport(bridge);
      final chunk = List<int>.filled(1024 * 1024, 7);
      Stream<List<int>> endless() async* {
        for (var i = 0; i < 512; i++) {
          yield chunk;
        }
      }

      final watch = Stopwatch()..start();
      await expectLater(
        transport.sendStream(
          'POST',
          '/api/v1/admin/update/upload-stall',
          data: endless(),
          length: 512 * 1024 * 1024,
          headers: {'X-Bridge-Token': 'adm1'},
        ),
        throwsA(
          isA<BridgeException>().having(
            (e) => e.failure,
            'failure',
            Failure.timeout,
          ),
        ),
      );
      expect(watch.elapsed, lessThan(const Duration(seconds: 5)));
    });

    test(
      'an upload whose file stops delivering ends within the stall time',
      () async {
        uploadStall = const Duration(milliseconds: 500);
        final transport = Transport(bridge);
        final never = StreamController<List<int>>()..add([1, 2, 3]);
        addTearDown(never.close);
        await expectLater(
          transport.sendStream(
            'POST',
            '/api/v1/admin/update/upload-stall',
            data: never.stream,
            length: 100,
            headers: {'X-Bridge-Token': 'adm1'},
          ),
          throwsA(
            isA<BridgeException>().having(
              (e) => e.failure,
              'failure',
              Failure.timeout,
            ),
          ),
        );
      },
    );
  });

  group('the controller', () {
    late Rig rig;
    late BridgeController c;
    late Bridge bridge;

    setUp(() async {
      rig = Rig();
      await rig.addBridge('1', 'Wohnzimmer');
      bridge = (await rig.store.bridges()).single;
      c = BridgeController(
        bridge: bridge,
        gateway: rig.gateway,
        store: rig.store,
        widgets: rig.widgets,
      );
      addTearDown(c.dispose);
      await c.start();
    });

    test(
      'unlocking asks the gateway, keeps no password, and reports the reason',
      () async {
        expect(c.unlocked, isFalse);
        rig.gateway.grantFailure = const BridgeException(
          Failure.refused,
          code: 'bad_password',
        );
        expect(await c.unlock('nope'), 'bad_password');
        expect(c.unlocked, isFalse);
        rig.gateway.grantFailure = const BridgeException(
          Failure.upgradeRequired,
        );
        expect(await c.unlock('x'), 'upgradeRequired');
        rig.gateway.grantFailure = null;
        expect(await c.unlock('right'), isNull);
        expect(c.unlocked, isTrue);
        expect(rig.gateway.grants, ['nope', 'x', 'right']);
        expect(c.busy, isEmpty);
      },
    );

    test('giving the right back revokes it and the sign-in stays', () async {
      await c.unlock('right');
      expect(await c.lock(), isTrue);
      expect(c.unlocked, isFalse);
      expect(c.signedIn, isTrue);
      expect(rig.gateway.adminRevoked, ['1']);
      await c.unlock('right');
      rig.gateway.confirmsAdminRevoke = false;
      expect(await c.lock(), isFalse);
      expect(c.unlocked, isFalse, reason: 'forgotten even when unconfirmed');
    });

    test('the widget configuration never holds the management token', () async {
      await c.unlock('right');
      await rig.widgets.publish(rig.store);
      expect(rig.widgets.published.last, isNot(contains('mock-admin-token')));
    });
  });

  group('routing and files', () {
    test('which calls belong to which token', () {
      for (final p in [
        'status',
        'system',
        'audio',
        'pairing',
        'pairing/request',
        'pairing/confirm',
        'devices',
        'devices/label',
        'playback/targets',
        'playback/activate',
        'lyrion/targets',
        'lyrion/server',
        'dlna/search',
      ]) {
        expect(isManagePath(p), isFalse, reason: p);
      }
      for (final p in [
        'system/details',
        'settings/appearance',
        'settings/mqtt',
        'security/apps',
        'security/password',
        'network/wifi',
        'update/install',
        'update/upload',
        'backup/import',
        'diagnostics/bundle',
        'diagnostics/test',
        'unknown/thing',
      ]) {
        expect(isManagePath(p), isTrue, reason: p);
      }
    });

    test('the management control only notifies when the right changes', () {
      final inner = ManageStub();
      final distinct = DistinctManage(inner);
      var n = 0;
      distinct.addListener(() => n++);
      inner.ping();
      inner.ping();
      expect(n, 0);
      inner.unlockedNow = true;
      inner.ping();
      inner.ping();
      expect(n, 1);
      distinct.dispose();
      inner.unlockedNow = false;
      inner.ping();
      expect(n, 1);
    });

    test(
      'a saved file goes through the picker where there is one, else the browser',
      () async {
        final files = FilesStub();
        filePlatform = files;
        addTearDown(() => filePlatform = null);
        expect(
          await saveFile('a.json', 'application/json', '{}'),
          SaveResult.saved,
        );
        files.problem = 'unwritable';
        expect(
          await saveFile('a.json', 'application/json', '{}'),
          SaveResult.failed,
        );
        filePlatform = null;
        final browser = <String>[];
        final old = fileSaver;
        fileSaver = (name, text) {
          browser.add(name);
          return true;
        };
        addTearDown(() => fileSaver = old);
        expect(
          await saveFile('b.json', 'application/json', '{}'),
          SaveResult.saved,
        );
        expect(browser, ['b.json']);
      },
    );
  });
}
