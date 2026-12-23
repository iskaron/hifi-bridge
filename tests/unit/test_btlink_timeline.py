"""UNIT (real adapter, model, service and export; scripted BlueZ bus, hand-written collector files - SIMULATED): the bridge's own
bounded timeline, the reading of the collector's file, the verdict about who ended a link, and the privacy of the export."""
import json
import os

import pytest
from fakes_bluez import addr, dev_path
from test_device_switch import BlockingBus, make
from test_pairing_confirm import agent
from test_service import wait

from btbridge.adapters.bluez.bus import IF_DEVICE, IF_PLAYER, IF_TRANSPORT
from btbridge.diag import timeline as T

A = addr(1)


def entry(mono, kind, device=A, **kw):
    return dict(mono=mono, wall=1.8e9 + mono, kind=kind, device=device, **kw)


def kernel(mono, name, a=A, event="disconnected"):
    return dict(event=event, address=a, address_type="bredr", reason={"timeout": 1, "local_host": 2, "remote_host": 3, "unspecified": 0,
                                                                     "auth_failure": 4}.get(name, 77), reason_name=name, mono=mono,
                wall=1.8e9 + mono, seq=1, controller=0)


# ---------------------------------------------------------------------------------------------------- the ring
def test_the_ring_is_bounded_and_counts_drops():
    tl = T.BtTimeline(size=5)
    for i in range(12):
        tl.note("device", A, Connected=bool(i % 2))
    e = tl.entries()
    assert len(e) == 5 and tl.dropped == 7 and e[-1]["seq"] == 12 and {"mono", "wall", "kind", "device"} <= set(e[0])


def test_a_volume_slider_cannot_flood_the_ring():
    now = [10.0]
    tl = T.BtTimeline(mono=lambda: now[0])
    for i in range(100):
        tl.note("transport", A, volume=i)
        now[0] += 0.01
    assert len(tl.entries()) == 1
    now[0] += 2
    tl.note("transport", A, volume=1)
    tl.note("transport", A, state="active")             # a state change is never rate limited
    assert len(tl.entries()) == 3


def test_note_never_raises():
    def boom():
        raise RuntimeError("clock")
    T.BtTimeline(mono=boom).note("device", A)
    tl = T.BtTimeline()
    tl.note("device", A, odd=object())                    # fine in memory; export serialises with default=str


# ---------------------------------------------------------------------------------------------------- the file
def write(path, doc):
    path.write_text(json.dumps(doc))


def good(events=(), excerpts=()):
    return {"format": "hifi-btevents/1", "mgmt": "ok", "events": list(events), "excerpts": list(excerpts), "started_mono": 1.0}


def test_collector_states(tmp_path):
    p = tmp_path / "state.json"
    assert T.read_collector(str(p))["reason"].startswith("collector not running")
    p.write_text("{not json")
    assert T.read_collector(str(p))["reason"] == "state file not valid"
    write(p, {"format": "other/9", "events": []})
    assert T.read_collector(str(p))["reason"] == "state file has an unknown format"
    write(p, {"format": "hifi-btevents/1", "events": "x"})
    assert not T.read_collector(str(p))["available"]
    p.write_text(" " * (T.MAX_COLLECTOR_BYTES + 5))
    assert T.read_collector(str(p))["reason"] == "state file too large"
    write(p, good([kernel(5.0, "timeout"), "junk", {"mono": "x"}, 3]))
    r = T.read_collector(str(p))
    assert r["available"] and len(r["events"]) == 1
    p.write_text(json.dumps(good([kernel(float(i), "timeout") for i in range(200)], [{"a": i} for i in range(9)])))
    r = T.read_collector(str(p))
    assert len(r["events"]) == 64 and len(r["excerpts"]) == 4


def test_unreadable_file_is_reported(tmp_path):
    p = tmp_path / "state.json"
    write(p, good())
    p.chmod(0)
    if os.geteuid() != 0:
        assert T.read_collector(str(p))["reason"] == "state file not readable by the bridge"
    p.chmod(0o600)


# ---------------------------------------------------------------------------------------------------- the verdict
def test_timeout_is_a_lost_link_not_a_command():
    v = T.verdict(kernel(100.0, "timeout"), [entry(100.2, "device", Connected=False)])
    assert v["initiator"].startswith("nobody: the link was lost") and "supervision" in v["meaning"]
    assert any("Connected=false" in e for e in v["evidence"])


def test_remote_host():
    assert T.verdict(kernel(100.0, "remote_host"), [entry(100.1, "device", Connected=False)])["initiator"] == "the remote device"


