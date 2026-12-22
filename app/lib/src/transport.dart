/// One HTTPS request to one bridge. Redirects are never followed, so neither
/// tokens nor proxy credentials can reach another host.
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'model.dart';
import 'store.dart';
import 'trust.dart';

/// How long connecting, sending and each part of the answer may take. Tests shorten it.
Duration requestTimeout = const Duration(seconds: 12);
const int _maxBody = 256 * 1024;

/// Answers of the management channel (backup text, diagnostics file) may be bigger than a status.
const int manageMaxBody = 1024 * 1024;

/// No byte of an upload that reaches the network (or is read from the file) for this long ends it; the whole transfer has no other
/// time limit. Tests shorten it.
Duration uploadStall = const Duration(seconds: 30);

/// The bridge checks and verifies a finished bundle before it answers.
const Duration _uploadAnswer = Duration(minutes: 3);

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

  /// A management grant was sent and its outcome is unknown (no or an unusable answer): the bridge may hold the new access.
  grantUnknown,
}

class BridgeException implements Exception {
  const BridgeException(
    this.failure, {
    this.code,
    this.presented,
    this.maybeSent = false,
  });
  final Failure failure;

  /// The request (with its body) may have reached the bridge before this failure: whether it acted on it is unknown. False: it
  /// failed before anything was sent (connect, trust, certificate).
  final bool maybeSent;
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
    int maxBody = _maxBody,
  }) async {
    final client = pinnedClient(bridge.pin);
    // From the moment the request is handed to the connection, a failure no longer proves that the bridge did not get it.
    var handedOver = false;
    try {
      final request = await client
          .openUrl(method, _uri(path))
          .timeout(requestTimeout);
      request.followRedirects = false;
      request.headers.set(HttpHeaders.acceptLanguageHeader, 'en');
      final login = proxy;
      if (login != null) {
        request.headers.set(HttpHeaders.authorizationHeader, login.header);
      }
      headers.forEach(request.headers.set);
      handedOver = true;
      if (body != null) {
        if (contentType != null) {
          request.headers.set(HttpHeaders.contentTypeHeader, contentType);
        }
        request.contentLength = body.length;
        request.add(body);
      }
      final response = await request.close().timeout(requestTimeout);
      final bytes = <int>[];
      await for (final chunk in response.timeout(requestTimeout)) {
        bytes.addAll(chunk);
        if (bytes.length > maxBody) {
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
      throw BridgeException(Failure.timeout, maybeSent: handedOver);
    } on IOException {
      throw BridgeException(Failure.unreachable, maybeSent: handedOver);
    } finally {
      client.close(force: true);
    }
  }

  /// One request with a body of known [length] that is read from [data] while it is sent (an update bundle: never held in memory).
  /// The same pinned connection, no redirects. [onProgress] gets the bytes sent so far.
  Future<Reply> sendStream(
    String method,
    String path, {
    required Stream<List<int>> data,
    required int length,
    Map<String, String> headers = const {},
    String contentType = 'application/octet-stream',
    void Function(int sent)? onProgress,
  }) async {
    final client = pinnedClient(bridge.pin);
    try {
      final request = await client
          .openUrl(method, _uri(path))
          .timeout(requestTimeout);
      request.followRedirects = false;
      request.headers.set(HttpHeaders.acceptLanguageHeader, 'en');
      final login = proxy;
      if (login != null) {
        request.headers.set(HttpHeaders.authorizationHeader, login.header);
      }
      headers.forEach(request.headers.set);
      request.headers.set(HttpHeaders.contentTypeHeader, contentType);
      request.contentLength = length;
      var sent = 0;
      // Every chunk is read from [data] within the stall time AND drained into the connection within it: a plain
      // `Stream.timeout` does not run while the stream is paused, i.e. exactly while the network does not take more.
      final chunks = StreamIterator<List<int>>(data);
      try {
        while (await chunks.moveNext().timeout(uploadStall)) {
          final chunk = chunks.current;
          request.add(chunk);
          await request.flush().timeout(uploadStall);
          sent += chunk.length;
          onProgress?.call(sent);
        }
      } finally {
        unawaited(chunks.cancel().catchError((Object _) {}));
      }
      final response = await request.close().timeout(_uploadAnswer);
      final bytes = <int>[];
      await for (final chunk in response.timeout(requestTimeout)) {
        bytes.addAll(chunk);
        if (bytes.length > _maxBody) {
          throw const BridgeException(Failure.badResponse);
        }
      }
      final text = utf8.decode(bytes, allowMalformed: true);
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
