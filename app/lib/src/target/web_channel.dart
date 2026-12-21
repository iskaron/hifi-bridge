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

/// The bridge's normal login, which returns to this page.
const loginUrl = '/login?next=/app/';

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
  final init = web.RequestInit(
    method: body == null ? 'GET' : 'POST',
    headers: headers,
    credentials: 'same-origin',
    cache: 'no-store',
    redirect: 'error',
  );
  if (body != null) init.body = jsonEncode(body).toJS;
  try {
    final resp = await web.window.fetch('/api/target/$path'.toJS, init).toDart;
    final text = (await resp.text().toDart).toDart;
    return JsonReply(resp.status, text);
  } on Object {
    throw const TargetError(TargetFailure.unreachable);
  }
}

String? _error(JsonReply r) {
  try {
    final d = jsonDecode(r.body);
    return d is Map<String, dynamic> ? d['error'] as String? : null;
  } on FormatException {
    return null;
  }
}

/// Session gone (expired, logged out elsewhere) or its CSRF token stale.
bool sessionLost(JsonReply r) =>
    r.status == 401 || (r.status == 403 && _error(r) == 'csrf');

/// Start of the page: the CSRF token of a signed-in session, or why not.
class WebStart {
  const WebStart({this.csrf, this.error});
  final String? csrf;

  /// `signed_out`, `upgrade` (bridge without these routes) or another code.
  final String? error;
}

Future<WebStart> startSession() async {
  final JsonReply r;
  try {
    r = await _fetch('session');
  } on TargetError {
    return const WebStart(error: 'unreachable');
  }
  if (r.status == 200) {
    final d = jsonDecode(r.body);
    if (d is Map<String, dynamic> && d['csrf'] is String) {
      return WebStart(csrf: d['csrf'] as String);
    }
  }
  if (r.status == 401) return const WebStart(error: 'signed_out');
  if (r.status == 404) return const WebStart(error: 'upgrade');
  return WebStart(error: _error(r) ?? 'bad_response');
}

class WebChannel implements JsonChannel {
  WebChannel(this.csrf, {required this.onSessionLost});

  /// Replaced when the owner changes the password: the bridge then starts a
  /// new session for this browser and answers with its CSRF token.
  String csrf;
  final void Function() onSessionLost;

  @override
  Future<JsonReply> call(String path, [Map<String, Object?>? body]) async {
    final r = await _fetch(path, csrf: csrf, body: body);
    if (sessionLost(r)) onSessionLost();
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

void navigate(String url) => web.window.location.assign(url);
