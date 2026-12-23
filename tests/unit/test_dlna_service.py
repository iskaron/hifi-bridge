"""UNIT/SIMULATED: DLNA as an opt-in backend of the appliance service and WebUI. Real service + stream server + WebUI, SIMULATED phone,
loopback SIMULATED renderer (which really fetches the bridge's stream URL) and a FAKE Lyrion. No real device, no SSDP on any network
(the scanner is a mock). Default (Lyrion) behaviour is asserted to be untouched and quiet."""
import json
import os
import re
import threading
import time

import pytest
from dlna_sim import SimRenderer
from test_service import P1, Lmses, fake_tree, wait
from test_webui import PW, Client, setup_account

from btbridge.config.schema import SettingError, validate
from btbridge.core.backend import capabilities_of
from btbridge.dlna import netpolicy, ssdp
from btbridge.dlna.backend import DlnaBackend
from btbridge.service import ApplianceService, UnconfiguredLms
from btbridge.stream import encoders
from btbridge.webui.server import WebUI
from btkit.sim_a2dp import SimulatedA2dpSource

HAVE_LAME = encoders.mp3_encoder_path() is not None


@pytest.fixture(autouse=True)
def loopback(monkeypatch):
    monkeypatch.setattr(netpolicy, "ALLOW_LOOPBACK", True)
    monkeypatch.setattr(ssdp, "default_socket", lambda: (_ for _ in ()).throw(AssertionError("SSDP must not run")))


@pytest.fixture
def env(tmp_path):
    sim = SimRenderer(fetch_streams=HAVE_LAME)
    scans = []
    lmses, a2dp = Lmses(), SimulatedA2dpSource()

    def scanner():
        scans.append(1)
        return [{"id": sim.udn, "name": sim.name, "model": "SimModel", "location": sim.location}]
    svc = ApplianceService(str(tmp_path / "data"), source=a2dp, stream_port=0, advertise_host="127.0.0.1", lms_factory=lmses,
                           monitor=fake_tree(tmp_path), echo=None, auth_iterations=1000, discover=lambda timeout: [],
                           dlna_scanner=scanner)
    svc.start()
    w = WebUI(svc, "127.0.0.1", 0); port = w.start()
    yield type("E", (), dict(svc=svc, sim=sim, a2dp=a2dp, lmses=lmses, scans=scans, web=w, c=Client(port),
                             code=open(svc.auth.code_file).read().strip(), tmp=tmp_path))
    w.stop(); svc.stop(); sim.close()


def login(e):
    setup_account(e)
    e.svc.store.update({"setup_complete": True})


# ------------------------------------------------------------------ default stays Lyrion and quiet
def test_default_is_lyrion_with_no_dlna_activity(env):
    st = env.svc.status()
    assert env.svc.store.get("playback_backend") == "lyrion" and st["playback"]["backend"] == "lyrion"
    assert st["playback"]["capabilities"] == {"power": True, "volume": True}
    assert isinstance(env.svc.runtime.lms, UnconfiguredLms)
    env.a2dp.connect(); env.a2dp.play(); time.sleep(0.6)
    assert env.scans == [] and env.sim.requests == []
    assert env.svc.runtime.stream.fmt == env.svc.store.get("stream_format")


def test_lyrion_configuration_is_unchanged_and_ignores_dlna_settings(env):
    env.svc.store.update({"dlna_renderer_id": env.sim.udn, "dlna_location": env.sim.location, "dlna_renderer_label": "x"})   # stored, inactive
    env.svc.store.update({"lms_host": "10.0.0.5", "target_player": P1})
    lms = env.lmses("http://10.0.0.5:9000")
    env.a2dp.connect(); env.a2dp.play()
    assert wait(lambda: lms.commands and lms.commands[-1][0] == "play")
    assert env.sim.requests == [] and env.svc.status()["lyrion"]["target"] == P1


