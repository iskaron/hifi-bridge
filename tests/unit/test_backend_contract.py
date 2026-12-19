"""UNIT/SIMULATED contract tests of the playback backend boundary (core/backend.py, docs/PLAYBACK_BACKEND.md).

The same ownership scenarios run against two backends that share no code: the Lyrion test double (``fakes.FakeLms``) and an
independent renderer-style fake below (URI + transport state, no power, no volume, optionally no report of the current URI).
They prove that the controller only relies on the contract, and that its safety rules hold when a backend lacks features.
Nothing here is evidence of real Lyrion or DLNA behaviour (real Lyrion: tests/integration)."""
import ast
import pathlib
import subprocess
import sys

import pytest
from fakes import FakeLms, FakeStream

from btbridge.core.backend import BackendUnreachable, Capabilities, Observation, PlaybackBackend, capabilities_of
from btbridge.core.clock import FakeClock
from btbridge.core.controller import Config, Controller
from btbridge.lms.client import LmsClient, LmsUnreachable

T1, T2 = "target-one", "group:living-room"          # opaque targets; the second stands for a backend-managed group


class FakeRenderer:
    """A renderer-style backend written from scratch: SetURI+Play semantics, no power, no volume. ``reports_uri=False`` models a
    renderer that cannot say which URI is current; it then cannot honour a URL-addressed release, so ``release`` does nothing."""
    capabilities = Capabilities(power=False, volume=False)

    def __init__(self, reports_uri: bool = True):
        self.reports_uri, self.down, self.commands = reports_uri, False, []
        self.dev: dict[str, dict] = {}

    def _chk(self):
        if self.down:
            raise BackendUnreachable("renderer offline")

    def observe(self, target):
        self._chk()
        d = self.dev.get(target)
        if d is None:
            return Observation(player_known=False, player_connected=False)
        mode = {"PLAYING": "play", "PAUSED_PLAYBACK": "pause"}.get(d["state"], "stop")
        return Observation(player_connected=d["online"], mode=mode, url=d["uri"] if self.reports_uri else None,
                           url_known=self.reports_uri, power=True, volume=None)

    def play(self, target, url, title="Bluetooth"):
        self._chk(); self.commands.append(("play", target, url))
        self.dev[target].update(state="PLAYING", uri=url)

    def release(self, target, url):
        self._chk(); self.commands.append(("release", target, url))
        d = self.dev[target]
        if self.reports_uri and d["uri"] == url:
            d.update(state="STOPPED", uri=None)

    def power_on(self, target):
        raise AssertionError("power_on called on a backend without the power capability")

    def volume_delta(self, target, delta):
        raise AssertionError("volume_delta called on a backend without the volume capability")


class World:
    """Backend-neutral handle for what the 'user' does at the playback system, plus a view of what the bridge sent."""

    def __init__(self, backend, kind):
        self.b, self.kind = backend, kind

    def add(self, target):
        if self.kind == "lyrion":
            self.b.add(target)
        else:
            self.b.dev[target] = dict(state="STOPPED", uri=None, online=True)

    def foreign_plays(self, target, uri="http://radio/stream"):
        if self.kind == "lyrion":
            self.b.user_plays(target, uri)
        else:
            self.b.dev[target].update(state="PLAYING", uri=uri)

    def user_stops(self, target):
        if self.kind == "lyrion":
            self.b.user_stops(target)
        else:
            self.b.dev[target].update(state="STOPPED", uri=None)

    def restart(self):
        for t in (self.b.players if self.kind == "lyrion" else self.b.dev):
            self.user_stops(t)

    def current(self, target):
        return self.b.observe(target).url

    @property
    def commands(self):
        return self.b.commands

    def sent(self, kind):
        return [c for c in self.commands if c[0] == kind]


class Rig:
    def __init__(self, world, **cfg):
        self.w, self.clock, self.stream = world, FakeClock(), FakeStream()
        self.cfg = Config(target_player=T1, **cfg)
        self.ctl = Controller(self.cfg, world.b, self.stream, self.clock, lambda sid: f"http://bridge:8090/s/TOKEN/{sid}.wav")

    def run(self, seconds, step=0.25):
        for _ in range(int(seconds / step)):
            self.clock.advance(step); self.ctl.tick()

    def play_from_phone(self):
        assert self.ctl.on_connected("phone")
        self.ctl.on_media(True)


def make(kind):
    if kind == "lyrion":
        w = World(FakeLms(), "lyrion")
    elif kind == "renderer":
        w = World(FakeRenderer(), "renderer")
    else:
        w = World(FakeRenderer(reports_uri=False), "renderer")
    w.add(T1); w.add(T2)
    return w


