/// One settings section ("playback", "bluetooth", "appearance") of the web
/// session's `settings/<section>` functions (bridge `api_settings.py`). The
/// bridge's answer replaces the values; nothing is assumed from what was sent.
library;

import 'dart:convert';

import 'package:flutter/foundation.dart';

import '../target/target_api.dart';

/// The outcome of a save: [ok], or why not (a bridge code, the refused
/// [field] and the setting's own [reason], e.g. `invalid_int`).
class SaveResult {
  const SaveResult.ok() : ok = true, code = null, field = null, reason = null;
  const SaveResult.refused(this.code, {this.field, this.reason}) : ok = false;
  final bool ok;
  final String? code, field, reason;
}

class SettingsModel extends ChangeNotifier {
  SettingsModel(this._channel, this.section);
  final JsonChannel _channel;
  final String section;

  Map<String, Object?>? values;

  /// Playback only: the appliance has one format; an MP3 encoder exists; the
  /// meter's numbers (null: meter off).
  bool mp3Only = false, mp3Encoder = true;
  Map<String, dynamic>? meter;

  /// Logging only: what the remote syslog sent so far (null: not running).
  Map<String, dynamic>? syslog;

  /// MQTT: whether a password is stored (it is never sent back). Access: the certificate status.
  bool passwordSet = false;
  Map<String, dynamic>? status;

  /// Null while fine, else `unreachable`, `signed_out`, `upgrade`, `scope`, ...
  String? problem;
  bool _disposed = false;

  bool get loaded => values != null;

  static String _code(TargetError e) => switch (e.failure) {
    TargetFailure.signedOut => 'signed_out',
    TargetFailure.upgradeRequired => 'upgrade',
    TargetFailure.unreachable => 'unreachable',
    _ => e.code ?? 'bad_response',
  };

  Future<void> load() async {
    try {
      final r = await _channel.call('settings/$section');
      if (_disposed) return;
      _take(r);
    } on TargetError catch (e) {
      if (_disposed) return;
      problem = _code(e);
    }
    notifyListeners();
  }

  Map<String, dynamic>? _decode(JsonReply r) {
    try {
      final d = jsonDecode(r.body);
      return d is Map<String, dynamic> ? d : null;
    } on FormatException {
      return null;
    }
  }

  bool _take(JsonReply r) {
    final d = _decode(r);
    if (r.status == 200 && d != null && d['values'] is Map) {
      values = Map<String, Object?>.from(d['values'] as Map);
      mp3Only = d['mp3_only'] == true;
      mp3Encoder = d['mp3_encoder'] != false;
      meter = d['meter'] is Map
          ? Map<String, dynamic>.from(d['meter'] as Map)
          : null;
      syslog = d['syslog'] is Map
          ? Map<String, dynamic>.from(d['syslog'] as Map)
          : null;
      passwordSet = d['mqtt_password_set'] == true;
      status = d['status'] is Map
          ? Map<String, dynamic>.from(d['status'] as Map)
          : null;
      problem = null;
      return true;
    }
    final code = d?['error'] as String?;
    problem = switch (r.status) {
      401 => 'signed_out',
      404 when code == null || code == 'not_found' => 'upgrade',
      403 => code == 'csrf' || code == 'origin' ? 'signed_out' : 'scope',
      _ => code ?? 'http_${r.status}',
    };
    return false;
  }

  /// Saves [changes] (only the changed fields); all-or-nothing on the bridge.
  Future<SaveResult> save(Map<String, Object?> changes) async {
    try {
      final r = await _channel.call('settings/$section', changes);
      if (_disposed) return const SaveResult.ok();
      final before = problem;
      if (_take(r)) {
        notifyListeners();
        return const SaveResult.ok();
      }
      final why = problem ?? 'bad_response';
      problem = before; // a refused save is not a broken page
      final d = _decode(r);
      final field = d?['field'] as String?;
      return SaveResult.refused(
        why,
        field: field == null || field.isEmpty ? null : field,
        reason: d?['reason'] as String?,
      );
    } on TargetError catch (e) {
      return SaveResult.refused(_code(e));
    }
  }

  /// An action of the section (`settings/access/renew`, `.../custom`): ok, or
  /// why not (the bridge's `error`, with `reason` for a certificate refusal).
  Future<SaveResult> action(String path, [Map<String, Object?>? body]) async {
    try {
      final r = await _channel.call(path, body ?? const {});
      if (r.status == 200) return const SaveResult.ok();
      final d = _decode(r);
      return SaveResult.refused(
        (d?['error'] as String?) ??
            (r.status == 401 ? 'signed_out' : 'http_${r.status}'),
        field: d?['field'] as String?,
        reason: d?['reason'] as String?,
      );
    } on TargetError catch (e) {
      return SaveResult.refused(_code(e));
    }
  }

  @override
  void dispose() {
    _disposed = true;
    super.dispose();
  }
}
