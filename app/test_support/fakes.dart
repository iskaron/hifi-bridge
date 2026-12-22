import 'package:hifi_bridge/src/api.dart';
import 'package:hifi_bridge/src/discovery.dart';
import 'package:hifi_bridge/src/gateway.dart';
import 'package:hifi_bridge/src/model.dart';
import 'package:hifi_bridge/src/services.dart';
import 'package:hifi_bridge/src/store.dart';
import 'package:hifi_bridge/src/target/target_api.dart';
import 'package:hifi_bridge/src/widget_sync.dart';

class MemoryStore implements KeyValueStore {
  final values = <String, String>{};

  /// Makes every write and delete fail, like a full disk.
  bool failWrites = false;

  /// When set, only these keys fail (with [failWrites]).
  Set<String>? failOnly;
  bool _fails(String key) =>
      failWrites && (failOnly == null || failOnly!.contains(key));
  @override
  Future<String?> read(String key) async => values[key];
  @override
  Future<void> write(String key, String value) async {
    if (_fails(key)) throw StateError('disk full');
    values[key] = value;
  }

  @override
  Future<void> delete(String key) async {
    if (_fails(key)) throw StateError('disk full');
    values.remove(key);
  }
}

class FakeDiscovery implements Discovery {
  FakeDiscovery([this.found = const []]);
  final List<FoundBridge> found;
  @override
  Stream<List<FoundBridge>> watch() => Stream.value(found);
}

class FakeWidgets implements WidgetSync {
  final themes = <String>[];

  @override
  Future<void> theme(String palette) async => themes.add(palette);

  final published = <String>[];
  final snapshots = <String>[];
  @override
  Future<void> publish(BridgeStore store) async =>
      published.add(await widgetConfig(store));
  @override
  Future<void> snapshot(String id, BridgeStatus status, DateTime at) async =>
      snapshots.add('$id ${status.headline}');
}

/// MOCK of a bridge; no network.
class MockApi implements BridgeApi, ManageSource {
  /// Set by the mock gateway from the stored management token.
  @override
  bool canManage = false;

  final calls = <String>[];

  /// Thrown by every call while set.
  BridgeException? failure;

  /// Thrown by actions only.
  BridgeException? refuse;

  bool audioAllowed = true;
  bool pairingOpen = false;
  String headline = 'playing';
  String bridgeId = 'b1';
  String? nowPlaying = 'Miles Davis – So What';
  List<String> degraded = const [];
  PairingRequest? request;
  final phones = <PhoneDevice>[
    const PhoneDevice(
      address: 'AA:BB:CC:00:11:22',
      name: 'Pixel 8',
      connected: true,
      switchable: true,
    ),
    const PhoneDevice(
      address: 'AA:BB:CC:00:11:33',
      name: 'iPhone',
      label: 'Anna',
      switchable: true,
    ),
  ];

  void _call(String name) {
    calls.add(name);
    if (failure != null) throw failure!;
  }

  void _act(String name) {
    _call(name);
    if (refuse != null) throw refuse!;
  }

  BridgeStatus get _status => BridgeStatus(
    headline: headline,
    version: '0.3.9-dev',
    audioAllowed: audioAllowed,
    bridgeId: bridgeId,
    name: 'Kitchen',
    nowPlaying: nowPlaying,
    connectedDevice: 'Pixel 8',
    lyrionServer: '192.168.1.10:9000',
    target: 'Living room',
    degraded: degraded,
    pairing: Pairing(
      open: pairingOpen,
      remainingS: pairingOpen ? 240 : 0,
      requestId: request?.id,
    ),
  );

  /// When set, `status()` parses this `/api/v1/status` body with the real
  /// parser (realistic payloads of both playback systems, old firmware).
  Map<String, dynamic>? v1;

  @override
  Future<BridgeStatus> status() async {
    _call('status');
    return v1 != null ? BridgeStatus.fromV1(v1!) : _status;
  }

  @override
  Future<SystemInfo?> system() async {
    _call('system');
    return const SystemInfo(
      uptimeS: 93784,
      cpuPercent: 14,
      temperatureC: 51,
      memoryPercent: 38,
      storagePercent: 22,
      audioStack: 'running',
    );
  }

  @override
  Future<BridgeStatus> setAudio(bool allowed) async {
    _act('audio $allowed');
    audioAllowed = allowed;
    return _status;
  }

