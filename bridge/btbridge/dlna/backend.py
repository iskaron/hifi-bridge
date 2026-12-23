"""UPnP/DLNA MediaRenderer as a ``PlaybackBackend`` (docs/DLNA_BACKEND.md): standard AVTransport only.

* ``observe``  GetTransportInfo + GetMediaInfo (+ GetPositionInfo if the URI is missing) - read-only
* ``play``     SetAVTransportURI(our MP3 stream URL) + Play
* ``release``  Stop, but ONLY if the renderer reports exactly our URL as current and is not stopped. A renderer that does not report a
               URI (or reports another) is left alone: never a blind stop. There is no power and no volume (no capabilities).

The target is the renderer's UDN (stable across IP changes); the description URL is only where it was last seen. A different device
answering at that address is detected by UDN and never controlled.
"""
from __future__ import annotations

import threading
import time
from xml.sax.saxutils import escape

from ..core.backend import BackendUnreachable, Capabilities, Observation
from ..core.bounded import BoundedList
from .description import fetch_description
from .netpolicy import MAX_SOAP, DlnaError, child_text, http, local, parse_xml

DESC_RECHECK_S = 300.0
DLNA_SETTLE_S = 6.0         # a renderer may report STOPPED for a few seconds while it buffers our stream: no ownership verdict before this
ENC = 'xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" s:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"'
MODES = {"PLAYING": "play", "TRANSITIONING": "play", "PAUSED_PLAYBACK": "pause", "PAUSED_RECORDING": "pause",
         "STOPPED": "stop", "NO_MEDIA_PRESENT": "stop"}


class SoapFault(DlnaError):
    def __init__(self, code: str):
        super().__init__(f"UPnP error {code}")
        self.code = code


def didl(url: str, title: str) -> str:
    return ('<DIDL-Lite xmlns="urn:schemas-upnp-org:metadata-1-0/DIDL-Lite/" xmlns:dc="http://purl.org/dc/elements/1.1/" '
            'xmlns:upnp="urn:schemas-upnp-org:metadata-1-0/upnp/"><item id="0" parentID="-1" restricted="1">'
            f'<dc:title>{escape(title)}</dc:title><upnp:class>object.item.audioItem.audioBroadcast</upnp:class>'
            f'<res protocolInfo="http-get:*:audio/mpeg:*">{escape(url)}</res></item></DIDL-Lite>')