BOTH = ["lyrion", "renderer"]                        # backends that report the current URI
ALL = BOTH + ["renderer-no-uri"]


@pytest.fixture(params=BOTH)
def rig(request):
    return Rig(make(request.param))


# ------------------------------------------------------------------ the contract itself
def test_every_backend_satisfies_the_protocol_and_defaults_describe_lyrion():
    assert isinstance(FakeRenderer(), PlaybackBackend) and isinstance(LmsClient("http://lms:9000"), PlaybackBackend)
    assert LmsClient.capabilities == Capabilities(power=True, volume=True)
    assert capabilities_of(FakeLms()) == Capabilities()                      # a backend that declares nothing behaves like Lyrion
    assert capabilities_of(FakeRenderer()) == Capabilities(power=False, volume=False)


def test_the_historic_lyrion_names_are_the_neutral_ones():
    import btbridge.lms.client as c
    assert c.LmsUnreachable is BackendUnreachable is LmsUnreachable and c.Observation is Observation


def test_the_core_does_not_import_the_lyrion_adapter():
    src = pathlib.Path(sys.modules[Controller.__module__].__file__).read_text()
    mods = [n.module or "" for n in ast.walk(ast.parse(src)) if isinstance(n, ast.ImportFrom)]
    assert not any("lms" in m.split(".") for m in mods)
    out = subprocess.run([sys.executable, "-I", "-c", "import sys; sys.path[:0]=sys.argv[1:]; import btbridge.core.controller; "
                          "sys.exit(any(m.startswith('btbridge.lms') for m in sys.modules))", *sys.path[:6]],
                         capture_output=True, text=True)
    assert out.returncode == 0, out.stderr


# ------------------------------------------------------------------ ownership guarantees, identical on every backend
def test_an_idle_target_is_taken_over_with_the_bridges_own_url(rig):
    rig.play_from_phone(); rig.run(1)
    assert rig.ctl.ownership == "owned" and [c[:2] for c in rig.w.sent("play")] == [("play", T1)]
    assert rig.w.current(T1) == rig.ctl.session.url


def test_a_foreign_source_is_never_interrupted_when_override_is_off():
    r = Rig(make("renderer"), override_lms=False)
    r.w.foreign_plays(T1); r.play_from_phone(); r.run(5)
    assert r.w.sent("play") == [] and r.ctl.blocked_reason == "override_disabled" and r.w.current(T1) == "http://radio/stream"


def test_a_foreign_source_is_overridden_only_after_the_notification_filter(rig):
    rig.w.foreign_plays(T1); rig.play_from_phone(); rig.run(1)
    assert rig.w.sent("play") == []                                           # a short notification must not cut music
    rig.run(2)
    assert rig.ctl.ownership == "owned" and len(rig.w.sent("play")) == 1


def test_a_source_switched_in_behind_our_back_loses_ownership_and_is_never_touched(rig):
    rig.play_from_phone(); rig.run(3)
    rig.w.foreign_plays(T1)
    rig.run(3)
    assert rig.ctl.ownership == "lost" and rig.w.current(T1) == "http://radio/stream"
    n = len(rig.w.commands)
    rig.ctl.on_media(False); rig.ctl.on_disconnected("phone"); rig.run(40)
    assert len(rig.w.commands) == n                                           # no release, no play, nothing for a lost session


def test_a_user_stop_is_not_resurrected(rig):
    rig.play_from_phone(); rig.run(3)
    rig.w.user_stops(T1); rig.run(5)
    assert rig.ctl.ownership == "lost" and len(rig.w.sent("play")) == 1


def test_changing_the_target_releases_exactly_our_url_at_the_old_target_and_starts_at_the_new_one(rig):
    rig.play_from_phone(); rig.run(3)
    url = rig.ctl.session.url
    rig.ctl.set_target(T2); rig.run(2)
    assert ("release", T1, url) in rig.w.commands and rig.w.current(T1) is None
    assert rig.w.sent("play")[-1][1] == T2 and rig.ctl.ownership == "owned"


def test_a_group_target_is_an_opaque_single_target(rig):
    rig.ctl.set_target(T2); rig.play_from_phone(); rig.run(2)
    assert {c[1] for c in rig.w.commands} == {T2}                              # the core addresses the group, never its members


