/// The bridge's app API (see docs/API.md).
library;

import 'dart:convert';

import 'status.dart';
import 'target/manage_channel.dart';
import 'target/target_api.dart';
import 'transport.dart';

export 'status.dart';
export 'transport.dart' show BridgeException, Failure, Transport;

const String tokenHeader = 'X-Bridge-Token';
const List<String> appScopes = ['status', 'control', 'manage'];
const List<String> widgetScopes = ['status', 'control'];

/// The management right: its own token, never part of [appScopes] or [widgetScopes] (the bridge refuses it there).
const String adminScope = 'admin';

abstract class BridgeApi {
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
  if (code == null) {
    // Every route the app calls exists with the app API, and its own 404 names
    // an error: an unnamed one is older bridge software.
    return BridgeException(
      reply.status == 404 ? Failure.upgradeRequired : Failure.badResponse,
    );
  }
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
class TokenApi implements BridgeApi, TargetSource, ManageSource {
  TokenApi(this._transport, this._token, {String? adminToken})
    : _admin = adminToken;

  /// The one channel of the shared bridge UI: status, pairing and playback target with the app token, everything of the management
  /// pages with the admin token - or, without one, a refusal that sends nothing.
  @override
  ManageChannel get targetChannel => ManageChannel(() => this);

  final Transport _transport;
  final String _token;
  final String? _admin;

  /// Whether this phone holds the bridge's management right.
  @override
  bool get canManage => _admin != null;

  /// One `/api/v1/admin/...` call with the admin token (see `webui/api_manage.py`); the answer as it is. Never called without one.
  Future<Reply> rawAdmin(String path, [Map<String, Object?>? body]) =>
      _transport.send(
        body == null ? 'GET' : 'POST',
        '/api/v1/admin/$path',
        headers: {tokenHeader: _admin!},
        contentType: body == null ? null : 'application/json',
        body: body == null ? null : utf8.encode(jsonEncode(body)),
        maxBody: manageMaxBody,
      );

  /// A file as the request body (the update bundle), streamed.
  Future<Reply> uploadAdmin(
    String path,
    Stream<List<int>> data,
    int length, {
    Map<String, String> headers = const {},
    void Function(int sent)? onProgress,
  }) => _transport.sendStream(
    'POST',
    '/api/v1/admin/$path',
    data: data,
    length: length,
    headers: {...headers, tokenHeader: _admin!},
    onProgress: onProgress,
  );

  /// One `/api/v1` call with this token, the answer as it is (any status):
  /// for screens with their own API wrapper (lib/src/target).
  Future<Reply> raw(String path, [Map<String, Object?>? body]) =>
      _transport.send(
        body == null ? 'GET' : 'POST',
        '/api/v1/$path',
        headers: {tokenHeader: _token},
        contentType: body == null ? null : 'application/json',
        body: body == null ? null : utf8.encode(jsonEncode(body)),
      );

  Future<Reply> _call(String path, [Map<String, Object?>? body]) async {
    final reply = await raw(path, body);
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
