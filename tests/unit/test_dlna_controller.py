"""UNIT/SIMULATED: the real Controller (fake clock) driving the real DlnaBackend against the loopback simulated renderer. Ownership rules
of docs/PLAYBACK_BACKEND.md / docs/DLNA_BACKEND.md: exact-URL release, never a blind stop, override-off protection, deferred stale
releases, reconnect. Simulated renderer only; not evidence of any real device."""
import pytest
from dlna_sim import SimRenderer
from fakes import FakeStream

from btbridge.core.clock import FakeClock
from btbridge.core.controller import Config, Controller
from btbridge.dlna import netpolicy
from btbridge.dlna.backend import DLNA_SETTLE_S, DlnaBackend


@pytest.fixture(autouse=True)
def loopback(monkeypatch):
    monkeypatch.setattr(netpolicy, "ALLOW_LOOPBACK", True)


class Rig:
    def __init__(self, **cfg):
        self.sim = SimRenderer()
        self.clock, self.stream = FakeClock(), FakeStream()
        self.backend = DlnaBackend(self.sim.udn, self.sim.location, timeout=1.0)
        self.ctl = Controller(Config(target_player=self.sim.udn, settle_s=DLNA_SETTLE_S, **cfg), self.backend, self.stream, self.clock,
                              lambda sid: f"http://192.168.1.5:8090/s/TOKEN/{sid}.mp3")

    def run(self, seconds, step=0.5):
        t = 0.0
        while t < seconds:
            self.clock.advance(step); self.ctl.tick(); t += step

    def phone_plays(self):
        assert self.ctl.on_connected("phone")
        self.ctl.on_media(True)

    @property
    def url(self):
        return self.ctl.session.url if self.ctl.session else None

    def close(self):
        self.sim.close()


@pytest.fixture
def rig():
    r = Rig()
    yield r
    r.close()


@pytest.fixture
def rig_no_override():
    r = Rig(override_lms=False)
    yield r
    r.close()


def test_takeover_of_an_idle_renderer_plays_our_url(rig):
    rig.phone_plays(); rig.run(8)
    assert rig.url and rig.sim.uri == rig.url and rig.sim.state == "PLAYING"
    assert rig.sim.writes() == ["SetAVTransportURI", "Play"] and rig.ctl.ownership == "owned"


def test_disconnect_releases_only_our_item(rig):
    rig.phone_plays(); rig.run(8)
    rig.ctl.on_disconnected("phone"); rig.run(1)
    assert rig.sim.state == "STOPPED" and rig.sim.writes()[-1] == "Stop"


def test_foreign_takeover_loses_ownership_and_nothing_is_stopped(rig):
    rig.phone_plays(); rig.run(8)
    rig.sim.user_plays("http://radio.example/other.mp3"); rig.run(3)
    assert rig.ctl.ownership == "lost"
    rig.ctl.on_disconnected("phone"); rig.run(1)
    assert rig.sim.state == "PLAYING" and rig.sim.uri.startswith("http://radio.example") and "Stop" not in rig.sim.requests


def test_user_stop_is_not_resurrected(rig):
    rig.phone_plays(); rig.run(8)
    rig.sim.user_stops(); rig.run(5)
    n = len(rig.sim.writes())
    rig.run(5)
    assert rig.ctl.ownership == "lost" and len(rig.sim.writes()) == n


def test_override_off_never_interrupts_a_known_foreign_source(rig_no_override):
    r = rig_no_override
    r.sim.user_plays("http://radio.example/other.mp3")
    r.phone_plays(); r.run(5)
    assert r.sim.writes() == [] and r.ctl.blocked_reason == "override_disabled" and r.url is None


def test_override_off_never_interrupts_a_renderer_that_hides_its_uri(rig_no_override):
    r = rig_no_override
    r.sim.report_uri = False; r.sim.state = "PLAYING"
    r.phone_plays(); r.run(5)
    assert r.sim.writes() == [] and r.ctl.blocked_reason == "override_disabled" and r.sim.state == "PLAYING"


def test_override_off_still_plays_when_the_renderer_is_idle(rig_no_override):
    r = rig_no_override
    r.phone_plays(); r.run(8)
    assert r.url and r.sim.state == "PLAYING"


def test_no_uri_report_means_no_blind_stop_at_release(rig):
    rig.phone_plays(); rig.run(8)
    rig.sim.report_uri = False                                 # the renderer stops telling us what it plays
    rig.ctl.on_disconnected("phone"); rig.run(1)
    assert "Stop" not in rig.sim.requests and rig.sim.state == "PLAYING"


