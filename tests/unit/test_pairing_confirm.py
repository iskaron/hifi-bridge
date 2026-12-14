"""Strict pairing (numeric comparison confirmed by the owner). UNIT with a scripted BlueZ bus and INTEGRATION over a private D-Bus
against the FAKE BlueZ service. SIMULATED: which association model a real phone and controller negotiate is a hardware gate."""
import json
import threading
import time

import pytest
from fakes_bluez import ADAPTER, FakeBus, addr, dev_path, device_props

from btbridge.adapters.bluez import BluezAdapter
from btbridge.adapters.bluez.bus import IF_DEVICE, BusError, Rejected, ServiceAppeared, ServiceVanished
from btbridge.core.confirm import Approvals

IF_ADAPTER = "org.bluez.Adapter1"


class Cb:
    def __getattr__(self, name):
        return lambda *a: True


class Pcm:
    def __init__(self): self.log = []
    def start(self, a, cb): self.log.append(a)
    def stop(self): pass


def rig(mode="confirm", bonded=(), pairable=True):
    bus = FakeBus({ADAPTER: {IF_ADAPTER: {}}, **{dev_path(n): {IF_DEVICE: device_props(n)} for n in bonded}})
    logs = []
    ad = BluezAdapter(bus, Pcm(), log=logs.append)
    ad.attach(Cb())
    ad.set_pairing_mode(mode)
    ad.start()
    if pairable:
        ad.set_pairable(True)
    return ad, bus, logs


def agent(bus, method, n, *extra):
    return bus.agent[2](method, dev_path(n), (dev_path(n), *extra))


def bond(bus, n):
    """A live pairing as BlueZ reports it: the device object appears, then turns Paired."""
    if dev_path(n) not in bus.objects:
        bus.add_device(n, paired=False, connected=True)
    bus.changed(dev_path(n), IF_DEVICE, Paired=True)


def removed(bus):
    return [c for c in bus.calls if c[2] == "RemoveDevice"]


def run_wait(wait):
    out = []

    def go():
        try:
            wait()
            out.append("accepted")
        except Rejected as e:
            out.append(f"rejected:{e}")
    t = threading.Thread(target=go)
    t.start()
    return t, out


def test_capability_follows_the_mode_and_switches_at_runtime():
    ad, bus, _ = rig("open")
    assert bus.agent[1] == "NoInputNoOutput"
    ad.set_pairing_mode("confirm")
    assert bus.agent[1] == "DisplayYesNo"
    ad.set_pairing_mode("open")
    assert bus.agent[1] == "NoInputNoOutput"
    assert rig("confirm")[1].agent[1] == "DisplayYesNo"


def test_a_capability_bluez_refuses_is_not_silently_open():
    ad, bus, _ = rig("open")
    bus.fail_calls = True
    with pytest.raises(BusError):
        ad.set_pairing_mode("confirm")
    assert ad.ready is False and ad.pairing_mode == "confirm"
    with pytest.raises(Rejected):
        agent(bus, "RequestAuthorization", 2)


@pytest.mark.parametrize("method,extra", [("RequestAuthorization", ()), ("RequestPinCode", ()), ("RequestPasskey", ()),
                                          ("DisplayPasskey", (123456, 0)), ("DisplayPinCode", ("0000",))])
def test_only_numeric_comparison_can_pair_in_strict_mode(method, extra):
    ad, bus, _ = rig()
    with pytest.raises(Rejected):
        agent(bus, method, 2, *extra)
    assert ad.approvals.pending() is None and ad.pairing_refusal == "unconfirmable"
    assert not [p for p in bus.props if p[2] == "Trusted"]


@pytest.mark.parametrize("passkey,code", [(123456, "123456"), (42, "000042"), (0, "000000")])
def test_the_number_keeps_its_leading_zeros_and_is_never_logged(passkey, code):
    ad, bus, logs = rig()
    wait = agent(bus, "RequestConfirmation", 2, passkey)
    p = ad.approvals.pending()
    assert p.code == code and code not in repr(p)
    t, out = run_wait(wait)
    assert ad.decide_pairing(p.id, True)
    t.join(5)
    assert out == ["accepted"] and p.code == "" and ad.approvals.pending() is None
    assert not [line for line in logs if code in line]


def test_allow_keeps_the_new_bond_and_trusts_it():
    ad, bus, _ = rig()
    wait = agent(bus, "RequestConfirmation", 2, 7)
    t, out = run_wait(wait)
    assert not [p for p in bus.props if p[2] == "Trusted"]                  # nothing is granted before the answer
    assert ad.decide_pairing(ad.approvals.pending().id, True)
    t.join(5)
    bond(bus, 2)
    assert not removed(bus) and (dev_path(2), IF_DEVICE, "Trusted", True) in bus.props
    assert agent(bus, "AuthorizeService", 2, "uuid") is None


