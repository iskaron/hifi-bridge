/// Saves a text as a file of the browser (the diagnostics file). Only the web
/// build can; elsewhere it reports false. Tests replace [fileSaver].
library;

import 'files.dart';
import 'download_stub.dart'
    if (dart.library.js_interop) 'download_web.dart'
    as impl;

typedef FileSaver = bool Function(String name, String text);

FileSaver fileSaver = impl.saveTextFile;

/// Saves [text] as a file: through the document picker of the app (the owner names the place) where there is one, else the browser's
/// download. False when it could not be saved; a cancelled picker also counts as not saved but is no error ([cancelled]).
Future<SaveResult> saveFile(String name, String mime, String text) async {
  final files = filePlatform;
  if (files == null) {
    return fileSaver(name, text) ? SaveResult.saved : SaveResult.failed;
  }
  try {
    return await files.saveText(name, mime, text)
        ? SaveResult.saved
        : SaveResult.cancelled;
  } on FileProblem {
    return SaveResult.failed;
  }
}

enum SaveResult { saved, cancelled, failed }
