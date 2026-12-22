/// The details of the diagnostics and system pages (log lines, faults, trends,
/// network, MQTT) through the web session's functions (bridge `api_pages.py`).
/// A read replaces the data; a failed read keeps the last data and names why.
library;

import 'dart:convert';

import 'package:flutter/foundation.dart';

import '../target/manage_api.dart';
import '../target/target_api.dart';

class DetailsModel extends ChangeNotifier {
  DetailsModel(this._channel, this.path);
  final JsonChannel _channel;
  final String path;

  Map<String, dynamic>? data;

  /// Null while fine, else `unreachable`, `signed_out`, `upgrade`, ...
  String? problem;
  bool _disposed = false;

  Future<void> load() async {
    try {
      final r = await _channel.call(path);
      if (_disposed) return;
      final d = _decode(r);
      if (r.status == 200 && d != null) {
        data = d;
        problem = null;
      } else {
        final code = d?['error'] as String?;
        problem = switch (r.status) {
          401 => 'signed_out',
          404 when code == null || code == 'not_found' => 'upgrade',
          _ => code ?? 'http_${r.status}',
        };
      }
    } on TargetError catch (e) {
      if (_disposed) return;
      problem = switch (e.failure) {
        TargetFailure.signedOut => 'signed_out',
        TargetFailure.upgradeRequired => 'upgrade',
        TargetFailure.unreachable => 'unreachable',
        _ => e.code ?? 'bad_response',
      };
    }
    notifyListeners();
  }

  /// A POST of the same area (`diagnostics/check`, `security/token`): the
  /// answer, or the bridge's error code with its whole answer ([error]).
  Future<
    ({Map<String, dynamic>? body, String? problem, Map<String, dynamic>? error})
  >
  post(String name, [Map<String, Object?> body = const {}]) async {
    try {
      final r = await _channel.call(name, body);
      final d = _decode(r);
      if (r.status == 200 && d != null) {
        return (body: d, problem: null, error: null);
      }
      return (
        body: null,
        problem:
            (d?['error'] as String?) ??
            (r.status == 401 ? 'signed_out' : 'http_${r.status}'),
        error: d,
      );
    } on TargetError catch (e) {
      return (
        body: null,
        problem: switch (e.failure) {
          TargetFailure.signedOut => 'signed_out',
          TargetFailure.unreachable => 'unreachable',
          _ => e.code ?? 'bad_response',
        },
        error: null,
      );
    }
  }

  /// A file as the body of a POST (the update package), streamed; the same answer shape as [post]. Only a channel that holds the
  /// management right can ([UploadChannel]): the web build never gets here.
  Future<
    ({Map<String, dynamic>? body, String? problem, Map<String, dynamic>? error})
  >
  upload(
    String name,
    Stream<List<int>> data,
    int length, {
    String? fileName,
    void Function(int sent)? onProgress,
  }) async {
    final c = _channel;
    if (c is! UploadChannel) {
      return (body: null, problem: 'unsupported', error: null);
    }
    try {
      final r = await c.upload(
        name,
        data,
        length,
        fileName: fileName,
        onProgress: onProgress,
      );
      final d = _decode(r);
      if (r.status == 200 && d != null) {
        return (body: d, problem: null, error: null);
      }
      return (
        body: null,
        problem:
            (d?['error'] as String?) ??
            (r.status == 401 ? 'signed_out' : 'http_${r.status}'),
        error: d,
      );
    } on TargetError catch (e) {
      return (
        body: null,
        problem: switch (e.failure) {
          TargetFailure.signedOut => 'signed_out',
          TargetFailure.unreachable => 'no_connection',
          _ => e.code ?? 'bad_response',
        },
        error: null,
      );
    }
  }

  /// The raw text of a read (the diagnostics file), or why not.
  Future<({String? text, String? problem})> readText(String name) async {
    try {
      final r = await _channel.call(name);
      return r.status == 200
          ? (text: r.body, problem: null)
          : (
              text: null,
              problem: r.status == 401 ? 'signed_out' : 'http_${r.status}',
            );
    } on TargetError catch (e) {
      return (
        text: null,
        problem: e.failure == TargetFailure.unreachable
            ? 'unreachable'
            : (e.code ?? 'bad_response'),
      );
    }
  }

  static Map<String, dynamic>? _decode(JsonReply r) {
    try {
      final d = jsonDecode(r.body);
      return d is Map<String, dynamic> ? d : null;
    } on FormatException {
      return null;
    }
  }

  @override
  void dispose() {
    _disposed = true;
    super.dispose();
  }
}
