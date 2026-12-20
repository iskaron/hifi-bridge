"""UNIT: rendered configuration files (the same files are parsed by the REAL wpa_supplicant/hostapd/dnsmasq/nft/systemd-networkd in
tests/net). Here: content rules - hex SSIDs (no injection), security settings, no DNS/default route on the hotspot, firewall policy."""
from btbridge.net import netconfig as N
from btbridge.net import netrender as R

CFG = N.validate({"country": "DE", "wifi": {"ssid": 'Home "net"\nx', "psk": 'pa"ss word#1'},
                  "hotspot": {"ssid": "Hi-Fi Bridge 4F2A", "psk": "correct horse battery"}})


def test_wpa_supplicant_uses_hex_ssid_wpa2_wpa3_and_pmf():
    conf = R.wpa_supplicant(CFG["wifi"], "DE")
    assert "ssid=" + 'Home "net"\nx'.encode().hex() in conf and "\nx" not in conf.split("network={")[1].split("psk")[0]
    assert "psk=" + R.pmk('pa"ss word#1', 'Home "net"\nx') in conf and "sae_password=" + 'pa"ss word#1'.encode().hex() in conf
    assert 'pa"ss' not in conf and "word#1" not in conf                            # the password never appears as text
    assert "key_mgmt=WPA-PSK WPA-PSK-SHA256 SAE" in conf and "ieee80211w=1" in conf
    assert "country=DE" in conf and "update_config=0" in conf and "scan_ssid=0" in conf
    hidden = R.wpa_supplicant({**CFG["wifi"], "hidden": True}, "DE")
    assert "scan_ssid=1" in hidden
    raw = R.wpa_supplicant({**CFG["wifi"], "psk": "AB" * 32}, "DE")
    assert "psk=" + "ab" * 32 in raw and "SAE" not in raw                        # a raw PSK cannot do WPA3-SAE


def test_hostapd_is_wpa2_ccmp_with_isolation_and_country():
    conf = R.hostapd(CFG["hotspot"], "DE", "wlan0")
    for line in ("interface=wlan0", "driver=nl80211", "ssid2=" + "Hi-Fi Bridge 4F2A".encode().hex(), "country_code=DE", "ieee80211d=1",
                 "channel=6", "wpa=2", "wpa_key_mgmt=WPA-PSK", "rsn_pairwise=CCMP", "wpa_psk=" + R.pmk("correct horse battery", "Hi-Fi Bridge 4F2A"), "ap_isolate=1",
                 "ignore_broadcast_ssid=0"):
        assert line in conf.splitlines(), line
    assert "wpa=1" not in conf and "TKIP" not in conf and "wep" not in conf.lower() and "correct horse" not in conf


def test_pmk_matches_the_ieee_802_11i_test_vector():
    # IEEE 802.11i-2004 Annex H.4.1: passphrase "password", SSID "IEEE"
    assert R.pmk("password", "IEEE") == "f42c6fc52df0ebef9ebb4b90b38a5f902e83fe1b135a70e23aed762e9710a12e"


def test_dnsmasq_serves_dhcp_only_without_dns_or_router():
    conf = R.dnsmasq("wlan0").splitlines()
    assert "port=0" in conf and "interface=wlan0" in conf and "bind-interfaces" in conf and "listen-address=10.42.0.1" in conf
    assert "dhcp-option=option:router" in conf and "dhcp-option=option:dns-server" in conf          # empty: no default route, no DNS
    assert "dhcp-range=10.42.0.10,10.42.0.60,255.255.255.0,1h" in conf and "no-resolv" in conf
    assert not any(x.startswith(("address=", "server=", "dhcp-option=114", "dhcp-option=option:captive")) for x in conf)


def test_networkd_ethernet_dhcp_and_auto_ipv6():
    files = R.networkd_files(CFG, ["eth0", "end0"], "wlan0", "off")
    assert list(files) == ["10-hifi-ethernet.network"]
    eth = files["10-hifi-ethernet.network"]
    assert "Name=eth0 end0" in eth and "DHCP=ipv4" in eth and "IPv6AcceptRA=yes" in eth and "SendHostname=yes" in eth
    assert "[IPv6AcceptRA]" in eth and "LinkLocalAddressing=ipv6" in eth


