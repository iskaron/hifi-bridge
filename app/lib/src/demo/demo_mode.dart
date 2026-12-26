/// The one switch the shared pages consult to keep the demo away from the phone: while [DemoMode.active] no document picker, no file
/// write, no clipboard and no real password entry is reachable. Pure Dart; set only by the app shell when the demo starts and ends.
library;

import '../status_page/files.dart';

abstract final class DemoMode {
  static bool active = false;
}

/// Stands in for the platform's document picker and writer while the demo runs: nothing is read or written. A "save" is only pretended
/// (the owner sees the usual confirmation, the text is dropped); choosing a file is not offered.
class DemoFiles implements FilePlatform {
  const DemoFiles();
  @override
  Future<PickedFile?> pick({
    required int maxBytes,
    List<String> types = const [],
  }) async => null;
  @override
  Stream<List<int>> open(PickedFile file) => const Stream.empty();
  @override
  Future<String> readText(PickedFile file) async =>
      throw const FileProblem('unsupported');
  @override
  Future<bool> saveText(String name, String mime, String text) async => true;
  @override
  Future<void> discard(PickedFile file) async {}
}
