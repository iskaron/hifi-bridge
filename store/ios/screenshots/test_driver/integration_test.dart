/// Persist each native iOS capture. The driver receives the images together
/// after the test, when the simulator is already on the last page.
library;

import 'dart:io';

import 'package:integration_test/integration_test_driver_extended.dart';

Future<void> main() {
  final dir = Platform.environment['SHOT_DIR'];
  if (dir == null || dir.isEmpty) throw StateError('SHOT_DIR required');
  Directory(dir).createSync(recursive: true);
  return integrationDriver(
    onScreenshot: (name, bytes, [args]) async {
      if (!RegExp(r'^[0-9]{2}-[a-z-]+$').hasMatch(name) || bytes.isEmpty) {
        return false;
      }
      await File('$dir/$name.png').writeAsBytes(bytes, flush: true);
      return true;
    },
  );
}