def test_local_host_without_a_bridge_request_is_not_blamed_on_the_bridge():
    v = T.verdict(kernel(100.0, "local_host"), [entry(100.1, "device", Connected=False)])
    assert "NOT requested by the bridge" in v["initiator"]


def test_local_host_after_a_bridge_request_is_the_bridge():
    v = T.verdict(kernel(100.0, "local_host"), [entry(98.0, "bridge_disconnect", why="policy: device switched off"),
                                                entry(100.1, "device", Connected=False)])
    assert v["initiator"] == "the bridge (asked for it)" and any("policy: device switched off" in e for e in v["evidence"])


def test_a_bridge_request_for_ANOTHER_device_does_not_count():
    v = T.verdict(kernel(100.0, "local_host"), [entry(99.0, "bridge_disconnect", device=addr(2), why="x")])
    assert "NOT requested by the bridge" in v["initiator"]


def test_an_old_bridge_request_does_not_count():
    v = T.verdict(kernel(100.0, "local_host"), [entry(80.0, "bridge_disconnect", why="x")])
    assert "NOT requested by the bridge" in v["initiator"]


def test_unknown_reason_stays_unknown():
    v = T.verdict(kernel(100.0, "unknown(77)"), [])
    assert v["initiator"] == "unknown" and v["meaning"] == "" and "no matching bridge entry" in v["evidence"][0]


def test_reconnect_race_matches_the_nearest_entry_of_the_same_address():
    bridge = [entry(100.0, "device", Connected=False), entry(100.4, "device", Connected=True), entry(130.0, "device", Connected=False),
              entry(130.1, "device", device=addr(2), Connected=False)]
    first, second = T.verdict(kernel(100.05, "timeout"), bridge), T.verdict(kernel(130.05, "remote_host"), bridge)
    assert "-0.05" in first["evidence"][0] or "+0.05" in first["evidence"][0] or "-0.0" in first["evidence"][0]
    assert second["initiator"] == "the remote device" and "Connected=false" in second["evidence"][0]


def test_connect_failed_is_not_a_link_end():
    assert T.verdict(dict(kernel(5.0, "x", event="connect_failed"), reason_name=None), [])["initiator"] == "not a link end"


def test_export_without_collector_or_timeline(tmp_path):
    out = T.export(None, str(tmp_path / "none.json"))
    assert out["collector"]["available"] is False and out["link_ends"] == [] and out["bridge_timeline"] == []
    json.dumps(out)


def test_export_joins_everything(tmp_path):
    p = tmp_path / "state.json"
    write(p, good([kernel(100.0, "timeout"), dict(kernel(90.0, "x"), event="connected")], [{"around_mono": 100.0, "sources": {}}]))
    tl = T.BtTimeline()
    tl.note("device", A, Connected=False)
    out = T.export(tl, str(p))
    assert [l["event"] for l in out["link_ends"]] == ["disconnected"] and out["link_ends"][0]["initiator"].startswith("nobody")
    assert len(out["kernel_events"]) == 2 and out["journal_excerpts"] and "mono_now" in out["clock"]


# ---------------------------------------------------------------------------------------------------- real adapter and service
@pytest.fixture
def rig(tmp_path, monkeypatch):
    monkeypatch.setattr(T, "COLLECTOR_STATE", str(tmp_path / "state.json"))
    bus, logs = BlockingBus(), []
    svc, ad, pcm, lmses = make(tmp_path, bus, logs=logs)
    yield type("R", (), dict(bus=bus, svc=svc, ad=ad, tmp=tmp_path))
    svc.stop()


def kinds(rig, kind):
    return [e for e in rig.ad.timeline.entries() if e["kind"] == kind]


