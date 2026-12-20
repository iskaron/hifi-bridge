"""LAB ONLY: SIMULATED UPnP/DLNA renderers for the real appliance (``btkit.appliance_lab --sim-dlna``), so browser tests can search,
save and activate a renderer without a real device or SSDP. Each renderer is a tiny HTTP server on 127.0.0.1 (description + the few
AVTransport actions the bridge uses); "search" returns them directly instead of sending multicast. Loopback renderers are only accepted
because this lab switches ``netpolicy.ALLOW_LOOPBACK`` on - the product never does. Nothing here is part of the product package."""
from __future__ import annotations

import http.server
import re
import threading

NS = "urn:schemas-upnp-org:service:AVTransport:1"
RENDERERS = (("uuid:5f9ec1b3-0000-4000-8000-00a0de000575", "RX-V575 (SIMULATED)", "RX-V575"),
             ("uuid:0b0e5a1d-0000-4000-8000-000000000002", "Küche Lautsprecher (SIMULATED)", "SimSpeaker"))


class SimRenderer:
    def __init__(self, udn: str, name: str, model: str):
        self.udn, self.name, self.model, self.state, self.uri = udn, name, model, "NO_MEDIA_PRESENT", ""
        self.lock = threading.Lock()
        sim = self

        class H(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"

            def log_message(self, *a):
                pass

            def _send(self, code: int, body: bytes):
                self.send_response(code); self.send_header("Content-Type", 'text/xml; charset="utf-8"')
                self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

            def do_GET(self):
                self._send(200, sim.description()) if self.path == "/desc.xml" else self._send(404, b"")

            def do_POST(self):
                body = self.rfile.read(min(int(self.headers.get("Content-Length", "0")), 1 << 16)).decode("utf-8", "replace")
                m = re.search(r"<u:(\w+) xmlns:u=", body)
                self._send(200, sim.soap(m.group(1) if m else "?", body)) if self.path == "/ctl" else self._send(404, b"")

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.location = f"http://127.0.0.1:{self.httpd.server_port}/desc.xml"
        threading.Thread(target=self.httpd.serve_forever, daemon=True, name="sim-dlna").start()

    def description(self) -> bytes:
        return (f'<?xml version="1.0"?><root xmlns="urn:schemas-upnp-org:device-1-0"><device>'
                f'<deviceType>urn:schemas-upnp-org:device:MediaRenderer:1</deviceType><friendlyName>{self.name}</friendlyName>'
                f'<modelName>{self.model}</modelName><UDN>{self.udn}</UDN><serviceList><service><serviceType>{NS}</serviceType>'
                f'<controlURL>/ctl</controlURL></service></serviceList></device></root>').encode()

    def soap(self, act: str, body: str) -> bytes:
        with self.lock:
            fields: dict[str, str] = {}
            if act == "SetAVTransportURI":
                m = re.search(r"<CurrentURI>(.*?)</CurrentURI>", body, re.S)
                self.uri, self.state = (m.group(1) if m else ""), "STOPPED"
            elif act in ("Play", "Stop"):
                self.state = "PLAYING" if act == "Play" else "STOPPED"
            elif act == "GetTransportInfo":
                fields = {"CurrentTransportState": self.state, "CurrentTransportStatus": "OK", "CurrentSpeed": "1"}
            elif act == "GetMediaInfo":
                fields = {"NrTracks": "1", "CurrentURI": self.uri}
            elif act == "GetPositionInfo":
                fields = {"Track": "1", "TrackURI": self.uri}
            inner = "".join(f"<{k}>{v}</{k}>" for k, v in fields.items())
            return (f'<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/"><s:Body>'
                    f'<u:{act}Response xmlns:u="{NS}">{inner}</u:{act}Response></s:Body></s:Envelope>').encode()


def start() -> tuple[list[SimRenderer], object]:
    """Start the simulated renderers; returns them and the scanner the appliance uses instead of SSDP."""
    from btbridge.dlna import netpolicy
    netpolicy.ALLOW_LOOPBACK = True
    sims = [SimRenderer(*r) for r in RENDERERS]
    print("SIMULATED UPnP/DLNA renderers: " + ", ".join(f"{s.name} at {s.location}" for s in sims), flush=True)
    return sims, lambda: [{"id": s.udn, "name": s.name, "model": s.model, "location": s.location} for s in sims]
