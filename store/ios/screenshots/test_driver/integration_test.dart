/// Host side of the store screenshots: `flutter drive` runs this on the Mac. Every `takeScreenshot` of the test waits here while the
/// Simulator's own screen (with the clean status bar set by the workflow) is saved with `simctl`.
/// Environment: SIM_UDID (booted simulator), SHOT_DIR (output directory, created).
library;

import 'dart:io';

import 'package:integration_test/integration_test_driver_extended.dart';

Future<void> main() {
  final udid = Platform.environment['SIM_UDID'];
  final dir = Platform.environment['SHOT_DIR'];
  if (udid == null || dir == null) {
    stderr.writeln('SIM_UDID and SHOT_DIR are required');
    exit(2);
  }
  Directory(dir).createSync(recursive: true);
  return integrationDriver(
    onScreenshot: (name, bytes, [args]) async {
      final file = '$dir/$name.png';
      final r = await Process.run('xcrun', [
        'simctl', 'io', udid, 'screenshot', '--type=png', file,
      ]);
      if (r.exitCode != 0) {
        stderr.writeln('simctl screenshot failed: ${r.stderr}');
        return false;
      }
      return true;
    },
  );
}
