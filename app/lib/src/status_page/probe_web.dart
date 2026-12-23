import 'dart:js_interop';
import 'dart:js_interop_unsafe';

/// `window[name] = value` (plain JSON-like values only).
void publish(String name, Object? value) =>
    globalContext.setProperty(name.toJS, value.jsify());
