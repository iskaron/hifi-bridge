/// What a bridge's TLS connection is pinned to.
enum PinKind {
  /// The bridge's own local CA. Server certificates may be renewed or get new
  /// addresses without a new trust decision.
  ca,

  /// One server certificate (bridges with a custom certificate).
  leaf,

  /// Nothing pinned: the phone verifies a public certificate and the host name,
  /// for example behind a reverse proxy.
  system,
}

class TrustPin {
  const TrustPin({required this.kind, required this.sha256, this.caPem});
  const TrustPin.system() : kind = PinKind.system, sha256 = '', caPem = null;

  final PinKind kind;

  /// SHA-256 of the DER certificate, upper case, colon separated (the same
  /// form as on the bridge's "trust" page).
  final String sha256;

  /// The pinned CA certificate; only for [PinKind.ca].
  final String? caPem;

  bool sameAs(TrustPin other) => kind == other.kind && sha256 == other.sha256;

  Map<String, Object?> toJson() => {
    'kind': kind.name,
    'sha256': sha256,
    'caPem': caPem,
  };

  factory TrustPin.fromJson(Map<String, dynamic> j) => TrustPin(
    kind: PinKind.values.byName(j['kind'] as String),
    sha256: j['sha256'] as String,
    caPem: j['caPem'] as String?,
  );
}

class Bridge {
  const Bridge({
    required this.id,
    required this.name,
    required this.host,
    required this.port,
    required this.pin,
    this.bridgeId,
  });

  final String id;
  final String name;
  final String host;
  final int port;
  final TrustPin pin;

  /// The identity the bridge reports (`/api/v1/info`), once known. A different
  /// one behind the same address is refused.
  final String? bridgeId;

  Bridge copyWith({
    String? name,
    String? host,
    int? port,
    TrustPin? pin,
    String? bridgeId,
  }) => Bridge(
    id: id,
    name: name ?? this.name,
    host: host ?? this.host,
    port: port ?? this.port,
    pin: pin ?? this.pin,
    bridgeId: bridgeId ?? this.bridgeId,
  );

  Map<String, Object?> toJson() => {
    'id': id,
    'name': name,
    'host': host,
    'port': port,
    'pin': pin.toJson(),
    'bridgeId': bridgeId,
  };

  factory Bridge.fromJson(Map<String, dynamic> j) => Bridge(
    id: j['id'] as String,
    name: j['name'] as String,
    host: j['host'] as String,
    port: j['port'] as int,
    pin: TrustPin.fromJson(j['pin'] as Map<String, dynamic>),
    bridgeId: j['bridgeId'] as String?,
  );
}

/// A bridge address typed by the owner.
class Address {
  const Address(this.host, this.port);

  final String host;
  final int port;

  /// Accepts `host`, `host:port`, `[v6]:port`, a bare IPv6 address and
  /// `https://...`. Returns null for anything else, including `http://`.
  static Address? parse(String input, {int defaultPort = 443}) {
    var s = input.trim();
    if (s.isEmpty || s.contains(RegExp(r'\s'))) return null;
    if (!s.contains('://')) {
      final bareV6 = !s.startsWith('[') && ':'.allMatches(s).length > 1;
      s = 'https://${bareV6 ? '[$s]' : s}';
    }
    final u = Uri.tryParse(s);
    if (u == null ||
        u.scheme != 'https' ||
        u.host.isEmpty ||
        u.userInfo.isNotEmpty ||
        (u.path.isNotEmpty && u.path != '/') ||
        u.hasQuery ||
        u.hasFragment) {
      return null;
    }
    // Uri reports 443 both for "no port" and for ":443".
    final explicit = RegExp(r':\d+/?$').hasMatch(s);
    final port = explicit ? u.port : defaultPort;
    if (port < 1 || port > 65535) return null;
    return Address(u.host, port);
  }
}