def test_the_phones_life_is_on_the_timeline_without_any_text(rig):
    bus = rig.bus
    bus.phone_connects(1)
    bus.changed(dev_path(1), IF_DEVICE, ServicesResolved=True)
    bus.added(dev_path(1) + "/fd0", IF_TRANSPORT, {"Device": dev_path(1), "State": "idle", "Codec": 0})
    bus.changed(dev_path(1) + "/fd0", IF_TRANSPORT, State="active")
    bus.changed(dev_path(1) + "/fd0", IF_TRANSPORT, Volume=100)
    bus.added(dev_path(1) + "/player0", IF_PLAYER, {"Device": dev_path(1), "Status": "playing"})
    bus.changed(dev_path(1) + "/player0", IF_PLAYER, Track={"Title": "Secret Song Title", "Artist": "Not Provided", "Album": ""})
    bus.changed(dev_path(1) + "/player0", IF_PLAYER, Track={"Title": "Not Provided", "Artist": "Not Provided", "Album": "Not Provided"})
    bus.disconnect(1)
    seq = [(e["kind"], {k: v for k, v in e.items() if k not in ("seq", "mono", "wall", "kind", "device")}) for e in rig.ad.timeline.entries()]
    names = [k for k, _ in seq]
    for k in ("device", "transport", "avrcp", "avrcp_track"):
        assert k in names
    assert [e for e in kinds(rig, "device") if e.get("Connected") is True] and [e for e in kinds(rig, "device") if e.get("Connected") is False]
    assert ("transport", {"state": "active"}) in seq and ("transport", {"volume": 100}) in seq
    tracks = [e for e in kinds(rig, "avrcp_track")]
    assert [(t["title"], t["artist"], t["album"], t["placeholders"]) for t in tracks] == [(True, False, False, 1), (False, False, False, 3)]
    assert "Secret Song Title" not in json.dumps(rig.ad.timeline.entries())
    assert all(e["mono"] > 0 and e["wall"] > 1e9 for e in rig.ad.timeline.entries())


def test_pairing_numbers_never_reach_the_timeline(rig):
    rig.svc.store.update({"pairing_mode": "confirm"})
    wait(lambda: rig.ad.pairing_mode == "confirm")
    rig.bus.add_device(2, paired=False, connected=True)
    try:
        agent(rig.bus, "RequestConfirmation", 2, 654321)
    except Exception:
        pass
    a = kinds(rig, "agent")
    assert a and all(set(e) <= {"seq", "mono", "wall", "kind", "device", "method", "decision"} for e in a)
    assert "654321" not in json.dumps(rig.ad.timeline.entries())


def test_a_refused_second_source_is_recorded_as_the_bridges_own_disconnect(rig):
    rig.bus.phone_connects(1)
    rig.bus.phone_connects(2)
    b = kinds(rig, "bridge_disconnect")
    assert len(b) == 1 and b[0]["device"] == addr(2) and "second source" in b[0]["why"]


def test_switching_a_connected_phone_off_is_recorded_as_a_policy_request(rig):
    rig.bus.phone_connects(1)
    rig.bus.props_of(1)["Connected"] = True
    rig.bus.refuse_block = True                           # BlueZ's Blocked is not possible: the bridge falls back to Disconnect
    rig.svc.set_device_enabled(addr(1), False)
    b = kinds(rig, "bridge_disconnect")
    assert b and b[-1]["why"] == "policy: device switched off"


def test_bluetoothd_vanishing_is_recorded(rig):
    from btbridge.adapters.bluez.bus import ServiceVanished
    rig.bus.phone_connects(1)
    rig.bus.emit(ServiceVanished())
    assert kinds(rig, "bluetoothd_vanished")


def test_the_bundle_shows_the_link_story_and_no_raw_address(rig):
    p = rig.tmp / "state.json"
    rig.bus.phone_connects(1)
    rig.bus.disconnect(1)
    t = rig.ad.timeline.entries()[-1]["mono"]
    write(p, good([kernel(t, "timeout")], [{"around_mono": t, "window_s": [-45, 8], "sources": {"kernel": {"error": "", "lines": [
        {"t": t, "line": f"kernel: Bluetooth: hci0: link to {A} lost"}]}}}]))
    b = rig.svc.diagnostics_bundle()
    link = b["bt_link"]
    assert link["link_ends"][0]["reason_name"] == "timeout" and link["link_ends"][0]["initiator"].startswith("nobody")
    assert link["bridge_timeline"] and "controller_clock_now" in link
    text = json.dumps(b)
    assert A not in text and A.lower() not in text and "AA:BB:CC:DD:EE" not in text.upper()      # pseudonymised everywhere
    assert "dev-" in json.dumps(link["link_ends"][0]["address"])


def test_the_bundle_still_works_without_a_collector(rig):
    b = rig.svc.diagnostics_bundle()
    assert b["bt_link"]["collector"]["available"] is False and "audio_levels" in b


def test_the_timeline_changes_nothing_about_policy_or_playback(rig):
    rig.bus.phone_connects(1)
    rig.bus.phone_plays(1)
    wait(lambda: rig.svc.status()["bridge"]["bluetooth_connection"] == "connected")
    before = list(rig.bus.calls)
    rig.svc.diagnostics_bundle()
    rig.svc.diagnostics_bundle()
    assert rig.bus.calls == before                        # reading the export sends nothing to BlueZ
