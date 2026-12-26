/// App Store screenshots of the REAL Flutter UI on an iOS Simulator.
///
/// Not part of the app: the workflow `ios-store-screenshots.yml` copies this directory into a throw-away copy of `app/` and adds
/// `integration_test` there, so the release project, its lock file and the release binary stay untouched. The bridge is the test
/// fixture of the app tests (neutral fake data, nothing talks to a network); the UI, fonts, layout and rendering are the real ones.
/// The host driver (../test_driver) takes each picture with `simctl` while the test waits, so the status bar is real, too.
/// Language: --dart-define=SHOT_LANG=en|de.
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hifi_bridge/main.dart';
import 'package:hifi_bridge/src/store.dart';
import 'package:hifi_bridge/src/ui/tab_bar.dart';
import 'package:integration_test/integration_test.dart';

import '../test_support/fake_bridge.dart';
import '../test_support/fakes.dart';
import '../test_support/tabs_fakes.dart';

const _language = String.fromEnvironment('SHOT_LANG', defaultValue: 'en');

void main() {
  final binding = IntegrationTestWidgetsFlutterBinding.ensureInitialized();

  testWidgets('store screenshots $_language', (tester) async {
    expect(_language, anyOf('en', 'de'));
    final bridge = FakeBridge();
    bridge.status['states'] = {
      'bluetooth_connection': 'connected',
      'lyrion_reachability': 'reachable',
    };
    final rig = Rig(mock: TabsMockApi(bridge));
    await rig.addBridge('1', _language == 'de' ? 'Wohnzimmer' : 'Living room');
    await rig.addBridge('2', _language == 'de' ? 'Arbeitszimmer' : 'Study');
    await rig.store.put(Secret.adminToken, '1', 'mock-admin');
    await rig.kv.write('language', _language);
    await rig.kv.write('theme', 'light');

    Future<void> settle() async {
      for (var i = 0; i < 12; i++) {
        await tester.pump(const Duration(milliseconds: 100));
      }
      expect(tester.takeException(), isNull);
    }

    var n = 0;
    Future<void> shot(String name) async {
      await settle();
      await binding.takeScreenshot('${(++n).toString().padLeft(2, '0')}-$name');
    }

    final wide = tester.view.physicalSize.shortestSide /
            tester.view.devicePixelRatio >=
        600;
    Future<void> tab(AppTab t) async {
      await tester.tap(
        wide
            ? find.descendant(
                of: find.byType(NavigationRail),
                matching: find.byIcon(t.icon),
              )
            : find.byKey(ValueKey('tab-${t.name}')),
      );
      await settle();
    }

    await tester.pumpWidget(HifiBridgeApp(services: rig.services));
    await shot('overview');
    await tab(AppTab.devices);
    await shot('devices');
    await tab(AppTab.settings);
    await shot('settings');
    await tab(AppTab.system);
    await shot('system');
    await tab(AppTab.overview);
    await tester.tap(find.byKey(const Key('openTarget')));
    await shot('playback-target');
  });
}
