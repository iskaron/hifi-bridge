"""SIMULATED UPnP/DLNA MediaRenderer for the tests (loopback HTTP only; no real device, no LAN, no music).

It implements just enough of UPnP device description + AVTransport SOAP to exercise the bridge's backend, and - like a real renderer -
fetches the stream URL it was told to play (so the real stream server is exercised). The knobs model misbehaviour: a renderer that
does not report its URI, SOAP faults, redirects, oversized answers, DOCTYPE bombs, a changed UDN."""
import http.server
import re
import threading
import urllib.request

NS = "urn:schemas-upnp-org:service:AVTransport:1"


class SimRenderer:
    def __init__(self, udn="uuid:sim-renderer-0001", name="Sim Speaker", fetch_streams=False):
        self.udn, self.name, self.fetch_streams = udn, name, fetch_streams
        self.state, self.uri = "NO_MEDIA_PRESENT", ""
        self.report_uri = True            # False: Get*Info omit the URI fields entirely
        self.faults: dict[str, str] = {}  # action -> UPnP error code
        self.desc_mode = "ok"             # ok | doctype | huge | crossctl | noavt | norenderer | redirect | foreign_ctl_host
        self.soap_mode = "ok"             # ok | huge | doctype | garbage | redirect
        self.requests: list[str] = []     # every action received (reads and writes)
        self.fetched: list[dict] = []     # stream fetches the renderer made
        self.lock = threading.Lock()
        sim = self

        class H(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"

            def log_message(self, *a):
                pass

            def _send(self, code, body, ctype="text/xml", extra=None):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                for k, v in (extra or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path == "/desc.xml":
                    if sim.desc_mode == "redirect":
                        return self._send(302, b"", extra={"Location": "http://127.0.0.1:9/x"})
                    return self._send(200, sim.description(self.server.server_port))
                self._send(404, b"")

            def do_POST(self):
                n = min(int(self.headers.get("Content-Length", "0")), 1 << 20)
                body = self.rfile.read(n).decode("utf-8", "replace")
                m = re.search(r"<u:(\w+) xmlns:u=", body)
                act = m.group(1) if m else "?"
                if self.path != "/ctl":
                    return self._send(404, b"")
                code, out = sim.soap(act, body)
                if sim.soap_mode == "redirect":
                    return self._send(302, b"", extra={"Location": "http://127.0.0.1:9/x"})
                self._send(code, out)

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.httpd.server_port
        self.location = f"http://127.0.0.1:{self.port}/desc.xml"
        threading.Thread(target=self.httpd.serve_forever, daemon=True, name="sim-renderer").start()

    def close(self):
        self.httpd.shutdown(); self.httpd.server_close()

    # -- description ------------------------------------------------------------
    def description(self, port) -> bytes:
        ctl = {"crossctl": "http://10.9.9.9:80/ctl", "foreign_ctl_host": "http://8.8.8.8/ctl"}.get(self.desc_mode, "/ctl")
        dtype = "urn:schemas-upnp-org:device:MediaServer:1" if self.desc_mode == "norenderer" else "urn:schemas-upnp-org:device:MediaRenderer:1"
        svc = "" if self.desc_mode == "noavt" else (
            f"<serviceList><service><serviceType>{NS}</serviceType><controlURL>{ctl}</controlURL></service></serviceList>")
        pre = "<!DOCTYPE r [<!ENTITY a 'aaaa'>]>" if self.desc_mode == "doctype" else ""
        pad = "<!-- " + "x" * (300 * 1024) + " -->" if self.desc_mode == "huge" else ""
        return (f'<?xml version="1.0"?>{pre}<root xmlns="urn:schemas-upnp-org:device-1-0"><URLBase>http://203.0.113.9/</URLBase>{pad}'
                f'<device><deviceType>{dtype}</deviceType><friendlyName>{self.name}</friendlyName><modelName>SimModel</modelName>'
                f'<UDN>{self.udn}</UDN>{svc}</device></root>').encode()

    # -- SOAP --------------------------------------------------------------------
    def soap(self, act, body):
        with self.lock:
            self.requests.append(act)
            if self.soap_mode == "huge":
                return 200, b"<x>" + b"a" * (200 * 1024) + b"</x>"
            if self.soap_mode == "doctype":
                return 200, b'<!DOCTYPE s [<!ENTITY e "x">]><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/"/>'
            if self.soap_mode == "garbage":
                return 200, b"not xml at all"
            if act in self.faults:
                return 500, (f'<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/"><s:Body><s:Fault><detail>'
                             f'<UPnPError xmlns="urn:schemas-upnp-org:control-1-0"><errorCode>{self.faults[act]}</errorCode></UPnPError>'
                             f'</detail></s:Fault></s:Body></s:Envelope>').encode()
            fields: dict[str, str] = {}
            if act == "SetAVTransportURI":
                uri = re.search(r"<CurrentURI>(.*?)</CurrentURI>", body, re.S)
                self.uri = _unesc(uri.group(1)) if uri else ""
                self.last_meta = body
                self.state = "STOPPED"
            elif act == "Play":
                self.state = "PLAYING"
                if self.fetch_streams and self.uri:
                    threading.Thread(target=self._fetch, args=(self.uri,), daemon=True, name="sim-fetch").start()
            elif act == "Stop":
                self.state = "STOPPED"
            elif act == "GetTransportInfo":
                fields = {"CurrentTransportState": self.state, "CurrentTransportStatus": "OK", "CurrentSpeed": "1"}
            elif act == "GetMediaInfo":
                fields = {"NrTracks": "1", "CurrentURI": self.uri} if self.report_uri else {"NrTracks": "1"}
            elif act == "GetPositionInfo":
                fields = {"Track": "1", "TrackURI": self.uri} if self.report_uri else {"Track": "1"}
            inner = "".join(f"<{k}>{v}</{k}>" for k, v in fields.items())
            return 200, (f'<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/"><s:Body>'
                         f'<u:{act}Response xmlns:u="{NS}">{inner}</u:{act}Response></s:Body></s:Envelope>').encode()

    def _fetch(self, url):
        rec = {"url": url, "status": None, "ctype": None, "bytes": 0, "head": b""}
        try:
            with urllib.request.urlopen(url, timeout=5) as r:                         # noqa: S310 - loopback test stream
                rec["status"], rec["ctype"] = r.status, r.headers.get("Content-Type")
                data = r.read(2048)
                rec["bytes"], rec["head"] = len(data), data[:16]                    # what really arrived (the first bytes are checked)
        except Exception as e:                                                       # noqa: BLE001
            rec["error"] = f"{type(e).__name__}"
        self.fetched.append(rec)

    # -- what a user / other controller does ---------------------------------------
    def user_plays(self, uri="http://radio.example/other.mp3"):
        with self.lock:
            self.uri, self.state = uri, "PLAYING"

    def user_stops(self):
        with self.lock:
            self.state = "STOPPED"

    def reboot(self):
        with self.lock:
            self.uri, self.state = "", "NO_MEDIA_PRESENT"

    def writes(self):
        return [a for a in self.requests if a in ("SetAVTransportURI", "Play", "Stop", "Pause", "Next")]


def _unesc(s):
    return s.replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"').replace("&apos;", "'").replace("&amp;", "&")
