"""Runs the bridge's REAL renderer search (btbridge.dlna.ssdp.scan: M-SEARCH, answers, description fetch) inside the device container,
behind the generated ruleset (scripts/run_net.sh), against the fake renderer of fw_renderer.py, which answers from source port 3911
like the real Yamaha RX-V575. A unicast answer to a multicast search matches no conntrack entry, so it passes only through the explicit
rule for the search's fixed reply port. Usage: fw_ssdp.py <expected renderer address>"""
import sys

sys.path.insert(0, "/work/bridge")
from btbridge.dlna import ssdp  # noqa: E402

want = sys.argv[1]
port = getattr(ssdp, "REPLY_PORT", "an ephemeral port")
found = ssdp.scan(timeout=2.5)
hit = [f for f in found if f["location"].startswith(f"http://{want}:")]
ok = len(hit) == 1 and hit[0]["name"] == "Lab Renderer" and hit[0]["id"] == "uuid:lab-renderer-0001"
print(f"{'PASS' if ok else 'FAIL'} renderer search from local port {port} behind the firewall found "
      f"{[(f['name'], f['location']) for f in found]}")
sys.exit(0 if ok else 1)
