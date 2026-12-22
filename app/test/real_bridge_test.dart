/// Against the real Python bridge of this repository with a SIMULATED phone
/// (tool/test.sh starts it). Skipped unless HIFI_BRIDGE_HOST and
/// HIFI_BRIDGE_SETUP_CODE are set; it sets the owner password, so use a
/// throw-away instance only.
library;

import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:hifi_bridge/src/api.dart';
import 'package:hifi_bridge/src/gateway.dart';
import 'package:hifi_bridge/src/model.dart';
import 'package:hifi_bridge/src/store.dart';
import 'package:hifi_bridge/src/target/manage_api.dart';

import '../test_support/fakes.dart';

void main() {
  final host = Platform.environment['HIFI_BRIDGE_HOST'];
  final code = Platform.environment['HIFI_BRIDGE_SETUP_CODE'];

  test(
    'TOFU, tokens, status and controls against the real bridge',
    () async {
      const password = 'throw-away-test-password-1';
      final jar = '${Directory.systemTemp.createTempSync('jar').path}/c';
      Future<String> curl(String path, [Map<String, String>? form]) async {
        final r = await Process.run('curl', [
          '-sS', '--max-time', '20', '-b', jar, '-c', jar, //
          for (final e in (form ?? {}).entries) ...[
            '--data-urlencode',
            '${e.key}=${e.value}',
          ],
          'http://$host:8080$path',
        ]);
        expect(r.exitCode, 0, reason: '${r.stderr}');
        return '${r.stdout}';
      }

      await curl('/setup', {
        'code': code!,
        'password': password,
        'confirm': password,
      });
      final csrf = RegExp(
        r'name="csrf" value="([^"]+)"',
      ).firstMatch(await curl('/setup/bluetooth'))!.group(1)!;

      final store = BridgeStore(MemoryStore());
      final gateway = HttpsGateway(store);
      final pin = await gateway.probe(host!, 8443);
      expect(pin.kind, PinKind.ca);
      var bridge = Bridge(
        id: '1',
        name: 'real',
        host: host,
        port: 8443,
        pin: pin,
      );
      await store.save(bridge);

      Matcher refused(String code) =>
          throwsA(isA<BridgeException>().having((e) => e.code, 'code', code));
      await expectLater(
        gateway.signIn(bridge, password, 'Test'),
        refused('setup_incomplete'),
      );
      await curl('/setup/finish', {'csrf': csrf});
      await expectLater(
        gateway.signIn(bridge, 'wrong password', 'Test'),
        refused('bad_password'),
      );
      bridge = await gateway.signIn(bridge, password, 'Test');

      final api = (await gateway.open(bridge))!;
      final status = await api.status();
      expect(status.bridgeId, bridge.bridgeId);
      expect(status.headline, isNot('unknown'));
      expect((await api.setAudio(false)).audioAllowed, isFalse);
      expect((await api.status()).headline, isNotEmpty);
      expect((await api.setAudio(true)).audioAllowed, isTrue);
      expect((await api.setPairing(true)).pairing.open, isTrue);
      expect((await api.setPairing(false)).pairing.open, isFalse);
      expect(await api.pairingRequest(), isNull);
      final devices = await api.devices();
      expect(devices.available, isTrue);
      expect((await api.system())!.audioStack, isNotNull);

      final widget = TokenApi(
        Transport(bridge),
        (await store.read(Secret.widgetToken, '1'))!,
      );
      expect((await widget.setAudio(true)).audioAllowed, isTrue);
      await expectLater(widget.devices(), refused('scope'));

      final page = await curl('/settings/security');
      expect(page, contains('Test (Widget)'));

      // The management right: separate, only by the password, never from the other tokens.
      final app = api as TokenApi;
      expect(app.canManage, isFalse);
      final locked = await app.targetChannel.call('settings/appearance');
      expect(locked.status, 403, reason: 'not even sent without the right');
      final direct = await app.raw('admin/settings/appearance');
      expect(direct.status, 403);
      expect(jsonDecode(direct.body), {'error': 'scope', 'required': 'admin'});
      await expectLater(
        gateway.grantAdmin(bridge, 'wrong password', 'Test'),
        refused('bad_password'),
      );
      await gateway.grantAdmin(bridge, password, 'Test (Verwaltung)');
      final manager = (await gateway.open(bridge))! as TokenApi;
      expect(manager.canManage, isTrue);
      final adminToken = (await store.read(Secret.adminToken, '1'))!;
      expect(adminToken, isNot(await store.read(Secret.token, '1')));
      // management token: the management area only
      final admin = TokenApi(Transport(bridge), adminToken);
      await expectLater(admin.status(), refused('scope'));
      await expectLater(admin.setAudio(false), refused('scope'));
      expect((await manager.targetChannel.call('status')).status, 200);
      final channel = manager.targetChannel;
      final theme = await channel.call('settings/appearance', {
        'theme': 'dark',
      });
      expect(theme.status, 200);
      expect(
        (await channel.call('settings/appearance')).body,
        contains('dark'),
      );
      expect((await channel.call('diagnostics/details')).status, 200);
      expect((await channel.call('system/details')).status, 200);
      expect((await channel.call('update/status')).status, 200);
      final apps = await channel.call('security/apps');
      expect(apps.body, contains('"admin"'));
      expect(apps.body, isNot(contains(adminToken)));
      // files: the backup goes out and comes back; an update bundle is refused by the simulated appliance (no update service)
      final export = await channel.call('backup/export', {});
      expect(export.status, 200);
      final content = RegExp(r'"content":\s*"').hasMatch(export.body);
      expect(content, isTrue);
      final bad = await channel.call('backup/import', {'content': 'nope'});
      expect(bad.status, 400);
      final up = await (channel as UploadChannel).upload(
        'update/upload',
        Stream.value([1, 2, 3]),
        3,
        fileName: 'x.raucb',
      );
      expect(up.status, 409);
      expect(await curl('/settings/security'), contains('Test (Verwaltung)'));
      // giving it back: the bridge revokes it, the sign-in stays
      expect(await gateway.revokeAdmin(bridge), isTrue);
      // an API object that still holds the old token is refused by the bridge; a freshly opened one holds none
      expect((await channel.call('settings/appearance')).status, 401);
      final after = (await gateway.open(bridge))! as TokenApi;
      expect(after.canManage, isFalse);
      expect(
        (await after.targetChannel.call('settings/appearance')).status,
        403,
      );
      expect((await admin.raw('admin/info')).status, 401, reason: 'revoked');
      expect((await app.status()).headline, isNotEmpty);

      final copy = TokenApi(
        Transport(bridge),
        (await store.read(Secret.token, '1'))!,
      );
      expect(await gateway.signOut(bridge), isTrue);
      // The real bridge's refusal is recognised as its own.
      for (final revoked in [copy, widget]) {
        await expectLater(
          revoked.status(),
          throwsA(
            isA<BridgeException>().having(
              (e) => e.failure,
              'why',
              Failure.signedOut,
            ),
          ),
        );
      }
    },
    skip: host == null || code == null ? 'no real bridge given' : false,
  );
}
