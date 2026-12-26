// The SIMULATED bridge of the app's demo mode ("Try without a bridge"): answers like the real /api/v1 (and /api/target) functions from
// mutable state in MEMORY only. Nothing here talks to a network, a device, the keychain or the disk; every effect is invented and the
// screens say so. Starts again from the same state whenever the demo is entered or the app restarts.
import 'dart:convert';

import 'package:hifi_bridge/src/target/target_api.dart';

class DemoBridge implements JsonChannel {
  DemoBridge() {
    reset();
  }

  final calls = <String>[];
  final bodies = <String, List<Map<String, Object?>>>{};

  /// true: every call fails like an unreachable bridge.
  bool offline = false;

  /// Non-null: every call answers with this status (401, 404, 500...).
  int? failWith;
  String? failCode;
  String? testRefusal;

  late Map<String, Object?> status;
  late Map<String, Object?> system;
  late List<Map<String, Object?>> devices;
  Map<String, Object?>? request;

  /// Playback / Bluetooth / Appearance as the web session's `settings/<section>` answers them.
  late Map<String, Map<String, Object?>> settings;
  bool mp3Encoder = true, mp3Only = false;
  Map<String, Object?>? meter;

  /// MQTT / access / security of the web session.
  bool mqttPasswordSet = false, httpsOnlyRefused = false, certRefused = false;
  String? mqttPassword;
  final certs = <Map<String, Object?>>[];
  var renewCalls = 0, rotateCalls = 0;
  String? passwordOnBridge = 'old-password-123';
  late List<Map<String, Object?>> apps;
  int rateLimit = 0;

  /// Network / update / backup of the web session.
  late Map<String, Object?> net, update;
  String? netRefusal; // problems text to answer a save with (400 invalid)
  String? updateRefusal; // upd.error code the next action is refused with
  String? exported; // last exported file text
  var netConfirmed = 0, netReverted = 0, netScans = 0;

  /// `diagnostics/*` and `system/details` of the web session; null: the bridge has no such function (older software).
  bool details = true;
  bool lyrionReachable = true, lyrionConfigured = true;
  final logLines = <Map<String, Object?>>[
    {'t': 1766250000, 'text': 'bridge started'},
    {'t': 1766250060, 'text': 'phone connected'},
  ];
  final faults = <Map<String, Object?>>[];

  /// Hold the next `status` answer until released (race tests).
  Future<void>? gate;

