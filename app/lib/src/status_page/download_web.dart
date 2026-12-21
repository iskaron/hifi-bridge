import 'dart:async';
import 'dart:js_interop';

import 'package:web/web.dart' as web;

/// How long the Blob URL stays valid after the click: the classic page's `data-blob-download`
/// (static/app.js) releases it after 30 s as well, so a slow save dialog still finds the data.
const blobUrlLifetime = Duration(seconds: 30);

/// A download through a Blob link, like the classic page's `data-blob-download`.
bool saveTextFile(String name, String text) {
  final blob = web.Blob(
    [text.toJS].toJS,
    web.BlobPropertyBag(type: 'application/json'),
  );
  final url = web.URL.createObjectURL(blob);
  final a = web.HTMLAnchorElement()
    ..href = url
    ..download = name;
  web.document.body!.append(a);
  a.click();
  a.remove();
  Timer(blobUrlLifetime, () => web.URL.revokeObjectURL(url)); // not at once
  return true;
}
