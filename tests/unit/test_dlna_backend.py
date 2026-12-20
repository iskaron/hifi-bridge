"""UNIT/SIMULATED: the UPnP/DLNA backend building blocks against a loopback simulated renderer (dlna_sim.SimRenderer): untrusted XML and
URLs, SSDP parsing with a mocked socket (no real multicast), description, AVTransport observe/play/release and their safety rules.
Nothing here is evidence of any real renderer's behaviour."""
import socket

import pytest
from dlna_sim import SimRenderer

from btbridge.core.backend import BackendUnreachable, PlaybackBackend
from btbridge.dlna import netpolicy, ssdp
from btbridge.dlna.backend import DlnaBackend, didl
from btbridge.dlna.description import fetch_description, parse_description
from btbridge.dlna.netpolicy import DlnaError, check_device_url

OURS = "http://192.168.1.5:8090/s/TOKEN/abc.mp3"


@pytest.fixture(autouse=True)
def loopback(monkeypatch):
    monkeypatch.setattr(netpolicy, "ALLOW_LOOPBACK", True)      # the simulated renderer lives on 127.0.0.1


@pytest.fixture
def sim():
    s = SimRenderer()
    yield s
    s.close()


def backend(sim, **kw):
    return DlnaBackend(sim.udn, sim.location, timeout=2.0, **kw)


# ------------------------------------------------------------------ URL scope
@pytest.mark.parametrize("url", ["http://8.8.8.8/d.xml", "https://192.168.1.2/d.xml", "http://user:pw@192.168.1.2/d.xml", "http://renderer.local/d.xml",
                                 "file:///etc/passwd", "http://[2001:db8::1]/d.xml", "http://224.0.0.251/d.xml", "http://0.0.0.0/d.xml",
                                 "http://192.168.1.2:99999/d.xml", "http://192.168.1.2/a b", "http://[fe80::1%25eth0]/d.xml", "ftp://192.168.1.2/",
                                 "http://192.168.1.2/" + "a" * 600])
def test_device_urls_outside_local_http_scope_are_refused(url):
    with pytest.raises(DlnaError):
        check_device_url(url)


@pytest.mark.parametrize("url", ["http://192.168.1.2:49152/d.xml", "http://10.1.2.3/d.xml", "http://172.16.0.9/x", "http://169.254.3.4/x",
                                 "http://[fe80::1]/x", "http://[fd00::5]:80/x"])
def test_local_scope_urls_are_accepted(url):
    assert check_device_url(url) == url


def test_loopback_is_refused_in_production(monkeypatch):
    monkeypatch.setattr(netpolicy, "ALLOW_LOOPBACK", False)
    with pytest.raises(DlnaError):
        check_device_url("http://127.0.0.1:1234/d.xml")


def test_control_url_must_stay_on_the_description_host():
    with pytest.raises(DlnaError):
        check_device_url("http://192.168.1.9/ctl", same_host_as="http://192.168.1.2/d.xml")


# ------------------------------------------------------------------ description (untrusted XML)
def test_description_is_parsed_and_urlbase_ignored(sim):
    d = fetch_description(sim.location)
    assert d["id"] == sim.udn and d["name"] == "Sim Speaker" and d["model"] == "SimModel"
    assert d["control_url"] == f"http://127.0.0.1:{sim.port}/ctl"          # URLBase 203.0.113.9 in the document is never used


@pytest.mark.parametrize("mode", ["doctype", "huge", "crossctl", "foreign_ctl_host", "noavt", "norenderer", "redirect"])
def test_hostile_or_unusable_descriptions_are_refused(sim, mode):
    sim.desc_mode = mode
    with pytest.raises(DlnaError):
        fetch_description(sim.location)


def test_description_without_usable_udn_is_refused():
    xml = (b'<root xmlns="urn:schemas-upnp-org:device-1-0"><device><deviceType>urn:schemas-upnp-org:device:MediaRenderer:1</deviceType>'
           b'<UDN>not-a-uuid</UDN></device></root>')
    with pytest.raises(DlnaError):
        parse_description(xml, "http://192.168.1.2/d.xml")


