"""UNIT (real adapter, service, runtime and WebUI; scripted BlueZ bus, FAKE LMS - SIMULATED): the owner switches a bonded phone off
and on again. ``BlockingBus`` models BlueZ 5.79 as read in its source: Device1.Blocked disconnects and persists, RemoveDevice does NOT
lift the block. Real bluetoothd/kernel behaviour is UNVERIFIED."""
import json
import time

import pytest
from fakes_bluez import ADAPTER, FakeBus, addr, dev_path, device_props
from test_pairing_confirm import Pcm
from test_service import P1, Lmses, fake_tree, wait

from btbridge.adapters.bluez.adapter import BluezAdapter
from btbridge.adapters.bluez.bus import IF_ADAPTER, IF_DEVICE, IF_PLAYER, IF_TRANSPORT, BusError, Rejected
from btbridge.service import ApplianceService


class BlockingBus(FakeBus):
    """Devices are BlueZ's persistent state (``objects``): they survive a new bridge process and a bluetoothd restart."""

    def __init__(self, bonded=(1, 2)):
        super().__init__({ADAPTER: {IF_ADAPTER: {}}, **{dev_path(n): {IF_DEVICE: dict(device_props(n), Blocked=False)} for n in bonded}})
        self.refuse_block = False
        self.order = []

    def props_of(self, n):
        return self.objects[dev_path(n)][IF_DEVICE]

    def set_property(self, path, interface, name, signature, value):
        if interface == IF_DEVICE and name == "Blocked":
            if self.refuse_block:
                raise BusError("Kernel lacks reject list support")
            self.order.append(("Blocked", path, value))
            dev = self.objects[path][IF_DEVICE]
            dev["Blocked"] = value
            changed = {"Blocked": value}
            if value and dev["Connected"]:
                dev["Connected"] = changed["Connected"] = False
            self.changed(path, IF_DEVICE, **changed)
        super().set_property(path, interface, name, signature, value)

    def call(self, path, interface, method, signature="", args=()):
        super().call(path, interface, method, signature, args)
        if method == "RemoveDevice":
            self.order.append(("RemoveDevice", args[0]))
            self.objects.pop(args[0], None)
            self.removed(args[0], IF_DEVICE)

    # BlueZ's side of a phone connecting and playing
    def phone_connects(self, n, force=False):
        if self.props_of(n)["Blocked"] and not force:
            return False                                       # the kernel rejects the connection
        self.props_of(n)["Connected"] = True
        self.connect(n)
        return True

    def phone_plays(self, n):
        self.added(dev_path(n) + "/fd0", IF_TRANSPORT, {"Device": dev_path(n), "State": "active"})
        self.added(dev_path(n) + "/player0", IF_PLAYER, {"Device": dev_path(n), "Status": "playing"})


def make(tmp_path, bus, lmses=None, logs=None, **kw):
    pcm = Pcm()
    ad = BluezAdapter(bus, pcm, log=(logs.append if logs is not None else lambda m: None))
    lmses = lmses or Lmses()
    svc = ApplianceService(str(tmp_path / "data"), source=ad, stream_port=0, advertise_host="bridge", lms_factory=lmses,
                           monitor=fake_tree(tmp_path), echo=None, auth_iterations=1000, discover=lambda timeout: [], **kw)
    if not svc.store.get("lms_host"):
        svc.store.update({"lms_host": "lms", "target_player": P1, "setup_complete": True})
    svc.start()
    return svc, ad, pcm, lmses


def lms_of(lmses):
    return next(iter(lmses.by_url.values()))


def releases(lms):
    return [c for c in lms.commands if c[0] == "release"]


@pytest.fixture
def rig(tmp_path):
    bus = BlockingBus()
    svc, ad, pcm, lmses = make(tmp_path, bus)
    yield type("R", (), dict(bus=bus, svc=svc, ad=ad, pcm=pcm, lmses=lmses, tmp=tmp_path))
    svc.stop()


def start_playing(r, n=1):
    assert r.bus.phone_connects(n)
    r.bus.phone_plays(n)
    assert wait(lambda: lms_of(r.lmses).players[P1]["mode"] == "play", t=8)
    return lms_of(r.lmses)


def device(svc, n):
    return next(d for d in svc.paired_devices() if d["address"] == addr(n))