def test_a_late_play_response_after_a_disconnect_removes_only_the_item_just_started(rig):
    real = rig.w.b.play

    def play_then_phone_leaves(target, url, title="x"):
        real(target, url, title)
        rig.ctl.on_disconnected("phone")                                       # the world changes while the start is in flight
    rig.w.b.play = play_then_phone_leaves
    rig.play_from_phone(); rig.run(2)
    assert rig.ctl.session is None and rig.w.sent("release") == [("release", T1, rig.w.sent("play")[0][2])]
    assert rig.w.current(T1) is None


def test_a_late_release_cannot_touch_a_foreign_source_that_started_meanwhile(rig):
    rig.play_from_phone(); rig.run(3)
    url = rig.ctl.session.url
    rig.w.foreign_plays(T1)
    rig.ctl.on_disconnected("phone"); rig.run(1)                              # our release is addressed by URL, the foreign item stays
    assert ("release", T1, url) in rig.w.commands and rig.w.current(T1) == "http://radio/stream" and len(rig.w.sent("play")) == 1


def test_pause_parks_and_resume_starts_a_fresh_session(rig):
    rig.play_from_phone(); rig.run(3)
    first = rig.ctl.session.sid
    rig.ctl.on_media(False); rig.run(1)
    assert rig.ctl.status()["stream_transport"] == "parked" and rig.w.current(T1) is None
    rig.ctl.on_media(True); rig.run(2)
    assert rig.ctl.ownership == "owned" and rig.ctl.session.sid != first and len(rig.w.sent("play")) == 2


def test_an_outage_defers_the_release_and_a_restarted_backend_gets_a_new_session(rig):
    rig.play_from_phone(); rig.run(3)
    rig.w.b.down = True; rig.run(3)
    assert rig.ctl.reachability == "unreachable" and rig.ctl.status()["lyrion_reachability"] == "unreachable"
    rig.w.b.down = False; rig.w.restart(); rig.run(4)
    assert rig.ctl.reachability == "reachable" and rig.ctl.ownership == "owned" and len(rig.w.sent("play")) == 2


def test_an_unconfigured_or_unreachable_backend_never_fails_the_phone_connection(rig):
    rig.w.b.down = True
    rig.play_from_phone(); rig.run(3)
    assert rig.ctl.device == "phone" and rig.ctl.blocked_reason == "lyrion_unreachable" and rig.w.commands == []


# ------------------------------------------------------------------ capabilities the backend does not have
def test_a_backend_without_power_or_volume_is_never_asked_for_them():
    r = Rig(make("renderer"))
    r.w.b.dev[T1]["state"] = "STOPPED"
    r.play_from_phone(); r.run(2)
    r.ctl.on_volume(30); r.ctl.on_volume(90); r.run(2)
    assert r.ctl.ownership == "owned" and {c[0] for c in r.w.commands} == {"play"}   # the fake raises if either were called


def test_lyrion_still_wakes_a_standby_target_and_follows_the_phone_volume():
    w = make("lyrion"); r = Rig(w)
    w.b.players[T1]["power"] = False
    r.play_from_phone(); r.run(2)
    assert w.sent("power_on") == [("power_on", T1)]
    r.ctl.on_volume(30); r.ctl.on_volume(60); r.run(1)
    assert w.sent("volume_delta")


# ------------------------------------------------------------------ a backend that cannot report the current URI
def test_without_a_reported_uri_a_playing_target_is_never_interrupted_when_override_is_off():
    r = Rig(make("renderer-no-uri"), override_lms=False)
    r.w.foreign_plays(T1); r.play_from_phone(); r.run(5)
    assert r.w.sent("play") == [] and r.ctl.blocked_reason == "override_disabled"


def test_without_a_reported_uri_our_session_stays_ours_while_it_plays_and_a_stop_is_not_resurrected():
    r = Rig(make("renderer-no-uri"))
    r.play_from_phone(); r.run(6)
    assert r.ctl.ownership == "owned" and len(r.w.sent("play")) == 1
    r.w.user_stops(T1); r.run(5)
    assert r.ctl.ownership == "lost" and len(r.w.sent("play")) == 1 and r.w.sent("release") == []


@pytest.mark.parametrize("kind", ALL)
def test_a_session_end_by_the_phone_sends_at_most_one_release_and_no_other_command(kind):
    r = Rig(make(kind)); r.play_from_phone(); r.run(3)
    r.ctl.on_disconnected("phone"); r.run(3)
    assert {c[0] for c in r.w.commands} == {"play", "release"} and len(r.w.sent("release")) == 1


