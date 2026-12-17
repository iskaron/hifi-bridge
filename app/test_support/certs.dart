import 'dart:io';

/// Throw-away certificates made with openssl, shaped like the ones of
/// bridge/btbridge/net/certs.py (name-constrained local CA, leaf + CA chain).
class TestPki {
  TestPki(this.dir, this.name, {bool constrained = true}) {
    _openssl([
      'req', '-x509', '-new', '-newkey', 'ec', '-pkeyopt',
      'ec_paramgen_curve:P-256', '-nodes', '-keyout', _p('ca.key'), '-out',
      _p('ca.crt'), '-days', '30', '-subj', '/CN=test CA $name', '-addext',
      'basicConstraints=critical,CA:TRUE,pathlen:0', '-addext',
      'keyUsage=critical,keyCertSign,cRLSign', //
      if (constrained) ...[
        '-addext',
        'nameConstraints=critical,permitted;DNS:local,'
            'permitted;IP:127.0.0.0/255.0.0.0',
      ],
    ]);
  }

  final Directory dir;
  final String name;
  var _n = 0;

  String _p(String file) => '${dir.path}/$name-$file';

  String get caPem => File(_p('ca.crt')).readAsStringSync();

  void _openssl(List<String> args) {
    final r = Process.runSync('openssl', args);
    if (r.exitCode != 0) throw StateError('openssl: ${r.stderr}');
  }

  /// A server context presenting a new leaf followed by [chainCa].
  SecurityContext server({String san = 'IP:127.0.0.1', String? chainCa}) {
    final i = _n++;
    final key = _p('$i.key'), csr = _p('$i.csr'), crt = _p('$i.crt');
    File(_p('$i.ext')).writeAsStringSync(
      'basicConstraints=critical,CA:FALSE\n'
      'keyUsage=critical,digitalSignature\nextendedKeyUsage=serverAuth\n'
      'subjectAltName=$san\n',
    );
    _openssl([
      'req', '-new', '-newkey', 'ec', '-pkeyopt', 'ec_paramgen_curve:P-256',
      '-nodes', '-keyout', key, '-out', csr, '-subj', '/CN=hifi-bridge', //
    ]);
    _openssl([
      'x509', '-req', '-in', csr, '-CA', _p('ca.crt'), '-CAkey', _p('ca.key'),
      '-days', '20', '-extfile', _p('$i.ext'), '-set_serial', '${i + 1}',
      '-out', crt, //
    ]);
    final chain = File(_p('$i-chain.crt'))
      ..writeAsStringSync(File(crt).readAsStringSync() + (chainCa ?? caPem));
    return SecurityContext()
      ..useCertificateChain(chain.path)
      ..usePrivateKey(key);
  }
}

/// A minimal HTTPS server that records every request it receives.
class FakeBridge {
  FakeBridge._(this._server, this.requests);

  final HttpServer _server;
  final List<String> requests;

  int get port => _server.port;

  static Future<FakeBridge> start(
    SecurityContext context, {
    String? servedCa,
    void Function(HttpRequest request)? handler,
    int port = 0,
  }) async {
    final server = await HttpServer.bindSecure('127.0.0.1', port, context);
    final requests = <String>[];
    server.listen((request) async {
      requests.add('${request.method} ${request.uri.path}');
      if (request.uri.path == '/ca.crt' && servedCa != null) {
        request.response.write(servedCa);
      } else if (handler != null) {
        return handler(request);
      } else {
        request.response.statusCode = 404;
      }
      await request.response.close();
    }, onError: (Object _) {});
    return FakeBridge._(server, requests);
  }

  Future<void> close() => _server.close(force: true);
}
