/// Everything that needs the network and the stored secrets together.
library;

import 'dart:convert';

import 'api.dart';
import 'model.dart';
import 'store.dart';
import 'trust.dart' as trust;

abstract class BridgeGateway {
  Future<TrustPin> probe(String host, int port);

  /// Null when signed out.
  Future<BridgeApi?> open(Bridge bridge);

  /// Returns the bridge as stored afterwards. The password is not kept.
  Future<Bridge> signIn(Bridge bridge, String password, String label);

  /// Forgets the local secrets. False when the bridge did not confirm that
  /// every one of them is invalid.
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
    final token = await store.read(Secret.token, bridge.id);
    if (token != null) return TokenApi(await _transport(bridge), token);
    final session = await store.read(Secret.session, bridge.id);
    if (session != null) return SessionApi(await _transport(bridge), session);
    return null;
  }

  @override
  Future<Bridge> signIn(Bridge bridge, String password, String label) async {
    final transport = await _transport(bridge);
    final info = await transport.send('GET', '/api/v1/info');
    if (info.status == 404) {
      await _legacyLogin(transport, bridge, password);
      return bridge;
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
    await store.delete(Secret.session, bridge.id);
    for (final old in replaced.nonNulls) {
      await _revoke(transport, old);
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

  Future<void> _legacyLogin(
    Transport transport,
    Bridge bridge,
    String password,
  ) async {
    final reply = await transport.send(
      'POST',
      '/login',
      contentType: 'application/x-www-form-urlencoded',
      body: utf8.encode(Uri(queryParameters: {'password': password}).query),
    );
    final session = reply.cookie(sessionCookie);
    if (reply.status == 303 && session != null && session.isNotEmpty) {
      await store.put(Secret.session, bridge.id, session);
      return;
    }
    throw BridgeException(
      Failure.refused,
      code: reply.location == '/setup' ? 'setup_incomplete' : 'bad_password',
    );
  }

  @override
  Future<bool> signOut(Bridge bridge) async {
    var confirmed = true;
    final transport = await _transport(bridge);
    for (final secret in [Secret.widgetToken, Secret.token]) {
      final token = await store.read(secret, bridge.id);
      if (token == null) continue;
      try {
        await TokenApi(transport, token).revoke();
      } on BridgeException catch (e) {
        // Already revoked is as good as revoked.
        if (e.failure != Failure.signedOut) confirmed = false;
      }
    }
    final session = await store.read(Secret.session, bridge.id);
    if (session != null) {
      try {
        confirmed = await SessionApi(transport, session).logout() && confirmed;
      } on BridgeException catch (e) {
        if (e.failure != Failure.signedOut) confirmed = false;
      }
    }
    for (final s in [Secret.token, Secret.widgetToken, Secret.session]) {
      await store.delete(s, bridge.id);
    }
    return confirmed;
  }
}
