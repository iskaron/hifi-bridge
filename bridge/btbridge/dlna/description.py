"""UPnP device description -> the facts we need: stable id (UDN), name, AVTransport control URL. Untrusted XML (netpolicy)."""
from __future__ import annotations

import re
from urllib.parse import urljoin

from .netpolicy import MAX_DESCRIPTION, DlnaError, check_device_url, child_text, clean, http, local, parse_xml

UDN_RE = re.compile(r"^uuid:[0-9A-Za-z._:\-]{1,100}$")
AVT_PREFIX = "urn:schemas-upnp-org:service:AVTransport:"
RENDERER_PREFIX = "urn:schemas-upnp-org:device:MediaRenderer:"


def valid_id(v: str) -> bool:
    return bool(UDN_RE.match(v or ""))


def _devices(el):
    yield el
    for dl in el:
        if local(dl.tag) == "deviceList":
            for d in dl:
                if local(d.tag) == "device":
                    yield from _devices(d)


def parse_description(body: bytes, location: str) -> dict:
    """Return {id, name, model, control_url, service_type}. ``URLBase`` is ignored (untrusted); the control URL is resolved against
    the location we fetched and must stay on that host."""
    root = parse_xml(body)
    top = next((c for c in root if local(c.tag) == "device"), None)
    if top is None:
        raise DlnaError("no device in description")
    for dev in _devices(top):
        dtype = child_text(dev, "deviceType") or ""
        if not dtype.startswith(RENDERER_PREFIX):
            continue
        udn = child_text(dev, "UDN") or ""
        if not valid_id(udn):
            raise DlnaError("renderer without a usable UDN")
        for sl in dev:
            if local(sl.tag) != "serviceList":
                continue
            for s in sl:
                stype = child_text(s, "serviceType") or ""
                ctl = child_text(s, "controlURL")
                if local(s.tag) == "service" and stype.startswith(AVT_PREFIX) and ctl:
                    control = check_device_url(urljoin(location, ctl), same_host_as=location)
                    return {"id": udn, "name": clean(child_text(dev, "friendlyName") or "") or udn, "model": clean(child_text(dev, "modelName") or ""),
                            "control_url": control, "service_type": clean(stype, 120)}
        raise DlnaError("renderer without AVTransport")
    raise DlnaError("not a MediaRenderer")


def fetch_description(location: str, timeout: float = 3.0) -> dict:
    check_device_url(location)
    status, body = http(location, timeout=timeout, max_bytes=MAX_DESCRIPTION)
    if status != 200:
        raise DlnaError(f"description HTTP {status}")
    d = parse_description(body, location)
    d["location"] = location
    return d