def test_embedded_renderer_device_is_found():
    xml = (b'<root xmlns="urn:schemas-upnp-org:device-1-0"><device><deviceType>urn:schemas-upnp-org:device:Basic:1</deviceType><deviceList>'
           b'<device><deviceType>urn:schemas-upnp-org:device:MediaRenderer:2</deviceType><friendlyName>Bad\x01 Name</friendlyName><UDN>uuid:abc-1</UDN>'
           b'<serviceList><service><serviceType>urn:schemas-upnp-org:service:AVTransport:2</serviceType><controlURL>c/ctl</controlURL></service>'
           b'</serviceList></device></deviceList></device></root>')
    d = parse_description(xml.replace(b"\x01", b""), "http://192.168.1.2:8000/dev/d.xml")
    assert d["id"] == "uuid:abc-1" and d["control_url"] == "http://192.168.1.2:8000/dev/c/ctl" and d["name"] == "Bad Name"


# ------------------------------------------------------------------ SSDP (mock socket only)
def answer(loc, st="urn:schemas-upnp-org:device:MediaRenderer:1"):
    return f"HTTP/1.1 200 OK\r\nCACHE-CONTROL: max-age=60\r\nLOCATION: {loc}\r\nST: {st}\r\nUSN: uuid:x::{st}\r\n\r\n".encode()


def test_ssdp_answer_is_accepted_only_from_the_host_it_names():
    assert ssdp.parse_response(answer("http://192.168.1.7:80/d.xml"), "192.168.1.7") == "http://192.168.1.7:80/d.xml"
    assert ssdp.parse_response(answer("http://192.168.1.7:80/d.xml"), "192.168.1.99") is None        # redirected to someone else
    assert ssdp.parse_response(answer("http://8.8.8.8/d.xml"), "8.8.8.8") is None                    # not local
    assert ssdp.parse_response(answer("http://192.168.1.7/d.xml", st="urn:schemas-upnp-org:device:MediaServer:1"), "192.168.1.7") is None
    for junk in (b"", b"\xff\xfe", b"NOTIFY * HTTP/1.1\r\n\r\n", b"HTTP/1.1 200 OK\r\n\r\n", b"A" * 5000):
        assert ssdp.parse_response(junk, "192.168.1.7") is None


class MockSock:
    def __init__(self, answers, hang=False):
        self.answers, self.sent, self.hang, self.timeout = list(answers), [], hang, None

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def sendto(self, data, addr):
        self.sent.append((data, addr))

    def settimeout(self, t):
        self.timeout = t

    def recvfrom(self, n):
        if self.answers:
            return self.answers.pop(0)
        raise socket.timeout()


def test_search_is_bounded_and_deduplicated():
    ans = [(answer(f"http://192.168.1.{i % 5 + 10}/d.xml"), (f"192.168.1.{i % 5 + 10}", 1900)) for i in range(60)]
    m = MockSock(ans)
    found = ssdp.search(timeout=1.0, max_results=3, sock_factory=lambda: m)
    assert len(found) == 3 and len(set(found)) == 3
    assert len(m.sent) == 2 and all(a == ("239.255.255.250", 1900) for _, a in m.sent) and b"M-SEARCH" in m.sent[0][0]
    assert m.timeout is not None and m.timeout <= 1.0


def test_search_deadline_ends_the_wait():
    t = [0.0]

    class Slow(MockSock):
        def recvfrom(self, n):
            t[0] += 0.6
            return answer("http://192.168.1.5/d.xml"), ("192.168.1.5", 1900)
    found = ssdp.search(timeout=1.0, sock_factory=lambda: Slow([]), clock=lambda: t[0])
    assert found == ["http://192.168.1.5/d.xml"]


def test_search_without_network_is_an_error_not_a_crash():
    def broken():
        raise OSError("Network is unreachable")
    with pytest.raises(DlnaError):
        ssdp.search(sock_factory=broken)


