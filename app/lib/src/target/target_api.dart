/// "Playback target" of the shared Flutter configuration (docs/FLUTTER_MIGRATION.md):
/// the bridge's `/api/v1/playback|lyrion|dlna` endpoints, without any platform
/// code so the Android app and the web build use the same logic.
library;

import 'dart:convert';

/// One HTTP exchange with the bridge's `/api/v1`. The app sends it through its
/// pinned TLS transport with its token, the web build with same-origin fetch.
abstract class JsonChannel {
  /// [body] null: GET, otherwise POST with a JSON body.
  Future<JsonReply> call(String path, [Map<String, Object?>? body]);
}

/// An API object that can also serve the "Playback target" screen (the app's
/// token API; test fakes).
abstract class TargetSource {
  JsonChannel get targetChannel;
}

/// An API object that may hold the bridge's management right (the app's token API).
abstract class ManageSource {
  bool get canManage;
}

class JsonReply {
  const JsonReply(this.status, this.body);
  final int status;
  final String body;
}

enum TargetFailure {
  /// The bridge software has no such endpoint yet (older firmware).
  upgradeRequired,
  signedOut,
  refused,
  unreachable,
  badResponse,
}

class TargetError implements Exception {
  const TargetError(this.failure, [this.code]);
  final TargetFailure failure;

  /// The bridge's error code for [TargetFailure.refused].
  final String? code;

  @override
  String toString() => 'TargetError($failure, $code)';
}

enum System { lyrion, dlna }

System? systemOf(Object? name) => switch (name) {
  'lyrion' => System.lyrion,
  'dlna' => System.dlna,
  _ => null,
};

/// How the saved Lyrion name relates to the server's list: only [match] may be
/// shown as a confirmed target; everything else is "the name that was saved".
enum SavedState { none, unconfirmed, match, changed, ambiguous, missing }

SavedState _savedState(Object? v) => SavedState.values.firstWhere(
  (s) => s.name == v,
  orElse: () => SavedState.unconfirmed,
);

class TargetOverview {
  const TargetOverview({
    required this.active,
    required this.lyrionHost,
    required this.lyrionPort,
    required this.lyrionLabel,
    required this.lyrionSaved,
    required this.lyrionState,
    required this.lyrionReady,
    required this.dlnaLabel,
    required this.dlnaSaved,
    required this.dlnaReady,
  });

  final System? active;
  final String? lyrionHost;
  final int lyrionPort;
  final String? lyrionLabel;
  final bool lyrionSaved;
  final SavedState lyrionState;
  final bool lyrionReady;
  final String? dlnaLabel;
  final bool dlnaSaved;
  final bool dlnaReady;

  /// The saved Lyrion name must be marked as such (not confirmed by a list).
  bool get lyrionNameUnconfirmed =>
      lyrionSaved && lyrionState != SavedState.match;

  bool ready(System s) => s == System.lyrion ? lyrionReady : dlnaReady;

  factory TargetOverview.fromJson(Map<String, dynamic> j) {
    final l = j['lyrion'] as Map<String, dynamic>;
    final d = j['dlna'] as Map<String, dynamic>;
    final ls = l['saved'] as Map<String, dynamic>?;
    final ds = d['saved'] as Map<String, dynamic>?;
    return TargetOverview(
      active: systemOf(j['active']),
      lyrionHost: l['host'] as String?,
      lyrionPort: (l['port'] as num?)?.toInt() ?? 9000,
      lyrionLabel: ls?['label'] as String?,
      lyrionSaved: ls != null,
      lyrionState: _savedState(l['saved_state']),
      lyrionReady: l['ready'] == true,
      dlnaLabel: ds?['label'] as String?,
      dlnaSaved: ds != null,
      dlnaReady: d['ready'] == true,
    );
  }
}

class LyrionEntry {
  const LyrionEntry({
    required this.kind,
    required this.id,
    required this.name,
    required this.model,
    required this.connected,
    required this.saved,
  });
  final String kind;
  final String id;
  final String name;
  final String? model;
  final bool connected;
  final bool saved;