# ------------------------------------------------------------------ inferred ownership is never clearance to replace playback (review seq1667)
def _diagnostic_then_something_else_plays(kind, override):
    """SYNTHETIC: the owner's test tone runs (a diagnostic session exists), then the target is switched to another source, then the
    phone starts playing."""
    r = Rig(make(kind), override_lms=override)
    ok, reason, sid = r.ctl.begin_diagnostic()
    assert ok and reason == "started" and len(r.w.sent("play")) == 1
    r.run(3)
    r.w.foreign_plays(T1)
    r.play_from_phone(); r.run(6)
    return r


def test_without_a_reported_uri_a_diagnostic_session_does_not_clear_a_replacement_of_active_playback_when_override_is_off():
    r = _diagnostic_then_something_else_plays("renderer-no-uri", override=False)
    assert len(r.w.sent("play")) == 1                                          # only the diagnostic tone: no new play for the phone
    assert r.ctl.blocked_reason == "override_disabled" and r.w.current(T1) is None   # (no URI is reported) and nothing was released
    assert r.w.b.dev[T1]["uri"] == "http://radio/stream" and r.w.sent("release") == []


def test_without_a_reported_uri_override_on_still_replaces_after_the_notification_filter():
    r = _diagnostic_then_something_else_plays("renderer-no-uri", override=True)
    assert len(r.w.sent("play")) == 2 and r.ctl.ownership == "owned"          # an intentional override is unchanged


def test_lyrion_url_known_behaviour_is_unchanged_for_the_same_diagnostic_scenario():
    r = _diagnostic_then_something_else_plays("lyrion", override=False)
    assert len(r.w.sent("play")) == 1 and r.ctl.blocked_reason == "override_disabled"      # foreign URL: busy, as before
    # the diagnostic tone itself (our own URL, known) is still replaced by the phone with override off
    r2 = Rig(make("lyrion"), override_lms=False)
    assert r2.ctl.begin_diagnostic()[0]; r2.run(3)
    r2.play_from_phone(); r2.run(3)
    assert len(r2.w.sent("play")) == 2 and r2.ctl.ownership == "owned" and r2.ctl.blocked_reason is None


def test_without_a_reported_uri_in_session_tracking_is_kept_and_no_stale_url_is_released():
    r = Rig(make("renderer-no-uri"), override_lms=False)
    r.play_from_phone(); r.run(6)
    assert r.ctl.ownership == "owned" and len(r.w.sent("play")) == 1           # a session that plays stays tracked as ours
    r.ctl.on_disconnected("phone"); r.run(3)
    assert len(r.w.sent("release")) == 1                                       # exactly our own URL, once


def test_without_a_reported_uri_a_normal_stop_is_not_resurrected_but_reconnect_recovery_may_restart():
    """Documented contract (docs/PLAYBACK_BACKEND.md): a plain stop is the user's choice; after an outage the bridge cannot know
    what happened, so the existing recovery rule restarts a stopped target for a still-wanted phone. Same as Lyrion."""
    for kind in ("renderer-no-uri", "lyrion"):
        r = Rig(make(kind)); r.play_from_phone(); r.run(6)
        r.w.user_stops(T1); r.run(6)
        assert r.ctl.ownership == "lost" and len(r.w.sent("play")) == 1, kind          # normal stop: not resurrected
        o = Rig(make(kind)); o.play_from_phone(); o.run(6)
        o.w.b.down = True; o.run(3)
        o.w.b.down = False; o.w.user_stops(T1); o.run(6)                                # outage, target found stopped
        assert o.ctl.ownership == "owned" and len(o.w.sent("play")) == 2, kind         # recovery restarts it


# ------------------------------------------------------------------ trace member rows follow a server swap (review seq1667)
def test_member_fetcher_resolves_the_current_backend_at_every_poll():
    from btbridge.app import member_fetcher

    class Grouped(FakeRenderer):
        def __init__(self, name):
            super().__init__(); self.name, self.asked = name, []

        def group_status(self, player):
            self.asked.append(player); return [{"name": self.name}]

    old, new = Grouped("old"), Grouped("new")
    r = Rig(World(old, "renderer")); r.w.add(T1); r.w.add(T2)
    fetch = member_fetcher(r.ctl)
    assert fetch() == [{"name": "old"}]
    r.ctl.change_server(new, T2)                                               # benign simulated swap, new target
    assert fetch() == [{"name": "new"}] and old.asked == [T1] and new.asked == [T2]


def test_member_fetcher_without_the_optional_method_or_target_yields_no_rows():
    from btbridge.app import member_fetcher
    r = Rig(make("renderer"))
    assert not hasattr(r.ctl.backend, "group_status") and member_fetcher(r.ctl)() == []
    r.ctl.cfg.target_player = ""
    r.ctl.backend.group_status = lambda p: [{"name": "x"}]
    assert member_fetcher(r.ctl)() == []