@pytest.mark.parametrize("how", ["deny", "timeout", "window", "cancel", "mode", "stop"])
def test_every_other_outcome_refuses(how):
    ad, bus, _ = rig()
    ad.approvals.timeout_s = 0.2 if how == "timeout" else 20
    wait = agent(bus, "RequestConfirmation", 2, 111111)
    p = ad.approvals.pending()
    t, out = run_wait(wait)
    {"deny": lambda: ad.decide_pairing(p.id, False), "timeout": lambda: None, "window": lambda: ad.set_pairable(False),
     "cancel": lambda: bus.agent[2]("Cancel", "", ()), "mode": lambda: ad.set_pairing_mode("open"), "stop": ad.stop}[how]()
    t.join(5)
    assert out and out[0].startswith("rejected"), out
    assert ad.decide_pairing(p.id, True) is False                           # too late: nothing is approved afterwards
    assert ad.pairing_refusal == {"deny": "denied", "timeout": "timeout"}.get(how, "")


def test_a_bond_made_without_the_owner_is_removed_even_if_bluez_never_asked():
    """The kernel can finish Just Works without any agent call: the reconciliation is what makes strict mode strict."""
    ad, bus, _ = rig(bonded=(1,))
    bond(bus, 3)
    assert removed(bus) == [(ADAPTER, IF_ADAPTER, "RemoveDevice")]
    assert ad.pairing_refusal == "unconfirmable"
    bus.changed(f"{ADAPTER}/dev_AA_BB_CC_DD_EE_03", "org.bluez.MediaTransport1", State="active")
    assert addr(3) not in ad.pcm.log
    with pytest.raises(Rejected):
        agent(bus, "AuthorizeService", 3, "uuid")


def test_a_failed_removal_is_retried_and_the_device_stays_refused():
    ad, bus, _ = rig()
    bus.fail_calls = True
    bond(bus, 3)
    assert not removed(bus)
    bus.fail_calls = False
    ad.enforce_pairing()
    assert len(removed(bus)) == 1


def test_existing_bonds_reconnect_without_a_prompt_and_are_never_removed():
    ad, bus, _ = rig(bonded=(1,), pairable=False)
    assert agent(bus, "AuthorizeService", 1, "uuid") is None
    bus.changed(dev_path(1), IF_DEVICE, Connected=True)
    assert not removed(bus) and ad.approvals.pending() is None
    ad2, bus2, _ = rig("open", bonded=(1,))                   # enabling strict later keeps what was paired while open
    bus2.add_device(2)
    bond(bus2, 3)                                             # both ways of appearing count as "before strict"
    ad2.set_pairing_mode("confirm")
    ad2.enforce_pairing()
    assert not removed(bus2)


def test_stored_bonds_survive_a_late_adapter_a_bluetoothd_restart_and_a_vanishing_adapter():
    """Preserving bond data: nothing BlueZ loads from its storage may ever look like a new, unconfirmed pairing."""
    bus = FakeBus()                                            # bluetoothd up, adapter and devices not there yet
    ad = BluezAdapter(bus, Pcm())
    ad.attach(Cb())
    ad.set_pairing_mode("confirm")
    bus.fail_calls = True
    bus.set_property = lambda *a: (_ for _ in ()).throw(BusError("no adapter"))
    ad.start()
    assert not ad.ready
    del bus.set_property
    bus.fail_calls = False
    bus.added(dev_path(1), IF_DEVICE, device_props(1))         # the stored bond appears, already Paired
    bus.objects = {ADAPTER: {IF_ADAPTER: {}}, dev_path(1): {IF_DEVICE: device_props(1)}}
    assert ad.ensure_ready()
    bus.changed(dev_path(1), IF_DEVICE, Paired=True)           # a repeated property is not a new bond
    ad.enforce_pairing()
    bus.emit(ServiceVanished())
    bus.emit(ServiceAppeared())
    bus.removed(dev_path(1), IF_DEVICE)                        # adapter reset: objects go and come back from storage
    bus.added(dev_path(1), IF_DEVICE, device_props(1))
    ad.enforce_pairing()
    assert not removed(bus)
    assert agent(bus, "AuthorizeService", 1, "uuid") is None


def test_a_second_request_and_a_closed_window_are_refused():
    ad, bus, _ = rig()
    agent(bus, "RequestConfirmation", 2, 1)
    first = ad.approvals.pending()
    with pytest.raises(Rejected):
        agent(bus, "RequestConfirmation", 3, 2)
    assert ad.approvals.pending() is first and ad.decide_pairing("0" * 16, True) is False
    closed, bus2, _ = rig(pairable=False)
    with pytest.raises(Rejected):
        agent(bus2, "RequestConfirmation", 2, 1)


