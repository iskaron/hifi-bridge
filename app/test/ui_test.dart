/// Widget tests with a MOCK bridge.
library;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hifi_bridge/main.dart';
import 'package:hifi_bridge/src/api.dart';
import 'package:hifi_bridge/src/l10n.dart';
import 'package:hifi_bridge/src/discovery.dart';
import 'package:hifi_bridge/src/model.dart';
import 'package:hifi_bridge/src/services.dart';
import 'package:hifi_bridge/src/store.dart';
import 'package:hifi_bridge/src/ui/add_screen.dart';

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
  settingsFailureTests();
  for (final lang in ['de', 'en']) {
    testWidgets('privacy is available before pairing in $lang', (tester) async {
      final rig = Rig();
      await rig.store.setPreferences(Preferences(language: lang));
      await start(tester, rig);
      await tap(tester, find.byKey(const Key('menu')));
      final title = lang == 'de' ? 'Datenschutzerklärung' : 'Privacy policy';
      await tap(tester, find.text(title));
      expect(find.text(title), findsOneWidget);
      expect(find.byType(CircularProgressIndicator), findsNothing);
      final heading = lang == 'de' ? 'Deine Rechte' : 'Your rights';
      expect(find.text(heading), findsOneWidget);
      expect(find.textContaining('olm@cativa.net'), findsWidgets);
      expect(rig.api.calls, isEmpty);
      await tester.pageBack();
      await settle(tester);
      expect(find.byKey(const Key('menu')), findsOneWidget);
    });
  }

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
    // 0.3.4: the target line names the playback system too (mock bridge without `playback` = Lyrion)
    expect(find.text('Living room · Lyrion'), findsOneWidget);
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

  testWidgets('older firmware asks for an update, also in German', (
    tester,
  ) async {
    final rig = Rig();
    await rig.addBridge('1', 'Kitchen', signedIn: false);
    rig.gateway.signInFailure = const BridgeException(Failure.upgradeRequired);
    await start(tester, rig);
    await tester.enterText(find.byKey(const Key('password')), 'pw');
    await tap(tester, find.text('Sign in').last);
    expect(find.textContaining('0.3.9 or newer'), findsOneWidget);
    expect(await rig.store.read(Secret.token, '1'), isNull);
    expect(texts['error.upgradeRequired']!.$2, contains('0.3.9'));
  });

  testWidgets('the update notice fits a small phone with large German text', (
    tester,
  ) async {
    final rig = Rig();
    await rig.store.setPreferences(const Preferences(language: 'de'));
    await rig.addBridge('1', 'Kitchen', signedIn: false);
    rig.gateway.signInFailure = const BridgeException(Failure.upgradeRequired);
    await start(tester, rig, size: const Size(320, 640), textScale: 2);
    await tester.ensureVisible(find.byKey(const Key('password')));
    await tester.enterText(find.byKey(const Key('password')), 'pw');
    await tap(tester, find.widgetWithText(FilledButton, 'Anmelden'));
    expect(find.textContaining('0.3.9 oder neuer'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('a stored session of another bridge is deleted at start', (
    tester,
  ) async {
    final rig = Rig();
    await rig.addBridge('1', 'Kitchen');
    await rig.addBridge('2', 'Office', signedIn: false);
    rig.kv.values['session:2'] = 'owner-session';
    await start(tester, rig);
    expect(rig.kv.values.containsKey('session:2'), isFalse);
  });

  testWidgets('a new certificate without a confirmed revocation says so', (
    tester,
  ) async {
    final rig = Rig();
    await rig.addBridge('1', 'Kitchen');
    rig.gateway.confirmsSignOut = false;
    rig.api.failure = const BridgeException(
      Failure.certificateChanged,
      presented: TrustPin(kind: PinKind.ca, sha256: 'CC:DD', caPem: 'y'),
    );
    await start(tester, rig);
    await tap(tester, find.text('Review new certificate'));
    await tap(tester, find.text('Fingerprint matches'));
    // Revoked with the old pin, before the new one was stored.
    expect(rig.gateway.signedOutAt.single.pin.sha256, 'AA:BB');
    // The toast and the durable warning.
    expect(find.textContaining('could not be confirmed'), findsNWidgets(2));
    expect(find.byKey(const Key('revocation:1')), findsOneWidget);
  });

  testWidgets('a certificate decision that cannot be stored is said so', (
    tester,
  ) async {
    final rig = Rig();
    await rig.addBridge('1', 'Kitchen');
    rig.api.failure = const BridgeException(
      Failure.certificateChanged,
      presented: TrustPin(kind: PinKind.ca, sha256: 'CC:DD', caPem: 'y'),
    );
    await start(tester, rig);
    rig.kv
      ..failWrites = true
      ..failOnly = {'bridges'};
    await tap(tester, find.text('Review new certificate'));
    await tap(tester, find.text('Fingerprint matches'));
    expect(find.text('Could not save. Please try again.'), findsOneWidget);
    expect(find.textContaining('could not be confirmed'), findsNothing);
    // Nothing was trusted: the old pin stays and the warning stays.
    rig.kv.failWrites = false;
    expect((await rig.store.bridges()).single.pin.sha256, 'AA:BB');
    expect(find.text('Review new certificate'), findsOneWidget);
  });

  testWidgets('a certificate decision that cannot be stored keeps the '
      'manual revocation advice, also on a retry without tokens', (
    tester,
  ) async {
    final rig = Rig();
    await rig.addBridge('1', 'Kitchen');
    rig.gateway.confirmsSignOut = false;
    rig.api.failure = const BridgeException(
      Failure.certificateChanged,
      presented: TrustPin(kind: PinKind.ca, sha256: 'CC:DD', caPem: 'y'),
    );
    await start(tester, rig);
    rig.kv
      ..failWrites = true
      ..failOnly = {'bridges'};
    await tap(tester, find.text('Review new certificate'));
    await tap(tester, find.text('Fingerprint matches'));
    expect(find.textContaining('Could not save'), findsOneWidget);
    expect(find.textContaining('could not be confirmed'), findsOneWidget);
    expect((await rig.store.bridges()).single.pin.sha256, 'AA:BB');
    // Retry: no token is stored any more; the advice must not disappear.
    await tester.pumpAndSettle(const Duration(seconds: 5));
    await tap(tester, find.text('Review new certificate'));
    await tap(tester, find.text('Fingerprint matches'));
    expect(find.textContaining('Could not save'), findsOneWidget);
    expect(find.textContaining('could not be confirmed'), findsOneWidget);
    rig.kv.failWrites = false;
    await tester.pumpAndSettle(const Duration(seconds: 5));
    await tap(tester, find.text('Review new certificate'));
    await tap(tester, find.text('Fingerprint matches'));
    expect(find.textContaining('could not be confirmed'), findsNWidgets(2));
    expect(find.byKey(const Key('revocation:1')), findsOneWidget);
    expect((await rig.store.bridges()).single.pin.sha256, 'CC:DD');
  });

  for (final confirmed in [true, false]) {
    testWidgets('a moved public bridge is revoked at the old address '
        '(confirmed: $confirmed)', (tester) async {
      final rig = Rig();
      rig.gateway.pin = const TrustPin.system();
      rig.gateway.confirmsSignOut = confirmed;
      await rig.addBridge('1', 'Kitchen');
      await start(tester, rig);
      await tap(tester, find.byKey(const Key('menu')));
      await tap(tester, find.text('Edit connection'));
      await tester.enterText(
        find.widgetWithText(TextField, '10.0.0.1:443'),
        'other.example.org',
      );
      await tap(tester, find.byKey(const Key('saveBridge')));
      expect(rig.gateway.signedOutAt.single.host, '10.0.0.1');
      expect(rig.gateway.tokenAtSignOut, ['mock-token']);
      expect((await rig.store.bridges()).single.host, 'other.example.org');
      expect(await rig.store.read(Secret.token, '1'), isNull);
      expect(
        find.textContaining('could not be confirmed'),
        confirmed ? findsNothing : findsNWidgets(2),
      );
      expect(
        find.byKey(const Key('revocation:1')),
        confirmed ? findsNothing : findsOneWidget,
      );
    });
  }

  testWidgets('a moved pinned bridge stays signed in', (tester) async {
    final rig = Rig();
    await rig.addBridge('1', 'Kitchen');
    await start(tester, rig);
    await tap(tester, find.byKey(const Key('menu')));
    await tap(tester, find.text('Edit connection'));
    await tester.enterText(
      find.widgetWithText(TextField, '10.0.0.1:443'),
      '10.0.0.9',
    );
    await tap(tester, find.byKey(const Key('saveBridge')));
    expect(rig.gateway.signedOut, isEmpty);
    expect(await rig.store.read(Secret.token, '1'), 'mock-token');
  });

  testWidgets('proxy sign-in is stored with the bridge', (tester) async {
    final rig = Rig();
    await rig.addBridge('1', 'Kitchen');
    await start(tester, rig);
    await tap(tester, find.byKey(const Key('menu')));
    await tap(tester, find.text('Edit connection'));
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
      await tap(tester, find.text('Edit connection'));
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

/// Wraps a store's key-value storage so writes can be made to fail.
class _FlakyKv implements KeyValueStore {
  _FlakyKv(this.inner);
  final KeyValueStore inner;
  bool failWrites = false;

  /// When set, only these keys fail (with [failWrites]).
  Set<String>? only;
  bool _fails(String key) =>
      failWrites && (only == null || only!.contains(key));
  @override
  Future<String?> read(String key) => inner.read(key);
  @override
  Future<void> write(String key, String value) async {
    if (_fails(key)) throw StateError('disk full');
    await inner.write(key, value);
  }

  @override
  Future<void> delete(String key) async {
    if (_fails(key)) throw StateError('disk full');
    await inner.delete(key);
  }
}

class _BrokenWidgets extends FakeWidgets {
  @override
  Future<void> publish(BridgeStore store) async =>
      throw PlatformException(code: 'widgets');
}

/// Opens [BridgeSettingsScreen] on top of a home route; the pop result lands
/// in [result].
Future<void> _openSettings(
  WidgetTester tester,
  Services services,
  Bridge bridge,
  List<Object?> result,
) async {
  await tester.pumpWidget(
    MaterialApp(
      supportedLocales: const [Locale('en')],
      home: Builder(
        builder: (context) => TextButton(
          onPressed: () async => result.add(
            await Navigator.of(context).push<Object?>(
              MaterialPageRoute(
                builder: (_) =>
                    BridgeSettingsScreen(services: services, bridge: bridge),
              ),
            ),
          ),
          child: const Text('open'),
        ),
      ),
    ),
  );
  await tester.tap(find.text('open'));
  await settle(tester);
}

void settingsFailureTests() {
  late Rig rig;
  late _FlakyKv flaky;
  late BridgeStore store;
  late Bridge bridge;
  late MockGateway gw;

  Services services({bool brokenWidgets = false}) => Services(
    store: store,
    discovery: FakeDiscovery(),
    gateway: gw,
    widgets: brokenWidgets ? _BrokenWidgets() : rig.widgets,
    now: () => rig.clock,
  );

  Future<void> setUpRig() async {
    rig = Rig();
    flaky = _FlakyKv(rig.kv);
    store = BridgeStore(flaky);
    gw = MockGateway(rig.api, store);
    await store.save(
      bridge = Bridge(
        id: '1',
        name: 'Kitchen',
        host: '10.0.0.1',
        port: 443,
        pin: const TrustPin(kind: PinKind.leaf, sha256: '11:22'),
      ),
    );
  }

  testWidgets('a failing save re-enables the screen, shows the error and '
      'allows leaving', (tester) async {
    await setUpRig();
    final result = <Object?>[];
    await _openSettings(tester, services(), bridge, result);
    flaky.failWrites = true;
    await tap(tester, find.byKey(const Key('saveBridge')));
    expect(find.text('Could not save. Please try again.'), findsOneWidget);
    expect(
      tester
          .widget<FilledButton>(find.byKey(const Key('saveBridge')))
          .onPressed,
      isNotNull,
    );
    expect(find.byType(LinearProgressIndicator), findsNothing);
    expect(tester.widget<PopScope>(find.byType(PopScope).last).canPop, isTrue);
    // Retry succeeds once storage works again.
    flaky.failWrites = false;
    await tap(tester, find.byKey(const Key('saveBridge')));
    expect(result, ['saved']);
  });

  testWidgets('a failing widget publish does not trap the save screen', (
    tester,
  ) async {
    await setUpRig();
    final result = <Object?>[];
    await _openSettings(tester, services(brokenWidgets: true), bridge, result);
    await tap(tester, find.byKey(const Key('saveBridge')));
    expect(result, ['saved']);
  });

  testWidgets('a failing remove re-enables the screen', (tester) async {
    await setUpRig();
    final result = <Object?>[];
    await _openSettings(tester, services(), bridge, result);
    flaky
      ..failWrites = true
      ..only = {'bridges'};
    await tap(tester, find.text('Remove bridge'));
    await tap(tester, find.widgetWithText(FilledButton, 'Remove bridge'));
    expect(find.text('Could not save. Please try again.'), findsOneWidget);
    expect(find.byType(LinearProgressIndicator), findsNothing);
    expect(tester.widget<PopScope>(find.byType(PopScope).last).canPop, isTrue);
    expect(result, isEmpty);
  });

  testWidgets('a failing remove after an unconfirmed revocation keeps the '
      'advice, also on a retry', (tester) async {
    await setUpRig();
    gw.confirmsSignOut = false;
    final result = <Object?>[];
    await _openSettings(tester, services(), bridge, result);
    flaky
      ..failWrites = true
      ..only = {'bridges'};
    await tap(tester, find.text('Remove bridge'));
    await tap(tester, find.widgetWithText(FilledButton, 'Remove bridge'));
    expect(find.textContaining('Could not save'), findsOneWidget);
    expect(find.textContaining('could not be confirmed'), findsOneWidget);
    // The mock already forgot the token; the retry has nothing to revoke but
    // the first answer still counts. A real gateway answers the same way.
    gw.confirmsSignOut = true;
    await tap(tester, find.text('Remove bridge'));
    await tap(tester, find.widgetWithText(FilledButton, 'Remove bridge'));
    expect(find.textContaining('could not be confirmed'), findsOneWidget);
    flaky.failWrites = false;
    await tap(tester, find.text('Remove bridge'));
    await tap(tester, find.widgetWithText(FilledButton, 'Remove bridge'));
    expect(result, ['unconfirmed']);
  });

  testWidgets('a failing edit after an unconfirmed revocation keeps the '
      'advice, also on a retry', (tester) async {
    await setUpRig();
    bridge = bridge.copyWith(pin: const TrustPin.system());
    await store.save(bridge);
    await store.put(Secret.token, bridge.id, 'mock-token');
    gw.confirmsSignOut = false;
    final result = <Object?>[];
    await _openSettings(tester, services(), bridge, result);
    await tester.enterText(
      find.widgetWithText(TextField, '10.0.0.1:443'),
      'other.example.org',
    );
    flaky
      ..failWrites = true
      ..only = {'bridges'};
    await tap(tester, find.byKey(const Key('saveBridge')));
    expect(find.textContaining('Could not save'), findsOneWidget);
    expect(find.textContaining('could not be confirmed'), findsOneWidget);
    gw.confirmsSignOut = true;
    await tap(tester, find.byKey(const Key('saveBridge')));
    expect(find.textContaining('could not be confirmed'), findsOneWidget);
    flaky.failWrites = false;
    await tap(tester, find.byKey(const Key('saveBridge')));
    expect(result, ['unconfirmed']);
  });

  Future<void> pumpAdd(WidgetTester tester, Services svc) async {
    await tester.pumpWidget(
      MaterialApp(
        home: Builder(
          builder: (context) => TextButton(
            onPressed: () => Navigator.of(context).push<Object?>(
              MaterialPageRoute(builder: (_) => AddScreen(services: svc)),
            ),
            child: const Text('open'),
          ),
        ),
      ),
    );
    await tester.tap(find.text('open'));
    await settle(tester);
    await tester.enterText(find.byType(TextField).first, '10.0.0.9:443');
  }

  testWidgets('adding: a failing save leaves the add screen usable', (
    tester,
  ) async {
    await setUpRig();
    await pumpAdd(tester, services());
    flaky.failWrites = true;
    await tap(tester, find.text('Connect'));
    await tap(tester, find.text('Fingerprint matches'));
    // A storage problem is said as such, not as a connection problem.
    expect(find.text('Could not save. Please try again.'), findsOneWidget);
    expect(find.textContaining('No secure connection'), findsNothing);
    expect((await store.bridges()).length, 1, reason: 'nothing was added');
    expect(find.byType(AddScreen), findsOneWidget);
    expect(find.byType(LinearProgressIndicator), findsNothing);
    expect(
      tester
          .widget<FilledButton>(find.widgetWithText(FilledButton, 'Connect'))
          .onPressed,
      isNotNull,
    );
  });

  testWidgets('adding: an unreachable address is still a connection error', (
    tester,
  ) async {
    await setUpRig();
    gw.probeFails = true;
    await pumpAdd(tester, services());
    await tap(tester, find.text('Connect'));
    expect(find.text('No secure connection to 10.0.0.9:443.'), findsOneWidget);
    expect(find.text('Could not save. Please try again.'), findsNothing);
  });

  testWidgets('adding: a failing widget publish still completes the add', (
    tester,
  ) async {
    await setUpRig();
    await pumpAdd(tester, services(brokenWidgets: true));
    await tap(tester, find.text('Connect'));
    await tap(tester, find.text('Fingerprint matches'));
    expect(find.byType(AddScreen), findsNothing);
    expect((await store.bridges()).length, 2);
  });
}
