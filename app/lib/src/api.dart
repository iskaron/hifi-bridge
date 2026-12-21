/// The bridge's app API (see docs/API.md).
library;

import 'dart:convert';

import 'status.dart';
import 'target/target_api.dart';
import 'target/token_channel.dart';
import 'transport.dart';

export 'status.dart';
export 'transport.dart' show BridgeException, Failure, Transport;

const String tokenHeader = 'X-Bridge-Token';
const List<String> appScopes = ['status', 'control', 'manage'];
const List<String> widgetScopes = ['status', 'control'];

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
class TokenApi implements BridgeApi, TargetSource {
  TokenApi(this._transport, this._token);

  @override
  JsonChannel get targetChannel => TokenChannel(this);

  final Transport _transport;
  final String _token;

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
