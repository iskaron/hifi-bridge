/// Everything that needs the network and the stored secrets together.
library;

import 'dart:convert';

import 'api.dart';
import 'model.dart';
import 'store.dart';
import 'transport.dart' show Reply;
import 'trust.dart' as trust;

abstract class BridgeGateway {
  Future<TrustPin> probe(String host, int port);

  /// Null when signed out. Throws [Failure.upgradeRequired] for a bridge whose
  /// stored WebUI session was retired.
  Future<BridgeApi?> open(Bridge bridge);

  /// Returns the bridge as stored afterwards. The password is not kept.
  Future<Bridge> signIn(Bridge bridge, String password, String label);

  /// Asks the bridge for its management right for this phone: the owner password (never stored) and an explicit confirmation, over
  /// the pinned connection of a bridge whose identity is the one signed in to. Replaces an earlier management token of this phone.
  /// Throws [BridgeException] (`refused` with the bridge's code: `bad_password`, `rate_limited`, `too_many_tokens`, ...;
  /// [Failure.upgradeRequired] for software without it).
  Future<void> grantAdmin(Bridge bridge, String password, String label);

  /// Ends the management token of this phone on the bridge, then forgets it. False when the bridge did not confirm that (the
  /// warning about a token to revoke by hand is then kept, as for a sign-out).
  Future<bool> revokeAdmin(Bridge bridge);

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
    if (token != null) {
      return TokenApi(
        await _transport(bridge),
        token,
        adminToken: await store.read(Secret.adminToken, bridge.id),
      );
    }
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
      await store.read(Secret.adminToken, bridge.id),
    ];
    await store.put(Secret.token, bridge.id, token);
    await store.put(Secret.widgetToken, bridge.id, widget);
    // A new sign-in never carries the management right over: the owner grants it again (and it is never raised from these tokens).
    await store.delete(Secret.adminToken, bridge.id);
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

  @override
  Future<void> grantAdmin(Bridge bridge, String password, String label) async {
    final transport = await _transport(bridge);
    final info = await transport.send('GET', '/api/v1/info');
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
    // Before the password leaves the phone: only the bridge that was signed in to.
    if (bridge.bridgeId == null || bridge.bridgeId != id) {
      throw const BridgeException(Failure.identityChanged);
    }
    // The phone's own current management token is the proof that lets the bridge swap it for the new one even when all places are
    // taken; it goes only to the bridge whose identity was just confirmed (above), never to another one.
    final old = await store.read(Secret.adminToken, bridge.id);
    final Reply reply;
    try {
      reply = await transport.send(
        'POST',
        '/api/v1/tokens/admin',
        contentType: 'application/json',
        body: utf8.encode(
          jsonEncode({
            'password': password,
            'label': label,
            'confirm': true,
            'replaces': ?old,
          }),
        ),
      );
    } on BridgeException catch (e) {
      // Once the request was handed to the connection, a timeout or a broken connection does not say whether the bridge made the
      // access. Before that (connect, certificate, trust) it did not.
      if (e.maybeSent &&
          (e.failure == Failure.timeout || e.failure == Failure.unreachable)) {
        throw const BridgeException(Failure.grantUnknown);
      }
      // Something in front of the bridge answered 401 to the request that carried the password: it was sent, to that something.
      if (e.failure == Failure.proxyLogin) {
        throw const BridgeException(Failure.proxyLogin, code: 'sent');
      }
      rethrow;
    }
    if (reply.status == 201) {
      final token = reply.json['token'];
      final scopes = reply.json['scopes'];
      // Exactly the management right, nothing else is kept as one. The bridge made an access we cannot use: possibly orphaned.
      if (token is! String ||
          scopes is! List ||
          scopes.length != 1 ||
          scopes.first != adminScope) {
        throw const BridgeException(Failure.grantUnknown);
      }
      await store.put(Secret.adminToken, bridge.id, token);
      // A bridge that knows `replaces` swapped the old access itself; an older one did not.
      if (old != null && reply.json['replaced'] != true) {
        await _revoke(transport, old);
      }
      return;
    }
    String? code;
    try {
      code = reply.json['error'] as String?;
    } on Object {
      code = null;
    }
    // Without the route the software is older (404/405 without an error code of the bridge's API).
    if (code == null && (reply.status == 404 || reply.status == 405)) {
      throw const BridgeException(Failure.upgradeRequired);
    }
    if (code == 'not_found' || code == 'method') {
      throw const BridgeException(Failure.upgradeRequired);
    }
    // A server error may come after the access was made.
    if (reply.status >= 500) throw const BridgeException(Failure.grantUnknown);
    throw BridgeException(Failure.refused, code: code);
  }

  @override
  Future<bool> revokeAdmin(Bridge bridge) async {
    var confirmed = true;
    try {
      final token = await store.read(Secret.adminToken, bridge.id);
      if (token != null) {
        final transport = await _transport(bridge);
        if (await _sameBridge(transport, bridge)) {
          try {
            await TokenApi(transport, token).revoke();
          } on BridgeException catch (e) {
            // The identified bridge does not know the token any more: that is what ending it means.
            confirmed = e.failure == Failure.signedOut;
          }
        } else {
          confirmed = false;
        }
      }
    } on Object {
      confirmed = false;
    }
    confirmed = await store.settleRevocation(bridge.id, confirmed, bridge.name);
    await store.delete(Secret.adminToken, bridge.id);
    return confirmed;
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
        await store.read(Secret.adminToken, bridge.id),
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
    for (final s in [Secret.token, Secret.widgetToken, Secret.adminToken]) {
      await store.delete(s, bridge.id);
    }
    return confirmed;
  }
}
