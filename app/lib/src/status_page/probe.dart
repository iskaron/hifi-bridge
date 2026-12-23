/// Hands layout facts of the preview to the page's JavaScript (web only) for
/// the screenshot comparison; does nothing elsewhere.
library;

export 'probe_stub.dart' if (dart.library.js_interop) 'probe_web.dart';