  void reset() {
    status = {
      'bridge_id': 'demo-1',
      'name': 'Demo bridge',
      'version': '0.4.1',
      'headline': 'playing',
      'degraded': <String>[],
      'audio_allowed': true,
      'now_playing': 'Demo track - simulated',
      'connected_device': {
        'name': 'Demo phone A',
        'address': 'DE:MO:00:00:00:01',
      },
      'pairing': {'open': false, 'remaining_s': 0, 'request_id': null},
      'lyrion': {
        'server': '192.0.2.10',
        'target': 'dev-1',
        'target_label': 'Living room',
      },
      'playback': {'backend': 'lyrion', 'target_label': 'Living room'},
      'states': {'bluetooth': 'connected', 'lyrion': 'connected'},
      'pairing_seconds': 300,
      'saved_name_unconfirmed': false,
      'appearance': {'language': 'de', 'theme': 'dark'},
    };
    system = {
      'cpu_percent': 12,
      'temperature_c': 47.2,
      'memory_percent': 38,
      'storage_percent': 21,
      'uptime_s': 90061,
      'thermal_state': 'ok',
      'load': [0.1, 0.2, 0.3],
      'memory_free_mb': 900,
      'storage_free_mb': 5000,
      'audio_stack': 'ready',
      'mqtt_enabled': false,
      'mqtt_connected': false,
    };
    devices = [
      {
        'address': 'DE:MO:00:00:00:01',
        'name': 'Demo phone A',
        'label': '',
        'connected': true,
        'enabled': true,
        'pending': false,
        'switchable': true,
      },
      {
        'address': 'DE:MO:00:00:00:02',
        'name': 'Demo phone B',
        'label': 'Guest',
        'connected': false,
        'enabled': true,
        'pending': false,
        'switchable': true,
      },
    ];
    request = null;
    mp3Encoder = true;
    mp3Only = false;
    mqttPasswordSet = false;
    mqttPassword = null;
    httpsOnlyRefused = false;
    certRefused = false;
    certs.clear();
    netRefusal = updateRefusal = exported = null;
    netConfirmed = netReverted = netScans = 0;
    net = {
      'managed': true,
      'state': 'connected',
      'hostname': 'hifi-bridge',
      'time_synchronized': true,
      'firewall': 'applied',
      'config_error': false,
      'fallback_in_s': null,
      'wifi': {'ssid': 'Home', 'signal_dbm': -50, 'failure': null},
      'hotspot': null,
      'addresses': [
        {
          'name': 'wlan0',
          'addresses': ['192.168.1.20'],
        },
      ],
      'trial': null,
      'scan': {
        'pending': false,
        'age_s': 120,
        'supported': true,
        'results': [
          {
            'ssid': 'Home',
            'security': 'wpa2',
            'signal_dbm': -50,
            'joinable': true,
          },
          {
            'ssid': 'Cafe',
            'security': 'open',
            'signal_dbm': -70,
            'joinable': false,
          },
        ],
      },
      'config': {
        'country': 'AT',
        'wifi': {
          'ssid': 'Home',
          'hidden': false,
          'psk_set': true,
          'ipv4': {'method': 'dhcp'},
          'ipv6': {'method': 'auto'},
        },
        'ethernet': {
          'ipv4': {'method': 'dhcp'},
          'ipv6': {'method': 'auto'},
        },
        'hotspot': {'ssid': 'Setup', 'psk_set': true},
      },
    };
    update = {
      'managed': true,
      'version': '0.3.17',
      'phase': 'staged',
      'reboot_required': false,
      'progress': {'done': 0, 'total': 0, 'message': ''},
      'staged': {'version': '0.4.0', 'name': 'b.raucb', 'size': 52428800},
      'installing_to': null,
      'result': null,
      'error': null,
      'restored': null,
      'bootenv_reset': false,
      'slots': {
        'available': true,
        'busy': false,
        'list': [
          {
            'bootname': 'A',
            'version': '0.3.17',
            'boot_status': 'good',
            'booted': true,
            'primary': true,
          },
          {
            'bootname': 'B',
            'version': '0.3.16',
            'boot_status': 'good',
            'booted': false,
            'primary': false,
          },
        ],
      },
      'trust': {
        'mode': 'own',
        'source': null,
        'certificates': [
          {'role': 'own', 'subject': 'CN=dev', 'sha256': 'AA:BB'},
        ],
      },
      'check_available': true,
      'check': {
        'status': 'update_available',
        'checked_at': 1766250000,
        'latest': {'version': '0.4.1', 'size': 1048576, 'page': ''},
      },
      'download_paused': false,
      'other_slot': {'bootname': 'B', 'version': '0.3.16'},
      'can_rollback': true,
      'snapshot': {'version': '0.3.17', 'created': 1766250000},
      'restore_requested': false,
    };
    renewCalls = rotateCalls = rateLimit = 0;
    passwordOnBridge = 'old-password-123';
    apps = [
      {
        'id': 'a1',
        'label': 'Demo phone A',
        'scopes': ['status', 'control'],
        'created': 1766250000,
        'last_used': 1766250600,
      },
      {
        'id': 'a2',
        'label': 'Demo tablet',
        'scopes': ['status'],
        'created': 1766250100,
        'last_used': null,
      },
    ];
    meter = null;
    settings = {
      'playback': {
        'override_lms': true,
        'pause_strategy': 'drop_restart',
        'stream_format': 'wav',
        'icy_metadata': false,
        'icy_mp3': false,
        'bridge_gain_db': 0,
        'audio_meter': false,
      },
      'bluetooth': {
        'device_name': 'Hi-Fi Bridge Demo',
        'pairing_seconds': 300,
        'pairing_mode': 'open',
      },
      'mqtt': {
        'mqtt_enabled': false,
        'mqtt_host': '',
        'mqtt_port': 1883,
        'mqtt_username': '',
        'mqtt_tls': false,
        'mqtt_ca_pem': '',
        'mqtt_base_topic': 'hifi-bridge',
        'mqtt_discovery_prefix': 'homeassistant',
        'mqtt_telemetry_s': 300,
        'mqtt_allow_pairing': false,
        'mqtt_allow_audio': false,
        'mqtt_allow_test': false,
        'mqtt_allow_devices': false,
        'mqtt_expose_pairing_code': false,
      },
      'access': {
        'local_hostname': 'hifi-bridge',
        'mdns_enabled': true,
        'mdns_backend': 'auto',
        'extra_hostnames': '',
        'tls_mode': 'local_ca',
        'trusted_proxies': '',
        'https_only': false,
      },
      'logging': {
        'syslog_enabled': false,
        'syslog_host': '',
        'syslog_port': 6514,
        'syslog_ca_pem': '',
      },
      'appearance': {'language': 'auto', 'theme': 'auto'},
    };
  }

