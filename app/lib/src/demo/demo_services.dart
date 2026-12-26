/// The app's demo mode ("Try without a bridge"): the real screens run on these services instead of the real ones.
///
/// Everything here lives in MEMORY and is dropped when the demo ends or the app restarts. By construction this library has no network, no
/// discovery, no Keychain/Keystore, no files, no widget channel and no platform permissions: it imports only the app's own abstract
/// interfaces. `test/demo_mode_test.dart` pins that (imports, behaviour, and that the real store is never written).
library;

import 'dart:convert';

import '../api.dart';
import '../discovery.dart';
import '../gateway.dart';
import '../model.dart';
import '../services.dart';
import '../store.dart';
import '../target/manage_api.dart';
import '../target/target_api.dart';
import '../widget_sync.dart';
import 'demo_bridge.dart';

/// A key-value store that exists only in memory.
class MemoryKeyValueStore implements KeyValueStore {
  final values = <String, String>{};
  @override
  Future<String?> read(String key) async => values[key];
  @override
  Future<void> write(String key, String value) async => values[key] = value;
  @override
  Future<void> delete(String key) async => values.remove(key);
}

/// No discovery: the demo never looks at the network.
class DemoDiscovery implements Discovery {
  const DemoDiscovery();
  @override
  Stream<List<FoundBridge>> watch() => Stream.value(const []);
}

/// No widgets: nothing is handed to the home screen widgets, no channel is opened.
class DemoWidgets implements WidgetSync {
  const DemoWidgets();
  @override
  Future<void> publish(BridgeStore store) async {}
  @override
  Future<void> snapshot(String id, BridgeStatus status, DateTime at) async {}
  @override
  Future<void> theme(String palette) async {}
}

/// Refuses management paths until this "phone" holds the (simulated) management right, like the real token channel.
class _GateChannel implements JsonChannel {
  _GateChannel(this.api);
  final DemoApi api;
  @override
  Future<JsonReply> call(String path, [Map<String, Object?>? body]) {
    if (!api.canManage && isManagePath(path)) {
      return Future.value(
        const JsonReply(403, '{"error":"scope","required":"admin"}'),
      );
    }
    return api.bridge.call(path, body);
  }
}

/// One simulated bridge behind the app's own API interfaces.
class DemoApi implements BridgeApi, ManageSource, TargetSource {
  DemoApi(this.bridge);
  final DemoBridge bridge;

  @override
  bool canManage = false;

  late final JsonChannel _channel = _GateChannel(this);
  @override
  JsonChannel get targetChannel => _channel;

  Map<String, dynamic> _map(JsonReply r) => r.status == 200
      ? (jsonDecode(r.body) as Map<String, dynamic>)
      : throw BridgeException(Failure.refused, code: 'demo_${r.status}');

  @override
  Future<BridgeStatus> status() async =>
      BridgeStatus.fromV1(_map(await bridge.call('status')));
  @override
  Future<SystemInfo?> system() async =>
      SystemInfo.fromJson(_map(await bridge.call('system')));
  @override
  Future<BridgeStatus> setAudio(bool allowed) async {
    await bridge.call('audio', {'allowed': allowed});
    return status();
  }

  @override
  Future<BridgeStatus> setPairing(bool open) async {
    await bridge.call('pairing', {'open': open});
    return status();
  }

  @override
  Future<PairingRequest?> pairingRequest() async {
    final r = _map(await bridge.call('pairing/request'))['request'];
    return r is Map<String, dynamic> ? PairingRequest.fromJson(r) : null;
  }

  @override
  Future<void> confirmPairing(String id, bool allow) async {
    await bridge.call('pairing/confirm', {'id': id, 'allow': allow});
  }

  @override
  Future<DeviceList> devices() async =>
      DeviceList.fromJson(_map(await bridge.call('devices')));
  @override
  Future<DeviceList> setDeviceEnabled(String address, bool enabled) async =>
      DeviceList.fromJson(
        _map(
          await bridge.call('devices/enabled', {
            'address': address,
            'enabled': enabled,
          }),
        ),
      );
  @override
  Future<DeviceList> setDeviceLabel(String address, String label) async =>
      DeviceList.fromJson(
        _map(
          await bridge.call('devices/label', {
            'address': address,
            'label': label,
          }),
        ),
      );
  @override
  Future<DeviceList> removeDevice(String address) async => DeviceList.fromJson(
    _map(await bridge.call('devices/remove', {'address': address})),
  );
}

/// The gateway of the demo: no probe, no TLS, no password is ever checked or stored.
class DemoGateway implements BridgeGateway {
  DemoGateway(this._store, this._apis);
  final BridgeStore _store;
  final Map<String, DemoApi> _apis;

  @override
  Future<TrustPin> probe(String host, int port) async =>
      throw const BridgeException(Failure.unreachable); // the demo has no network: adding a real bridge is not possible here

  @override
  Future<BridgeApi?> open(Bridge bridge) async {
    final api = _apis[bridge.id];
    if (api == null || await _store.read(Secret.token, bridge.id) == null) {
      return null;
    }
    api.canManage = await _store.read(Secret.adminToken, bridge.id) != null;
    return api;
  }

  @override
  Future<Bridge> signIn(Bridge bridge, String password, String label) async {
    await _store.put(Secret.token, bridge.id, 'demo');
    return bridge;
  }

  @override
  Future<void> grantAdmin(Bridge bridge, String password, String label) async =>
      _store.put(Secret.adminToken, bridge.id, 'demo'); // whatever is typed is ignored and dropped

  @override
  Future<bool> revokeAdmin(Bridge bridge) async {
    await _store.delete(Secret.adminToken, bridge.id);
    return true;
  }

  @override
  Future<bool> signOut(Bridge bridge) async {
    for (final s in [Secret.token, Secret.widgetToken, Secret.adminToken]) {
      await _store.delete(s, bridge.id);
    }
    return true;
  }
}

/// A complete, fresh set of demo services: two simulated bridges, signed in, management unlocked (nothing to type).
Future<Services> createDemoServices({DateTime Function()? now}) async {
  final store = BridgeStore(MemoryKeyValueStore());
  final apis = <String, DemoApi>{};
  for (final (id, name) in [
    ('1', 'Demo bridge - living room'),
    ('2', 'Demo bridge - study'),
  ]) {
    final bridge = DemoBridge();
    bridge.status['name'] = name;
    bridge.status['bridge_id'] = 'demo-$id';
    apis[id] = DemoApi(bridge);
    await store.save(
      Bridge(
        id: id,
        name: name,
        host:
            'demo.invalid', // a name that cannot resolve: nothing could connect even by mistake
        port: 443,
        pin: const TrustPin(kind: PinKind.ca, sha256: 'DE:MO', caPem: ''),
      ),
    );
    await store.put(Secret.token, id, 'demo');
    await store.put(Secret.adminToken, id, 'demo');
  }
  return Services(
    store: store,
    discovery: const DemoDiscovery(),
    gateway: DemoGateway(store, apis),
    widgets: const DemoWidgets(),
    now: now ?? DateTime.now,
    demo: true,
  );
}
