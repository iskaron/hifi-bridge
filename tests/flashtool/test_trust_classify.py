"""The device check must say whether it never reached the device or whether the device failed it; neither ever counts as verified."""
import errno
import http.client
import socket
import ssl
import urllib.error

import pytest

from btbridge import trustproof
from hififlash import trust


def url(reason):
    return urllib.error.URLError(reason)


def http_error(code):
    return urllib.error.HTTPError("http://d/trust/proof", code, "x", {}, None)


@pytest.mark.parametrize("error", [
    url(OSError(errno.EHOSTUNREACH, "No route to host")), url(OSError(errno.ENETUNREACH, "unreachable")),
    url(ConnectionRefusedError(errno.ECONNREFUSED, "refused")), url(socket.gaierror(-2, "Name or service not known")),
    url(TimeoutError("timed out")), TimeoutError(), ConnectionResetError(), http.client.RemoteDisconnected("closed"),
    OSError(errno.EHOSTUNREACH, "No route to host"), http.client.IncompleteRead(b""), http_error(503)])
def test_network_problems(error):
    assert trust.classify(error) == "network"


@pytest.mark.parametrize("error", [
    trustproof.TrustProofError("wrong key"), url(ssl.SSLCertVerificationError("self-signed")), ssl.SSLCertVerificationError("name"),
    url(ssl.SSLError("handshake failure")), ssl.SSLEOFError()])
def test_tls_and_trust_rejections(error):
    assert trust.classify(error) == "rejected"


@pytest.mark.parametrize("error", [http_error(404), http_error(500), ValueError("not JSON"), OSError(), url("no host given"),
                                   http.client.BadStatusLine("x"), RuntimeError()])
def test_everything_else_fails_closed(error):
    assert trust.classify(error) == "failed"