  Map<String, Object?> _settingsView(String section) {
    final v = Map<String, Object?>.from(settings[section]!);
    if (section == 'playback' && mp3Only) {
      v
        ..remove('stream_format')
        ..remove('icy_metadata');
    }
    return {
      'section': section,
      'values': v,
      if (section == 'mqtt') 'mqtt_password_set': mqttPasswordSet,
      if (section == 'access')
        'status': {
          'main_name': 'hifi-bridge.local',
          'mdns_backend': 'builtin',
          'https_port': 8443,
          'cert_until': '2028-01-21',
          'ca_sha256': 'AB:CD:EF',
          'error': null,
          'tls_mode': 'local_ca',
          'can_renew': true,
        },
      if (section == 'logging')
        'syslog': {
          'sent': 12,
          'queued': 0,
          'dropped': 1,
          'last_error': 'tls handshake failed',
        },
      if (section == 'playback') ...{
        'mp3_only': mp3Only,
        'mp3_encoder': mp3Encoder,
        'meter': meter,
      },
    };
  }

  JsonReply _saveSettings(String section, Map<String, Object?> body) {
    final s = settings[section]!;
    for (final e in body.entries) {
      if (section == 'mqtt' && e.key == 'mqtt_password') continue;
      if (!s.containsKey(e.key)) {
        return json({'error': 'bad_field', 'field': e.key}, 400);
      }
    }
    final pairing = body['pairing_seconds'];
    if (pairing is int && (pairing < 60 || pairing > 1800)) {
      return json({
        'error': 'bad_field',
        'field': 'pairing_seconds',
        'reason': pairing < 60 ? 'too_small' : 'too_large',
      }, 400);
    }
    final name = body['device_name'];
    if (name is String && (name.isEmpty || name.length > 32)) {
      return json({
        'error': 'bad_field',
        'field': 'device_name',
        'reason': 'invalid_name',
      }, 400);
    }
    final mport = body['mqtt_port'];
    if (mport is int && mport < 1) {
      return json({
        'error': 'bad_field',
        'field': 'mqtt_port',
        'reason': 'too_small',
      }, 400);
    }
    if (body['https_only'] == true && httpsOnlyRefused) {
      return json({'error': 'https_only_needs_https'}, 409);
    }
    final pw = body['mqtt_password'];
    if (pw is String && pw.isNotEmpty) {
      mqttPassword = pw;
      mqttPasswordSet = true;
    }
    body = {...body}..remove('mqtt_password');
    final port = body['syslog_port'];
    if (port is int && (port < 1 || port > 65535)) {
      return json({
        'error': 'bad_field',
        'field': 'syslog_port',
        'reason': 'invalid_int',
      }, 400);
    }
    if (body['stream_format'] == 'mp3' && !mp3Encoder) {
      return json({'error': 'encoder_missing'}, 409);
    }
    s.addAll(body);
    return json(_settingsView(section));
  }

  Map<String, Object?> get pairing =>
      status['pairing']! as Map<String, Object?>;

  static JsonReply json(Object? body, [int status = 200]) =>
      JsonReply(status, jsonEncode(body));

  int count(String call) => calls.where((c) => c == call).length;

