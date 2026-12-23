/// The real [StatusPort]: the bridge's own status, system, audio, pairing and
/// test-sound functions through a [JsonChannel] - the app's token channel on
/// Android, the same-origin session channel (CSRF, Origin) in the web build.
/// Fakes stay in fake_port.dart (preview and tests only).
///
/// Polling: one request round at a time (never overlapping), every
/// [interval] while active, backing off while the bridge does not answer; it
/// stops while the page is in the background ([setActive]) and when the
/// session is lost. An answer that arrives after a newer action is dropped.
library;

import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';

import '../status.dart';
import '../target/target_api.dart';
import 'port.dart';

/// A reason that is a code of the bridge or of this port, not yet a text;
/// the page translates it (see [reasonText]).
class LiveStatusPort extends ChangeNotifier implements StatusPort {
  LiveStatusPort(
    this._channel, {
    this.interval = const Duration(seconds: 2),
    this.maxBackoff = const Duration(seconds: 15),
    bool testSoundAvailable = false,
  }) : _testSound = testSoundAvailable;

  final JsonChannel _channel;
  final Duration interval;
  final Duration maxBackoff;

  StatusPageData? _data;
  StatusLoad _load = StatusLoad.loading;
  String? _problem;
  PairingRequest? _request;
  Timer? _timer;
  bool _active = false;
  bool _disposed = false;
  bool _polling = false;
  int _epoch = 0; // bumped by every action: older poll answers are dropped
  int _failures = 0;
  SystemInfo _system = const SystemInfo();
  int _systemAge = 0;

  @override
  bool get hasData => _data != null;
  @override
  StatusPageData get data => _data!;
  @override
  StatusLoad get load => _load;
  @override
  String? get problem => _problem;
  @override
  PairingRequest? get pairingRequest => _request;

  @override
  void setActive(bool active) {
    if (_active == active || _disposed) return;
    _active = active;
    _timer?.cancel();
    if (active) unawaited(refresh());
  }

  void _schedule() {
    _timer?.cancel();
    if (!_active || _disposed) return;
    if (_load == StatusLoad.signedOut || _load == StatusLoad.upgradeRequired) {
      return;
    }
    final factor = _failures == 0 ? 1 : (1 << _failures.clamp(1, 4));
    final wait = interval * factor;
    _timer = Timer(wait > maxBackoff ? maxBackoff : wait, () {
      unawaited(refresh());
    });
  }

  /// Sets [_load] to the state a failed call means; false when [r] was fine.
  bool _failed(JsonReply r) {
    if (r.status == 200) return false;
    String? code;
    try {
      final d = jsonDecode(r.body);
      if (d is Map<String, dynamic>) code = d['error'] as String?;
    } on FormatException {
      code = null;
    }
    if (r.status == 401) {
      _load = StatusLoad.signedOut;
    } else if (r.status == 404 && (code == null || code == 'not_found')) {
      _load = StatusLoad.upgradeRequired;
    } else {
      _load = StatusLoad.failed;
      _problem = code ?? 'http_${r.status}';
    }
    return true;
  }

  static Map<String, dynamic> _object(JsonReply r) {
    final d = jsonDecode(r.body);
    if (d is! Map<String, dynamic>) throw const FormatException('object');
    return d;
  }

  @override
  Future<void> refresh() async {
    if (_polling || _disposed) return;
    _polling = true;
    final epoch = _epoch;
    try {
      final r = await _channel.call('status');
      if (_disposed || epoch != _epoch) return;
      if (_failed(r)) {
        _failures++;
        return;
      }
      final j = _object(r);
      final status = BridgeStatus.fromV1(j);
      // The system strip changes slowly: every second round is enough, and
      // its failure never hides the status.
      if (_systemAge++ % 2 == 0 || _data == null) {
        try {
          final s = await _channel.call('system');
          if (s.status == 200) _system = SystemInfo.fromJson(_object(s));
        } on Object {
          // keep the last values
        }
        if (_disposed || epoch != _epoch) return;
      }
      PairingRequest? request;
      if (status.pairing.requestId != null) {
        try {
          final q = await _channel.call('pairing/request');
          if (q.status == 200) {
            final m = _object(q)['request'];
            if (m is Map<String, dynamic>) request = PairingRequest.fromJson(m);
          }
        } on Object {
          request = _request; // keep what is shown until the next answer
        }
        if (_disposed || epoch != _epoch) return;
      }
      _apply(j, status, request);
      _failures = 0;
    } on TargetError catch (e) {
      if (_disposed || epoch != _epoch) return;
      _failures++;
      switch (e.failure) {
        case TargetFailure.signedOut:
          _load = StatusLoad.signedOut;
        case TargetFailure.upgradeRequired:
          _load = StatusLoad.upgradeRequired;
        case TargetFailure.unreachable:
          _load = StatusLoad.offline;
        case TargetFailure.refused || TargetFailure.badResponse:
          _load = StatusLoad.failed;
          _problem = e.code ?? e.failure.name;
      }
    } on FormatException {
      _failures++;
      _load = StatusLoad.failed;
      _problem = 'bad_response';
    } finally {
      _polling = false;
      if (!_disposed) {
        // no data and an unreachable bridge is "offline", not "loading"
        if (_data == null && _load == StatusLoad.offline) {
          _problem = 'unreachable';
        }
        notifyListeners();
        _schedule();
      }
    }
  }