def test_existing_config_without_the_new_keys_loads_with_defaults(tmp_path):
    os.makedirs(tmp_path / "data")
    (tmp_path / "data" / "settings.json").write_text(json.dumps({"schema_version": 1, "lms_host": "10.0.0.5", "target_player": P1}))
    s = ApplianceService(str(tmp_path / "data"), source=SimulatedA2dpSource(), stream_port=0, advertise_host="bridge", lms_factory=Lmses(),
                         monitor=fake_tree(tmp_path), echo=None, auth_iterations=1000, discover=lambda timeout: [])
    assert s.store.get("playback_backend") == "lyrion" and s.configured() and not isinstance(s.runtime.lms, UnconfiguredLms)


# ------------------------------------------------------------------ settings validation
@pytest.mark.parametrize("key,val", [("playback_backend", "sonos"), ("dlna_renderer_id", "not-a-uuid"), ("dlna_renderer_id", "uuid:" + "a" * 200),
                                     ("dlna_location", "http://8.8.8.8/d.xml"), ("dlna_location", "https://192.168.1.2/d.xml"),
                                     ("dlna_location", "http://host.example/d.xml"), ("dlna_location", "http://u:p@192.168.1.2/d.xml")])
def test_dlna_settings_reject_bad_values(key, val):
    with pytest.raises(SettingError):
        validate({key: val})


def test_dlna_settings_accept_good_values():
    assert validate({"playback_backend": "dlna", "dlna_renderer_id": "uuid:abc-1", "dlna_location": "http://192.168.1.2:49152/d.xml"})


# ------------------------------------------------------------------ selection, status, persistence
def test_scan_then_select_persists_backend_and_stable_id(env):
    r = env.svc.dlna_scan()
    assert r["ok"] and env.scans == [1]
    assert env.svc.select_renderer(env.sim.udn)
    c = env.svc.store.all()
    assert (c["playback_backend"], c["dlna_renderer_id"], c["dlna_renderer_label"]) == ("dlna", env.sim.udn, "Sim Speaker")
    assert isinstance(env.svc.runtime.lms, DlnaBackend) and env.svc.runtime.controller.cfg.target_player == env.sim.udn
    assert env.svc.configured() and env.svc.runtime.controller.cfg.settle_s > 1.5
    pb = env.svc.status()["playback"]
    assert pb["backend"] == "dlna" and pb["target"] == env.sim.udn and pb["capabilities"] == {"power": False, "volume": False}
    assert env.svc.status()["lyrion"] == {"server": None, "target": None}
    assert capabilities_of(env.svc.runtime.lms).power is False


def test_select_only_accepts_ids_of_the_last_search(env):
    assert not env.svc.select_renderer(env.sim.udn)               # nothing searched yet: no client-supplied URL is ever trusted
    env.svc.dlna_scan()
    assert not env.svc.select_renderer("uuid:other")
    assert env.svc.store.get("playback_backend") == "lyrion"


def test_scan_is_serialised_and_rate_limited(env):
    assert env.svc.dlna_scan()["ok"]
    r = env.svc.dlna_scan()
    assert not r["ok"] and r["error"] == "too_soon" and env.scans == [1]


def test_scan_failure_is_reported_not_raised(env):
    from btbridge.dlna.netpolicy import DlnaError

    def bad():
        raise DlnaError("no network")
    env.svc.dlna_scanner = bad
    assert env.svc.dlna_scan() == {"ok": False, "error": "network", "renderers": []}


def test_selection_survives_a_restart(env, tmp_path):
    env.svc.dlna_scan(); env.svc.select_renderer(env.sim.udn)
    s2 = ApplianceService(str(tmp_path / "data"), source=SimulatedA2dpSource(), stream_port=0, advertise_host="127.0.0.1", lms_factory=Lmses(),
                          monitor=fake_tree(tmp_path), echo=None, auth_iterations=1000, discover=lambda timeout: [])
    assert isinstance(s2.runtime.lms, DlnaBackend) and s2.runtime.lms.renderer_id == env.sim.udn
    assert s2.runtime.controller.cfg.target_player == env.sim.udn and s2.runtime.stream.fmt == "mp3" and s2.store.get("stream_format") != "mp3"