  @override
  Future<JsonReply> call(String path, [Map<String, Object?>? body]) async {
    final key = '${body == null ? 'GET' : 'POST'} $path';
    calls.add(key);
    if (body != null) (bodies[path] ??= []).add(body);
    if (offline) throw const TargetError(TargetFailure.unreachable);
    if (failWith != null) {
      return json({if (failCode != null) 'error': failCode}, failWith!);
    }
    final m = RegExp(r'^(GET|POST) settings/(\w+)$').firstMatch(key);
    if (m != null) {
      if (!settings.containsKey(m.group(2))) {
        return json({'error': 'not_found'}, 404);
      }
      return m.group(1) == 'GET'
          ? json(_settingsView(m.group(2)!))
          : _saveSettings(m.group(2)!, body!);
    }
    if (!details &&
        RegExp(
          r'(diagnostics/(details|check|bundle)|system/details)$',
        ).hasMatch(key)) {
      return json({'error': 'not_found'}, 404);
    }
    switch (key) {
      case 'GET network/status':
        return json(net);
      case 'POST network/scan':
        netScans++;
        return json({'ok': true});
      case 'POST network/wifi' ||
          'POST network/ip' ||
          'POST network/hotspot' ||
          'POST network/hotspot/remove' ||
          'POST network/forget':
        if (netRefusal != null) {
          return json({
            'error': 'invalid',
            'problems': [netRefusal],
          }, 400);
        }
        net['trial'] = {
          'state': 'pending',
          'confirm_in_s': 175,
          'reason': null,
          'addresses': <String>[],
        };
        return json({'result': 'pending'});
      case 'POST network/confirm':
        netConfirmed++;
        final had = net['trial'] != null;
        net['trial'] = null;
        return json({'result': had ? 'kept' : 'too_late'});
      case 'POST network/revert':
        netReverted++;
        net['trial'] = null;
        return json({'result': 'undone'});
      case 'GET update/status':
        return json(update);
      case 'POST update/check':
        if (updateRefusal != null) {
          return json({'error': 'update_error', 'reason': updateRefusal}, 400);
        }
        return json({
          'ok': true,
          'status': 'update_available',
          'version': '0.4.1',
        });
      case 'POST update/download' ||
          'POST update/cancel-download' ||
          'POST update/discard' ||
          'POST update/install' ||
          'POST update/reboot' ||
          'POST update/cancel' ||
          'POST update/rollback' ||
          'POST update/dismiss' ||
          'POST backup/restore-snapshot':
        if (updateRefusal != null) {
          return json({
            'error': 'update_error',
            'reason': updateRefusal,
            'detail': 'x',
          }, updateRefusal == 'busy' ? 409 : 400);
        }
        if (key == 'POST update/discard') {
          update['staged'] = null;
          update['phase'] = 'idle';
        } else if (key == 'POST update/install') {
          update['phase'] = 'installed';
          update['installing_to'] = '0.4.0';
        } else if (key == 'POST backup/restore-snapshot') {
          update['restore_requested'] = true;
        }
        return json({'ok': true});
      case 'POST backup/export':
        final inc = body!['include_secrets'] == true;
        if (inc && body['passphrase'] != body['confirm']) {
          return json({'error': 'passphrase_mismatch'}, 400);
        }
        if (inc && '${body['passphrase']}'.length < 10) {
          return json({
            'error': 'backup_error',
            'reason': 'weak_passphrase',
          }, 400);
        }
        return json({
          'filename': 'hifi-bridge-backup-x.json',
          'content': '{"format":"x","secrets":${inc ? '"enc"' : 'null'}}',
        });
      case 'POST settings/access/custom':
        if (certRefused) {
          return json({'error': 'cert_error', 'reason': 'key_mismatch'}, 400);
        }
        certs.add(Map.of(body!));
        return json({'ok': true});
      case 'POST settings/access/renew':
        renewCalls++;
        return json({'ok': true});
      case 'GET security/apps':
        return json({'apps': apps});
      case 'POST security/apps/revoke':
        final id = body!['id'];
        if (id == '*') {
          apps.clear();
        } else if (apps.any((a) => a['id'] == id)) {
          apps.removeWhere((a) => a['id'] == id);
        } else {
          return json({'error': 'app_not_found'}, 404);
        }
        return json({'apps': apps});
      case 'POST security/token':
        rotateCalls++;
        return json({'ok': true});
      case 'POST security/password':
        if (rateLimit > 0) {
          return json({'error': 'rate_limited', 'retry_after': rateLimit}, 429);
        }
        if (body!['new'] != body['confirm']) {
          return json({'error': 'password_mismatch'}, 400);
        }
        if (body['old'] != passwordOnBridge) {
          return json({'error': 'bad_password'}, 400);
        }
        if ((body['new'] as String).length < 10) {
          return json({
            'error': 'weak_password',
            'reasons': ['too_short'],
          }, 400);
        }
        passwordOnBridge = body['new'] as String;
        apps.clear();
        return json({'ok': true, 'new_csrf': 'csrf-2'});
      case 'GET status':
        final g = gate;
        if (g != null) {
          gate = null;
          final snapshot = jsonDecode(jsonEncode(status));
          await g;
          return json(snapshot);
        }
        return json(status);
      case 'GET system':
        return json(system);
      case 'POST audio':
        status['audio_allowed'] = body!['allowed'];
        _refresh();
        return json(status);
      case 'POST pairing':
        final open = body!['open'] == true;
        // A simulated guest phone asks to pair as soon as the window is open (nothing real is nearby).
        request = open && !devices.any((d) => d['address'] == _guest)
            ? {
                'id': 'demo-req',
                'name': 'Guest phone (simulated)',
                'code': '482 913',
                'remaining_s': 120,
              }
            : null;
        status['pairing'] = {
          'open': open,
          'remaining_s': open ? 300 : 0,
          'request_id': request?['id'],
        };
        return json(status);
      case 'GET pairing/request':
        return json({'request': request});
      case 'POST pairing/confirm':
        if (request == null || request!['id'] != body!['id']) {
          return json({'error': 'request_gone'}, 409);
        }
        if (body['allow'] == true) {
          devices.add({
            'address': _guest,
            'name': 'Guest phone (simulated)',
            'label': '',
            'connected': false,
            'enabled': true,
            'pending': false,
            'switchable': true,
          });
        }
        request = null;
        pairing['request_id'] = null;
        return json({'ok': true});
      case 'POST diagnostics/test':
        return testRefusal == null
            ? json({'ok': true})
            : json({'error': 'refused', 'reason': testRefusal}, 409);
      case 'GET devices':
        return json({'available': true, 'devices': devices});
      case 'POST devices/enabled':
        _device(body!)['enabled'] = body['enabled'];
        if (body['enabled'] != true) _device(body)['connected'] = false;
        _refresh();
        return json({'available': true, 'devices': devices});
      case 'POST devices/label':
        _device(body!)['label'] = body['label'];
        return json({'available': true, 'devices': devices});
      case 'POST devices/remove':
        devices.remove(_device(body!));
        _refresh();
        return json({'available': true, 'devices': devices});
      case 'GET diagnostics/details':
        return json({'logs': logLines, 'faults': faults, 'server': '10.0.0.5'});
      case 'POST diagnostics/check':
        if (!lyrionConfigured) return json({'error': 'not_configured'}, 409);
        return json({
          'reachable': lyrionReachable,
          'version': lyrionReachable ? '9.0.1' : null,
          'server': '10.0.0.5:9000',
        });
      case 'GET diagnostics/bundle':
        return json({'version': status['version'], 'settings': {}});
      case 'GET system/details':
        return json({
          'trend': {
            'cpu': [10, 12, 30, 12],
            'temperature': [45.0, 46.5, 47.2, null],
            'memory': [38, 38, 38, 38],
          },
          'network': [
            {
              'name': 'wlan0',
              'rx_mb': 12.5,
              'tx_mb': 3.2,
              'wifi_signal_dbm': -61,
            },
            {
              'name': 'eth0',
              'rx_mb': 1.0,
              'tx_mb': 0.5,
              'wifi_signal_dbm': null,
            },
          ],
          'mqtt': {
            'enabled': true,
            'connected': false,
            'broker': 'mqtt.local',
            'last_error': 'refused',
          },
        });
      case 'GET playback/targets':
        return json(_overview());
      case 'POST playback/activate':
        _active = body!['backend'] == 'dlna' ? 'dlna' : 'lyrion';
        _refresh();
        return json(_overview());
      case 'GET lyrion/targets':
        return json({
          'saved_state': 'match',
          'targets': [
            for (final t in _players)
              {...t, 'saved': t['id'] == _lyrionId && t['kind'] == _lyrionKind},
          ],
        });
      case 'POST lyrion/server':
        return json(_overview());
      case 'POST lyrion/target':
        final t = _players.firstWhere(
          (p) => p['id'] == body!['id'] && p['kind'] == body['kind'],
          orElse: () => _players.first,
        );
        _lyrionId = '${t['id']}';
        _lyrionKind = '${t['kind']}';
        _refresh();
        return json(_overview());
      case 'POST dlna/search':
        return json({
          'renderers': [
            for (final r in _renderers) {...r, 'saved': r['id'] == _dlnaId},
          ],
        });
      case 'POST dlna/renderer':
        _dlnaId = '${body!['id']}';
        _refresh();
        return json(_overview());
    }
    return json({'error': 'not_found'}, 404);
  }

