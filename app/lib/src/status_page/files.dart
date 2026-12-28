/// File actions of the owner app, without any platform type: choose a file (an update package, a backup) and save a text (the
/// backup, the diagnostics file). Android does both through the system's document picker (no storage permission, one file the
/// owner names; see FileActions.kt); the web build keeps its own browser download ([fileSaver]) and has no picker.
/// Tests replace [filePlatform].
library;

import 'files_stub.dart' if (dart.library.io) 'files_native.dart' as impl;

/// A file the owner chose, copied into the app's private cache. [path] is only ever given back to [FilePlatform].
class PickedFile {
  const PickedFile(this.path, this.name, this.size);
  final String path;

  /// A display name without path parts (the platform cleans it).
  final String name;
  final int size;
}

/// Why a file action failed: `too_large`, `unreadable`, `unwritable`, `busy`, `unsupported`.
class FileProblem implements Exception {
  const FileProblem(this.code);
  final String code;
  @override
  String toString() => 'FileProblem($code)';
}

abstract interface class FilePlatform {
  /// The owner chooses one file of [types] (mime types; empty: any). Null when they cancel. Throws [FileProblem].
  Future<PickedFile?> pick({required int maxBytes, List<String> types});

  /// The chosen file as a stream (never held in memory as a whole).
  Stream<List<int>> open(PickedFile file);

  /// The chosen file as text (UTF-8); for small files only. Throws [FormatException] for something that is not text.
  Future<String> readText(PickedFile file);

  /// The owner names the place; true when written, false when they cancel. Throws [FileProblem].
  Future<bool> saveText(String name, String mime, String text);

  /// Removes the private copy; always call it when done.
  Future<void> discard(PickedFile file);
}

FilePlatform? _platform = impl.createFilePlatform();

/// The real platform, or while the demo runs a stand-in that touches nothing (lib/src/demo/demo_mode.dart sets [demoFiles]).
FilePlatform? get filePlatform => demoFiles ?? _platform;
set filePlatform(FilePlatform? value) => _platform = value;

/// Non-null only while the demo runs.
FilePlatform? demoFiles;
