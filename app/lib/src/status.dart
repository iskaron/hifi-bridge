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

/// Playback system reported in `/api/v1/status` -> `playback.backend`.
enum Backend {
  lyrion,
  dlna,
  unknown;

  static Backend parse(Object? v) => switch (v) {
    'lyrion' => Backend.lyrion,
    'dlna' => Backend.dlna,
    _ => Backend.unknown,
  };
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
    this.backend = Backend.lyrion,
    this.degraded = const [],
    this.pairing = const Pairing(),
    this.states = const {},
  });

  /// Bridge states by dimension (`bluetooth`, `lyrion`, ...): `states` of the status.
  final Map<String, String> states;

  final String headline;
  final String version;

  /// Null when the bridge did not say.
  final bool? audioAllowed;
  final String? bridgeId;
  final String? name;
  final String? nowPlaying;
  final String? connectedDevice;

  /// Only for [Backend.lyrion].
  final String? lyrionServer;

  /// Display name of what plays: the Lyrion player/group, or the UPnP/DLNA
  /// renderer's name. Never a renderer UUID or address.
  final String? target;

  /// Which playback system the bridge uses. Firmware before 0.3.13 has no
  /// `playback` object and only knows Lyrion.
  final Backend backend;
  final List<String> degraded;
  final Pairing pairing;

  /// `/api/v1/status`.
  factory BridgeStatus.fromV1(Map<String, dynamic> j) {
    final p = _map(j['pairing']);
    final lyrion = _map(j['lyrion']);
    final hasPlayback = j['playback'] is Map;
    final playback = _map(j['playback']);
    final backend = hasPlayback
        ? Backend.parse(playback['backend'])
        : Backend.lyrion;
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
      lyrionServer: backend == Backend.lyrion ? _text(lyrion['server']) : null,
      target: switch (backend) {
        // the id of a Lyrion player is its name of last resort (as before)
        Backend.lyrion =>
          _text(lyrion['target_label']) ??
              _text(lyrion['target']) ??
              _text(playback['target_label']),
        // name only: playback.target is a UUID, never shown
        Backend.dlna || Backend.unknown => _text(playback['target_label']),
      },
      backend: backend,
      degraded: [for (final d in j['degraded'] as List? ?? []) '$d'],
      states: {
        for (final e in _map(j['states']).entries)
          if (e.value is String) e.key: e.value as String,
      },
      pairing: Pairing(
        open: p['open'] == true,
        remainingS: _num(p['remaining_s'])?.toInt() ?? 0,
        requestId: _text(p['request_id']),
        refusal: _text(p['refusal']),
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
    this.thermalState,
    this.load,
    this.memoryFreeMb,
    this.storageFreeMb,
  });
  final String? thermalState;
  final List<num>? load;
  final num? memoryFreeMb;
  final num? storageFreeMb;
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
    thermalState: _text(j['thermal_state']),
    load: j['load'] is List
        ? [
            for (final v in j['load'] as List)
              if (v is num) v,
          ]
        : null,
    memoryFreeMb: _num(j['memory_free_mb']),
    storageFreeMb: _num(j['storage_free_mb']),
  );
}
