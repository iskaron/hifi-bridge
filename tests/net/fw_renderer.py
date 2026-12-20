"""A fake UPnP/DLNA renderer on the LAN for the live firewall test (scripts/run_net.sh). Answers an SSDP M-SEARCH for a MediaRenderer the
way the real Yamaha RX-V575 does: by unicast to the sender's address and port, but from ANOTHER source port (3911, measured on the
owner's LAN), not from 1900 - so a firewall rule keyed on source port 1900 would not help. Serves its device description on TCP 8080.
Prints every search it answered. Usage: fw_renderer.py <own address>"""
import http.server
import socket
import struct
import sys
import threading

ME = sys.argv[1]
GROUP, PORT, ANSWER_SPORT, HTTP_PORT = "239.255.255.250", 1900, 3911, 8080
UDN, NAME = "uuid:lab-renderer-0001", "Lab Renderer"
DESC = (f'<?xml version="1.0"?><root xmlns="urn:schemas-upnp-org:device-1-0"><device>'
        f'<deviceType>urn:schemas-upnp-org:device:MediaRenderer:1</deviceType><friendlyName>{NAME}</friendlyName>'
        f'<modelName>LabModel</modelName><UDN>{UDN}</UDN><serviceList><service>'
        f'<serviceType>urn:schemas-upnp-org:service:AVTransport:1</serviceType><controlURL>/ctl</controlURL>'
        f'</service></serviceList></device></root>').encode()


class Desc(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        ok = self.path == "/desc.xml"
        self.send_response(200 if ok else 404)
        self.send_header("Content-Type", "text/xml")
        self.send_header("Content-Length", str(len(DESC) if ok else 0))
        self.end_headers()
        if ok:
            self.wfile.write(DESC)

    def log_message(self, *a):
        pass


threading.Thread(target=http.server.HTTPServer(("0.0.0.0", HTTP_PORT), Desc).serve_forever, daemon=True).start()

listen = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
listen.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
listen.bind(("0.0.0.0", PORT))
listen.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, struct.pack("4s4s", socket.inet_aton(GROUP), socket.inet_aton(ME)))
answer = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
answer.bind(("0.0.0.0", ANSWER_SPORT))
print("ready", flush=True)
while True:
    data, addr = listen.recvfrom(2048)
    text = data.decode("ascii", "replace")
    if not text.startswith("M-SEARCH") or "MediaRenderer" not in text and "ssdp:all" not in text:
        continue
    answer.sendto((f"HTTP/1.1 200 OK\r\nCACHE-CONTROL: max-age=1800\r\nEXT:\r\nLOCATION: http://{ME}:{HTTP_PORT}/desc.xml\r\n"
                   f"SERVER: Lab/1 UPnP/1.0 DMP/3.5\r\nST: urn:schemas-upnp-org:device:MediaRenderer:1\r\n"
                   f"USN: {UDN}::urn:schemas-upnp-org:device:MediaRenderer:1\r\n\r\n").encode(), addr)
    print(f"answered M-SEARCH from {addr[0]}:{addr[1]} (answer from port {ANSWER_SPORT})", flush=True)