def test_open_mode_is_unchanged():
    ad, bus, _ = rig("open")
    assert agent(bus, "RequestAuthorization", 2) is None and agent(bus, "RequestConfirmation", 2, 5) is None
    bond(bus, 2)
    assert not removed(bus) and ad.approvals.pending() is None


def test_an_approval_does_not_cover_a_much_later_bond():
    ap = Approvals(timeout_s=0.0)
    p = ap.open("d", "n", 1)
    assert ap.decide(p.id, True) is False and ap.wait(p) == (False, "timeout")
    ad, bus, _ = rig()
    ad._approved[dev_path(2)] = time.monotonic() - 1
    bond(bus, 2)
    assert removed(bus)


# ------------------------------------------------------------------ over D-Bus: the reply is deferred, signals keep flowing
@pytest.mark.dbus
def test_over_dbus_the_reply_waits_for_the_owner_and_cancel_gets_through():
    pytest.importorskip("jeepney")
    from btkit.fake_bluez import FakeBluez, PrivateBus

    from btbridge.adapters.bluez.jeepney_bus import JeepneyBus

    def until(cond):
        end = time.monotonic() + 5
        while not cond():
            assert time.monotonic() < end
            time.sleep(0.02)

    pb = PrivateBus()
    fb = FakeBluez(pb.address)
    fb.start()
    ad = BluezAdapter(JeepneyBus(bus=pb.address), Pcm())
    try:
        ad.attach(Cb())
        ad.start()
        ad.set_pairing_mode("confirm")
        until(lambda: fb.agent is not None)
        assert fb.agent_capability == "DisplayYesNo"
        ad.set_pairable(True)
        dev = fb.add_device(1, paired=False)
        for answer in (True, "cancel"):
            out = []
            t = threading.Thread(target=lambda: out.append(fb.agent_call("RequestConfirmation", dev, "ou", (dev, 4711), timeout=10)))
            t.start()
            until(lambda: ad.approvals.pending() is not None)
            assert not out and ad.approvals.pending().code == "004711"
            if answer is True:
                assert ad.decide_pairing(ad.approvals.pending().id, True)
            else:
                assert fb.agent_call("Cancel", dev, "", ()) == ("ok",)      # handled while the other call is still open
            t.join(8)
            assert out == ([("ok",)] if answer is True else [("error", "org.bluez.Error.Rejected")])
        assert fb.agent_call("RequestAuthorization", dev) == ("error", "org.bluez.Error.Rejected")
    finally:
        ad.stop()
        fb.stop()
        pb.close()


# ------------------------------------------------------------------ service + WebUI
def test_owner_page_shows_the_number_and_nothing_else_does(tmp_path):
    from test_service import Lmses, fake_tree
    from test_webui import PW, Client

    from btbridge.service import ApplianceService
    from btbridge.webui.server import WebUI

    bus = FakeBus({ADAPTER: {IF_ADAPTER: {}}})
    ad = BluezAdapter(bus, Pcm())
    logged = []
    svc = ApplianceService(str(tmp_path / "data"), source=ad, stream_port=0, advertise_host="bridge", lms_factory=Lmses(),
                           monitor=fake_tree(tmp_path), echo=logged.append, auth_iterations=1000, discover=lambda timeout: [])
    svc.start()
    ui = WebUI(svc, "127.0.0.1", 0)
    port = ui.start()
    try:
        c = Client(port)
        code = open(svc.auth.code_file).read().strip()
        assert c.post("/setup", {"code": code, "password": PW, "confirm": PW}, csrf=False).status == 303
        svc.store.update({"setup_complete": True})
        c.post("/settings/bluetooth", {"device_name": "Kitchen", "pairing_seconds": "300", "pairing_mode": "confirm"})
        assert svc.store.get("pairing_mode") == "confirm" and bus.agent[1] == "DisplayYesNo"
        assert svc.open_pairing()
        wait = bus.agent[2]("RequestConfirmation", dev_path(2), (dev_path(2), 42))
        t, out = run_wait(wait)
        page = c.get("/pairing").body
        assert "000042" in page and "000042" in c.get("/").body
        rid = svc.pairing_request()["id"]
        for elsewhere in (c.get("/api/status").body, c.get("/api/diagnostics").body, json.dumps(svc.health()),
                          "\n".join(logged)):
            assert "000042" not in elsewhere
        assert rid in c.get("/api/status").body
        anonymous = Client(port)
        assert anonymous.get("/pairing").status != 200 and "000042" not in anonymous.get("/pairing").body
        forged = c.post("/pairing/confirm", {"id": rid, "value": "allow"}, csrf=False)
        assert forged.getheader("Location") == "/login" and svc.pairing_request()["id"] == rid and not out     # no CSRF token
        assert c.post("/pairing/confirm", {"id": rid, "value": "allow"}).status == 303
        t.join(5)
        assert out == ["accepted"] and "000042" not in c.get("/pairing").body
    finally:
        ui.stop()
        svc.stop()