def test_existing_and_new_bonds_are_on_by_default_and_nothing_is_blocked(rig):
    rig.bus.objects[dev_path(3)] = {IF_DEVICE: dict(device_props(3), Blocked=False)}
    rig.bus.added(dev_path(3), IF_DEVICE, rig.bus.props_of(3))
    assert [d["enabled"] for d in rig.svc.paired_devices()] == [True, True, True] and rig.bus.order == []


def test_switching_off_the_playing_phone_releases_only_our_stream_and_keeps_the_bond(rig):
    lms = start_playing(rig)
    url = lms.players[P1]["url"]
    assert rig.svc.set_device_enabled(addr(1), False) == "ok"
    assert rig.bus.props_of(1)["Blocked"] and not rig.bus.props_of(1)["Connected"] and rig.bus.props_of(1)["Paired"]
    assert wait(lambda: lms.players[P1]["mode"] == "stop") and releases(lms) == [("release", P1, url)]
    assert rig.ad.active_address is None and rig.ad.capture_status()["capturing_for"] is None
    assert device(rig.svc, 1)["enabled"] is False and not rig.bus.phone_connects(1) and device(rig.svc, 2)["enabled"]


def test_switching_off_another_phone_does_not_touch_the_active_one(rig):
    lms = start_playing(rig, 1)
    before = list(lms.commands)
    assert rig.svc.set_device_enabled(addr(2), False) == "ok"
    time.sleep(0.3)
    assert lms.commands == before and rig.ad.active_address == addr(1) and lms.players[P1]["mode"] == "play"
    assert rig.bus.props_of(2)["Blocked"] and not rig.bus.props_of(1)["Blocked"]


def test_radio_that_replaced_our_stream_is_not_stopped(rig):
    lms = start_playing(rig)
    url = lms.players[P1]["url"]
    lms.user_plays(P1)
    rig.svc.set_device_enabled(addr(1), False)
    time.sleep(0.3)
    assert lms.players[P1] == dict(lms.players[P1], mode="play", url="http://radio/stream")
    assert all(c[2] == url for c in releases(lms))             # URL-addressed: never "stop"


def test_the_bridge_refuses_it_even_when_bluez_will_not_block(rig):
    lms = start_playing(rig)
    rig.bus.refuse_block = True
    assert rig.svc.set_device_enabled(addr(1), False) == "pending"
    assert wait(lambda: lms.players[P1]["mode"] == "stop")
    assert (dev_path(1), IF_DEVICE, "Disconnect") in rig.bus.calls
    rig.bus.props_of(1)["Connected"] = False
    rig.bus.disconnect(1)
    n = len(rig.bus.calls)
    rig.bus.phone_connects(1)                                   # not blocked in BlueZ: the bridge still says no
    rig.bus.phone_plays(1)
    time.sleep(0.3)
    assert rig.ad.active_address is None and (dev_path(1), IF_DEVICE, "Disconnect") in rig.bus.calls[n:]
    assert rig.ad.capture_status()["capturing_for"] is None and lms.players[P1]["mode"] == "stop"
    rig.bus.refuse_block = False
    rig.svc.enforce_devices()                                   # the watch loop's retry
    assert rig.bus.props_of(1)["Blocked"]


def test_stale_connected_event_after_switching_off_is_refused(rig):
    rig.svc.set_device_enabled(addr(1), False)
    rig.bus.phone_connects(1, force=True)                       # an event that was already on its way
    rig.bus.phone_plays(1)
    assert rig.ad.active_address is None and rig.ad.capture_status()["capturing_for"] is None


def test_pairing_window_and_strict_mode_do_not_let_it_back_in(rig):
    rig.svc.set_device_enabled(addr(1), False)
    for mode in ("open", "confirm"):
        rig.svc.store.update({"pairing_mode": mode})
        assert rig.svc.open_pairing()
        for method in ("RequestAuthorization", "AuthorizeService", "RequestConfirmation"):
            with pytest.raises(Rejected):
                rig.bus.agent[2](method, dev_path(1), (dev_path(1), 1))
        assert rig.svc.pairing_request() is None and rig.bus.props_of(1)["Blocked"]