  static const _guest = 'DE:MO:00:00:00:09';
  String _active = 'lyrion',
      _lyrionId = 'dev-1',
      _lyrionKind = 'player',
      _dlnaId = 'uuid:demo-rx';
  static const _players = <Map<String, Object?>>[
    {
      'kind': 'player',
      'id': 'dev-1',
      'name': 'Living room',
      'model': 'Demo player',
      'connected': true,
    },
    {
      'kind': 'player',
      'id': 'dev-2',
      'name': 'Study',
      'model': 'Demo player',
      'connected': true,
    },
    {
      'kind': 'group',
      'id': 'dev-3',
      'name': 'Living room + Study',
      'model': null,
      'connected': true,
    },
  ];
  static const _renderers = <Map<String, Object?>>[
    {
      'id': 'uuid:demo-rx',
      'name': 'Demo receiver',
      'model': 'Simulated UPnP/DLNA',
    },
  ];

  String get _label {
    if (_active == 'dlna') return 'Demo receiver';
    return '${_players.firstWhere((p) => p['id'] == _lyrionId && p['kind'] == _lyrionKind)['name']}';
  }

  Map<String, Object?> _overview() => {
    'active': _active,
    'lyrion': {
      'host': '192.0.2.10',
      'port': 9000,
      'saved': {
        'label':
            '${_players.firstWhere((p) => p['id'] == _lyrionId && p['kind'] == _lyrionKind)['name']}',
      },
      'saved_state': 'match',
      'ready': true,
    },
    'dlna': {
      'saved': {'label': 'Demo receiver'},
      'ready': true,
    },
  };

