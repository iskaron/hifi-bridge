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

import '../test_support/fakes.dart';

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
      File('screenshots/app/$name.png')
        ..createSync(recursive: true)
        ..writeAsBytesSync(bytes!.buffer.asUint8List());
    });
  }

  for (final (language, brightness) in [
    ('en', Brightness.light),
    ('de', Brightness.dark),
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
        final rig = Rig();
        await rig.addBridge('1', 'Kitchen');
        await rig.addBridge('2', 'Studio', signedIn: false);
        final theme = brightness == Brightness.dark ? 'dark' : 'light';
        final suffix = '$device-$language-$theme';
        await tester.pumpWidget(HifiBridgeApp(services: rig.services));
        addTearDown(() => tester.pumpWidget(const SizedBox()));
        await shot(tester, '1-overview-$suffix');

        final tabs = find.byType(
          device == 'phone' ? NavigationBar : NavigationRail,
        );
        Future<void> tab(IconData icon) async {
          await tester.tap(
            find.descendant(of: tabs, matching: find.byIcon(icon)),
          );
        }

        await tab(Icons.smartphone_outlined);
        await shot(tester, '2-devices-$suffix');
        await tab(Icons.tune_outlined);
        await shot(tester, '3-system-$suffix');
        await tab(Icons.home_outlined);
        rig.api.failure = const BridgeException(Failure.unreachable);
        rig.clock = rig.clock.add(const Duration(seconds: 30));
        await tester.pump(const Duration(seconds: 6));
        await shot(tester, '4-offline-$suffix');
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
