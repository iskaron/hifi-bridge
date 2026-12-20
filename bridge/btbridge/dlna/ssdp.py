"""Bounded, read-only SSDP search for MediaRenderers. Called ONLY from an explicit owner action (WebUI "search"); never at start-up,
never periodically. One M-SEARCH datagram (sent twice), listen for at most ``timeout`` seconds, at most ``max_results`` answers.
An answer is accepted only if its LOCATION points at the host that sent it (a device cannot send us to another host).

The search leaves from the fixed local port ``REPLY_PORT`` (exclusive bind, no SO_REUSEADDR): the device firewall accepts the unicast
answers on exactly that port from local IPv4 networks (a unicast answer to a multicast request has no conntrack entry; renderers answer
from any source port). One search at a time: a second concurrent search fails cleanly with ``DlnaError`` instead of sharing the port."""
from __future__ import annotations

import socket
import threading
import time

from . import SSDP_REPLY_PORT as REPLY_PORT
from .netpolicy import DlnaError, check_device_url

GROUP, PORT = "239.255.255.250", 1900
ST = "urn:schemas-upnp-org:device:MediaRenderer:1"
MAX_DATAGRAM = 2048
_lock = threading.Lock()


def _msearch(mx: int) -> bytes:
    return (f"M-SEARCH * HTTP/1.1\r\nHOST: {GROUP}:{PORT}\r\nMAN: \"ssdp:discover\"\r\nMX: {mx}\r\nST: {ST}\r\n"
            f"USER-AGENT: hifi-bridge/1 UPnP/1.1\r\n\r\n").encode()


def parse_response(data: bytes, source_ip: str) -> str | None:
    """LOCATION of a valid MediaRenderer answer from ``source_ip``, else None. Never raises on garbage."""
    try:
        text = data[:MAX_DATAGRAM].decode("ascii")
    except UnicodeDecodeError:
        return None
    lines = text.split("\r\n")
    if not lines[0].upper().startswith("HTTP/1.1 200"):
        return None
    h = {}
    for ln in lines[1:]:
        k, sep, v = ln.partition(":")
        if sep:
            h.setdefault(k.strip().lower(), v.strip())
    if not h.get("st", "").startswith("urn:schemas-upnp-org:device:MediaRenderer:"):
        return None
    loc = h.get("location", "")
    try:
        check_device_url(loc)
        from urllib.parse import urlsplit
        if urlsplit(loc).hostname != source_ip:
            return None
    except DlnaError:
        return None
    return loc


def default_socket() -> socket.socket:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
        s.bind(("0.0.0.0", REPLY_PORT))  # nosec B104 - answers arrive by unicast on the LAN interface; firewall: local IPv4 -> this port only
    except OSError:
        s.close()
        raise
    return s


def search(timeout: float = 2.5, max_results: int = 24, sock_factory=default_socket, clock=time.monotonic) -> list[str]:
    """LOCATION URLs (unique) of renderers that answered. Raises ``DlnaError`` if the network cannot be used at all."""
    timeout = max(0.2, min(float(timeout), 5.0))
    found: list[str] = []
    if not _lock.acquire(blocking=False):
        raise DlnaError("search not possible: another search is running")
    try:
        with sock_factory() as s:
            deadline = clock() + timeout
            for _ in range(2):
                s.sendto(_msearch(2), (GROUP, PORT))
            while len(found) < max_results:
                left = deadline - clock()
                if left <= 0:
                    break
                s.settimeout(left)
                try:
                    data, addr = s.recvfrom(MAX_DATAGRAM)
                except (TimeoutError, socket.timeout):
                    break
                loc = parse_response(data, addr[0])
                if loc and loc not in found:
                    found.append(loc)
    except OSError as e:
        raise DlnaError(f"search not possible: {type(e).__name__}") from None
    finally:
        _lock.release()
    return found


def scan(timeout: float = 2.5, fetch=None, search_fn=search, max_fetch: int = 16, per_fetch_timeout: float = 2.0) -> list[dict]:
    """Search + read each description. A device that answers badly is skipped, never fatal. Result: [{id, name, model, location}]
    (control URLs stay inside the backend), unique by id, sorted by name."""
    from .description import fetch_description
    fetch = fetch or fetch_description
    out: dict[str, dict] = {}
    for loc in search_fn(timeout)[:max_fetch]:
        try:
            d = fetch(loc, per_fetch_timeout)
        except DlnaError:
            continue
        out.setdefault(d["id"], {"id": d["id"], "name": d["name"], "model": d["model"], "location": loc})
    return sorted(out.values(), key=lambda x: x["name"].lower())