def test_dlna_forces_mp3_while_active_and_restores_the_stored_format(env):
    env.svc.store.update({"stream_format": "flac"})
    env.svc.dlna_scan(); env.svc.select_renderer(env.sim.udn)
    assert env.svc.runtime.stream.fmt == "mp3"
    env.svc.store.update({"stream_format": "wav"})                # owner edits the Lyrion format while DLNA is active: still mp3 on the wire
    assert env.svc.runtime.stream.fmt == "mp3" and env.svc.store.get("stream_format") == "wav"
    env.svc.use_lyrion()
    assert env.svc.runtime.stream.fmt == "wav" and isinstance(env.svc.runtime.lms, UnconfiguredLms) and env.svc.runtime.controller.cfg.settle_s == 1.5


# ------------------------------------------------------------------ end to end: phone -> bridge stream -> renderer
@pytest.mark.skipif(not HAVE_LAME, reason="the lame MP3 encoder is not installed in this environment")
def test_phone_audio_reaches_the_renderer_which_fetches_the_live_mp3_stream(env):
    env.svc.dlna_scan(); env.svc.select_renderer(env.sim.udn)
    env.a2dp.connect(); env.a2dp.play()
    assert wait(lambda: env.sim.state == "PLAYING" and env.sim.fetched, 6)
    f = env.sim.fetched[0]
    assert f["status"] == 200 and f["ctype"] == "audio/mpeg" and f["url"].endswith(".mp3") and f["url"].startswith("http://127.0.0.1:")
    assert env.sim.uri == f["url"] and env.svc.status()["headline"] == "playing"
    head = f["head"]                                       # real bytes arrived and they are MP3: an ID3 tag or an MPEG audio frame sync
    assert f["bytes"] > 0 and len(head) >= 4 and f["bytes"] >= len(head)
    assert head[:3] == b"ID3" or (head[0] == 0xFF and head[1] & 0xE0 == 0xE0), head.hex()
    env.a2dp.disconnect()
    assert wait(lambda: env.sim.state == "STOPPED")
    assert env.sim.writes() == ["SetAVTransportURI", "Play", "Stop"]


def test_playing_without_encoder_is_visible_and_sends_nothing(env, monkeypatch):
    import btbridge.stream.server as srv
    monkeypatch.setattr(srv, "mp3_encoder_path", lambda: None)
    env.svc.dlna_scan(); env.svc.select_renderer(env.sim.udn)
    env.a2dp.connect(); env.a2dp.play(); time.sleep(0.8)
    assert env.sim.writes() == [] and "stream_encoder_unavailable" in env.svc.status()["degraded"]


def test_the_test_setup_has_the_encoder_where_it_is_required():
    """scripts/run_py314.sh sets HIFI_REQUIRE_LAME=1: there the playback tests below must run with the real lame encoder (as in the lab
    image and on the device), never fall back silently (until r8 the 3.14 image had no lame and four of them failed)."""
    if os.environ.get("HIFI_REQUIRE_LAME") == "1":
        assert HAVE_LAME, "lame missing in a test setup that requires it"


def test_switching_back_to_lyrion_releases_our_item_at_the_renderer_only(env):
    env.svc.dlna_scan(); env.svc.select_renderer(env.sim.udn)
    env.a2dp.connect(); env.a2dp.play()
    assert wait(lambda: env.sim.state == "PLAYING", 6) if HAVE_LAME else wait(lambda: "Play" in env.sim.requests, 6)
    env.svc.store.update({"lms_host": "10.0.0.5", "target_player": P1})            # inactive while DLNA is the backend
    assert env.lmses.by_url == {}
    env.svc.use_lyrion()
    lms = env.lmses("http://10.0.0.5:9000")
    assert wait(lambda: env.sim.state == "STOPPED" and lms.commands and lms.commands[-1][0] == "play")
    assert env.svc.status()["bridge"]["bluetooth_connection"] == "connected"          # the phone stayed connected


