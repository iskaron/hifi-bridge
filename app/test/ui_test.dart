/// Widget tests with a MOCK bridge.
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hifi_bridge/main.dart';
import 'package:hifi_bridge/src/api.dart';
import 'package:hifi_bridge/src/discovery.dart';
import 'package:hifi_bridge/src/model.dart';
import 'package:hifi_bridge/src/store.dart';

import '../test_support/fakes.dart';

/// Progress indicators never settle.
Future<void> settle(WidgetTester tester) async {
  for (var i = 0; i < 10; i++) {
    await tester.pump(const Duration(milliseconds: 100));
  }
}

Future<void> start(
  WidgetTester tester,
  Rig rig, {
  Size size = const Size(412, 915),
  double textScale = 1,
}) async {
  tester.view.physicalSize = size;
  tester.view.devicePixelRatio = 1;
  tester.platformDispatcher.textScaleFactorTestValue = textScale;
  addTearDown(tester.view.reset);
  addTearDown(tester.platformDispatcher.clearAllTestValues);
  await tester.pumpWidget(HifiBridgeApp(services: rig.services));
  await settle(tester);
  // Disposes the app and with it the refresh timer.
  addTearDown(() => tester.pumpWidget(const SizedBox()));
}

Future<void> tap(WidgetTester tester, Finder finder) async {
  await tester.ensureVisible(finder);
  await settle(tester);
  await tester.tap(finder);
  await settle(tester);
}

