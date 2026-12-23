/// The paired phones of the pairing page through a [JsonChannel] (the same
/// `devices` functions the app uses). Answers of the bridge replace the list;
/// nothing is assumed from what was asked.
library;

import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';

import '../status.dart';
import '../target/target_api.dart';

class DevicesModel extends ChangeNotifier {
  DevicesModel(this._channel);
  final JsonChannel _channel;

  DeviceList? list;

  /// Null while fine, else a code (`unreachable`, `signed_out`, `scope`, ...).
  String? problem;
  bool _disposed = false;
  int _epoch = 0;

  Future<void> refresh() async {
    final epoch = _epoch;
    try {
      final r = await _channel.call('devices');
      if (_disposed || epoch != _epoch) return;
      _take(r);
    } on TargetError catch (e) {
      if (_disposed) return;
      problem = _code(e);
    }
    if (!_disposed) notifyListeners();
  }

  static String _code(TargetError e) => switch (e.failure) {
    TargetFailure.signedOut => 'signed_out',
    TargetFailure.upgradeRequired => 'upgrade',
    TargetFailure.unreachable => 'unreachable',
    _ => e.code ?? 'bad_response',
  };

  /// True when [r] was a good device list.
  bool _take(JsonReply r) {
    final Object? d;
    try {
      d = jsonDecode(r.body);
    } on FormatException {
      problem = 'bad_response';
      return false;
    }
    if (r.status == 200 && d is Map<String, dynamic>) {
      try {
        list = DeviceList.fromJson(d);
        problem = null;
        return true;
      } on Object {
        problem = 'bad_response';
        return false;
      }
    }
    final code = d is Map<String, dynamic> ? d['error'] as String? : null;
    problem = switch (r.status) {
      401 => 'signed_out',
      404 when code == null || code == 'not_found' => 'upgrade',
      _ => code ?? 'http_${r.status}',
    };
    return false;
  }

  Future<String?> _act(String path, Map<String, Object?> body) async {
    _epoch++;
    try {
      final r = await _channel.call(path, body);
      final before = problem;
      final ok = _take(r);
      final why = problem;
      if (!ok) problem = before; // a refused action is not a broken list
      if (!_disposed) notifyListeners();
      return ok ? null : why;
    } on TargetError catch (e) {
      return _code(e);
    }
  }

  Future<String?> setEnabled(String address, bool enabled) =>
      _act('devices/enabled', {'address': address, 'enabled': enabled});

  Future<String?> setLabel(String address, String label) =>
      _act('devices/label', {'address': address, 'label': label});

  Future<String?> remove(String address) =>
      _act('devices/remove', {'address': address});

  @override
  void dispose() {
    _disposed = true;
    super.dispose();
  }
}