def test_on_again_lifts_the_block_connects_nothing_and_leaves_no_entry(rig):
    rig.svc.set_device_enabled(addr(1), False)
    calls = list(rig.bus.calls)
    assert rig.svc.set_device_enabled(addr(1), True) == "ok"
    assert not rig.bus.props_of(1)["Blocked"] and not rig.bus.props_of(1)["Connected"] and rig.bus.calls == calls
    assert rig.svc.store.get("device_policy") == {} and device(rig.svc, 1)["enabled"]
    start_playing(rig)


def test_an_unblock_bluez_refused_is_retried_and_then_forgotten(rig):
    rig.svc.set_device_enabled(addr(1), False)
    rig.bus.refuse_block = True
    assert rig.svc.set_device_enabled(addr(1), True) == "pending"
    assert rig.svc.store.get("device_policy") == {addr(1): "unblock"} and device(rig.svc, 1)["enabled"]
    rig.bus.refuse_block = False
    rig.svc.enforce_devices()
    assert not rig.bus.props_of(1)["Blocked"] and rig.svc.store.get("device_policy") == {}


@pytest.mark.parametrize("bluez_kept_the_block", [True, False])
def test_the_switch_survives_a_restart_of_the_bridge(tmp_path, bluez_kept_the_block):
    bus = BlockingBus()
    svc, _, _, lmses = make(tmp_path, bus)
    svc.set_device_enabled(addr(1), False)
    svc.stop()
    bus.props_of(1).update(Blocked=bluez_kept_the_block, Connected=not bluez_kept_the_block)
    bus.order.clear()
    svc, ad, _, _ = make(tmp_path, bus, lmses)
    try:
        assert bus.props_of(1)["Blocked"] and ad.active_address is None and not device(svc, 1)["enabled"]
        assert not releases(lms_of(lmses)) and not [c for c in lms_of(lmses).commands if c[0] == "play"]
    finally:
        svc.stop()


def test_late_adapter_and_bluetoothd_restart(tmp_path):
    bus = BlockingBus()
    objects = bus.objects
    svc, ad, _, lmses = make(tmp_path, bus)
    try:
        svc.set_device_enabled(addr(1), False)
        from btbridge.adapters.bluez.bus import ServiceAppeared, ServiceVanished
        bus.emit(ServiceVanished())
        objects[dev_path(1)][IF_DEVICE]["Blocked"] = False       # bluetoothd came back without it
        bus.emit(ServiceAppeared())
        assert objects[dev_path(1)][IF_DEVICE]["Blocked"]
        late = objects.pop(dev_path(1))                          # the device object shows up only later
        bus.removed(dev_path(1), IF_DEVICE)
        late[IF_DEVICE]["Blocked"] = False
        objects[dev_path(1)] = late
        bus.added(dev_path(1), IF_DEVICE, dict(late[IF_DEVICE]))
        assert late[IF_DEVICE]["Blocked"]
        objects[dev_path(1)][IF_DEVICE]["Blocked"] = False       # somebody else unblocks it: the switch wins
        bus.changed(dev_path(1), IF_DEVICE, Blocked=False)
        assert objects[dev_path(1)][IF_DEVICE]["Blocked"]
    finally:
        svc.stop()


def test_removing_a_switched_off_phone_unblocks_first_and_drops_name_and_switch(rig):
    rig.svc.set_device_label(addr(1), "Olli")
    rig.svc.set_device_enabled(addr(1), False)
    rig.bus.order.clear()
    assert rig.svc.remove_device(addr(1))
    assert rig.bus.order == [("Blocked", dev_path(1), False), ("RemoveDevice", dev_path(1))]     # never blocked again on the way
    assert rig.svc.store.get("device_policy") == {} and rig.svc.store.get("device_labels") == {}


def test_a_removal_that_cannot_unblock_keeps_the_bond_the_name_and_the_switch(rig):
    rig.svc.set_device_label(addr(1), "Olli")
    rig.svc.set_device_enabled(addr(1), False)
    rig.bus.refuse_block = True
    assert rig.svc.remove_device(addr(1)) is False
    assert dev_path(1) in rig.bus.objects and rig.svc.store.get("device_policy") == {addr(1): "off"}
    assert rig.svc.store.get("device_labels") == {addr(1): "Olli"} and addr(1) not in rig.ad._removing


