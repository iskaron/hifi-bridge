/// The web build's channel: same-origin fetch to the bridge that served the
/// page, with the bridge's existing WebUI session (cookie of the normal login,
/// HttpOnly, SameSite=Strict) - no app token, so a closed or reloaded tab never
/// leaves anything behind. Routes /api/target/* (the seven target functions);
/// every POST carries the session's CSRF token, which is held in memory only
/// (GET /api/target/session). The bridge also checks Origin on every POST.
library;

import 'dart:convert';
import 'dart:js_interop';

import 'package:web/web.dart' as web;

import 'target_api.dart';
import 'web_session.dart';

export 'web_session.dart';

Future<JsonReply> _fetch(
  String path, {
  String? csrf,
  Map<String, Object?>? body,
}) async {
  final headers = web.Headers();
  if (body != null) {
    headers.append('Content-Type', 'application/json');
    if (csrf != null) headers.append('X-CSRF-Token', csrf);
  }
  final abort = web.AbortController();
  final init = web.RequestInit(
    signal: abort.signal,
    method: body == null ? 'GET' : 'POST',
    headers: headers,
    credentials: 'same-origin',
    cache: 'no-store',
    redirect: 'error',
  );
  if (body != null) init.body = jsonEncode(body).toJS;
  Future<JsonReply> send() async {
    try {
      final resp = await web.window
          .fetch('/api/target/$path'.toJS, init)
          .toDart;
      final text = (await resp.text().toDart).toDart;
      return JsonReply(resp.status, text);
    } on Object {
      throw const TargetError(TargetFailure.unreachable);
    }
  }

  return body == null && startReads.contains(path)
      ? withLimit(send, () => abort.abort())
      : send();
}

String? _error(JsonReply r) {
  try {
    final d = jsonDecode(r.body);
    return d is Map<String, dynamic> ? d['error'] as String? : null;
  } on FormatException {
    return null;
  }
}

Future<WebStart> startSession() => readSession(() => _fetch('session'));

class WebChannel implements JsonChannel {
  WebChannel(this.csrf, {required this.onSessionLost});

  /// Replaced when the owner changes the password: the bridge then starts a
  /// new session for this browser and answers with its CSRF token.
  String csrf;
  final void Function() onSessionLost;

  @override
  Future<JsonReply> call(String path, [Map<String, Object?>? body]) async {
    final r = await _fetch(path, csrf: csrf, body: body);
    if (sessionLost(r.status, _error(r), post: body != null)) onSessionLost();
    if (path == 'security/password' && r.status == 200) {
      try {
        final d = jsonDecode(r.body);
        if (d is Map<String, dynamic> && d['new_csrf'] is String) {
          csrf = d['new_csrf'] as String;
        }
      } on FormatException {
        // the answer was not JSON: the next call finds out the session state
      }
    }
    return r;
  }
}

/// The classic logout of the WebUI (same session, its CSRF token). True once
/// the bridge says the session is gone: the answer of /logout is a redirect,
/// which looks the same when it refused.
/// Sent once; no answer within [readLimit] is "not known to be gone".
Future<bool> logout(String csrf) async {
  final abort = web.AbortController();
  try {
    await withLimit(() async {
      final resp = await web.window
          .fetch(
            '/logout'.toJS,
            web.RequestInit(
              signal: abort.signal,
              method: 'POST',
              headers: web.Headers()..append('X-CSRF-Token', csrf),
              credentials: 'same-origin',
              cache: 'no-store',
              redirect: 'manual',
            ),
          )
          .toDart;
      return JsonReply(resp.status, '');
    }, () => abort.abort());
    return (await _fetch('session')).status == 401;
  } on Object {
    return false;
  }
}

void navigate(String url) => web.window.location.assign(url);

/// Leaves no history entry behind: "back" from the login does not return here.
void replace(String url) => web.window.location.replace(url);

/// The bridge's own light/dark setting, which the bridge writes into the page
/// (webui/flutter_web.py); null: follow the browser.
String? pageTheme() => web.document.documentElement?.getAttribute('data-theme');
