/// What the bridge reports. Parsing is tolerant; missing values stay null.
library;

Map<String, dynamic> _map(Object? v) =>
    v is Map<String, dynamic> ? v : const <String, dynamic>{};
String? _text(Object? v) => v is String && v.isNotEmpty ? v : null;
num? _num(Object? v) => v is num ? v : null;

class Pairing {
  const Pairing({
    this.open = false,
    this.remainingS = 0,
    this.requestId,
    this.refusal,
  });
  final bool open;
  final int remainingS;
  final String? requestId;
  final String? refusal;
}

class BridgeStatus {
  const BridgeStatus({
    required this.headline,
    required this.version,
    required this.audioAllowed,
    this.bridgeId,
    this.name,
    this.nowPlaying,
    this.connectedDevice,
    this.lyrionServer,
    this.target,
    this.degraded = const [],
    this.pairing = const Pairing(),
  });

  final String headline;
  final String version;

  /// Null when the bridge did not say.
  final bool? audioAllowed;
  final String? bridgeId;
  final String? name;
  final String? nowPlaying;
  final String? connectedDevice;
  final String? lyrionServer;
  final String? target;
  final List<String> degraded;
  final Pairing pairing;

  /// `/api/v1/status`.
  factory BridgeStatus.fromV1(Map<String, dynamic> j) {
    final p = _map(j['pairing']);
    final lyrion = _map(j['lyrion']);
    final headline = j['headline'];
    if (headline is! String) throw const FormatException('headline');
    return BridgeStatus(
      headline: headline,
      version: '${j['version'] ?? '?'}',
      audioAllowed: j['audio_allowed'] is bool ? j['audio_allowed'] : null,
      bridgeId: _text(j['bridge_id']),
      name: _text(j['name']),
      nowPlaying: _text(j['now_playing']),
      connectedDevice: _text(_map(j['connected_device'])['name']),
      lyrionServer: _text(lyrion['server']),
      target: _text(lyrion['target_label']) ?? _text(lyrion['target']),
      degraded: [for (final d in j['degraded'] as List? ?? []) '$d'],
      pairing: Pairing(
        open: p['open'] == true,
        remainingS: _num(p['remaining_s'])?.toInt() ?? 0,
        requestId: _text(p['request_id']),
        refusal: _text(p['refusal']),
      ),
    );
  }

  /// `/api/status` of a bridge without the app API.
  factory BridgeStatus.fromLegacy(Map<String, dynamic> j) {
    final bluetooth = _map(j['bluetooth']);
    final permission = _map(j['bridge'])['audio_permission'];
    final headline = j['headline'];
    if (headline is! String) throw const FormatException('headline');
    return BridgeStatus(
      headline: headline,
      version: '${j['version'] ?? '?'}',
      audioAllowed: permission is String ? permission == 'allowed' : null,
      name: _text(bluetooth['name']),
      nowPlaying: _text(j['now_playing']),
      connectedDevice: _text(_map(bluetooth['connected_device'])['name']),
      lyrionServer: _text(_map(j['lyrion'])['server']),
      target: _text(_map(j['lyrion'])['target']),
      degraded: [for (final d in j['degraded'] as List? ?? []) '$d'],
      pairing: Pairing(
        open: bluetooth['pairing_open'] == true,
        remainingS: _num(bluetooth['pairing_remaining_s'])?.toInt() ?? 0,
      ),
    );
  }
}

class PhoneDevice {
  const PhoneDevice({
    required this.address,
    required this.name,
    this.label = '',
    this.connected = false,
    this.enabled = true,
    this.pending = false,
    this.switchable = false,
  });
  final String address;
  final String name;
  final String label;
  final bool connected;
  final bool enabled;
  final bool pending;
  final bool switchable;

  String get shownName => label.isNotEmpty ? label : name;

  factory PhoneDevice.fromJson(Map<String, dynamic> j) => PhoneDevice(
    address: j['address'] as String,
    name: '${j['name']}',
    label: '${j['label'] ?? ''}',
    connected: j['connected'] == true,
    enabled: j['enabled'] == true,
    pending: j['pending'] == true,
    switchable: j['switchable'] == true,
  );
}

class DeviceList {
  const DeviceList(this.available, this.devices);

  /// False when the bridge cannot know its paired phones right now.
  final bool available;
  final List<PhoneDevice> devices;

  factory DeviceList.fromJson(Map<String, dynamic> j) =>
      DeviceList(j['available'] == true, [
        for (final d in j['devices'] as List)
          PhoneDevice.fromJson(d as Map<String, dynamic>),
      ]);
}

class PairingRequest {
  const PairingRequest(this.id, this.name, this.code, this.remainingS);
  final String id;
  final String name;
  final String code;
  final int remainingS;

  factory PairingRequest.fromJson(Map<String, dynamic> j) => PairingRequest(
    j['id'] as String,
    '${j['name']}',
    '${j['code']}',
    _num(j['remaining_s'])?.toInt() ?? 0,
  );
}

class SystemInfo {
  const SystemInfo({
    this.uptimeS,
    this.cpuPercent,
    this.temperatureC,
    this.memoryPercent,
    this.storagePercent,
    this.audioStack,
    this.mqttEnabled = false,
    this.mqttConnected = false,
  });
  final num? uptimeS;
  final num? cpuPercent;
  final num? temperatureC;
  final num? memoryPercent;
  final num? storagePercent;
  final String? audioStack;
  final bool mqttEnabled;
  final bool mqttConnected;

  factory SystemInfo.fromJson(Map<String, dynamic> j) => SystemInfo(
    uptimeS: _num(j['uptime_s']),
    cpuPercent: _num(j['cpu_percent']),
    temperatureC: _num(j['temperature_c']),
    memoryPercent: _num(j['memory_percent']),
    storagePercent: _num(j['storage_percent']),
    audioStack: _text(j['audio_stack']),
    mqttEnabled: j['mqtt_enabled'] == true,
    mqttConnected: j['mqtt_connected'] == true,
  );
}
