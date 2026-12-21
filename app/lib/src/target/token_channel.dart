/// The app's channel for the "Playback target" screen: its pinned TLS
/// transport and token (lib/src/api.dart), so trust and proxy rules stay the
/// same as for every other call of the app.
library;

import '../api.dart';
import 'target_api.dart';

class TokenChannel implements JsonChannel {
  TokenChannel(this.api);
  final TokenApi api;

  @override
  Future<JsonReply> call(String path, [Map<String, Object?>? body]) async {
    try {
      final r = await api.raw(path, body);
      return JsonReply(r.status, r.body);
    } on BridgeException catch (e) {
      throw switch (e.failure) {
        Failure.signedOut => const TargetError(TargetFailure.signedOut),
        Failure.upgradeRequired => const TargetError(
          TargetFailure.upgradeRequired,
        ),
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
    }
  }
}
