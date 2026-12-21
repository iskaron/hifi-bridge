/// What the web build's start means, free of browser code so that it can be
/// tested on the Dart VM. The fetch itself is in web_channel.dart.
library;

import 'dart:async';
import 'dart:convert';

import 'target_api.dart';

/// The bridge's normal login, which returns to this page.
const loginUrl = '/login?next=/app/';

/// Start of the page: the CSRF token of a signed-in session, or why not.
class WebStart {
  const WebStart({this.csrf, this.error});
  final String? csrf;

  /// `signed_out`, `unreachable`, `upgrade` (bridge without these routes) or
  /// another code. Only `signed_out` (a clear 401) leads to the login.
  final String? error;
}

/// The GETs the start of the page waits for. Each is given up (and aborted)
/// after [readLimit]; POSTs are never cut off or repeated by this.
const startReads = {'session', 'status', 'system', 'pairing/request'};
const readLimit = Duration(seconds: 10);

/// [send], but no longer than [limit]: then [abort] ends the request, so that
/// no late answer arrives, and the bridge counts as unreachable.
Future<JsonReply> withLimit(
  Future<JsonReply> Function() send,
  void Function() abort, {
  Duration limit = readLimit,
}) async {
  try {
    return await send().timeout(limit);
  } on TimeoutException {
    abort();
    throw const TargetError(TargetFailure.unreachable);
  }
}

/// A signed-in call found the session gone: 401, or for a POST the stale CSRF
/// token (the bridge never asks a GET for one).
bool sessionLost(int status, String? code, {required bool post}) =>
    status == 401 || (post && status == 403 && code == 'csrf');

/// Codes this page gives its own meaning: a body cannot claim them.
const _ownCodes = {'signed_out', 'unreachable', 'upgrade'};

/// Asks for the session once. It always ends: no answer within [timeout] is
/// `unreachable`, an answer that cannot be read is `bad_response`. Only the
/// status 401 (the bridge's answer without a session) means `signed_out`.
Future<WebStart> readSession(
  Future<JsonReply> Function() fetch, {
  Duration timeout = const Duration(seconds: 15),
}) async {
  final JsonReply r;
  try {
    r = await fetch().timeout(timeout);
  } on TargetError {
    return const WebStart(error: 'unreachable');
  } on TimeoutException {
    return const WebStart(error: 'unreachable');
  }
  if (r.status == 401) return const WebStart(error: 'signed_out');
  if (r.status == 404) return const WebStart(error: 'upgrade');
  Object? d;
  try {
    d = jsonDecode(r.body);
  } on FormatException {
    d = null;
  }
  if (d is Map<String, dynamic>) {
    final csrf = d['csrf'], code = d['error'];
    if (r.status == 200 && csrf is String && csrf.isNotEmpty) {
      return WebStart(csrf: csrf);
    }
    if (r.status != 200 && code is String && !_ownCodes.contains(code)) {
      return WebStart(error: code);
    }
  }
  return const WebStart(error: 'bad_response');
}
