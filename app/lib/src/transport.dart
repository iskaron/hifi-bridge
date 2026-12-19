/// One HTTPS request to one bridge. Redirects are never followed, so neither
/// tokens nor proxy credentials can reach another host.
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'model.dart';
import 'store.dart';
import 'trust.dart';

const Duration _timeout = Duration(seconds: 12);
const int _maxBody = 256 * 1024;

enum Failure {
  unreachable,
  timeout,
  certificateChanged,
  certificateInvalid,

  /// Something in front of the bridge refused the request.
  proxyLogin,
  signedOut,
  identityChanged,

  /// The bridge software has no app API (before 0.3.9).
  upgradeRequired,
  badResponse,

  /// The bridge said no; [BridgeException.code] says why.
  refused,
}

class BridgeException implements Exception {
  const BridgeException(this.failure, {this.code, this.presented});
  final Failure failure;
  final String? code;

  /// The certificate seen instead of the trusted one.
  final TrustPin? presented;

  @override
  String toString() => 'BridgeException(${failure.name}, $code)';
}

class Reply {
  const Reply(this.status, this.body);
  final int status;
  final String body;

  Map<String, dynamic> get json {
    try {
      return jsonDecode(body) as Map<String, dynamic>;
    } on Object {
      throw const BridgeException(Failure.badResponse);
    }
  }
}

class Transport {
  Transport(this.bridge, {this.proxy});

  final Bridge bridge;
  final ProxyLogin? proxy;

  Uri _uri(String path) => Uri.parse(
    Uri(scheme: 'https', host: bridge.host, port: bridge.port).toString() +
        path,
  );

  Future<Reply> send(
    String method,
    String path, {
    Map<String, String> headers = const {},
    String? contentType,
    List<int>? body,
  }) async {
    final client = pinnedClient(bridge.pin);
    try {
      final request = await client
          .openUrl(method, _uri(path))
          .timeout(_timeout);
      request.followRedirects = false;
      request.headers.set(HttpHeaders.acceptLanguageHeader, 'en');
      final login = proxy;
      if (login != null) {
        request.headers.set(HttpHeaders.authorizationHeader, login.header);
      }
      headers.forEach(request.headers.set);
      if (body != null) {
        if (contentType != null) {
          request.headers.set(HttpHeaders.contentTypeHeader, contentType);
        }
        request.contentLength = body.length;
        request.add(body);
      }
      final response = await request.close().timeout(_timeout);
      final bytes = <int>[];
      await for (final chunk in response.timeout(_timeout)) {
        bytes.addAll(chunk);
        if (bytes.length > _maxBody) {
          throw const BridgeException(Failure.badResponse);
        }
      }
      final text = utf8.decode(bytes, allowMalformed: true);
      // A 401 ends the sign-in (and deletes tokens) only if it is the bridge's.
      if (response.statusCode == 401 &&
          !_isBridgeRefusal(response.headers, text)) {
        throw const BridgeException(Failure.proxyLogin);
      }
      return Reply(response.statusCode, text);
    } on PinMismatch {
      throw await _explainMismatch();
    } on TimeoutException {
      throw const BridgeException(Failure.timeout);
    } on IOException {
      throw const BridgeException(Failure.unreachable);
    } finally {
      client.close(force: true);
    }
  }

  /// Exactly what `webui/api_v1.py` answers to a token it does not accept:
  /// no authentication challenge (a proxy has to send one), JSON, and nothing
  /// but its error code. Anything else came from something in between. The
  /// same rule as `bridgeRefused` in BridgeClient.kt.
  static bool _isBridgeRefusal(HttpHeaders headers, String body) {
    if (headers[HttpHeaders.wwwAuthenticateHeader] != null) return false;
    final type = headers[HttpHeaders.contentTypeHeader]?.join(',') ?? '';
    if (type.split(';').first.trim().toLowerCase() != 'application/json') {
      return false;
    }
    try {
      final json = jsonDecode(body);
      return json is Map && json.length == 1 && json['error'] == 'unauthorized';
    } on FormatException {
      return false;
    }
  }

  Future<BridgeException> _explainMismatch() async {
    // A publicly trusted bridge is never offered for pinning instead.
    if (bridge.pin.kind == PinKind.system) {
      return const BridgeException(Failure.certificateInvalid);
    }
    try {
      final now = await probe(bridge.host, bridge.port);
      return now.sameAs(bridge.pin)
          ? const BridgeException(Failure.certificateInvalid)
          : BridgeException(Failure.certificateChanged, presented: now);
    } on Exception {
      return const BridgeException(Failure.unreachable);
    }
  }
}
