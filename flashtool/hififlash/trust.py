"""P7 on the owner's computer: authenticate the freshly booted device's CA with the trust key from the provisioning file, then prove that
the HTTPS endpoint really uses a certificate from that CA. Only after both checks is the fingerprint shown as "verified" and offered for
installation into the owner's trust stores (that last step is platform UI, not part of this package)."""
from __future__ import annotations

import errno
import http.client
import json
import secrets
import socket
import ssl
import urllib.error
import urllib.request

from btbridge import trustproof


def _require(base: str, schemes: tuple) -> str:
    if not isinstance(base, str) or not base.startswith(schemes):
        raise ValueError(f"the device address must start with {' or '.join(schemes)}")
    return base.rstrip("/")


# failures of the way to the device: nothing about its identity was checked. Everything else counts as "not verified".
_NETWORK_ERRNO = frozenset(getattr(errno, n) for n in (
    "EHOSTUNREACH", "ENETUNREACH", "EHOSTDOWN", "ENETDOWN", "ECONNREFUSED", "ECONNRESET", "ECONNABORTED", "ETIMEDOUT", "EPIPE",
    "EADDRNOTAVAIL", "WSAEHOSTUNREACH", "WSAENETUNREACH", "WSAEHOSTDOWN", "WSAENETDOWN", "WSAECONNREFUSED", "WSAECONNRESET",
    "WSAECONNABORTED", "WSAETIMEDOUT", "WSAEADDRNOTAVAIL") if hasattr(errno, n))
_NOT_READY_HTTP = (502, 503, 504)


def classify(error: BaseException) -> str:
    """"network": the device was not reached, try again. "rejected": the device or its certificate failed the check.
    "failed": anything else (an unexpected answer). Only "network" may be presented as harmless; none of them is ever "verified"."""
    if isinstance(error, urllib.error.HTTPError):                 # a subclass of URLError: the device did answer
        return "network" if error.code in _NOT_READY_HTTP else "failed"
    if isinstance(error, urllib.error.URLError):
        error = error.reason
    if isinstance(error, (trustproof.TrustProofError, ssl.SSLError, ssl.CertificateError)):
        return "rejected"
    if isinstance(error, (socket.gaierror, TimeoutError, ConnectionError, http.client.IncompleteRead)):
        return "network"
    if isinstance(error, OSError) and (error.errno in _NETWORK_ERRNO or getattr(error, "winerror", None) in _NETWORK_ERRNO):
        return "network"
    return "failed"


def fetch_verified_ca(http_base: str, key: bytes, opener=urllib.request.urlopen, timeout: float = 10) -> bytes:
    http_base = _require(http_base, ("http://", "https://"))
    nonce = secrets.token_hex(16)
    with opener(f"{http_base}/trust/proof?nonce={nonce}", timeout=timeout) as r:
        doc = json.loads(r.read(65536))
    return trustproof.verify(key, nonce, doc)


def check_https(https_base: str, ca_der: bytes, timeout: float = 10) -> int:
    """GET /healthz over HTTPS trusting ONLY the verified CA; the host name in ``https_base`` must be in the server certificate."""
    url = _require(https_base, ("https://",)) + "/healthz"
    ctx = ssl.create_default_context(cadata=ssl.DER_cert_to_PEM_cert(ca_der))
    ctx.check_hostname, ctx.verify_mode = True, ssl.CERT_REQUIRED
    with urllib.request.urlopen(url, context=ctx, timeout=timeout) as r:     # nosec B310 - scheme checked: https only
        return r.status
