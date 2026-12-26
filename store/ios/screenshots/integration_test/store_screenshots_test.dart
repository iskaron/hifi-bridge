/// App Store screenshots of the REAL Flutter UI on an iOS Simulator.
///
/// Not part of the app: the workflow `ios-store-screenshots.yml` copies this directory into a throw-away copy of `app/` and adds
/// `integration_test` there, so the release project, its lock file and the release binary stay untouched. The bridge is the test
/// fixture of the app tests (neutral fake data, nothing talks to a network); the UI, fonts, layout and rendering are the real ones.
///
/// No `flutter drive`, no VM service, no host connection: the simulator build is installed and launched by `simctl`, takes the native
/// iOS frame of every screen with `binding.takeScreenshot` (the plugin hands the PNG bytes back in-process) and writes them itself into
/// the directory the host names in the environment variable SHOT_DIR (`simctl launch` passes SIMCTL_CHILD_SHOT_DIR; it is `<app data container>/tmp/shots`, `<lang>/NN-name.png` inside). Without it the test uses `Directory.systemTemp/shots` and logs the path. HOME is NOT the app container on the simulator. Both languages run in one start. The host reads
/// them through `simctl get_app_container`. Markers in the same directory: `progress.txt` (one line per step), then exactly one of
/// `ready` (all ten frames written) or `failed` (the reason; a `diagnostic.png` of the last screen is attempted first).
library;

import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:hifi_bridge/main.dart';
import 'package:hifi_bridge/src/store.dart';
import 'package:hifi_bridge/src/ui/tab_bar.dart';
import 'package:integration_test/integration_test.dart';

import '../test_support/fake_bridge.dart';
import '../test_support/fakes.dart';
import '../test_support/tabs_fakes.dart';

const _languages = ['en', 'de'];
const _expectedPerLanguage = 5;

void main() {
  final binding = IntegrationTestWidgetsFlutterBinding.ensureInitialized();

  testWidgets('store screenshots', (tester) async {
    final fromHost = Platform.environment['SHOT_DIR'];
    final root = Directory(
      fromHost != null && fromHost.isNotEmpty
          ? fromHost
          : '${Directory.systemTemp.path}/shots',
    );
    debugPrint(
      'store screenshots: directory ${root.path} (SHOT_DIR=$fromHost)',
    );
    // only a directory that is called "shots" is ever cleared: nothing else is touched
    if (!root.path.endsWith('/shots')) {
      throw StateError('refusing to use ${root.path}');
    }
    if (root.existsSync()) root.deleteSync(recursive: true);
    root.createSync(recursive: true);
    void progress(String line) => File(
      '${root.path}/progress.txt',
    ).writeAsStringSync('$line\n', mode: FileMode.append, flush: true);

    Future<void> settle() async {
      for (var i = 0; i < 12; i++) {
        await tester.pump(const Duration(milliseconds: 100));
      }
      expect(tester.takeException(), isNull);
    }

    Future<void> write(String path, String name) async {
      final bytes = await binding
          .takeScreenshot(name)
          .timeout(const Duration(seconds: 60));
      // a PNG, not an empty or foreign answer
      if (bytes.length < 1000 ||
          bytes[0] != 0x89 ||
          bytes[1] != 0x50 ||
          bytes[2] != 0x4E ||
          bytes[3] != 0x47) {
        throw StateError('not a PNG: $name (${bytes.length} bytes)');
      }
      File(path)
        ..parent.createSync(recursive: true)
        ..writeAsBytesSync(bytes, flush: true);
      progress('wrote $path ${bytes.length}');
    }

    try {
      final wide =
          tester.view.physicalSize.shortestSide /
              tester.view.devicePixelRatio >=
          600;
      progress(
        'start size=${tester.view.physicalSize} ratio=${tester.view.devicePixelRatio} wide=$wide',
      );
      for (final lang in _languages) {
        final bridge = FakeBridge();
        bridge.status['states'] = {
          'bluetooth_connection': 'connected',
          'lyrion_reachability': 'reachable',
        };
        final rig = Rig(mock: TabsMockApi(bridge));
        await rig.addBridge('1', lang == 'de' ? 'Wohnzimmer' : 'Living room');
        await rig.addBridge('2', lang == 'de' ? 'Arbeitszimmer' : 'Study');
        await rig.store.put(Secret.adminToken, '1', 'mock-admin');
        await rig.kv.write('language', lang);
        await rig.kv.write('theme', 'light');

        var n = 0;
        Future<void> shot(String name) async {
          await settle();
          final file = '${(++n).toString().padLeft(2, '0')}-$name';
          await write('${root.path}/$lang/$file.png', file);
        }

        Future<void> tab(AppTab t) async {
          // phones: the bottom bar's keys; iPad: the navigation rail's icons
          final target = wide
              ? find.descendant(
                  of: find.byType(NavigationRail),
                  matching: find.byIcon(t.icon),
                )
              : find.byKey(ValueKey('tab-${t.name}'));
          expect(target, findsOneWidget, reason: 'tab ${t.name} ($lang)');
          await tester.tap(target);
          await settle();
        }

        await tester.pumpWidget(const SizedBox());
        await tester.pumpWidget(HifiBridgeApp(services: rig.services));
        await shot('overview');
        await tab(AppTab.devices);
        await shot('devices');
        await tab(AppTab.settings);
        await shot('settings');
        await tab(AppTab.system);
        await shot('system');
        await tab(AppTab.overview);
        final open = find.byKey(const Key('openTarget'));
        expect(open, findsOneWidget, reason: 'openTarget ($lang)');
        await tester.tap(open);
        await shot('playback-target');
        expect(
          Directory('${root.path}/$lang').listSync().length,
          _expectedPerLanguage,
        );
      }
      // Tear the app down first, and let go of semantics the simulator's accessibility switched on during the run: otherwise the test
      // framework reports "A SemanticsHandle was active at the end of the test" after everything was written.
      await tester.pumpWidget(const SizedBox());
      tester.platformDispatcher.semanticsEnabledTestValue = false;
      await tester.pump(const Duration(milliseconds: 100));
      // `ready` only after the files were read back from disk
      var total = 0;
      for (final lang in _languages) {
        final files = Directory('${root.path}/$lang')
            .listSync()
            .whereType<File>()
            .where((f) => f.path.endsWith('.png'))
            .toList();
        if (files.length != _expectedPerLanguage) {
          throw StateError('$lang: ${files.length} frames on disk');
        }
        for (final f in files) {
          final head = f.readAsBytesSync().take(4).toList();
          if (f.lengthSync() < 1000 || head.join(',') != '137,80,78,71') {
            throw StateError('bad file on disk: ${f.path}');
          }
          total++;
        }
      }
      File('${root.path}/ready').writeAsStringSync('$total\n', flush: true);
      progress('ready $total');
    } catch (e, st) {
      try {
        await write('${root.path}/diagnostic.png', 'diagnostic');
      } on Object catch (d) {
        progress('no diagnostic: $d');
      }
      File('${root.path}/failed').writeAsStringSync('$e\n$st\n', flush: true);
      rethrow;
    }
  }, timeout: const Timeout(Duration(minutes: 8)));
}