def test_own_ambiguous_restart_never_overrides_active_transport_with_override_off():
    """Outage while we own the session; the renderer returns PLAYING something with an unreported URI. Override is off: the bridge
    neither stops nor replaces it, and sends no write at all."""
    r = Rig(override_lms=False)
    try:
        r.phone_plays(); r.run(8)
        assert r.ctl.ownership == "owned"
        r.sim.httpd.shutdown(); r.sim.httpd.server_close()
        r.run(4)
        assert r.ctl.reachability == "unreachable"
        sim2 = SimRenderer(udn=r.sim.udn); sim2.report_uri = False; sim2.state = "PLAYING"
        r.backend.location = sim2.location; r.backend._desc = None
        r.run(8)
        assert sim2.writes() == [] and sim2.state == "PLAYING"
        r.ctl.on_disconnected("phone"); r.run(2)
        assert sim2.writes() == [] and "Stop" not in sim2.requests
        sim2.close()
    finally:
        pass


def test_deferred_stale_release_stops_it_after_reconnect_only_if_still_ours():
    """A release attempted during an outage is deferred; when the renderer is back and STILL plays exactly our URL it is stopped."""
    r = Rig()
    try:
        r.phone_plays(); r.run(8)
        url = r.url
        port = r.sim.port
        r.sim.fail_all = True
        r.sim.httpd.shutdown(); r.sim.httpd.server_close()
        r.ctl.on_disconnected("phone"); r.run(2)                 # release attempt fails -> deferred
        assert (r.sim.udn, url) in r.ctl.stale_urls
        # renderer returns (same address, state kept: still plays our URL)
        sim2 = SimRenderer(udn=r.sim.udn); sim2.uri, sim2.state = url, "PLAYING"
        r.backend.location = sim2.location; r.backend._desc = None
        r.run(3)
        assert sim2.state == "STOPPED" and r.ctl.stale_urls == []
        sim2.close()
    finally:
        pass


def test_deferred_stale_release_is_dropped_when_something_else_plays_after_reconnect():
    r = Rig()
    try:
        r.phone_plays(); r.run(8)
        url = r.url
        r.sim.httpd.shutdown(); r.sim.httpd.server_close()
        r.ctl.on_disconnected("phone"); r.run(2)
        assert (r.sim.udn, url) in r.ctl.stale_urls
        sim2 = SimRenderer(udn=r.sim.udn); sim2.user_plays("http://radio.example/other.mp3")
        r.backend.location = sim2.location; r.backend._desc = None
        r.run(4)
        assert sim2.state == "PLAYING" and sim2.writes() == [] and "Stop" not in sim2.requests
        sim2.close()
    finally:
        pass


def test_reconnect_after_outage_restarts_for_a_still_wanted_phone():
    """Existing reconnect rule (restart_after_outage): the renderer rebooted (idle), the phone still plays -> a fresh session."""
    r = Rig()
    try:
        r.phone_plays(); r.run(8)
        first = r.url
        r.sim.httpd.shutdown(); r.sim.httpd.server_close()
        r.run(3)
        assert r.ctl.reachability == "unreachable"
        sim2 = SimRenderer(udn=r.sim.udn)                       # came back empty
        r.backend.location = sim2.location; r.backend._desc = None
        r.run(6)
        assert r.url and r.url != first and sim2.uri == r.url and sim2.state == "PLAYING"
        sim2.close()
    finally:
        pass


def test_unreachable_renderer_blocks_start_and_retries_without_crashing():
    r = Rig()
    r.sim.close()
    try:
        r.phone_plays(); r.run(6)
        assert r.url is None and r.ctl.blocked_reason == "lyrion_unreachable" and r.ctl.reachability == "unreachable"
    finally:
        pass


def test_failed_play_is_cleaned_up_with_an_exact_release_attempt(rig):
    rig.sim.faults["Play"] = "701"
    rig.phone_plays(); rig.run(2)
    assert rig.url is None and rig.stream.open == set()
    rig.sim.faults.clear()
    rig.run(6)
    assert rig.url and rig.sim.state == "PLAYING"


def test_pause_drop_restart_releases_our_item_and_resume_plays_a_fresh_url(rig):
    rig.phone_plays(); rig.run(8)
    first = rig.url
    rig.ctl.on_media(False); rig.run(2)
    assert rig.sim.state == "STOPPED"
    rig.ctl.on_media(True); rig.run(3)
    assert rig.sim.state == "PLAYING" and rig.sim.uri != first


def test_slow_starting_renderer_that_reports_stopped_for_a_while_keeps_our_session(rig):
    rig.phone_plays(); rig.run(1)
    rig.sim.state = "STOPPED"                                   # buffering: still STOPPED a few seconds after Play
    rig.run(3)
    rig.sim.state = "PLAYING"; rig.run(5)
    assert rig.ctl.ownership == "owned" and rig.url == rig.sim.uri
