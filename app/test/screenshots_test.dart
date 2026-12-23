/// Review images with a MOCK bridge, rendered headless (not on a device).
/// Run with SCREENSHOTS=1; skipped otherwise.
library;

import 'dart:io';
import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hifi_bridge/main.dart';
import 'package:hifi_bridge/src/api.dart';
import 'package:hifi_bridge/src/store.dart';
import 'package:hifi_bridge/src/ui/tab_bar.dart';

import '../test_support/fake_bridge.dart';
import '../test_support/fakes.dart';
import '../test_support/tabs_fakes.dart';

Future<void> fonts() async {
  final dir =
      '${Platform.environment['FLUTTER_ROOT']}/bin/cache/artifacts/material_fonts';
  Future<void> load(String family, List<String> files) async {
    final loader = FontLoader(family);
    for (final f in files) {
      loader.addFont(
        File('$dir/$f').readAsBytes().then((b) => ByteData.sublistView(b)),
      );
    }
    await loader.load();
  }

  await load('Roboto', [
    'Roboto-Regular.ttf',
    'Roboto-Medium.ttf',
    'Roboto-Bold.ttf',
  ]);
  await load('MaterialIcons', ['MaterialIcons-Regular.otf']);
  // The SDK has no serif face: Classic headings are drawn with a stand-in.
  await load('serif', ['Roboto-Medium.ttf']);
}

void main() {
  final enabled = Platform.environment['SCREENSHOTS'] == '1';
  if (enabled) setUpAll(fonts);

  Future<void> settle(WidgetTester tester) async {
    for (var i = 0; i < 10; i++) {
      await tester.pump(const Duration(milliseconds: 100));
    }
  }

  Future<void> shot(WidgetTester tester, String name) async {
    await settle(tester);
    expect(tester.takeException(), isNull, reason: name);
    final view = tester.binding.renderViews.first;
    await tester.runAsync(() async {
      final layer = view.debugLayer! as OffsetLayer;
      final image = await layer.toImage(view.paintBounds);
      final bytes = await image.toByteData(format: ui.ImageByteFormat.png);
      File(
          '${Platform.environment['SCREENSHOT_DIR'] ?? 'screenshots/app'}/$name.png',
        )
        ..createSync(recursive: true)
        ..writeAsBytesSync(bytes!.buffer.asUint8List());
    });
  }

  for (final (language, brightness, admin) in [
    ('en', Brightness.light, false),
    ('de', Brightness.dark, true),
  ]) {
    for (final (device, size) in [
      ('phone', const Size(412, 915)),
      ('tablet', const Size(1280, 800)),
    ]) {
      testWidgets('screens $language $device', skip: !enabled, (tester) async {
        tester.view.physicalSize = size * 2;
        tester.view.devicePixelRatio = 2;
        tester.platformDispatcher.localesTestValue = [Locale(language)];
        tester.platformDispatcher.platformBrightnessTestValue = brightness;
        addTearDown(tester.view.reset);
        addTearDown(tester.platformDispatcher.clearAllTestValues);
        final bridge = FakeBridge();
        bridge.status['states'] = {
          'bluetooth_connection': 'connected',
          'lyrion_reachability': 'reachable',
        };
        final api = TabsMockApi(bridge);
        final rig = Rig(mock: api);
        await rig.addBridge('1', 'Kitchen');
        await rig.addBridge('2', 'Studio', signedIn: false);
        if (admin) await rig.store.put(Secret.adminToken, '1', 'mock-admin');
        final theme = brightness == Brightness.dark ? 'dark' : 'light';
        final suffix = '$device-$language-$theme${admin ? '-admin' : ''}';
        await tester.pumpWidget(HifiBridgeApp(services: rig.services));
        addTearDown(() => tester.pumpWidget(const SizedBox()));
        await shot(tester, '1-overview-$suffix');

        Future<void> tab(AppTab t) async {
          await tester.tap(
            device == 'phone'
                ? find.byKey(ValueKey('tab-${t.name}'))
                : find.descendant(
                    of: find.byType(NavigationRail),
                    matching: find.byIcon(t.icon),
                  ),
          );
          await settle(tester);
        }

        await tab(AppTab.devices);
        await shot(tester, '2-devices-$suffix');
        await tab(AppTab.settings);
        await shot(tester, '3-settings-$suffix');
        await tab(AppTab.system);
        await shot(tester, '4-system-$suffix');
        await tester.drag(find.byType(Scrollable).first, const Offset(0, -900));
        await shot(tester, '4-system-diagnostics-$suffix');
        await tab(AppTab.settings);
        await tester.scrollUntilVisible(
          find.byKey(const ValueKey('section-bluetooth')),
          300,
          scrollable: find.byType(Scrollable).first,
        );
        await tester.tap(find.byKey(const ValueKey('section-bluetooth')));
        await settle(tester);
        await shot(tester, '5-settings-page-$suffix');
        await tester.binding.handlePopRoute();
        await settle(tester);
        await tab(AppTab.overview);
        await tester.tap(find.byKey(const Key('openTarget')));
        await settle(tester);
        await shot(tester, '6-target-$suffix');
        await tester.binding.handlePopRoute();
        await settle(tester);
        rig.api.failure = const BridgeException(Failure.unreachable);
        rig.clock = rig.clock.add(const Duration(seconds: 30));
        await tester.pump(const Duration(seconds: 6));
        await shot(tester, '7-offline-$suffix');
      });
    }
  }

  for (final (family, brightness) in [
    ('classic', Brightness.light),
    ('classic', Brightness.dark),
    ('spectrum', Brightness.light),
    ('spectrum', Brightness.dark),
  ]) {
    testWidgets('theme $family $brightness', skip: !enabled, (tester) async {
      tester.view.physicalSize = const Size(412, 915) * 2;
      tester.view.devicePixelRatio = 2;
      tester.platformDispatcher.platformBrightnessTestValue = brightness;
      addTearDown(tester.view.reset);
      addTearDown(tester.platformDispatcher.clearAllTestValues);
      final rig = Rig();
      await rig.addBridge('1', 'Kitchen');
      await rig.kv.write('themeFamily', family);
      await tester.pumpWidget(HifiBridgeApp(services: rig.services));
      addTearDown(() => tester.pumpWidget(const SizedBox()));
      final suffix = '$family-${brightness.name}';
      await shot(tester, 'theme-$suffix');
      await tester.tap(find.byKey(const Key('menu')));
      await settle(tester);
      await tester.tap(find.text('App settings'));
      await shot(tester, 'theme-settings-$suffix');
    });
  }
}