  bool get isGroup => kind == 'group';

  /// Group and its first player share the id: the kind is part of the key.
  String get key => '$kind:$id';

  factory LyrionEntry.fromJson(Map<String, dynamic> j) => LyrionEntry(
    kind: j['kind'] as String,
    id: j['id'] as String,
    name: j['name'] as String,
    model: j['model'] as String?,
    connected: j['connected'] == true,
    saved: j['saved'] == true,
  );
}

class LyrionList {
  const LyrionList(this.entries, this.state);
  final List<LyrionEntry> entries;
  final SavedState state;
}

class Renderer {
  const Renderer({
    required this.id,
    required this.name,
    required this.model,
    required this.saved,
  });
  final String id;
  final String name;
  final String? model;
  final bool saved;

  factory Renderer.fromJson(Map<String, dynamic> j) => Renderer(
    id: j['id'] as String,
    name: j['name'] as String,
    model: j['model'] as String?,
    saved: j['saved'] == true,
  );
}

class TargetApi {
  TargetApi(this.channel);
  final JsonChannel channel;

  Future<Map<String, dynamic>> _json(
    String path, [
    Map<String, Object?>? body,
  ]) async {
    final JsonReply reply;
    try {
      reply = await channel.call(path, body);
    } on TargetError {
      rethrow;
    } on Object {
      throw const TargetError(TargetFailure.unreachable);
    }
    Map<String, dynamic>? json;
    try {
      final decoded = jsonDecode(reply.body);
      if (decoded is Map<String, dynamic>) json = decoded;
    } on FormatException {
      json = null;
    }
    if (reply.status == 200 && json != null) return json;
    final code = json?['error'] as String?;
    if (reply.status == 401) throw const TargetError(TargetFailure.signedOut);
    // Older firmware: no app API at all (unnamed 404) or no such route
    // ("not_found" from 0.3.9-dev on) - never a crash or a wrong statement.
    if (reply.status == 404 && (code == null || code == 'not_found')) {
      throw const TargetError(TargetFailure.upgradeRequired);
    }
    if (code == null) throw const TargetError(TargetFailure.badResponse);
    throw TargetError(TargetFailure.refused, code);
  }

  T _parse<T>(Map<String, dynamic> j, T Function(Map<String, dynamic>) read) {
    try {
      return read(j);
    } on Object {
      throw const TargetError(TargetFailure.badResponse);
    }
  }

  /// Never makes the bridge ask a server.
  Future<TargetOverview> overview() async =>
      _parse(await _json('playback/targets'), TargetOverview.fromJson);

  /// The only call that switches the playback system.
  Future<TargetOverview> activate(System s) async => _parse(
    await _json('playback/activate', {'backend': s.name}),
    TargetOverview.fromJson,
  );

  Future<LyrionList> lyrionTargets() async =>
      _parse(await _json('lyrion/targets'), (j) {
        final list = (j['targets'] as List)
            .map((e) => LyrionEntry.fromJson(e as Map<String, dynamic>))
            .toList();
        return LyrionList(list, _savedState(j['saved_state']));
      });

  Future<TargetOverview> saveServer(String host, int port) async => _parse(
    await _json('lyrion/server', {'host': host, 'port': port}),
    TargetOverview.fromJson,
  );

  Future<TargetOverview> saveLyrionTarget(LyrionEntry e) async => _parse(
    await _json('lyrion/target', {'kind': e.kind, 'id': e.id}),
    TargetOverview.fromJson,
  );

  Future<List<Renderer>> searchRenderers() async =>
      _parse(await _json('dlna/search', {}), (j) {
        return (j['renderers'] as List)
            .map((e) => Renderer.fromJson(e as Map<String, dynamic>))
            .toList();
      });

  Future<TargetOverview> saveRenderer(Renderer r) async => _parse(
    await _json('dlna/renderer', {'id': r.id}),
    TargetOverview.fromJson,
  );
}