def test_networkd_static_and_off():
    cfg = N.validate({"ethernet": {"ipv4": {"method": "static", "address": "192.168.1.20/24", "gateway": "192.168.1.1", "dns": ["192.168.1.1"]},
                                   "ipv6": {"method": "off"}},
                      "country": "DE", "wifi": {"ssid": "Home", "psk": "12345678",
                                                "ipv4": {"method": "dhcp"},
                                                "ipv6": {"method": "static", "address": "2001:db8::9/64", "gateway": "fe80::1", "dns": ["2001:db8::53"]}}})
    files = R.networkd_files(cfg, ["eth0"], "wlan0", "client")
    eth, wifi = files["10-hifi-ethernet.network"], files["11-hifi-wifi.network"]
    for line in ("DHCP=no", "LinkLocalAddressing=no", "IPv6AcceptRA=no", "Address=192.168.1.20/24", "Gateway=192.168.1.1", "DNS=192.168.1.1"):
        assert line in eth.splitlines(), line
    assert "[DHCPv4]" not in eth
    for line in ("Name=wlan0", "DHCP=ipv4", "IPv6AcceptRA=no", "Address=2001:db8::9/64", "Gateway=fe80::1", "DNS=2001:db8::53"):
        assert line in wifi.splitlines(), line
    no_gw = N.validate({"ethernet": {"ipv4": {"method": "static", "address": "192.168.1.20/24"}}})
    assert "Gateway=" not in R.networkd_files(no_gw, ["eth0"], None, "off")["10-hifi-ethernet.network"]


def test_networkd_hotspot_and_no_interfaces():
    files = R.networkd_files(CFG, [], "wlan0", "hotspot")
    assert list(files) == ["11-hifi-wifi.network"]
    ap = files["11-hifi-wifi.network"].splitlines()
    assert "Address=10.42.0.1/24" in ap and "DHCP=no" in ap and "IPv6AcceptRA=no" in ap and "RequiredForOnline=no" in ap
    assert R.networkd_files(CFG, [], None, "client") == {}
    assert R.networkd_files(N.defaults(), [], "wlan0", "client") == {}                 # client role without Wi-Fi config: nothing


def test_nftables_lan_policy():
    rs = R.nftables(80, 443, 8090)
    assert "policy drop;" in rs and "hook forward" in rs and "jump hotspot" not in rs and "chain hotspot" not in rs
    assert "tcp dport { 80, 443, 8090 } accept" in rs and "udp dport 5353 accept" in rs and "udp sport 67 udp dport 68 accept" in rs
    assert rs.index("delete table inet hifi") < rs.index("table inet hifi {")       # atomic replace in one transaction
    assert "nd-neighbor-solicit" in rs and "ct state established,related accept" in rs


def test_nftables_hotspot_clients_reach_only_dhcp_and_webui():
    rs = R.nftables(80, 443, 8090, hotspot_iface="wlan0")
    hot = rs.split("chain hotspot {")[1].split("\n\t}")[0]
    assert "udp dport 67 accept" in hot and "tcp dport { 80, 443 } accept" in hot and hot.strip().endswith("drop")
    assert "8090" not in hot
    assert rs.index('iifname "wlan0" jump hotspot') < rs.index("tcp dport { 80, 443, 8090 } accept")
    assert rs.index('iifname "wlan0" jump hotspot') < rs.index("udp sport 3483")


def test_nftables_dlna_search_answers_reach_only_the_fixed_reply_port_from_local_ipv4():
    """Regression 0.3.14-dev: a renderer answers the multicast M-SEARCH by unicast from its own port (the Yamaha RX-V575 from 3911, not
    1900), which matches no conntrack entry - the search found nothing behind the firewall. Exactly one rule: the search's fixed reply
    port, local IPv4 sources only, any source port; no IPv6 or global source, no port range; hotspot clients jump away before it."""
    import ipaddress

    from btbridge.dlna import SSDP_REPLY_PORT, SSDP_REPLY_SOURCES, netpolicy, ssdp
    assert ssdp.REPLY_PORT == SSDP_REPLY_PORT == 1902
    rule = f"ip saddr {{ {', '.join(SSDP_REPLY_SOURCES)} }} udp dport {SSDP_REPLY_PORT} accept"
    for hs in (None, "wlan0"):
        rs = R.nftables(80, 443, 8090, hotspot_iface=hs)
        assert [ln.strip() for ln in rs.splitlines() if str(SSDP_REPLY_PORT) in ln] == [rule]
        assert "sport 1900" not in rs and "dport 1900" not in rs
        if hs:
            assert rs.index('iifname "wlan0" jump hotspot') < rs.index(rule)
            assert str(SSDP_REPLY_PORT) not in rs.split("chain hotspot {")[1]
    # the same local networks the DLNA URL policy accepts (its IPv4 part), nothing global
    v4 = sorted(str(n) for n in netpolicy._LOCAL_NETS if n.version == 4)
    assert sorted(SSDP_REPLY_SOURCES) == v4
    assert all(ipaddress.ip_network(n).is_private for n in SSDP_REPLY_SOURCES)
    assert SSDP_REPLY_PORT not in (80, 443, 8090, 5353, 3483, 3484, 1900) and SSDP_REPLY_PORT < 32768   # not in the ephemeral range
