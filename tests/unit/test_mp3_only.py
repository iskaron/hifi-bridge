"""UNIT: the appliance profile ``--mp3-only`` (MP3 320 kbit/s is the one format). Lab and self-built installations keep all formats."""
import json
import os
import urllib.parse

import pytest
from test_service import P1, Lmses, fake_tree, wait
from test_webui import PW, Client

from btbridge import appliance
from btbridge.ota import backup
from btbridge.service import ApplianceService
from btbridge.stream import encoders
from btbridge.webui.server import WebUI
from btkit.sim_a2dp import SimulatedA2dpSource

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def stored(tmp_path, **values):
    os.makedirs(tmp_path / "data", exist_ok=True)
    (tmp_path / "data" / "settings.json").write_text(json.dumps({"schema_version": 1, **values}))


def make(tmp_path, mp3_only=True, **kw):
    sim = SimulatedA2dpSource()
    svc = ApplianceService(str(tmp_path / "data"), source=sim, stream_port=0, advertise_host="bridge", lms_factory=Lmses(),
                           monitor=fake_tree(tmp_path), echo=None, auth_iterations=1000, discover=lambda timeout: [],
                           mp3_only=mp3_only, **kw)
    return svc, sim


def media(svc):
    return {k: svc.store.get(k) for k in ("stream_format", "icy_metadata", "icy_mp3")}


@pytest.mark.parametrize("before,after", [
    ({"stream_format": "wav"}, {"stream_format": "mp3", "icy_metadata": False, "icy_mp3": False}),
    ({"stream_format": "flac"}, {"stream_format": "mp3", "icy_metadata": False, "icy_mp3": False}),
    ({"stream_format": "wav", "icy_metadata": True}, {"stream_format": "mp3", "icy_metadata": True, "icy_mp3": True}),
    ({"stream_format": "mp3", "icy_mp3": True}, {"stream_format": "mp3", "icy_metadata": False, "icy_mp3": True}),
    ({"stream_format": "mp3", "icy_mp3": False, "icy_metadata": True}, {"stream_format": "mp3", "icy_metadata": True, "icy_mp3": False}),
    ({"stream_format": "opus"}, {"stream_format": "mp3", "icy_metadata": False, "icy_mp3": False}),
])
def test_a_configured_device_moves_to_mp3_and_keeps_its_title_choice(tmp_path, before, after):
    stored(tmp_path, setup_complete=True, icy_mp3=False, **{k: v for k, v in before.items() if k != "icy_mp3"}) \
        if "icy_mp3" not in before else stored(tmp_path, setup_complete=True, **before)
    svc, _ = make(tmp_path)
    assert media(svc) == after and svc.runtime.stream.fmt == "mp3" and svc.runtime.stream.icy_mp3 == after["icy_mp3"]
    assert json.loads((tmp_path / "data" / "settings.json").read_text())["stream_format"] == "mp3"


def test_a_new_setup_starts_with_titles_and_an_opt_out_stays(tmp_path):
    svc, _ = make(tmp_path)
    assert media(svc) == {"stream_format": "mp3", "icy_metadata": False, "icy_mp3": True}
    svc.store.update({"setup_complete": True, "icy_mp3": False})
    svc, _ = make(tmp_path)
    assert media(svc)["icy_mp3"] is False


def test_nothing_can_set_another_format_not_even_an_old_backup(tmp_path):
    svc, _ = make(tmp_path)
    svc.store.update({"stream_format": "wav"})
    assert media(svc)["stream_format"] == "mp3" and svc.runtime.stream.fmt == "mp3"
    backup.apply(svc.store, {"settings": {"stream_format": "flac", "theme": "dark"}, "secrets": {}, "skipped": [], "had_secrets": False})
    assert media(svc)["stream_format"] == "mp3" and svc.store.get("theme") == "dark"


def test_without_the_profile_every_format_stays_available(tmp_path):
    stored(tmp_path, setup_complete=True, stream_format="wav")
    svc, _ = make(tmp_path, mp3_only=False)
    assert media(svc)["stream_format"] == "wav" and media(svc)["icy_mp3"] is False
    svc.store.update({"stream_format": "flac"})
    assert media(svc)["stream_format"] == "flac"


def test_a_missing_encoder_is_shown_before_anyone_plays_and_wav_is_never_used(tmp_path, monkeypatch):
    stored(tmp_path, setup_complete=True, lms_host="lms", target_player=P1)
    monkeypatch.setattr(encoders, "mp3_encoder_path", lambda: None)
    monkeypatch.setattr("btbridge.stream.server.mp3_encoder_path", lambda: None)
    svc, sim = make(tmp_path)
    svc.start()
    try:
        st = svc.status()
        assert "stream_encoder_unavailable" in st["degraded"] and st["headline"] == "stream_encoder_unavailable"
        sim.connect(); sim.play()
        assert wait(lambda: svc.status()["bridge"]["blocked_reason"] == "stream_encoder_unavailable")
        lms = next(iter(svc.lms_factory.by_url.values()))
        assert not [c for c in lms.commands if c[0] == "play"] and svc.store.get("stream_format") == "mp3"
    finally:
        svc.stop()


def test_the_appliance_pages_offer_mp3_only_and_saving_keeps_the_hidden_switch(tmp_path):
    stored(tmp_path, stream_format="wav", icy_metadata=True)
    svc, _ = make(tmp_path)
    svc.start()
    ui = WebUI(svc, "127.0.0.1", 0)
    port = ui.start()
    try:
        c = Client(port)
        code = open(svc.auth.code_file).read().strip()
        assert c.post("/setup", {"code": code, "password": PW, "confirm": PW}, csrf=False).status == 303
        svc.store.update({"setup_complete": True, "language": "en"})
        page = c.get("/settings/playback").body
        assert 'name="stream_format"' not in page and 'name="icy_metadata"' not in page and "FLAC" not in page and "WAV" not in page
        assert "Audio stream: MP3 320 kbit/s" in page and 'name="icy_mp3"' in page
        assert "MP3 320 kbit/s" in c.get("/settings").body
        c.post("/settings/playback", {"pause_strategy": "keepalive_silence", "stream_format": "wav"})     # forged field, ICY off
        assert media(svc) == {"stream_format": "mp3", "icy_metadata": True, "icy_mp3": False}
        assert svc.store.get("pause_strategy") == "keepalive_silence"
    finally:
        ui.stop(); svc.stop()


def test_the_image_unit_selects_the_profile():
    unit = open(os.path.join(ROOT, "packaging/systemd/hifi-bridge.service")).read()
    exec_start = next(x for x in unit.splitlines() if x.startswith("ExecStart="))
    args = appliance.parser().parse_args(exec_start.split("btbridge.appliance ")[1].split())
    assert args.mp3_only and args.own_bluetooth
    assert appliance.parser().parse_args(["--data", "x"]).mp3_only is False
