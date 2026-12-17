/// The two ways to talk to a bridge (see docs/API.md).
library;

import 'dart:convert';
import 'dart:io';

import 'status.dart';
import 'transport.dart';

export 'status.dart';
export 'transport.dart' show BridgeException, Failure, Transport;

const String sessionCookie = 'bab_session';
const String tokenHeader = 'X-Bridge-Token';
const List<String> appScopes = ['status', 'control', 'manage'];
const List<String> widgetScopes = ['status', 'control'];

abstract class BridgeApi {
  /// False for a bridge without the app API: it can only be read.
  bool get canControl;

  Future<BridgeStatus> status();
  Future<SystemInfo?> system();

  /// Both return what the bridge reports afterwards.
  Future<BridgeStatus> setAudio(bool allowed);
  Future<BridgeStatus> setPairing(bool open);

  Future<PairingRequest?> pairingRequest();
  Future<void> confirmPairing(String id, bool allow);
  Future<DeviceList> devices();
  Future<DeviceList> setDeviceEnabled(String address, bool enabled);
  Future<DeviceList> setDeviceLabel(String address, String label);
  Future<DeviceList> removeDevice(String address);
}

BridgeException _refusal(Reply reply) {
  String? code;
  try {
    code = (jsonDecode(reply.body) as Map<String, dynamic>)['error'] as String?;
  } on Object {
    code = null;
  }
  if (reply.status == 401) return const BridgeException(Failure.signedOut);
  if (code == null) return const BridgeException(Failure.badResponse);
  return BridgeException(Failure.refused, code: code);
}

T _parse<T>(Reply reply, T Function(Map<String, dynamic>) read) {
  try {
    return read(reply.json);
  } on BridgeException {
    rethrow;
  } on Object {
    throw const BridgeException(Failure.badResponse);
  }
}

/// `/api/v1`.
class TokenApi implements BridgeApi {
  TokenApi(this._transport, this._token);

  final Transport _transport;
  final String _token;

  @override
  bool get canControl => true;

  Future<Reply> _call(String path, [Map<String, Object?>? body]) async {
    final reply = await _transport.send(
      body == null ? 'GET' : 'POST',
      '/api/v1/$path',
      headers: {tokenHeader: _token},
      contentType: body == null ? null : 'application/json',
      body: body == null ? null : utf8.encode(jsonEncode(body)),
    );
    if (reply.status != 200) throw _refusal(reply);
    return reply;
  }

  @override
  Future<BridgeStatus> status() async =>
      _parse(await _call('status'), BridgeStatus.fromV1);

  @override
  Future<SystemInfo?> system() async =>
      _parse(await _call('system'), SystemInfo.fromJson);

  @override
  Future<BridgeStatus> setAudio(bool allowed) async =>
      _parse(await _call('audio', {'allowed': allowed}), BridgeStatus.fromV1);

  @override
  Future<BridgeStatus> setPairing(bool open) async =>
      _parse(await _call('pairing', {'open': open}), BridgeStatus.fromV1);

  @override
  Future<PairingRequest?> pairingRequest() async =>
      _parse(await _call('pairing/request'), (j) {
        final r = j['request'] as Map<String, dynamic>?;
        return r == null ? null : PairingRequest.fromJson(r);
      });

  @override
  Future<void> confirmPairing(String id, bool allow) async =>
      _call('pairing/confirm', {'id': id, 'allow': allow});

  @override
  Future<DeviceList> devices() async =>
      _parse(await _call('devices'), DeviceList.fromJson);

  Future<DeviceList> _device(String action, Map<String, Object?> body) async =>
      _parse(await _call('devices/$action', body), DeviceList.fromJson);

  @override
  Future<DeviceList> setDeviceEnabled(String address, bool enabled) =>
      _device('enabled', {'address': address, 'enabled': enabled});

  @override
  Future<DeviceList> setDeviceLabel(String address, String label) =>
      _device('label', {'address': address, 'label': label});

  @override
  Future<DeviceList> removeDevice(String address) =>
      _device('remove', {'address': address});

  Future<void> revoke() async => _call('tokens/revoke', {});
}

/// The WebUI session of a bridge without `/api/v1`: status only.
class SessionApi implements BridgeApi {
  SessionApi(this._transport, this._session);

  final Transport _transport;
  final String _session;

  List<Cookie> get _cookies => [Cookie(sessionCookie, _session)];

  @override
  bool get canControl => false;

  Future<Map<String, dynamic>> _raw() async {
    final reply = await _transport.send(
      'GET',
      '/api/status',
      cookies: _cookies,
    );
    if (reply.status != 200) throw _refusal(reply);
    return reply.json;
  }

  @override
  Future<BridgeStatus> status() async {
    final raw = await _raw();
    try {
      return BridgeStatus.fromLegacy(raw);
    } on Object {
      throw const BridgeException(Failure.badResponse);
    }
  }

  @override
  Future<SystemInfo?> system() async {
    final s = (await _raw())['system'];
    if (s is! Map<String, dynamic>) return null;
    return SystemInfo.fromJson({
      'uptime_s': s['uptime_s'],
      'cpu_percent': s['cpu_percent'],
      'temperature_c': s['temperature_c'],
    });
  }

  Never _no() => throw const BridgeException(Failure.unsupported);

  @override
  Future<BridgeStatus> setAudio(bool allowed) async => _no();
  @override
  Future<BridgeStatus> setPairing(bool open) async => _no();
  @override
  Future<PairingRequest?> pairingRequest() async => null;
  @override
  Future<void> confirmPairing(String id, bool allow) async => _no();
  @override
  Future<DeviceList> devices() async => _no();
  @override
  Future<DeviceList> setDeviceEnabled(String address, bool enabled) async =>
      _no();
  @override
  Future<DeviceList> setDeviceLabel(String address, String label) async =>
      _no();
  @override
  Future<DeviceList> removeDevice(String address) async => _no();

  /// True when the bridge confirmed the end of the session. The old WebUI has
  /// no API for this: the CSRF token has to be read from a page.
  Future<bool> logout() async {
    String? csrf;
    for (final path in const ['/', '/setup/bluetooth']) {
      final page = await _transport.send('GET', path, cookies: _cookies);
      if (page.location == '/login') return true; // already invalid
      csrf = RegExp(
        r'name="csrf" value="([^"]+)"',
      ).firstMatch(page.body)?.group(1);
      if (csrf != null) break;
    }
    if (csrf == null) return false;
    final reply = await _transport.send(
      'POST',
      '/logout',
      cookies: _cookies,
      contentType: 'application/x-www-form-urlencoded',
      body: utf8.encode(Uri(queryParameters: {'csrf': csrf}).query),
    );
    return reply.status == 303 && reply.cookie(sessionCookie) != null;
  }
}