def test_factory_reset_bond_removal_unblocks(rig):
    rig.svc.set_device_enabled(addr(1), False)
    rig.bus.order.clear()
    rig.ad.locked = True                                         # as during a pending bond removal
    assert rig.ad.remove_all_bonds() == 2
    assert rig.bus.order.index(("Blocked", dev_path(1), False)) < rig.bus.order.index(("RemoveDevice", dev_path(1)))
    assert not [d for d in rig.bus.objects if d != ADAPTER]


def test_a_block_without_a_switch_can_still_be_lifted(rig):
    """E.g. an older backup was restored, or the settings were lost: BlueZ keeps the block; the owner is not locked out."""
    rig.bus.props_of(1)["Blocked"] = True
    rig.bus.changed(dev_path(1), IF_DEVICE, Blocked=True)
    assert rig.svc.store.get("device_policy") == {} and device(rig.svc, 1)["blocked"]
    from types import SimpleNamespace

    from btbridge.webui import views
    from btbridge.webui.i18n import Translator
    req = SimpleNamespace(t=Translator("en"), ui=SimpleNamespace(svc=rig.svc), session={"csrf": "tok"})
    row = views.device_row(req, device(rig.svc, 1))
    assert 'aria-checked="false"' in row and 'title="Switch on"' in row and "Still blocked in Bluetooth" in row
    assert rig.svc.set_device_enabled(addr(1), True) == "ok"
    assert not rig.bus.props_of(1)["Blocked"] and rig.svc.store.get("device_policy") == {}


def test_a_missed_removal_signal_does_not_disable_the_switch_for_good(rig):
    rig.ad._removing.add(addr(1))                               # removal asked, InterfacesRemoved never arrived
    rig.bus.added(dev_path(1), IF_DEVICE, dict(rig.bus.props_of(1)))
    rig.svc.set_device_enabled(addr(1), False)
    assert rig.bus.props_of(1)["Blocked"]


def test_unknown_addresses_are_refused_and_never_stored(rig):
    assert rig.svc.set_device_enabled("11:22:33:44:55:66", False) == "unknown"
    assert rig.svc.set_device_enabled("junk", False) == "unknown" and rig.svc.store.get("device_policy") == {}


def test_diagnostics_name_no_switched_off_address(rig):
    rig.svc.set_device_enabled(addr(1), False)
    out = json.dumps(rig.svc.diagnostics_bundle())
    assert addr(1) not in out and "1 device(s) switched off" in out


def test_web_switch_needs_login_and_csrf_and_says_the_state_in_both_languages(rig):
    from test_webui import PW, Client

    from btbridge.webui.server import WebUI
    ui = WebUI(rig.svc, "127.0.0.1", 0)
    port = ui.start()
    try:
        c = Client(port)
        rig.svc.store.update({"setup_complete": False})
        code = open(rig.svc.auth.code_file).read().strip()
        assert c.post("/setup", {"code": code, "password": PW, "confirm": PW}, csrf=False).status == 303
        rig.svc.store.update({"setup_complete": True, "language": "en"})
        page = c.get("/pairing").body
        assert 'action="/devices/enabled"' in page and 'role="switch"' in page and 'title="Switch off"' in page and 'action="/devices/label"' in page
        assert 'action="/devices/remove"' in page and 'may connect and play"' in page
        form = {"address": addr(1), "enabled": "0"}
        assert Client(port).post("/devices/enabled", form, csrf=False).getheader("Location") == "/login"
        assert c.post("/devices/enabled", form, csrf=False).getheader("Location") == "/login"
        assert rig.svc.store.get("device_policy") == {}
        c = Client(port)
        c.post("/login", {"password": PW}, csrf=False)
        assert c.post("/devices/enabled", form).getheader("Location") == "/pairing"
        assert rig.svc.store.get("device_policy") == {addr(1): "off"}
        page = c.get("/pairing").body
        assert "Switched off – cannot connect" in page and 'aria-checked="false"' in page and 'title="Switch on"' in page
        rig.svc.store.update({"language": "de"})
        c.cookies.pop("bab_lang", None)
        page = c.get("/pairing").body
        assert "Deaktiviert – kann sich nicht verbinden" in page and 'title="Aktivieren"' in page
        c.post("/devices/enabled", {"address": addr(1), "enabled": "maybe"})
        assert rig.svc.store.get("device_policy") == {addr(1): "off"}
        c.post("/devices/enabled", {"address": addr(1), "enabled": "1"})
        assert rig.svc.store.get("device_policy") == {}
    finally:
        ui.stop()