  void _apply(
    Map<String, dynamic> j,
    BridgeStatus status,
    PairingRequest? request,
  ) {
    final seconds = j['pairing_seconds'];
    final appearance = j['appearance'];
    _data = StatusPageData(
      status: status,
      system: _system,
      deviceName: status.name ?? _data?.deviceName ?? 'Hi-Fi Bridge',
      pairingSeconds: seconds is int && seconds > 0 ? seconds : 300,
      savedNameUnconfirmed: j['saved_name_unconfirmed'] == true,
      language: appearance is Map ? '${appearance['language']}' : 'auto',
      theme: appearance is Map ? '${appearance['theme']}' : 'auto',
    );
    _request = request;
    _load = StatusLoad.ready;
    _problem = null;
  }

  /// One POST. The bridge's answer to audio and pairing is its status after
  /// the change: shown at once, nothing is assumed from what was asked.
  Future<ActionResult> _post(
    String path,
    Map<String, Object?> body, {
    bool showsStatus = true,
  }) async {
    _epoch++; // answers of polls that started before this action are stale
    final JsonReply r;
    try {
      r = await _channel.call(path, body);
    } on TargetError catch (e) {
      return switch (e.failure) {
        TargetFailure.signedOut => 'signed_out',
        TargetFailure.upgradeRequired => 'upgrade',
        TargetFailure.unreachable => 'unreachable',
        _ => e.code ?? 'bad_response',
      };
    }
    if (r.status != 200) {
      if (r.status == 401 || (r.status == 403 && _code(r) == 'csrf')) {
        _load = StatusLoad.signedOut;
        _timer?.cancel();
        notifyListeners();
        return 'signed_out';
      }
      if (r.status == 404 && (_code(r) == null || _code(r) == 'not_found')) {
        return 'upgrade';
      }
      final reason = _object2(r)['reason'];
      return reason is String ? reason : (_code(r) ?? 'http_${r.status}');
    }
    if (showsStatus) {
      try {
        final j = _object(r);
        _apply(j, BridgeStatus.fromV1(j), _request);
        _failures = 0;
        notifyListeners();
      } on Object {
        // the next poll shows it
        unawaited(refresh());
      }
    } else {
      unawaited(refresh());
    }
    return null;
  }

  static String? _code(JsonReply r) => _object2(r)['error'] as String?;

  static Map<String, dynamic> _object2(JsonReply r) {
    try {
      final d = jsonDecode(r.body);
      return d is Map<String, dynamic> ? d : const {};
    } on FormatException {
      return const {};
    }
  }

  @override
  Future<ActionResult> setAudioAllowed(bool allowed) =>
      _post('audio', {'allowed': allowed});

  @override
  Future<ActionResult> openPairing() => _post('pairing', {'open': true});

  @override
  Future<ActionResult> closePairing() => _post('pairing', {'open': false});

  /// True for the web build's session channel and for an app that holds the
  /// bridge's management right (the test tone is a management function; no
  /// other token reaches it). Follows the right when it is given or taken back.
  @override
  bool get testSoundAvailable => _testSound;
  bool _testSound;
  set testSoundAvailable(bool value) {
    if (_testSound == value || _disposed) return;
    _testSound = value;
    notifyListeners();
  }

  @override
  Future<ActionResult> playTestSound() async => _testSound
      ? _post('diagnostics/test', {}, showsStatus: false)
      : 'test_sound_unavailable'; // nothing is sent

  @override
  Future<ActionResult> decidePairing(String id, bool allow) async {
    final why = await _post('pairing/confirm', {
      'id': id,
      'allow': allow,
    }, showsStatus: false);
    if (why == null || why == 'request_gone') {
      _request = null;
      notifyListeners();
    }
    return why;
  }

  /// Another call of the page (the target screen) found the session gone.
  void markSignedOut() {
    if (_disposed) return;
    _load = StatusLoad.signedOut;
    _timer?.cancel();
    notifyListeners();
  }

  @override
  void dispose() {
    _disposed = true;
    _timer?.cancel();
    super.dispose();
  }
}