class DlnaBackend:
    capabilities = Capabilities(power=False, volume=False)

    def __init__(self, renderer_id: str, location: str, timeout: float = 3.0, fetch=fetch_description, clock=time.monotonic):
        self.renderer_id, self.location, self.timeout, self._fetch, self._clock = renderer_id, location, timeout, fetch, clock
        self._lock = threading.Lock()
        self._desc: dict | None = None
        self._desc_at = 0.0
        self.commands_sent: list[tuple] = BoundedList(1000)      # audit trail of state-changing commands
        self.command_times: list[tuple[float, float]] = BoundedList(1000)
        self.last_error = ""

    # -- device access ---------------------------------------------------------
    def _description(self) -> dict:
        with self._lock:
            now = self._clock()
            if self._desc is not None and now - self._desc_at < DESC_RECHECK_S:
                return self._desc
        try:
            d = self._fetch(self.location, self.timeout)
        except BackendUnreachable as e:
            self._desc = None
            self.last_error = str(e)
            raise
        if d["id"] != self.renderer_id:                          # another device now lives at this address: never control it
            self._desc = None
            self.last_error = "another device answers at the stored address"
            raise DlnaError(self.last_error)
        with self._lock:
            self._desc, self._desc_at = d, self._clock()
        return d

    def _soap(self, action: str, args: dict | None = None) -> dict:
        d = self._description()
        body = "".join(f"<{k}>{escape(str(v))}</{k}>" for k, v in {"InstanceID": 0, **(args or {})}.items())
        env = (f'<?xml version="1.0" encoding="utf-8"?><s:Envelope {ENC}><s:Body><u:{action} xmlns:u="{d["service_type"]}">{body}'
               f'</u:{action}></s:Body></s:Envelope>').encode()
        hdr = {"Content-Type": 'text/xml; charset="utf-8"', "SOAPACTION": f'"{d["service_type"]}#{action}"'}
        try:
            status, resp = http(d["control_url"], data=env, headers=hdr, timeout=self.timeout, max_bytes=MAX_SOAP)
        except BackendUnreachable:
            with self._lock:
                self._desc = None                                # re-read (and re-check identity) on the next call
            raise
        try:
            root = parse_xml(resp)
        except DlnaError:
            raise DlnaError(f"{action}: unusable answer (HTTP {status})") from None
        out: dict = {}
        for el in root.iter():
            n = local(el.tag)
            if n == "errorCode":
                raise SoapFault((el.text or "?").strip()[:8])
            if n.endswith("Response") and n.startswith(action):
                out = {local(c.tag): (c.text or "").strip() for c in el}
        if status != 200 and not out:
            raise DlnaError(f"{action}: HTTP {status}")
        return out

    def _audit(self, *what):
        self.commands_sent.append(what)

    # -- read-only -------------------------------------------------------------
    def info(self) -> dict:
        d = self._desc or {}
        return {"id": self.renderer_id, "name": d.get("name"), "last_error": self.last_error}

    def _uri(self) -> tuple[str | None, bool]:
        """(current URI or None, whether the renderer reported the field at all - an empty value is a report of "nothing loaded")."""
        reported = False
        for action, field in (("GetMediaInfo", "CurrentURI"), ("GetPositionInfo", "TrackURI")):
            try:
                r = self._soap(action)
            except SoapFault:
                continue
            v = r.get(field)
            if v is None or v.upper() == "NOT_IMPLEMENTED":
                continue
            reported = True
            if v:
                return v, True
        return None, reported

    def observe(self, target: str) -> Observation:
        if target != self.renderer_id:
            return Observation(player_known=False, player_connected=False)
        state = self._soap("GetTransportInfo").get("CurrentTransportState", "").upper()
        if state not in MODES:                                   # an unknown state may be playing: busy, URI unknown
            return Observation(mode="play", url_known=False)
        mode = MODES[state]
        if mode == "stop":
            # UPnP keeps the last URI after a stop, so a stopped renderer still "names" our URL. A stop is the user's (or the renderer's)
            # choice and must not be resurrected: report nothing current. Slow starters are covered by DLNA_SETTLE_S.
            return Observation(mode="stop", url=None, url_known=True)
        url, reported = self._uri()
        if mode in ("play", "pause") and url is None:            # something is loaded but we cannot tell what: unknown, not "none"
            return Observation(mode=mode, url_known=False)
        return Observation(mode=mode, url=url, url_known=reported, waiting=state == "TRANSITIONING")

    # -- state-changing (audited) -----------------------------------------------
    def _timed(self, fn, *a):
        t0 = time.time()
        try:
            return fn(*a)
        finally:
            self.command_times.append((t0, time.time()))

    def play(self, target: str, url: str, title: str = "Bluetooth") -> None:
        if target != self.renderer_id:
            raise DlnaError("not the configured renderer")
        self._audit("play", target, url)
        self._timed(self._soap, "SetAVTransportURI", {"CurrentURI": url, "CurrentURIMetaData": didl(url, title)})
        self._timed(self._soap, "Play", {"Speed": "1"})

    def release(self, target: str, url: str) -> None:
        """Stop only our own item: exactly our URL current and the transport not already stopped. Anything else = no-op."""
        if target != self.renderer_id:
            return
        obs = self.observe(target)
        if not (obs.url_known and obs.url == url and obs.mode in ("play", "pause")):
            return
        self._audit("release", target, url)
        self._timed(self._soap, "Stop")

    def power_on(self, target: str) -> None:             # never called (no capability)
        raise DlnaError("power is not supported")

    def volume_delta(self, target: str, delta: int) -> None:
        raise DlnaError("volume is not supported")