@pytest.fixture
def free_port(monkeypatch):
    """The fixed reply port semantics on a free port of this test host (the real 1902 is pinned in test_netrender.py)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    monkeypatch.setattr(ssdp, "REPLY_PORT", port)
    return port


def test_search_socket_uses_the_fixed_reply_port_exclusively(free_port):
    """Regression 0.3.14-dev: answers to the M-SEARCH reach the device only on the firewall's fixed reply port, so the search must leave
    from it (an ephemeral port was dropped). A second bind fails instead of sharing the port; a failed bind leaks no socket."""
    import os
    first = ssdp.default_socket()
    try:
        assert first.getsockname()[1] == free_port
        assert first.getsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR) == 0
        fds = len(os.listdir("/proc/self/fd"))
        with pytest.raises(OSError):
            ssdp.default_socket()
        assert len(os.listdir("/proc/self/fd")) == fds
    finally:
        first.close()
    ssdp.default_socket().close()                               # free again after close: searches run one after the other


def test_busy_reply_port_is_a_clean_search_error(free_port):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as other:
        other.bind(("0.0.0.0", free_port))
        import errno
        with pytest.raises(OSError) as e:
            ssdp.default_socket()
        assert e.value.errno == errno.EADDRINUSE                 # the port is the reason, not a missing network
        with pytest.raises(DlnaError, match="search not possible"):
            ssdp.search(timeout=0.2)
    assert ssdp.search(timeout=0.2, sock_factory=lambda: MockSock([])) == []   # lock released after the error


def test_concurrent_search_fails_cleanly_and_errors_release_the_lock():
    import threading
    entered, go = threading.Event(), threading.Event()

    class Blocking(MockSock):
        def recvfrom(self, n):
            entered.set()
            go.wait(5)
            raise socket.timeout()
    t = threading.Thread(target=lambda: ssdp.search(timeout=1.0, sock_factory=lambda: Blocking([])))
    t.start()
    try:
        assert entered.wait(5)
        with pytest.raises(DlnaError, match="another search is running"):
            ssdp.search(timeout=0.2, sock_factory=lambda: MockSock([]))
    finally:
        go.set()
        t.join(5)
    def broken():
        raise OSError("Network is unreachable")
    with pytest.raises(DlnaError):
        ssdp.search(sock_factory=broken)
    assert ssdp.search(timeout=0.2, sock_factory=lambda: MockSock([])) == []   # neither the thread nor the error kept the lock


def test_search_accepts_answers_from_any_source_port():
    """The Yamaha RX-V575 answers from port 3911; the source port is not a criterion (LOCATION host = sender and local scope are)."""
    m = MockSock([(answer("http://192.168.0.103:8080/MediaRenderer/desc.xml"), ("192.168.0.103", 3911))])
    assert ssdp.search(timeout=0.5, sock_factory=lambda: m) == ["http://192.168.0.103:8080/MediaRenderer/desc.xml"]


def test_scan_skips_bad_devices_and_returns_stable_ids(sim):
    bad = SimRenderer(udn="uuid:bad-1"); bad.desc_mode = "doctype"
    try:
        out = ssdp.scan(search_fn=lambda t: [bad.location, sim.location, sim.location])
        assert out == [{"id": sim.udn, "name": "Sim Speaker", "model": "SimModel", "location": sim.location}]
    finally:
        bad.close()


def test_nothing_in_the_dlna_package_searches_on_import_or_construction(sim, monkeypatch):
    monkeypatch.setattr(ssdp, "default_socket", lambda: (_ for _ in ()).throw(AssertionError("SSDP socket opened")))
    backend(sim).observe(sim.udn)                              # a backend never searches


# ------------------------------------------------------------------ backend: observe
def test_backend_contract_surface(sim):
    b = backend(sim)
    assert isinstance(b, PlaybackBackend)
    assert (b.capabilities.power, b.capabilities.volume) == (False, False)


@pytest.mark.parametrize("state,mode", [("PLAYING", "play"), ("TRANSITIONING", "play"), ("PAUSED_PLAYBACK", "pause"), ("STOPPED", "stop"),
                                        ("NO_MEDIA_PRESENT", "stop")])
def test_observe_maps_transport_state_and_reports_the_uri(sim, state, mode):
    sim.uri, sim.state = "http://x/y.mp3", state
    o = backend(sim).observe(sim.udn)
    # UPnP keeps the URI after a stop: a stopped renderer reports nothing current (a stop is never resurrected)
    assert (o.mode, o.url, o.url_known, o.player_connected) == (mode, "http://x/y.mp3" if mode != "stop" else None, True, True)


def test_idle_renderer_reports_known_empty_uri(sim):
    o = backend(sim).observe(sim.udn)
    assert o.url is None and o.url_known and o.mode == "stop" and not o.playing_something


def test_renderer_that_reports_no_uri_is_unknown_when_playing_and_idle_when_stopped(sim):
    sim.report_uri = False
    sim.state = "PLAYING"
    o = backend(sim).observe(sim.udn)
    assert not o.url_known and o.mode == "play" and o.playing_something
    sim.state = "STOPPED"
    assert not backend(sim).observe(sim.udn).playing_something


def test_unknown_transport_state_is_treated_as_busy_with_unknown_uri(sim, monkeypatch):
    b = backend(sim)
    monkeypatch.setattr(b, "_soap", lambda a, args=None: {"CurrentTransportState": "WEIRD"})
    o = b.observe(sim.udn)
    assert o.playing_something and not o.url_known


def test_playing_with_empty_uri_is_unknown_not_idle(sim):
    sim.state, sim.uri = "PLAYING", ""
    o = backend(sim).observe(sim.udn)
    assert not o.url_known and o.playing_something


def test_uri_falls_back_to_track_uri_when_media_info_is_not_implemented(sim):
    sim.uri, sim.state = "http://x/y.mp3", "PLAYING"
    sim.faults["GetMediaInfo"] = "602"
    o = backend(sim).observe(sim.udn)
    assert o.url == "http://x/y.mp3" and o.url_known


def test_other_target_is_unknown_and_never_contacted(sim):
    b = backend(sim)
    o = b.observe("uuid:somebody-else")
    assert not o.player_known and sim.requests == []
    b.release("uuid:somebody-else", OURS)
    with pytest.raises(DlnaError):
        b.play("uuid:somebody-else", OURS)
    assert sim.requests == []


# ------------------------------------------------------------------ backend: failures
def test_unreachable_renderer_is_a_backend_outage():
    s = SimRenderer(); loc, udn = s.location, s.udn
    s.close()
    with pytest.raises(BackendUnreachable):
        DlnaBackend(udn, loc, timeout=0.5).observe(udn)


@pytest.mark.parametrize("mode", ["huge", "doctype", "garbage", "redirect"])
def test_hostile_soap_answers_are_an_outage_never_a_crash(sim, mode):
    b = backend(sim)
    b.observe(sim.udn)
    sim.soap_mode = mode
    with pytest.raises(BackendUnreachable):
        b.observe(sim.udn)


def test_soap_fault_on_play_is_reported_as_unreachable(sim):
    sim.faults["Play"] = "701"
    with pytest.raises(BackendUnreachable):
        backend(sim).play(sim.udn, OURS)


def test_a_different_device_at_the_stored_address_is_never_controlled(sim):
    b = backend(sim)
    b.observe(sim.udn)
    sim.udn = "uuid:another-device"                           # DHCP gave the address to someone else
    b._desc = None
    with pytest.raises(DlnaError):
        b.play(b.renderer_id, OURS)
    assert sim.writes() == []


def test_description_is_cached_between_calls(sim):
    b = backend(sim)
    b.observe(sim.udn); b.observe(sim.udn)
    # the description is a GET (not recorded as SOAP): identity is re-read after a failure, not on every poll
    assert b._desc is not None


# ------------------------------------------------------------------ backend: play / release
def test_play_sets_uri_with_didl_then_plays(sim):
    b = backend(sim)
    b.play(sim.udn, OURS, "Bluetooth")
    assert sim.writes() == ["SetAVTransportURI", "Play"] and sim.uri == OURS and sim.state == "PLAYING"
    assert "audio/mpeg" in sim.last_meta and "audioBroadcast" in sim.last_meta
    assert b.commands_sent[0][:2] == ("play", sim.udn)


def test_didl_escapes_title_and_url():
    x = didl("http://a/b?x=1&y=2", "<b>&")
    assert "&lt;b&gt;&amp;" in x and "x=1&amp;y=2" in x


def test_release_stops_only_when_exactly_our_url_is_current(sim):
    b = backend(sim)
    b.play(sim.udn, OURS)
    b.release(sim.udn, OURS)
    assert sim.state == "STOPPED" and sim.writes()[-1] == "Stop"


def test_release_never_touches_a_foreign_source(sim):
    b = backend(sim)
    sim.user_plays("http://radio.example/other.mp3")
    before = list(sim.writes())
    b.release(sim.udn, OURS)
    assert sim.state == "PLAYING" and sim.writes() == before


def test_release_never_stops_blindly_when_the_uri_is_unknown(sim):
    sim.report_uri = False
    sim.state = "PLAYING"
    backend(sim).release(sim.udn, OURS)
    assert sim.state == "PLAYING" and "Stop" not in sim.requests


def test_release_with_nothing_playing_sends_nothing(sim):
    b = backend(sim)
    b.play(sim.udn, OURS); sim.user_stops()
    n = len(sim.writes())
    b.release(sim.udn, OURS)
    assert len(sim.writes()) == n


def test_release_of_an_older_url_leaves_the_newer_one_playing(sim):
    b = backend(sim)
    b.play(sim.udn, OURS)
    b.play(sim.udn, OURS.replace("abc", "new"))
    b.release(sim.udn, OURS)
    assert sim.state == "PLAYING" and sim.uri.endswith("new.mp3")
