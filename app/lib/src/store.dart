import 'dart:convert';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';

import 'model.dart';
import 'theming.dart';

abstract class KeyValueStore {
  Future<String?> read(String key);
  Future<void> write(String key, String value);
  Future<void> delete(String key);
}

/// Android Keystore / iOS Keychain. Keychain items stay on this device.
class SecureKeyValueStore implements KeyValueStore {
  const SecureKeyValueStore();

  static const _storage = FlutterSecureStorage(
    iOptions: IOSOptions(
      accessibility: KeychainAccessibility.first_unlock_this_device,
    ),
  );

  @override
  Future<String?> read(String key) => _storage.read(key: key);

  @override
  Future<void> write(String key, String value) =>
      _storage.write(key: key, value: value);

  @override
  Future<void> delete(String key) => _storage.delete(key: key);
}

/// HTTP Basic credentials of a reverse proxy in front of one bridge.
class ProxyLogin {
  const ProxyLogin(this.user, this.password);
  final String user;
  final String password;

  String get header => 'Basic ${base64.encode(utf8.encode('$user:$password'))}';
}

enum Secret {
  /// App token with all scopes (`/api/v1`).
  token,

  /// Separate token for the home screen widgets: read and playback only.
  widgetToken,

  /// WebUI session of a bridge without the app API.
  session,
  proxy,
}

class Preferences {
  const Preferences({
    this.theme = 'system',
    this.language = 'system',
    this.family = 'spectrum',
    this.custom,
  });
  final String theme; // light or dark: system, light, dark
  final String language; // system, de, en
  final String family; // spectrum, classic, custom
  final String? custom; // the imported theme file

  Preferences copyWith({String? theme, String? language, String? family}) =>
      Preferences(
        theme: theme ?? this.theme,
        language: language ?? this.language,
        family: family ?? this.family,
        custom: custom,
      );

  Preferences imported(String file) => Preferences(
    theme: theme,
    language: language,
    family: 'custom',
    custom: file,
  );

  /// Spectrum, following the phone; the language stays.
  Preferences resetTheme() => Preferences(language: language);
}

/// The paired bridges and their secrets. Owner passwords are never stored.
class BridgeStore {
  BridgeStore(this._kv);

  final KeyValueStore _kv;
  static const _bridges = 'bridges';
  static String _key(Secret secret, String id) => '${secret.name}:$id';

  Future<List<Bridge>> bridges() async {
    final raw = await _kv.read(_bridges);
    if (raw == null) return [];
    return [
      for (final j in jsonDecode(raw) as List)
        Bridge.fromJson(j as Map<String, dynamic>),
    ];
  }

  /// Adds or replaces a bridge and drops credentials that must not follow:
  /// all of them after a new trust decision, or when a publicly trusted bridge
  /// gets another address; the proxy login whenever the address changes.
  Future<void> save(Bridge bridge) async {
    final all = await bridges();
    final i = all.indexWhere((b) => b.id == bridge.id);
    if (i < 0) {
      all.add(bridge);
    } else {
      final old = all[i];
      final moved = old.host != bridge.host || old.port != bridge.port;
      if (!old.pin.sameAs(bridge.pin) ||
          (moved && bridge.pin.kind == PinKind.system)) {
        await clearSecrets(bridge.id);
      } else if (moved) {
        await delete(Secret.proxy, bridge.id);
      }
      all[i] = bridge;
    }
    await _write(all);
  }

  Future<void> remove(String id) async {
    await clearSecrets(id);
    await _write((await bridges()).where((b) => b.id != id).toList());
  }

  Future<String?> read(Secret secret, String id) => _kv.read(_key(secret, id));
  Future<void> put(Secret secret, String id, String value) =>
      _kv.write(_key(secret, id), value);
  Future<void> delete(Secret secret, String id) => _kv.delete(_key(secret, id));

  Future<void> clearSecrets(String id) async {
    for (final s in Secret.values) {
      await delete(s, id);
    }
  }

  Future<ProxyLogin?> proxy(String id) async {
    final raw = await read(Secret.proxy, id);
    if (raw == null) return null;
    final j = jsonDecode(raw) as Map<String, dynamic>;
    return ProxyLogin(j['user'] as String, j['password'] as String);
  }

  Future<void> setProxy(String id, ProxyLogin? login) => login == null
      ? delete(Secret.proxy, id)
      : put(
          Secret.proxy,
          id,
          jsonEncode({'user': login.user, 'password': login.password}),
        );

  Future<String?> selected() => _kv.read('selected');
  Future<void> select(String id) => _kv.write('selected', id);

  /// Settings of an older version have no theme family: they get Spectrum and
  /// keep their light/dark choice. A damaged imported theme is ignored.
  Future<Preferences> preferences() async {
    var custom = await _kv.read('customTheme');
    if (custom != null) {
      try {
        ThemeSpec.parse(custom);
      } on ThemeRejected {
        custom = null;
      }
    }
    final family = await _kv.read('themeFamily');
    return Preferences(
      theme: await _kv.read('theme') ?? 'system',
      language: await _kv.read('language') ?? 'system',
      family: family == 'classic' || (family == 'custom' && custom != null)
          ? family!
          : 'spectrum',
      custom: custom,
    );
  }

  Future<void> setPreferences(Preferences p) async {
    await _kv.write('theme', p.theme);
    await _kv.write('language', p.language);
    await _kv.write('themeFamily', p.family);
    final custom = p.custom;
    await (custom == null
        ? _kv.delete('customTheme')
        : _kv.write('customTheme', custom));
  }

  Future<void> _write(List<Bridge> all) =>
      _kv.write(_bridges, jsonEncode([for (final b in all) b.toJson()]));
}
