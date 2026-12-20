"""Defensive HTTP + XML for untrusted device data (docs/DLNA_BACKEND.md, "Untrusted input").

* Device URLs: ``http`` only, host is an IP literal in local scope (private, link-local, optionally loopback), no user info, no names
  (so nothing is resolved and a name can never point somewhere else later).
* No redirects, no proxy from the environment, bounded timeout and bounded body size.
* XML: documents with a DOCTYPE/ENTITY declaration are rejected before parsing (no entity expansion of any kind).
"""
from __future__ import annotations

import ipaddress
import re
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET  # nosec B405 - input is size bounded and DOCTYPE/ENTITY declarations are refused first
from urllib.parse import urlsplit

from ..core.backend import BackendUnreachable

ALLOW_LOOPBACK = False          # tests (and only tests) switch this on: a renderer on the bridge itself is never real
MAX_DESCRIPTION = 256 * 1024
MAX_SOAP = 64 * 1024
_DANGEROUS = re.compile(rb"<!\s*(DOCTYPE|ENTITY)", re.I)


class DlnaError(BackendUnreachable):
    """Anything that makes a device unusable: bad URL, bad XML, too large, redirect, refused. Is an outage for the core."""


_LOCAL_NETS = tuple(ipaddress.ip_network(n) for n in (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16", "fc00::/7", "fe80::/10"))


def host_in_scope(host: str) -> bool:
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    if ip.is_loopback:
        return ALLOW_LOOPBACK
    return any(ip in n for n in _LOCAL_NETS)          # explicit list: ``is_private`` also covers documentation and other special ranges


def check_device_url(url: str, same_host_as: str | None = None) -> str:
    """Return ``url`` if it is a plain http URL to a local-scope IP literal (and, if asked, to the same host as another URL)."""
    if not isinstance(url, str) or len(url) > 512 or not url.isascii() or not url.isprintable() or " " in url:
        raise DlnaError("invalid device URL")
    try:
        u = urlsplit(url)
        port = u.port
        host = u.hostname or ""
    except ValueError:
        raise DlnaError("invalid device URL") from None
    if u.scheme != "http" or u.username is not None or u.password is not None or "%" in host or not host_in_scope(host):
        raise DlnaError("device URL is not a local http address")
    if port is not None and not 0 < port < 65536:
        raise DlnaError("invalid device URL")
    if same_host_as is not None and ipaddress.ip_address(urlsplit(same_host_as).hostname) != ipaddress.ip_address(host):
        raise DlnaError("device URL points to another host")
    return url


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)


def http(url: str, *, data: bytes | None = None, headers: dict | None = None, timeout: float = 3.0, max_bytes: int = MAX_SOAP) -> tuple[int, bytes]:
    """One bounded request. Returns (status, body); 3xx is an error; 4xx/5xx bodies are returned (SOAP faults come as 500)."""
    check_device_url(url)
    req = urllib.request.Request(url, data, headers or {})
    try:
        with _OPENER.open(req, timeout=timeout) as r:                   # nosec B310 - http only, local IP literal, checked above
            status, body = r.status, r.read(max_bytes + 1)
    except urllib.error.HTTPError as e:
        if 300 <= e.code < 400:
            raise DlnaError(f"redirect refused ({e.code})") from None
        status, body = e.code, e.read(max_bytes + 1)
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise DlnaError(f"{type(e).__name__}: {str(e)[:100]}") from None
    if len(body) > max_bytes:
        raise DlnaError("response too large")
    return status, body


def parse_xml(body: bytes) -> ET.Element:
    if _DANGEROUS.search(body):
        raise DlnaError("XML with DOCTYPE/ENTITY refused")
    try:
        return ET.fromstring(body)                                       # nosec B314 - see the guard above
    except ET.ParseError:
        raise DlnaError("invalid XML") from None


def local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def child_text(el: ET.Element, name: str) -> str | None:
    for c in el:
        if local(c.tag) == name:
            return (c.text or "").strip()
    return None


def clean(s: str, n: int = 80) -> str:
    return " ".join("".join(ch for ch in s if ch.isprintable()).split())[:n]
