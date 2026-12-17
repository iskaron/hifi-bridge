/// Per-bridge trust on first use.
///
/// There is deliberately no `HttpOverrides` and no `badCertificateCallback`:
/// every connection is made by [connectPinned] for exactly one bridge and is
/// verified before a single byte is sent over it.
library;

import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:crypto/crypto.dart' as crypto;

import 'cert_signature.dart';
import 'model.dart';

const Duration connectTimeout = Duration(seconds: 8);
const int _maxCaBytes = 16 * 1024;

String fingerprint(List<int> der) => crypto.sha256
    .convert(der)
    .bytes
    .map((b) => b.toRadixString(16).padLeft(2, '0').toUpperCase())
    .join(':');

/// The server did not prove the pinned identity.
class PinMismatch implements Exception {
  const PinMismatch();
}

/// A socket on which nothing has been verified yet except that the server
/// holds the key of [SecureSocket.peerCertificate]. The caller must check that
/// certificate before writing anything.
Future<SecureSocket> _unverified(String host, int port, Duration timeout) =>
    SecureSocket.connect(
      host,
      port,
      context: SecurityContext(withTrustedRoots: false),
      onBadCertificate: (_) => true,
      timeout: timeout,
    );

/// A TLS socket to a server that matches [pin], or [PinMismatch].
///
/// With a CA pin the identity is the bridge's CA, not a host name: a new
/// address or a renewed certificate of the same bridge is accepted. With
/// [PinKind.system] the platform validates the chain and the host name.
Future<SecureSocket> connectPinned(
  String host,
  int port,
  TrustPin pin, {
  Duration timeout = connectTimeout,
  DateTime? now,
}) async {
  if (pin.kind == PinKind.system) {
    try {
      return await SecureSocket.connect(host, port, timeout: timeout);
    } on HandshakeException {
      throw const PinMismatch(); // never falls back to trust on first use
    }
  }
  final socket = await _unverified(host, port, timeout);
  final cert = socket.peerCertificate;
  if (cert != null && _matches(cert, pin, now ?? DateTime.now())) {
    return socket;
  }
  socket.destroy();
  throw const PinMismatch();
}

bool _matches(X509Certificate cert, TrustPin pin, DateTime now) {
  switch (pin.kind) {
    case PinKind.leaf:
      return fingerprint(cert.der) == pin.sha256;
    case PinKind.system:
      return false; // handled by normal validation
    case PinKind.ca:
      final ca = _singleCertificate(pin.caPem ?? '');
      const skew = Duration(minutes: 5);
      return ca != null &&
          fingerprint(ca) == pin.sha256 &&
          now.isAfter(cert.startValidity.subtract(skew)) &&
          now.isBefore(cert.endValidity.add(skew)) &&
          signedBy(cert.der, ca);
  }
}

/// An HTTP client that can only talk to the server matching [pin].
HttpClient pinnedClient(TrustPin pin) {
  final client = HttpClient()
    ..connectionTimeout = connectTimeout
    ..findProxy = ((_) => 'DIRECT');
  client.connectionFactory = (uri, proxyHost, proxyPort) async {
    if (uri.scheme != 'https') throw const PinMismatch();
    return ConnectionTask.fromSocket(
      connectPinned(uri.host, uri.port, pin),
      () {},
    );
  };
  return client;
}

/// How to trust a server that is added: the platform's verdict for a public
/// certificate, otherwise what would be pinned after the owner accepts it.
/// Sends no credentials; the only request is for the public CA certificate.
/// The result means nothing until the owner accepts its fingerprint.
Future<TrustPin> probe(
  String host,
  int port, {
  Duration timeout = connectTimeout,
}) async {
  try {
    const system = TrustPin.system();
    (await connectPinned(host, port, system, timeout: timeout)).destroy();
    return system;
  } on PinMismatch {
    // not publicly trusted: look at what would be pinned
  }
  final socket = await _unverified(host, port, timeout);
  final cert = socket.peerCertificate;
  socket.destroy();
  if (cert == null) throw const PinMismatch();
  final leaf = TrustPin(kind: PinKind.leaf, sha256: fingerprint(cert.der));

  final pem = await _fetchCa(host, port, leaf, timeout);
  if (pem == null) return leaf;
  final der = _singleCertificate(pem);
  // e.g. a custom certificate that the device CA did not issue
  if (der == null || !signedBy(cert.der, der)) return leaf;
  return TrustPin(kind: PinKind.ca, sha256: fingerprint(der), caPem: pem);
}

Future<String?> _fetchCa(
  String host,
  int port,
  TrustPin leaf,
  Duration timeout,
) async {
  final client = pinnedClient(leaf);
  try {
    final request = await client
        .getUrl(Uri(scheme: 'https', host: host, port: port, path: '/ca.crt'))
        .timeout(timeout);
    request.followRedirects = false;
    final response = await request.close().timeout(timeout);
    if (response.statusCode != 200) return null;
    final bytes = <int>[];
    await for (final chunk in response.timeout(timeout)) {
      bytes.addAll(chunk);
      if (bytes.length > _maxCaBytes) return null;
    }
    return utf8.decode(bytes, allowMalformed: true);
  } on IOException {
    return null;
  } on TimeoutException {
    return null;
  } finally {
    client.close(force: true);
  }
}

/// DER bytes if [pem] is exactly one certificate; the shown fingerprint must
/// cover everything that would be trusted.
List<int>? _singleCertificate(String pem) {
  final match = RegExp(
    r'^\s*-----BEGIN CERTIFICATE-----([A-Za-z0-9+/=\s]+)'
    r'-----END CERTIFICATE-----\s*$',
  ).firstMatch(pem);
  if (match == null) return null;
  try {
    return base64.decode(match.group(1)!.replaceAll(RegExp(r'\s'), ''));
  } on FormatException {
    return null;
  }
}