def test_switch_sends_nothing_to_the_old_renderer_after_the_release(env):
    """The tick (every second in production, hammered here) must never start a new session on the OLD target between the release and
    the swap of the backend, even while the old renderer's release is slow (a DLNA release can take up to three 3 s calls)."""
    env.svc.dlna_scan(); env.svc.select_renderer(env.sim.udn)
    env.a2dp.connect(); env.a2dp.play()
    assert wait(lambda: "Play" in env.sim.requests, 6)
    ctl, old = env.svc.runtime.controller, env.svc.runtime.lms
    assert isinstance(old, DlnaBackend)
    real, in_release = old.release, threading.Event()

    def slow_release(target, url):
        in_release.set()
        time.sleep(1.5)
        real(target, url)
    old.release = slow_release
    rt, real_set_lms = env.svc.runtime, env.svc.runtime.set_lms

    def slow_set_lms(*a, **k):                                # widens whatever lies between "released" and "swapped": the old order failed here
        time.sleep(0.8)
        real_set_lms(*a, **k)
    rt.set_lms = slow_set_lms
    stop = threading.Event()

    def hammer():
        while not stop.is_set():
            with ctl.lock:
                ctl.next_start_attempt = 0.0                  # the 2 s backoff has expired: nothing but the switch order protects us
            ctl.tick()
            time.sleep(0.02)
    t = threading.Thread(target=hammer, daemon=True)
    t.start()
    try:
        env.svc.use_lyrion()
        assert in_release.is_set()
        time.sleep(0.5)
    finally:
        stop.set(); t.join(5)
    assert env.sim.writes() == ["SetAVTransportURI", "Play", "Stop"], env.sim.writes()      # no second session on the old renderer
    assert isinstance(env.svc.runtime.lms, UnconfiguredLms)


def test_switching_never_stops_a_third_party_playing_on_the_renderer(env):
    env.svc.dlna_scan(); env.svc.select_renderer(env.sim.udn)
    env.a2dp.connect(); env.a2dp.play()
    assert wait(lambda: "Play" in env.sim.requests, 6)
    env.sim.user_plays("http://radio.example/other.mp3")
    n = env.sim.writes().count("Stop")
    env.svc.use_lyrion()
    time.sleep(0.5)
    assert env.sim.state == "PLAYING" and env.sim.uri.startswith("http://radio.example") and env.sim.writes().count("Stop") == n


def test_unreachable_renderer_is_reported_as_renderer_not_lyrion(env):
    env.svc.dlna_scan(); env.svc.select_renderer(env.sim.udn)
    env.sim.close()
    env.a2dp.connect(); env.a2dp.play()
    assert wait(lambda: "renderer_unreachable" in env.svc.status()["degraded"], 8)
    st = env.svc.status()
    assert "lyrion_unreachable" not in st["degraded"] and st["headline"] == "renderer_unreachable"
    env.sim = SimRenderer()                                         # (closed twice by the fixture is harmless)


# ------------------------------------------------------------------ WebUI + API
def test_webui_settings_page_scan_save_activate_and_back(env):
    """0.3.16-dev: searching and saving switch nothing; only the explicit "Use UPnP/DLNA" (/settings/target/activate) does."""
    login(env)
    page = env.c.get("/settings/dlna")
    assert page.status == 200 and "Search now" in page.body and env.scans == []                   # opening the page searches nothing
    assert "/settings/target" in env.c.get("/settings").body and "/settings/dlna" in env.c.get("/settings/target").body
    assert env.c.post("/settings/dlna/scan").status == 303 and env.scans == [1]
    assert env.sim.udn in env.c.get("/settings/dlna").body
    r = env.c.post("/settings/dlna/select", {"renderer_id": env.sim.udn})
    assert r.status == 303 and env.svc.store.get("playback_backend") == "lyrion"                  # saved, not switched
    assert env.svc.store.get("dlna_renderer_id") == env.sim.udn and "Sim Speaker" in env.c.get("/settings/dlna").body
    assert env.c.post("/settings/target/activate", {"backend": "dlna"}).status == 303
    assert env.svc.store.get("playback_backend") == "dlna" and "Sim Speaker" in env.c.get("/").body
    assert env.c.post("/settings/dlna/lyrion").status == 303 and env.svc.store.get("playback_backend") == "lyrion"


