/// The one channel of the shared bridge UI in the owner app: what the web build does with its login session, the app does with two
/// separate rights.
///
/// * Status, pairing, devices and the playback target (`status`, `system`, `audio`, `pairing…`, `devices…`, `playback…`, `lyrion…`,
///   `dlna…`) go with the app token over `/api/v1/<path>`.
/// * Everything else - settings, security, network, update, backup, diagnostics, system details - goes with the management token
///   over `/api/v1/admin/<path>`. Without that token nothing is sent: the answer is the bridge's own refusal (403 `scope`), so the
///   pages ask the owner to unlock management first.
/// * A 401 for the management token means the bridge no longer knows it (revoked, password changed): [onManageLost] drops it.
library;

import 'dart:async';

import '../api.dart';
import '../transport.dart' show Reply;
import 'manage_api.dart';
import 'target_api.dart';

class ManageChannel implements UploadChannel {
  /// [source] is asked at every call: the app replaces its [TokenApi] when the right is gained or lost, and a page that is open
  /// keeps this channel. Null: nobody is signed in.
  ManageChannel(this.source, {this.onManageLost});
  final TokenApi? Function() source;

  TokenApi get api {
    final a = source();
    if (a == null) throw const TargetError(TargetFailure.signedOut);
    return a;
  }

  /// Called once per 401 of a management call.
  void Function()? onManageLost;

  @override
  bool get canManage => source()?.canManage ?? false;

  static const _noRight = JsonReply(
    403,
    '{"error":"scope","required":"admin"}',
  );

  JsonReply _wrap(Reply r) => JsonReply(r.status, r.body);

  TargetError _error(BridgeException e) => switch (e.failure) {
    Failure.signedOut => const TargetError(TargetFailure.signedOut),
    Failure.upgradeRequired => const TargetError(TargetFailure.upgradeRequired),
    Failure.badResponse => const TargetError(TargetFailure.badResponse),
    // the app's own trust and proxy checks: named, never "signed out"
    Failure.proxyLogin ||
    Failure.certificateChanged ||
    Failure.certificateInvalid ||
    Failure.identityChanged => TargetError(
      TargetFailure.refused,
      e.failure.name,
    ),
    _ => const TargetError(TargetFailure.unreachable),
  };

  @override
  Future<JsonReply> call(String path, [Map<String, Object?>? body]) async {
    final manage = isManagePath(path);
    final api = this.api;
    if (manage && !api.canManage) return _noRight;
    try {
      final r = manage
          ? await api.rawAdmin(path, body)
          : await api.raw(path, body);
      if (manage && r.status == 401) onManageLost?.call();
      return _wrap(r);
    } on BridgeException catch (e) {
      throw _error(e);
    }
  }

  @override
  Future<JsonReply> upload(
    String path,
    Stream<List<int>> data,
    int length, {
    String? fileName,
    void Function(int sent)? onProgress,
  }) async {
    final api = this.api;
    if (!api.canManage) return _noRight;
    try {
      final r = await api.uploadAdmin(
        path,
        data,
        length,
        headers: {'X-File-Name': ?fileName},
        onProgress: onProgress,
      );
      if (r.status == 401) onManageLost?.call();
      return _wrap(r);
    } on BridgeException catch (e) {
      throw _error(e);
    } on Object {
      // the bridge closed the connection before the end of a refused body, or the file could not be read
      throw const TargetError(TargetFailure.unreachable);
    }
  }
}
