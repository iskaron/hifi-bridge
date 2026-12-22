import 'dart:convert';
import 'dart:math' as math;

import 'package:flutter/foundation.dart';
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

  proxy,

  /// The bridge's separate management right (`admin`), granted after an explicit owner password step. Only the app reads it; it is
  /// never part of what the widgets get (see [widgetConfig]) and never replaces or widens [token].
  adminToken,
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

  /// A WebUI session that earlier app versions stored for bridge software
  /// without the app API, and the note that replaces it.
  static String _legacy(String id) => 'session:$id';
  static String _upgrade(String id) => 'upgrade:$id';

  /// Set while the bridge has not confirmed that the tokens of this phone are
  /// invalid. Holds no secret. It survives a failed save, a removed token and
  /// a removed bridge until [acknowledgeRevocation], so the owner is told to
  /// revoke by hand however often the step is repeated.
  static String _unrevoked(String id) => 'unrevoked:$id';

  /// The same note while this process runs, for a disk that refuses the write:
  /// id to the name shown with the warning.
  final _unrevokedHere = <String, String>{};

  /// The ids with a note and their names, one record, so that the warning of a
  /// removed bridge can still be listed.
  static const _unrevokedIndex = 'unrevoked';

  /// Bumped whenever a note is set or cleared: the visible warning listens.
  final revocationChanges = ValueNotifier<int>(0);

  Future<Map<String, String>> _index() async {
    final raw = await _kv.read(_unrevokedIndex);
    if (raw == null) return {};
    try {
      return {
        for (final e in (jsonDecode(raw) as Map<String, dynamic>).entries)
          e.key: e.value as String,
      };
    } on Object {
      return {};
    }
  }

  /// Runs one store change after the one before it: saves, removals and notes
  /// never interleave their reads and writes.
  Future<void> _tail = Future.value();
  Future<T> _serial<T>(Future<T> Function() change) {
    final result = _tail.then((_) => change());
    _tail = result.then((_) {}, onError: (_) {});
    return result;
  }

  Future<void> markRevocationUnconfirmed(String id, [String name = '']) {
    _unrevokedHere[id] = name;
    revocationChanges.value++;
    return _serial(() async {
      await _kv.write(_unrevoked(id), '1');
      final index = await _index();
      index[id] = name;
      await _kv.write(_unrevokedIndex, jsonEncode(index));
    });
  }

  /// Also true when only the index still lists [id]: an acknowledgement that
  /// deleted the flag but could not rewrite the index leaves the warning
  /// listed after a restart, and a clean answer would contradict it.
  Future<bool> revocationUnconfirmed(String id) async {
    if (_unrevokedHere.containsKey(id)) return true;
    if (await _kv.read(_unrevoked(id)) != null) return true;
    return (await _index()).containsKey(id);
  }

  /// Every note, also of bridges that were removed since: id to name. [known]
  /// names the notes an older version stored without the record.
  Future<Map<String, String>> pendingRevocations(Iterable<Bridge> known) async {
    final out = {..._unrevokedHere};
    try {
      for (final e in (await _index()).entries) {
        out.putIfAbsent(e.key, () => e.value);
      }
    } on Object {
      // What this process knows stands.
    }
    for (final b in known) {
      try {
        if (!out.containsKey(b.id) &&
            await _kv.read(_unrevoked(b.id)) != null) {
          out[b.id] = b.name;
        }
      } on Object {
        // see above
      }
    }
    for (final b in known) {
      if (out[b.id] == '') out[b.id] = b.name;
    }
    return out;
  }

  /// Only the owner's explicit dismissal of the visible warning calls this:
  /// never a save, rename, move, removal, navigation or timeout. Throws when
  /// the disk refuses, and then the note stays, here and on disk.
  Future<void> acknowledgeRevocation(String id) => _serial(() async {
    await _kv.delete(_unrevoked(id));
    final index = await _index();
    if (index.remove(id) != null) {
      await _kv.write(_unrevokedIndex, jsonEncode(index));
    }
    _unrevokedHere.remove(id);
    revocationChanges.value++;
  });

  /// The answer to show after a sign-out of [id] that said [confirmed]: false
  /// also when an earlier sign-out was not confirmed and its tokens are no
  /// longer stored. Never throws: a note that cannot be stored still counts
  /// for this answer.
  Future<bool> settleRevocation(
    String id,
    bool confirmed, [
    String name = '',
  ]) async {
    try {
      if (!confirmed) {
        await markRevocationUnconfirmed(id, name);
        return false;
      }
      return !await revocationUnconfirmed(id);
    } on Object {
      return false;
    }
  }

  /// Deletes a stored WebUI session unused: it is never sent again, not even to
  /// end it. The bridge ends it by itself.
  Future<void> retireLegacySession(String id) async {
    if (await _kv.read(_legacy(id)) == null) return;
    await _kv.write(_upgrade(id), '1');
    await _kv.delete(_legacy(id));
  }

  /// A short random tag of this installation (no device data, no account), kept so the entries of several phones differ in the
  /// bridge's list of accesses. The same tag is used for every bridge on this phone; it identifies nothing outside it.
  Future<String> installTag([math.Random? random]) async {
    final known = await _kv.read('install_tag');
    if (known != null && RegExp(r'^[A-HJ-NP-Z2-9]{4}$').hasMatch(known)) {
      return known;
    }
    const letters = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'; // no 0/O, 1/I
    final r = random ?? math.Random.secure();
    final tag = String.fromCharCodes([
      for (var i = 0; i < 4; i++) letters.codeUnitAt(r.nextInt(letters.length)),
    ]);
    await _kv.write('install_tag', tag);
    return tag;
  }

  /// True until the next sign-in of a bridge whose session was retired.
  Future<bool> upgradeRequired(String id) async =>
      await _kv.read(_upgrade(id)) != null;

  Future<void> clearUpgradeRequired(String id) => _kv.delete(_upgrade(id));

  /// Whether saving [next] over [old] drops the sign-in: after another trust
  /// decision, or when a publicly trusted bridge gets another address. Revoke
  /// the tokens over [old] first.
  static bool forgetsSignIn(Bridge old, Bridge next) =>
      !old.pin.sameAs(next.pin) ||
      (next.pin.kind == PinKind.system &&
          (old.host != next.host || old.port != next.port));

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
  Future<void> save(Bridge bridge) => _serial(() async {
    final all = await bridges();
    final i = all.indexWhere((b) => b.id == bridge.id);
    if (i < 0) {
      all.add(bridge);
    } else {
      final old = all[i];
      final moved = old.host != bridge.host || old.port != bridge.port;
      if (forgetsSignIn(old, bridge)) {
        await clearSecrets(bridge.id);
      } else if (moved) {
        await delete(Secret.proxy, bridge.id);
      }
      all[i] = bridge;
    }
    await _write(all);
  });

  Future<void> remove(String id) => _serial(() async {
    await clearSecrets(id);
    await _write((await bridges()).where((b) => b.id != id).toList());
  });

  Future<String?> read(Secret secret, String id) => _kv.read(_key(secret, id));
  Future<void> put(Secret secret, String id, String value) =>
      _kv.write(_key(secret, id), value);
  Future<void> delete(Secret secret, String id) => _kv.delete(_key(secret, id));

  Future<void> clearSecrets(String id) async {
    for (final s in Secret.values) {
      await delete(s, id);
    }
    await _kv.delete(_legacy(id));
    await clearUpgradeRequired(id);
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