def test_webui_dlna_actions_need_csrf_a_login_and_same_origin(env):
    assert env.c.post("/settings/dlna/scan", csrf=False).status in (302, 303, 401, 403) and env.scans == []
    login(env)
    r = env.c.post("/settings/dlna/scan", headers={"Origin": "http://evil.example"})
    assert r.status == 403 and env.scans == []
    r = env.c.post("/settings/dlna/scan", csrf=False)
    assert r.status == 303 and r.getheader("Location") == "/login" and env.scans == []                # no CSRF token: not accepted


def test_webui_select_rejects_an_id_that_was_not_found(env):
    login(env)
    env.c.post("/settings/dlna/scan")
    r = env.c.post("/settings/dlna/select", {"renderer_id": "uuid:made-up"})
    assert r.status == 303 and "/settings/dlna" in r.getheader("Location") and env.svc.store.get("playback_backend") == "lyrion"


def test_webui_escapes_renderer_names(env):
    login(env)
    env.svc._scan_results = [{"id": "uuid:x-1", "name": "<script>alert(1)</script>", "model": "<b>", "location": "http://192.168.1.2/d.xml"}]
    body = env.c.get("/settings/dlna").body
    assert "<script>alert(1)</script>" not in body and "&lt;script&gt;" in body


def test_status_api_adds_playback_without_changing_existing_fields(env):
    from btbridge.webui import api_v1
    v = api_v1.status_view(env.svc)
    assert v["lyrion"] == {"server": None, "target": None, "target_label": None} and v["playback"]["backend"] == "lyrion"
    assert {"bridge_id", "name", "version", "headline", "degraded", "configured", "now_playing", "states"} <= set(v)


def test_status_api_hides_stored_lyrion_label_while_dlna_is_active_and_restores_it(env):
    from btbridge.webui import api_v1
    env.svc.store.update({"lms_host": "10.0.0.5", "target_player": P1, "target_label": "Living room"})
    v = api_v1.status_view(env.svc)
    assert v["lyrion"] == {"server": "10.0.0.5:9000", "target": P1, "target_label": "Living room"}
    assert v["playback"]["backend"] == "lyrion" and v["playback"]["target"] == P1 and v["playback"]["target_label"] == "Living room"
    env.svc.dlna_scan()
    assert env.svc.select_renderer(env.sim.udn)
    assert env.svc.store.get("target_label") == "Living room"                         # stored, inactive, untouched
    v = api_v1.status_view(env.svc)
    assert v["lyrion"] == {"server": None, "target": None, "target_label": None}
    assert v["playback"]["backend"] == "dlna" and v["playback"]["target"] == env.sim.udn and v["playback"]["target_label"] == "Sim Speaker"
    env.svc.use_lyrion()
    v = api_v1.status_view(env.svc)
    assert v["lyrion"] == {"server": "10.0.0.5:9000", "target": P1, "target_label": "Living room"}
    assert v["playback"]["backend"] == "lyrion" and v["playback"]["target"] == P1 and v["playback"]["target_label"] == "Living room"


def test_diagnostics_never_expose_the_stream_token_for_dlna(env):
    env.svc.dlna_scan(); env.svc.select_renderer(env.sim.udn)
    env.a2dp.connect(); env.a2dp.play()
    assert wait(lambda: "Play" in env.sim.requests, 6)
    tok = env.svc.store.secret("stream_token")
    dump = json.dumps(env.svc.status()) + "\n".join(m for _, m in env.svc.logs.recent(500))
    assert tok not in dump
