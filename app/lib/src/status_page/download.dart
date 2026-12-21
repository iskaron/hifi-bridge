/// Saves a text as a file of the browser (the diagnostics file). Only the web
/// build can; elsewhere it reports false. Tests replace [fileSaver].
library;

import 'download_stub.dart'
    if (dart.library.js_interop) 'download_web.dart'
    as impl;

typedef FileSaver = bool Function(String name, String text);

FileSaver fileSaver = impl.saveTextFile;
