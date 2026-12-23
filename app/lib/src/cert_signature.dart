/// Checks that a server certificate was signed by the pinned bridge CA.
///
/// Why not normal chain validation: the bridge CA carries IP name constraints,
/// which the TLS library of Dart (BoringSSL) rejects as "unsupported name
/// constraint type". Only what certs.py produces is accepted: a P-256 CA
/// signing with ECDSA/SHA-256. Anything else returns false.
library;

import 'dart:typed_data';

import 'package:pointycastle/export.dart';

const _ecdsaSha256 = '06082a8648ce3d040302'; // 1.2.840.10045.4.3.2
const _ecKeyP256 =
    '06072a8648ce3d020106082a8648ce3d030107'; // ecPublicKey, prime256v1

class _Der {
  _Der(this.tag, this.all, this.body);
  final int tag;
  final Uint8List all;
  final Uint8List body;

  static _Der read(Uint8List data, [int offset = 0]) {
    final tag = data[offset];
    var i = offset + 1;
    var length = data[i++];
    if (length & 0x80 != 0) {
      final n = length & 0x7f;
      if (n == 0 || n > 3) throw const FormatException('length');
      length = 0;
      for (var k = 0; k < n; k++) {
        length = (length << 8) | data[i++];
      }
    }
    if (i + length > data.length) throw const FormatException('truncated');
    return _Der(
      tag,
      Uint8List.sublistView(data, offset, i + length),
      Uint8List.sublistView(data, i, i + length),
    );
  }

  List<_Der> get children {
    final out = <_Der>[];
    for (var i = 0; i < body.length; i += out.last.all.length) {
      out.add(_Der.read(body, i));
    }
    return out;
  }
}

String _hex(List<int> bytes) =>
    bytes.map((b) => b.toRadixString(16).padLeft(2, '0')).join();

BigInt _integer(_Der d) => BigInt.parse(_hex(d.body), radix: 16);

bool signedBy(List<int> certificate, List<int> caCertificate) {
  try {
    final cert = _Der.read(Uint8List.fromList(certificate)).children;
    final ca = _Der.read(Uint8List.fromList(caCertificate)).children;
    final caFields = ca[0].children;
    final spki = caFields[(caFields[0].tag == 0xa0 ? 1 : 0) + 5].children;
    if (_hex(spki[0].body) != _ecKeyP256) return false;
    if (_hex(cert[1].body) != _ecdsaSha256) return false;

    final curve = ECCurve_prime256v1();
    final key = ECPublicKey(
      curve.curve.decodePoint(spki[1].body.sublist(1)),
      curve,
    );
    // BIT STRING: one "unused bits" byte, then SEQUENCE { r, s }.
    final rs = _Der.read(Uint8List.fromList(cert[2].body.sublist(1))).children;
    final verifier = ECDSASigner(SHA256Digest())
      ..init(false, PublicKeyParameter<ECPublicKey>(key));
    return verifier.verifySignature(
      cert[0].all,
      ECSignature(_integer(rs[0]), _integer(rs[1])),
    );
  } catch (_) {
    return false; // malformed input of any kind is simply not signed by it
  }
}