void main() {
  testWidgets('nothing is saved unless the fingerprint is accepted', (
    tester,
  ) async {
    final rig = Rig()
      ..found = const [FoundBridge('Hi-Fi Bridge (Kitchen)', '10.0.0.3', 443)];
    await start(tester, rig);
    await tap(tester, find.text('Add bridge'));
    await tap(tester, find.text('Hi-Fi Bridge (Kitchen)'));
    expect(find.text('AA:BB'), findsOneWidget);
    await tap(tester, find.text('Cancel'));
    expect(await rig.store.bridges(), isEmpty);
    await tap(tester, find.text('Hi-Fi Bridge (Kitchen)'));
    await tap(tester, find.text('Fingerprint matches'));
    expect((await rig.store.bridges()).single.name, 'Kitchen');
    expect(find.byKey(const Key('password')), findsOneWidget);
    expect(rig.api.calls, isEmpty);
  });

  testWidgets('a publicly trusted bridge needs no fingerprint dialog', (
    tester,
  ) async {
    final rig = Rig();
    rig.gateway.pin = const TrustPin.system();
    await start(tester, rig);
    await tap(tester, find.text('Add bridge'));
    await tester.enterText(find.byKey(const Key('address')), 'hifi.example');
    await tap(tester, find.text('Connect'));
    expect(find.text('Check the certificate'), findsNothing);
    expect((await rig.store.bridges()).single.host, 'hifi.example');
  });

  testWidgets('sign in, overview, playback switch, sign out', (tester) async {
    final rig = Rig();
    await rig.addBridge('1', 'Kitchen', signedIn: false);
    await start(tester, rig);
    rig.gateway.signInFailure = const BridgeException(
      Failure.refused,
      code: 'bad_password',
    );
    await tester.enterText(find.byKey(const Key('password')), 'x');
    await tap(tester, find.byKey(const Key('signIn')));
    expect(find.text('Wrong password.'), findsOneWidget);
    rig.gateway.signInFailure = null;
    await tester.enterText(find.byKey(const Key('password')), 'y');
    await tap(tester, find.byKey(const Key('signIn')));
    expect(find.text('Miles Davis – So What'), findsOneWidget);
    expect(find.text('Living room'), findsOneWidget);
    expect(find.text('Everything works'), findsOneWidget);
    await tap(tester, find.byKey(const Key('audioSwitch')));
    expect(rig.api.calls, contains('audio false'));
    expect(
      find.text('Phones stay connected, nothing is played.'),
      findsOneWidget,
    );
    await tap(tester, find.byKey(const Key('menu')));
    await tap(tester, find.text('Sign out'));
    expect(await rig.store.read(Secret.token, '1'), isNull);
    expect(find.byKey(const Key('password')), findsOneWidget);
  });

  testWidgets('pairing and phones; forgetting asks first', (tester) async {
    final rig = Rig();
    rig.api.request = const PairingRequest('r1', 'New phone', '123456', 20);
    await rig.addBridge('1', 'Kitchen');
    await start(tester, rig);
    await tap(tester, find.text('Phones').last);
    expect(find.text('123456'), findsOneWidget);
    await tap(tester, find.text('Numbers match, allow'));
    expect(rig.api.calls, contains('confirm r1 true'));
    await tap(tester, find.byKey(const Key('pairingButton')));
    expect(rig.api.calls, contains('pairing true'));
    expect(find.textContaining('240 s'), findsOneWidget);
    await tap(tester, find.byTooltip('Options for Anna'));
    await tap(tester, find.text('Forget'));
    expect(rig.api.calls.where((c) => c.startsWith('remove')), isEmpty);
    await tap(tester, find.widgetWithText(FilledButton, 'Forget'));
    expect(rig.api.calls, contains('remove AA:BB:CC:00:11:33'));
    expect(find.text('Anna'), findsNothing);
  });

  testWidgets('system page and bridge selection', (tester) async {
    final rig = Rig();
    await rig.addBridge('1', 'Kitchen');
    await rig.addBridge('2', 'Office', signedIn: false);
    await start(tester, rig);
    await tap(tester, find.text('System').last);
    expect(find.text('0.3.9-dev'), findsOneWidget);
    expect(find.text('1d 2h'), findsOneWidget);
    await tap(tester, find.byKey(const Key('bridgeSelector')));
    await tap(tester, find.text('Office'));
    expect(find.byKey(const Key('password')), findsOneWidget);
    expect(await rig.store.selected(), '2');
  });

  testWidgets('offline shows the last state and disables controls', (
    tester,
  ) async {
    final rig = Rig();
    await rig.addBridge('1', 'Kitchen');
    await start(tester, rig);
    rig.api.failure = const BridgeException(Failure.unreachable);
    await tap(tester, find.byTooltip('Refresh now'));
    expect(
      find.textContaining('Offline · showing the state of'),
      findsOneWidget,
    );
    expect(find.text('Miles Davis – So What'), findsOneWidget);
    final tile = tester.widget<SwitchListTile>(
      find.byKey(const Key('audioSwitch')),
    );
    expect(tile.onChanged, isNull);
    // Offline never claims health.
    rig.api.failure = const BridgeException(Failure.unreachable);
    await tester.pump(const Duration(seconds: 6));
    await settle(tester);
    expect(find.text('Everything works'), findsNothing);
    expect(find.text('Unknown: there is no current status.'), findsOneWidget);
  });

  testWidgets('a changed certificate warns and needs a new decision', (
    tester,
  ) async {
    final rig = Rig();
    await rig.addBridge('1', 'Kitchen');
    rig.api.failure = const BridgeException(
      Failure.certificateChanged,
      presented: TrustPin(kind: PinKind.ca, sha256: 'CC:DD', caPem: 'y'),
    );
    await start(tester, rig);
    expect(find.text('Warning: the certificate has changed'), findsOneWidget);
    expect(find.text('CC:DD'), findsOneWidget);
    await tap(tester, find.text('Review new certificate'));
    await tap(tester, find.text('Cancel'));
    expect(await rig.store.read(Secret.token, '1'), 'mock-token');
    await tap(tester, find.text('Review new certificate'));
    await tap(tester, find.text('Fingerprint matches'));
    expect((await rig.store.bridges()).single.pin.sha256, 'CC:DD');
    expect(await rig.store.read(Secret.token, '1'), isNull);
    expect(find.byKey(const Key('password')), findsOneWidget);
  });

  testWidgets('a read-only bridge offers no controls', (tester) async {
    final rig = Rig(canControl: false);
    await rig.addBridge('1', 'Kitchen');
    await start(tester, rig);
    expect(find.textContaining('can only be read'), findsOneWidget);
    expect(
      tester
          .widget<SwitchListTile>(find.byKey(const Key('audioSwitch')))
          .onChanged,
      isNull,
    );
  });

  testWidgets('proxy sign-in is stored with the bridge', (tester) async {
    final rig = Rig();
    await rig.addBridge('1', 'Kitchen');
    await start(tester, rig);
    await tap(tester, find.byKey(const Key('menu')));
    await tap(tester, find.text('Bridge settings'));
    await tester.enterText(find.byKey(const Key('proxyUser')), 'li');
    await tester.enterText(find.byKey(const Key('proxyPassword')), 'pw');
    await tap(tester, find.byKey(const Key('saveBridge')));
    expect((await rig.store.proxy('1'))!.user, 'li');
  });

  for (final (address, password, expected) in [
    (null, null, 'secret'),
    ('typo.example', null, null),
    ('other.example', 'fresh', 'fresh'),
  ]) {
    testWidgets('the proxy password stays with its address: $address', (
      tester,
    ) async {
      final rig = Rig();
      await rig.addBridge('1', 'Kitchen');
      await rig.store.setProxy('1', const ProxyLogin('li', 'secret'));
      await start(tester, rig);
      await tap(tester, find.byKey(const Key('menu')));
      await tap(tester, find.text('Bridge settings'));
      expect(find.text('secret'), findsNothing);
      if (address != null) {
        await tester.enterText(find.byType(TextField).at(1), address);
      }
      if (password != null) {
        await tester.enterText(
          find.byKey(const Key('proxyPassword')),
          password,
        );
      }
      await tap(tester, find.byKey(const Key('saveBridge')));
      expect((await rig.store.proxy('1'))?.password, expected);
    });
  }

  for (final language in ['de', 'en']) {
    for (final size in const [Size(320, 640), Size(1280, 800)]) {
      testWidgets(
        'no overflow and labelled targets: $language ${size.width.toInt()}, '
        'large text',
        (tester) async {
          final semantics = tester.ensureSemantics();
          final rig = Rig();
          rig.api.degraded = ['lyrion_unreachable', 'thermal_warning'];
          rig.api.request = const PairingRequest(
            'r1',
            'New phone',
            '123456',
            20,
          );
          await rig.store.setPreferences(
            Preferences(language: language, theme: 'dark'),
          );
          await rig.addBridge('1', 'A bridge with a rather long name');
          await start(tester, rig, size: size, textScale: 2);
          expect(tester.takeException(), isNull);
          expect(tester, meetsGuideline(labeledTapTargetGuideline));
          for (final icon in [Icons.smartphone_outlined, Icons.tune_outlined]) {
            await tap(tester, find.byIcon(icon).first);
            expect(tester.takeException(), isNull);
            expect(tester, meetsGuideline(labeledTapTargetGuideline));
          }
          semantics.dispose();
        },
      );
    }
  }
}