  /// The invented consequences of an action: who is connected, what is shown as playing, where.
  void _refresh() {
    final connected = devices
        .where((d) => d['enabled'] == true && d['connected'] == true)
        .toList();
    if (connected.isEmpty && devices.any((d) => d['enabled'] == true)) {
      final first = devices.firstWhere((d) => d['enabled'] == true);
      first['connected'] = true;
      connected.add(first);
    }
    status['connected_device'] = connected.isEmpty
        ? null
        : {
            'name': connected.first['name'],
            'address': connected.first['address'],
          };
    final allowed = status['audio_allowed'] == true;
    status['now_playing'] = connected.isNotEmpty && allowed
        ? 'Demo track - simulated'
        : null;
    status['headline'] = connected.isEmpty
        ? 'ready'
        : (allowed ? 'playing' : 'audio_disabled');
    status['states'] = {
      'bluetooth': connected.isEmpty ? 'ready' : 'connected',
      'lyrion': 'connected',
    };
    status['lyrion'] = {
      'server': '192.0.2.10',
      'target': _lyrionId,
      'target_label': _label,
    };
    status['playback'] = {'backend': _active, 'target_label': _label};
  }

  Map<String, Object?> _device(Map<String, Object?> body) =>
      devices.firstWhere((d) => d['address'] == body['address']);
}
