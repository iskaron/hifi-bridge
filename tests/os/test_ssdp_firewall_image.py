"""UNIT (fake root file system): the image's boot ruleset lets DLNA search answers in only on the search's fixed reply port, only from
local IPv4 networks, and with the SAME port and networks as the bridge code in that image (btbridge/dlna/__init__.py).

Regression for 0.3.14-dev: renderers answer the multicast M-SEARCH by unicast from their own port (the Yamaha RX-V575 from 3911), which
matches no conntrack entry; with no rule for it the search behind the device firewall found nothing. The real ruleset and the real code
are compared by tests/unit/test_network_os.py and tests/unit/test_netrender.py; this pins the check that runs on every BUILT image."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "os", "tools"))
import image_check  # noqa: E402

BASE = os.path.join(ROOT, "os", "br2-external", "board", "hifi-bridge", "overlay", "usr", "share", "hifi-bridge", "nftables-base.nft")
NETS = '("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16")'
RULE = "ip saddr { 10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16, 169.254.0.0/16 } udp dport 1902 accept"


def make_root(tmp_path, port="1902", nets=NETS):
    pkg = tmp_path / "usr/lib/hifi-bridge/btbridge/dlna"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text(f'"""doc"""\n\nSSDP_REPLY_PORT = {port}\nSSDP_REPLY_SOURCES = {nets}\n')
    return str(tmp_path)


def run(root, ruleset):
    report = image_check.Report()                     # the real one
    image_check.check_ssdp_reply_rule(report, root, ruleset)
    return {c["id"]: c for c in report.checks}["network.firewall-ssdp-reply-only"]


def base_with(rule):
    return open(BASE).read().replace(RULE, rule)


def test_the_committed_base_ruleset_passes_with_the_committed_code(tmp_path):
    root = str(tmp_path)
    pkg = tmp_path / "usr/lib/hifi-bridge/btbridge/dlna"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_bytes(open(os.path.join(ROOT, "bridge", "btbridge", "dlna", "__init__.py"), "rb").read())
    c = run(root, open(BASE).read())
    assert c["status"] == "PASS", c


def test_missing_rule_fails_like_0_3_14(tmp_path):
    c = run(make_root(tmp_path), base_with(""))
    assert c["status"] == "FAIL" and "1902" in c["detail"]


def test_a_rule_on_source_port_1900_does_not_count(tmp_path):
    c = run(make_root(tmp_path), base_with("udp sport 1900 accept"))
    assert c["status"] == "FAIL"


def test_unrestricted_or_global_sources_fail(tmp_path):
    assert run(make_root(tmp_path / "a"), base_with("udp dport 1902 accept"))["status"] == "FAIL"
    global_nets = '("0.0.0.0/0",)'
    rule = "ip saddr { 0.0.0.0/0 } udp dport 1902 accept"
    assert run(make_root(tmp_path / "b", nets=global_nets), base_with(rule))["status"] == "FAIL"


def test_code_and_boot_ruleset_must_use_the_same_port(tmp_path):
    c = run(make_root(tmp_path, port="1903"), open(BASE).read())
    assert c["status"] == "FAIL"


def test_a_second_rule_for_the_port_fails(tmp_path):
    c = run(make_root(tmp_path), base_with(RULE + "\n\t\tudp dport 1902 accept"))
    assert c["status"] == "FAIL"


def test_an_image_without_the_dlna_package_fails(tmp_path):
    c = run(str(tmp_path), open(BASE).read())
    assert c["status"] == "FAIL"