  @override
  Future<BridgeStatus> setPairing(bool open) async {
    _act('pairing $open');
    pairingOpen = open;
    return _status;
  }

  @override
  Future<PairingRequest?> pairingRequest() async => request;

  @override
  Future<void> confirmPairing(String id, bool allow) async {
    _act('confirm $id $allow');
    request = null;
  }

  @override
  Future<DeviceList> devices() async {
    _call('devices');
    return DeviceList(true, List.of(phones));
  }

  @override
  Future<DeviceList> setDeviceEnabled(String address, bool enabled) async {
    _act('enabled $address $enabled');
    return DeviceList(true, List.of(phones));
  }

  @override
  Future<DeviceList> setDeviceLabel(String address, String label) async {
    _act('label $address $label');
    return DeviceList(true, List.of(phones));
  }

  @override
  Future<DeviceList> removeDevice(String address) async {
    _act('remove $address');
    phones.removeWhere((d) => d.address == address);
    return DeviceList(true, List.of(phones));
  }
}

class MockGateway implements BridgeGateway {
  MockGateway(this.api, this.store);
  final MockApi api;
  final BridgeStore store;
  TrustPin pin = const TrustPin(kind: PinKind.ca, sha256: 'AA:BB', caPem: 'x');
  BridgeException? signInFailure;
  bool confirmsSignOut = true;

  /// When set, `signOut` waits for it: a save or removal stays in progress.
  Future<void>? holdSignOut;
  final signedOut = <String>[];
  final signedOutAt = <Bridge>[];
  final tokenAtSignOut = <String?>[];

  /// Makes `probe` fail like an unreachable address.
  bool probeFails = false;

  @override
  Future<TrustPin> probe(String host, int port) async {
    if (probeFails) throw const BridgeException(Failure.unreachable);
    return pin;
  }

  @override
  Future<BridgeApi?> open(Bridge bridge) async {
    if (await store.read(Secret.token, bridge.id) == null) return null;
    api.canManage = await store.read(Secret.adminToken, bridge.id) != null;
    return api;
  }

  @override
  Future<Bridge> signIn(Bridge bridge, String password, String label) async {
    if (signInFailure != null) throw signInFailure!;
    await store.put(Secret.token, bridge.id, 'mock-token');
    await store.put(Secret.widgetToken, bridge.id, 'mock-widget-token');
    return bridge;
  }

  /// What `grantAdmin` does next (null: the bridge grants it and the mock stores a token).
  BridgeException? grantFailure;
  final grants = <String>[];
  bool confirmsAdminRevoke = true;
  final adminRevoked = <String>[];

  @override
  Future<void> grantAdmin(Bridge bridge, String password, String label) async {
    grants.add(password);
    if (grantFailure != null) throw grantFailure!;
    await store.put(Secret.adminToken, bridge.id, 'mock-admin-token');
  }

  @override
  Future<bool> revokeAdmin(Bridge bridge) async {
    adminRevoked.add(bridge.id);
    await store.delete(Secret.adminToken, bridge.id);
    return confirmsAdminRevoke;
  }

  @override
  Future<bool> signOut(Bridge bridge) async {
    signedOut.add(bridge.id);
    await holdSignOut;
    signedOutAt.add(bridge);
    tokenAtSignOut.add(await store.read(Secret.token, bridge.id));
    for (final s in [Secret.token, Secret.widgetToken, Secret.adminToken]) {
      await store.delete(s, bridge.id);
    }
    return confirmsSignOut;
  }
}

class Rig {
  Rig({MockApi? mock}) : api = mock ?? MockApi() {
    store = BridgeStore(kv);
    gateway = MockGateway(api, store);
  }

  final kv = MemoryStore();
  final MockApi api;
  late final BridgeStore store;
  late final MockGateway gateway;
  final widgets = FakeWidgets();
  List<FoundBridge> found = const [];
  DateTime clock = DateTime(2026, 12, 17, 14, 3);

  Services get services => Services(
    store: store,
    discovery: FakeDiscovery(found),
    gateway: gateway,
    widgets: widgets,
    now: () => clock,
  );

  Future<void> addBridge(String id, String name, {bool signedIn = true}) async {
    await store.save(
      Bridge(
        id: id,
        name: name,
        host: '10.0.0.$id',
        port: 443,
        pin: gateway.pin,
      ),
    );
    if (signedIn) await store.put(Secret.token, id, 'mock-token');
  }
}
