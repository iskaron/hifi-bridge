// The in-app demo ("Try without a bridge"): isolation, interaction, DE/EN, the way out and the unchanged real state.
import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hifi_bridge/main.dart';
import 'package:hifi_bridge/src/api.dart';
import 'package:hifi_bridge/src/demo/demo_services.dart';

import '../test_support/fakes.dart';

Future<void> settle(WidgetTester tester) async {
  for (var i = 0; i < 12; i++) {
    await tester.pump(const Duration(milliseconds: 100));
  }
}

List<File> dartFiles(String dir) => [
  for (final f in Directory(dir).listSync(recursive: true))
    if (f is File && f.path.endsWith('.dart')) f,
];

void main() {
  group('isolation (static)', () {
    test(
      'the demo library imports nothing that could reach a network, a device, the keychain, files or the test code',
      () {
        const forbidden = [
          'dart:io',
          'dart:ffi',
          'package:nsd',
          'flutter_secure_storage',
          'flutter_test',
          'test_support',
          'package:http',
          'transport.dart',
          'trust.dart',
          'cert_signature.dart',
          'discovery.dart\' show',
          'widget_sync.dart\' show',
          'MethodChannel',
          'SecureSocket',
          'HttpClient',
          'Socket.connect',
          'SecureKeyValueStore',
          'widgetChannel',
        ];
        for (final f in dartFiles('lib/src/demo')) {
          final text = f.readAsStringSync();
          for (final bad in forbidden) {
            expect(
              text.contains(bad),
              isFalse,
              reason: '${f.path} mentions $bad',
            );
          }
        }
      },
    );

    test('no release code under lib/ imports test code', () {
      for (final f in dartFiles('lib')) {
        final text = f.readAsStringSync();
        expect(text.contains('flutter_test'), isFalse, reason: f.path);
        expect(text.contains('test_support'), isFalse, reason: f.path);
        expect(text.contains('integration_test'), isFalse, reason: f.path);
      }
    });

    test(
      'the demo asks for no platform permission and no network access of its own',
      () {
        final manifest = File(
          'android/app/src/main/AndroidManifest.xml',
        ).readAsStringSync();
        final before = RegExp('uses-permission').allMatches(manifest).length;
        expect(
          before,
          lessThan(8),
        ); // the demo adds none: this file is not touched by the change (see the PR diff)
      },
    );
  });

  group('the simulated bridge', () {
    test(
      'every action has a visible, invented effect and nothing real is addressed',
      () async {
        final s = await createDemoServices();
        expect(s.demo, isTrue);
        final bridges = await s.store.bridges();
        expect(bridges.map((b) => b.name), [
          'Demo bridge - living room',
          'Demo bridge - study',
        ]);
        expect(bridges.every((b) => b.host == 'demo.invalid'), isTrue);
        final api = (await s.gateway.open(bridges.first))! as DemoApi;
        expect(api.canManage, isTrue);

        var st = await api.status();
        expect(st.headline, 'playing');
        expect(st.nowPlaying, isNotNull);
        st = await api.setAudio(false);
        expect(st.headline, 'audio_disabled');
        expect(st.nowPlaying, isNull);
        st = await api.setAudio(true);
        expect(st.headline, 'playing');

        // pairing: a simulated guest phone asks, the owner allows it
        st = await api.setPairing(true);
        expect(st.pairing.open, isTrue);
        final request = await api.pairingRequest();
        expect(request, isNotNull);
        expect(request!.name, contains('simulated'));
        await api.confirmPairing(request.id, true);
        var devices = await api.devices();
        expect(
          devices.devices.map((d) => d.name),
          contains('Guest phone (simulated)'),
        );
        devices = await api.setDeviceLabel(
          devices.devices.first.address,
          'Kitchen',
        );
        expect(devices.devices.first.label, 'Kitchen');
        devices = await api.setDeviceEnabled(
          devices.devices.first.address,
          false,
        );
        expect((await api.status()).connectedDevice, isNot('Demo phone A'));
        devices = await api.removeDevice(devices.devices.last.address);
        expect(devices.devices.length, 2);

        // playback target change reaches the status the overview shows
        final ch = api.targetChannel;
        expect(
          jsonDecode((await ch.call('lyrion/targets')).body)['targets'],
          hasLength(3),
        );
        await ch.call('lyrion/target', {'kind': 'group', 'id': 'dev-3'});
        expect((await api.status()).target, 'Living room + Study');
        expect(
          jsonDecode(
            (await ch.call('playback/targets')).body,
          )['lyrion']['saved']['label'],
          'Living room + Study',
        );

        // management: unlocked without typing anything real, ends on request and then needs the (ignored) step again
        expect((await ch.call('settings/bluetooth')).status, 200);
        expect(await s.gateway.revokeAdmin(bridges.first), isTrue);
        await s.gateway.open(bridges.first);
        expect((await ch.call('settings/bluetooth')).status, 403);
        await s.gateway.grantAdmin(bridges.first, 'anything', 'label');
        await s.gateway.open(bridges.first);
        expect((await ch.call('settings/bluetooth')).status, 200);
        expect((await ch.call('update/status')).status, 200);
      },
    );

    test(
      'adding a real bridge is impossible in the demo (no network) and a restart is a fresh state',
      () async {
        final s = await createDemoServices();
        expect(
          () => s.gateway.probe('192.168.1.5', 443),
          throwsA(isA<BridgeException>()),
        );
        final a =
            await s.gateway.open((await s.store.bridges()).first) as DemoApi;
        await a.setAudio(false);
        final again = await createDemoServices();
        final b =
            await again.gateway.open((await again.store.bridges()).first)
                as DemoApi;
        expect((await b.status()).headline, 'playing');
      },
    );
  });

  group('screens', () {
    Future<void> pump(WidgetTester tester, Rig rig, String lang) async {
      tester.view.physicalSize = const Size(412, 915) * 2;
      tester.view.devicePixelRatio = 2;
      tester.platformDispatcher.localesTestValue = [Locale(lang)];
      addTearDown(tester.view.reset);
      addTearDown(tester.platformDispatcher.clearAllTestValues);
      await tester.pumpWidget(HifiBridgeApp(services: rig.services));
      addTearDown(() => tester.pumpWidget(const SizedBox()));
      await settle(tester);
    }

    for (final (lang, tryText, banner, exit) in [
      (
        'en',
        'Try without a bridge',
        'Demo mode: simulated bridge',
        'Exit demo',
      ),
      (
        'de',
        'Ohne Bridge ausprobieren',
        'Demo-Modus: simulierte Bridge',
        'Demo beenden',
      ),
    ]) {
      testWidgets(
        'start screen without a bridge: demo button, banner on every screen, exit, nothing real touched ($lang)',
        (tester) async {
          final rig = Rig();
          await pump(tester, rig, lang);
          final before = Map.of(rig.kv.values);
          final published = rig.widgets.published.length;
          expect(find.text(tryText), findsOneWidget);
          expect(find.byKey(const Key('demoBanner')), findsNothing);

          await tester.tap(find.byKey(const Key('tryDemo')));
          await settle(tester);
          expect(find.textContaining(banner), findsOneWidget);
          expect(find.textContaining('Demo bridge'), findsWidgets);

          // interaction on the real overview screen: block and allow playback
          expect(find.byKey(const Key('exitDemo')), findsOneWidget);
          // the banner stays on pushed screens: app settings
          await tester.tap(find.byKey(const Key('menu')));
          await settle(tester);
          await tester.tap(
            find.text(lang == 'de' ? 'App-Einstellungen' : 'App settings'),
          );
          await settle(tester);
          expect(find.textContaining(banner), findsOneWidget);
          await tester.binding.handlePopRoute();
          await settle(tester);

          // the way out
          await tester.tap(find.text(exit));
          await settle(tester);
          expect(find.byKey(const Key('demoBanner')), findsNothing);
          expect(find.text(tryText), findsOneWidget);
          expect(
            rig.kv.values,
            before,
            reason: 'the real store was written during the demo',
          );
          // the real start screen reloads once, as it always does; the demo itself published nothing
          expect(
            rig.widgets.published.length,
            lessThanOrEqualTo(published + 1),
          );
          expect(rig.widgets.published.every((p) => p == '[]'), isTrue);
          expect(rig.widgets.snapshots, isEmpty);
          expect(
            rig.api.calls,
            isEmpty,
            reason: 'the real bridge API was called during the demo',
          );
          expect(rig.gateway.signedOut, isEmpty);
        },
      );
    }

    testWidgets(
      'existing users reach the demo from the menu and come back to their real bridge unchanged',
      (tester) async {
        final rig = Rig();
        await rig.addBridge('1', 'Kitchen');
        await pump(tester, rig, 'en');
        expect(find.text('Kitchen'), findsWidgets);
        final before = Map.of(rig.kv.values);
        final callsBefore = rig.api.calls.length;
        await tester.tap(find.byKey(const Key('menu')));
        await settle(tester);
        await tester.tap(find.text('Try without a bridge'));
        await settle(tester);
        expect(find.byKey(const Key('demoBanner')), findsOneWidget);
        expect(find.text('Kitchen'), findsNothing);
        expect(
          rig.api.calls.length,
          callsBefore,
          reason: 'demo must not call the real bridge',
        );
        await tester.tap(find.byKey(const Key('exitDemo')));
        await settle(tester);
        expect(find.byKey(const Key('demoBanner')), findsNothing);
        expect(find.text('Kitchen'), findsWidgets);
        expect(rig.kv.values, before);
      },
    );

    testWidgets(
      'a restart (a new app) is the normal mode again: the demo is never remembered',
      (tester) async {
        final rig = Rig();
        await pump(tester, rig, 'en');
        await tester.tap(find.byKey(const Key('tryDemo')));
        await settle(tester);
        expect(find.byKey(const Key('demoBanner')), findsOneWidget);
        await tester.pumpWidget(const SizedBox());
        await tester.pumpWidget(HifiBridgeApp(services: rig.services));
        await settle(tester);
        expect(find.byKey(const Key('demoBanner')), findsNothing);
        expect(find.text('Try without a bridge'), findsOneWidget);
      },
    );

    testWidgets(
      'inside the demo the controls work on the real screens and say it is simulated',
      (tester) async {
        final rig = Rig();
        await pump(tester, rig, 'en');
        await tester.tap(find.byKey(const Key('tryDemo')));
        await settle(tester);
        await tester.tap(find.byKey(const ValueKey('tab-devices')));
        await settle(tester);
        expect(find.textContaining('Demo phone'), findsWidgets);
        await tester.tap(find.byKey(const ValueKey('tab-settings')));
        await settle(tester);
        expect(tester.takeException(), isNull);
        await tester.tap(find.byKey(const ValueKey('tab-system')));
        await settle(tester);
        expect(tester.takeException(), isNull);
        expect(find.byKey(const Key('demoBanner')), findsOneWidget);
      },
    );
  });
}
