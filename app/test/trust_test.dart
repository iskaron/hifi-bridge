import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:hifi_bridge/src/api.dart';
import 'package:hifi_bridge/src/cert_signature.dart';
import 'package:hifi_bridge/src/model.dart';
import 'package:hifi_bridge/src/trust.dart';

import '../test_support/certs.dart';

void main() {
  late Directory dir;
  late TestPki own, other;
  final running = <FakeBridge>[];

  setUpAll(() {
    dir = Directory.systemTemp.createTempSync('hifi-pki');
    own = TestPki(dir, 'own');
    other = TestPki(dir, 'other');
  });
  tearDownAll(() => dir.deleteSync(recursive: true));
  tearDown(() async {
    for (final s in running) {
      await s.close();
    }
    running.clear();
  });

  Future<FakeBridge> serve(
    SecurityContext c, {
    String? ca,
    void Function(HttpRequest)? handler,
    int port = 0,
  }) async {
    final s = await FakeBridge.start(
      c,
      servedCa: ca,
      handler: handler,
      port: port,
    );
    running.add(s);
    return s;
  }

  Bridge bridge(int port, TrustPin pin) =>
      Bridge(id: '1', name: 'n', host: '127.0.0.1', port: port, pin: pin);

  Matcher changed(TrustPin trusted) => throwsA(
    isA<BridgeException>()
        .having((e) => e.failure, 'why', Failure.certificateChanged)
        .having((e) => e.presented!.sha256, 'other', isNot(trusted.sha256)),
  );

  test('probe pins the device CA and sends no more than GET /ca.crt', () async {
    final s = await serve(own.server(), ca: own.caPem);
    final pin = await probe('127.0.0.1', s.port);
    expect(pin.kind, PinKind.ca);
    expect(pin.caPem, own.caPem);
    final openssl = Process.runSync('openssl', [
      'x509', '-in', '${dir.path}/own-ca.crt', '-noout', '-fingerprint',
      '-sha256', //
    ]);
    expect('${openssl.stdout}', contains(pin.sha256));
    expect(s.requests, ['GET /ca.crt']);
  });

  test('a CA pin accepts a renewed server certificate', () async {
    final first = await serve(own.server(), ca: own.caPem);
    final pin = await probe('127.0.0.1', first.port);
    final renewed = await serve(own.server(), ca: own.caPem);
    (await connectPinned('127.0.0.1', renewed.port, pin)).destroy();
  });

  test(
    'a different CA is reported as changed and receives nothing else',
    () async {
      final first = await serve(own.server(), ca: own.caPem);
      final pin = await probe('127.0.0.1', first.port);
      final evil = await serve(other.server(), ca: other.caPem);
      await expectLater(
        TokenApi(Transport(bridge(evil.port, pin)), 'secret').status(),
        changed(pin),
      );
      expect(evil.requests, ['GET /ca.crt']);
    },
  );

  test(
    'serving the real CA next to a foreign certificate does not help',
    () async {
      final first = await serve(own.server(), ca: own.caPem);
      final pin = await probe('127.0.0.1', first.port);
      // The CA is public: an attacker can append it to the chain and serve it.
      final evil = await serve(other.server(chainCa: own.caPem), ca: own.caPem);
      await expectLater(
        connectPinned('127.0.0.1', evil.port, pin),
        throwsA(isA<PinMismatch>()),
      );
      await expectLater(
        TokenApi(Transport(bridge(evil.port, pin)), 'secret').status(),
        changed(pin),
      );
      expect(evil.requests, everyElement('GET /ca.crt'));
    },
  );

  test(
    'without a matching CA the server certificate itself is pinned',
    () async {
      final s = await serve(own.server()); // no /ca.crt
      final pin = await probe('127.0.0.1', s.port);
      expect(pin.kind, PinKind.leaf);
      (await connectPinned('127.0.0.1', s.port, pin)).destroy();
      final next = await serve(own.server());
      await expectLater(
        connectPinned('127.0.0.1', next.port, pin),
        throwsA(isA<PinMismatch>()),
      );
    },
  );

  test(
    'a new address keeps the identity, an expired certificate does not',
    () async {
      final first = await serve(own.server(), ca: own.caPem);
      final pin = await probe('127.0.0.1', first.port);
      final moved = await serve(own.server(san: 'IP:127.0.0.2'), ca: own.caPem);
      (await connectPinned('127.0.0.1', moved.port, pin)).destroy();
      await expectLater(
        connectPinned(
          '127.0.0.1',
          moved.port,
          pin,
          now: DateTime.now().add(const Duration(days: 60)),
        ),
        throwsA(isA<PinMismatch>()),
      );
    },
  );

  test('signature check: own CA only, damaged input is refused', () {
    own.server();
    List<int> der(String file) => base64.decode(
      File(
        '${dir.path}/$file',
      ).readAsStringSync().replaceAll(RegExp(r'-----[^-]+-----|\s'), ''),
    );
    final cert = der('own-0.crt');
    final ca = der('own-ca.crt');
    expect(signedBy(cert, ca), isTrue);
    expect(signedBy(cert, der('other-ca.crt')), isFalse);
    expect(signedBy([...cert]..[cert.length ~/ 3] ^= 1, ca), isFalse);
    expect(signedBy(cert.sublist(0, 40), ca), isFalse);
    expect(signedBy([], ca), isFalse);
  });

  test('two served certificates are never pinned as a CA', () async {
    final s = await serve(own.server(), ca: own.caPem + other.caPem);
    expect((await probe('127.0.0.1', s.port)).kind, PinKind.leaf);
  });

  test('there is no global TLS bypass', () async {
    final s = await serve(own.server(), ca: own.caPem);
    await probe('127.0.0.1', s.port);
    final plain = HttpClient();
    await expectLater(
      plain.getUrl(Uri.parse('https://127.0.0.1:${s.port}/')),
      throwsA(isA<HandshakeException>()),
    );
    plain.close(force: true);
    for (final f in Directory('lib').listSync(recursive: true)) {
      if (f is! File) continue;
      final code = f
          .readAsLinesSync()
          .where((l) => !l.trimLeft().startsWith('//'))
          .join('\n');
      expect(code, isNot(contains('HttpOverrides')), reason: f.path);
      expect(code, isNot(contains('badCertificateCallback')), reason: f.path);
      if (!f.path.endsWith('trust.dart')) {
        expect(code, isNot(contains('onBadCertificate')), reason: f.path);
      }
    }
  });
}
