/// Publicly trusted certificates. Its own file: it adds a test root to the
/// process-wide platform store.
library;

import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:hifi_bridge/src/api.dart';
import 'package:hifi_bridge/src/model.dart';
import 'package:hifi_bridge/src/trust.dart';

import '../test_support/certs.dart';

void main() {
  test(
    'platform trust: no pin, host name checked, never downgraded to TOFU',
    () async {
      final dir = Directory.systemTemp.createTempSync('hifi-sys');
      final public = TestPki(dir, 'public', constrained: false);
      final other = TestPki(dir, 'other');
      SecurityContext.defaultContext.setTrustedCertificatesBytes(
        utf8.encode(public.caPem),
      );
      final good = await FakeBridge.start(
        public.server(),
        servedCa: public.caPem,
      );
      final wrongName = await FakeBridge.start(
        public.server(san: 'IP:127.0.0.2'),
      );
      final strange = await FakeBridge.start(
        other.server(),
        servedCa: other.caPem,
      );
      addTearDown(() async {
        await good.close();
        await wrongName.close();
        await strange.close();
        dir.deleteSync(recursive: true);
      });

      final pin = await probe('127.0.0.1', good.port);
      expect(pin.kind, PinKind.system);
      expect(good.requests, isEmpty);
      expect((await probe('127.0.0.1', wrongName.port)).kind, PinKind.leaf);

      for (final port in [wrongName.port, strange.port]) {
        final bridge = Bridge(
          id: '1',
          name: 'n',
          host: '127.0.0.1',
          port: port,
          pin: pin,
        );
        await expectLater(
          TokenApi(Transport(bridge), 't').status(),
          throwsA(
            isA<BridgeException>()
                .having((e) => e.failure, 'why', Failure.certificateInvalid)
                .having((e) => e.presented, 'offered for pinning', isNull),
          ),
        );
      }
      expect(strange.requests, isEmpty);
    },
  );
}
