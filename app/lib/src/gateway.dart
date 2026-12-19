/// Everything that needs the network and the stored secrets together.
library;

import 'dart:convert';

import 'api.dart';
import 'model.dart';
import 'store.dart';
import 'trust.dart' as trust;

abstract class BridgeGateway {
  Future<TrustPin> probe(String host, int port);

  /// Null when signed out. Throws [Failure.upgradeRequired] for a bridge whose
  /// stored WebUI session was retired.
  Future<BridgeApi?> open(Bridge bridge);

  /// Returns the bridge as stored afterwards. The password is not kept.
  Future<Bridge> signIn(Bridge bridge, String password, String label);

  /// Revokes the tokens over [bridge]'s address and pin, then forgets them.
  /// False when the bridge did not confirm that every one of them is invalid.
  /// Call it with the old [bridge] before changing its pin or address.
  Future<bool> signOut(Bridge bridge);
}

class HttpsGateway implements BridgeGateway {
  HttpsGateway(this.store);

  final BridgeStore store;

  Future<Transport> _transport(Bridge bridge) async =>
      Transport(bridge, proxy: await store.proxy(bridge.id));

  @override
  Future<TrustPin> probe(String host, int port) => trust.probe(host, port);

  @override
  Future<BridgeApi?> open(Bridge bridge) async {
    await store.retireLegacySession(bridge.id);
    final token = await store.read(Secret.token, bridge.id);
    if (token != null) return TokenApi(await _transport(bridge), token);
    if (await store.upgradeRequired(bridge.id)) {
      throw const BridgeException(Failure.upgradeRequired);
    }
    return null;
  }

  @override
  Future<Bridge> signIn(Bridge bridge, String password, String label) async {
    final transport = await _transport(bridge);
    final info = await transport.send('GET', '/api/v1/info');
    // Without the app API there is no scoped token: the password stays here.
    if (info.status == 404) {
      throw const BridgeException(Failure.upgradeRequired);
    }
    if (info.status != 200) {
      throw const BridgeException(Failure.badResponse);
    }
    final id = info.json['bridge_id'];
    if (id is! String || id.isEmpty) {
      throw const BridgeException(Failure.badResponse);
    }
    // Before the password leaves the phone.
    if (bridge.bridgeId != null && bridge.bridgeId != id) {
      throw const BridgeException(Failure.identityChanged);
    }
    final token = await _createToken(transport, password, label, appScopes);
    final String widget;
    try {
      widget = await _createToken(
        transport,
        password,
        '$label (Widget)',
        widgetScopes,
      );
    } on Object {
      // Half a sign-in is none: the first token must not stay behind.
      await _revoke(transport, token);
      rethrow;
    }
    final updated = bridge.copyWith(bridgeId: id);
    await store.save(updated);
    final replaced = [
      await store.read(Secret.widgetToken, bridge.id),
      await store.read(Secret.token, bridge.id),
    ];
    await store.put(Secret.token, bridge.id, token);
    await store.put(Secret.widgetToken, bridge.id, widget);
    await store.clearUpgradeRequired(bridge.id);
    // Old tokens are only sent to a bridge whose identity was saved before and
    // is the same now (checked above); a first sign-in has nothing to confirm.
    if (bridge.bridgeId == id) {
      for (final old in replaced.nonNulls) {
        await _revoke(transport, old);
      }
    }
    return updated;
  }

  /// Best effort: a token nobody keeps should not stay valid.
  Future<void> _revoke(Transport transport, String token) async {
    try {
      await TokenApi(transport, token).revoke();
    } on Object {
      // Unreachable or already invalid; the owner can revoke it in the web UI.
    }
  }

  Future<String> _createToken(
    Transport transport,
    String password,
    String label,
    List<String> scopes,
  ) async {
    final reply = await transport.send(
      'POST',
      '/api/v1/tokens',
      contentType: 'application/json',
      body: utf8.encode(
        jsonEncode({'password': password, 'label': label, 'scopes': scopes}),
      ),
    );
    if (reply.status == 201) {
      final token = reply.json['token'];
      if (token is String) return token;
      throw const BridgeException(Failure.badResponse);
    }
    String? code;
    try {
      code = reply.json['error'] as String?;
    } on Object {
      code = null;
    }
    throw BridgeException(Failure.refused, code: code);
  }

  /// Whether the bridge at this address positively says it is the one that was
  /// signed in to. Asked before a token is sent for revocation: a saved
  /// identity that is missing or empty, an answer that is not 200 or has no
  /// identity, or any difference means no.
  Future<bool> _sameBridge(Transport transport, Bridge bridge) async {
    final saved = bridge.bridgeId;
    if (saved == null || saved.isEmpty) return false;
    final info = await transport.send('GET', '/api/v1/info');
    if (info.status != 200) return false;
    final id = info.json['bridge_id'];
    return id is String && id.isNotEmpty && id == saved;
  }

  @override
  Future<bool> signOut(Bridge bridge) async {
    var confirmed = true;
    try {
      final tokens = [
        await store.read(Secret.widgetToken, bridge.id),
        await store.read(Secret.token, bridge.id),
      ].nonNulls.toList();
      if (tokens.isNotEmpty) {
        final transport = await _transport(bridge);
        if (await _sameBridge(transport, bridge)) {
          for (final token in tokens) {
            try {
              await TokenApi(transport, token).revoke();
            } on BridgeException {
              // Also a 401: it has the bridge's shape, but a proxy can send the
              // same, so it is no proof that the token is gone.
              confirmed = false;
            }
          }
        } else {
          confirmed = false;
        }
      }
    } on Object {
      // Unreachable, another certificate or unreadable: nothing more is sent.
      confirmed = false;
    }
    // Noted before the tokens are forgotten: nothing that fails later may turn
    // an unconfirmed revocation into a clean one, and a retry that finds no
    // token must still say so.
    confirmed = await store.settleRevocation(bridge.id, confirmed);
    for (final s in [Secret.token, Secret.widgetToken]) {
      await store.delete(s, bridge.id);
    }
    return confirmed;
  }
}
