"""UNIT (FAKE BlueZ bus, temporary data directory): a confirmed factory reset removes ALL Bluetooth bonds (DECISIONS #148). No real
pairing is ever touched."""
import os
import threading
import time
from pathlib import Path

import pytest
from fakes_bluez import ADAPTER, FakeBus, Recorder, dev_path, device_props
from test_recovery import setup_device
from test_webui import Client, finish_wizard, ui  # noqa: F401  (fixture)

from btbridge import appliance as AP
from btbridge import bonds, bootfiles
from btbridge import recovery as R
from btbridge import service as SV
from btbridge.adapters.bluez import BluezAdapter
from btbridge.adapters.bluez.bus import IF_ADAPTER, IF_DEVICE, BusError, Rejected
from btbridge.config import ConfigStore

ROOT = Path(__file__).resolve().parents[2]


class Bus(FakeBus):
    """RemoveDevice deletes the object; ``stuck`` paths fail; ``down`` fails the snapshot."""

    def __init__(self, n=0, paired=True, adapter=True):
        super().__init__({ADAPTER: {IF_ADAPTER: {}}} if adapter else {})
        self.stuck, self.down, self.removed_via = set(), False, []
        for i in range(1, n + 1):
            self.objects[dev_path(i)] = {IF_DEVICE: device_props(i, paired=paired)}

    def managed_objects(self):
        if self.down:
            raise BusError("org.bluez is not running")
        return dict(self.objects)

    def call(self, path, interface, method, signature="", args=()):
        if method == "RemoveDevice":
            if args[0] in self.stuck:
                raise BusError("org.bluez.Error.Failed")
            self.removed_via.append((path, args[0]))
            self.objects.pop(args[0], None)
            return
        super().call(path, interface, method, signature, args)


class NoPcm:
    def start(self, *a): pass
    def stop(self): pass


def bonded(bus):
    return [p for p, i in bus.objects.items() if IF_DEVICE in i]


def adapter(bus):
    a = BluezAdapter(bus, NoPcm())
    a.attach(Recorder())
    return a


def attempted(svc):
    """Wait for the running removal attempt."""
    if svc._bond_thread is not None:
        svc._bond_thread.join(10)
        assert not svc._bond_thread.is_alive()


def service(tmp_path, bus, own=True, source=True):
    return SV.ApplianceService(str(tmp_path), source=BluezAdapter(bus, NoPcm()) if source else None, stream_port=0,
                               advertise_host="bridge", echo=None, auth_iterations=1000, own_bluetooth=own)


# ---------------------------------------------------------------- the adapter
@pytest.mark.parametrize("n", [0, 1, 5])
def test_all_bonds_are_removed_and_counted(n):
    bus = Bus(n)
    assert adapter(bus).remove_all_bonds() == n and bonded(bus) == []


def test_every_adapter_and_bonded_or_trusted_devices_but_no_mere_scan_result():
    bus = Bus()
    bus.objects["/org/bluez/hci1"] = {IF_ADAPTER: {}}
    bus.objects["/org/bluez/hci1/dev_1"] = {IF_DEVICE: {"Bonded": True, "Adapter": "/org/bluez/hci1"}}
    bus.objects[dev_path(1)] = {IF_DEVICE: {"Trusted": True}}
    bus.objects[dev_path(2)] = {IF_DEVICE: {"Paired": False, "UUIDs": []}}
    assert adapter(bus).remove_all_bonds() == 2
    assert ("/org/bluez/hci1", "/org/bluez/hci1/dev_1") in bus.removed_via and bonded(bus) == [dev_path(2)]


def test_a_bond_that_stays_is_an_error_after_the_others_were_removed():
    bus = Bus(3); bus.stuck.add(dev_path(2))
    with pytest.raises(BusError, match="1 of 3"):
        adapter(bus).remove_all_bonds()
    assert bonded(bus) == [dev_path(2)]


@pytest.mark.parametrize("bus", [Bus(adapter=False), Bus(2)])
def test_no_adapter_or_no_bluez_is_never_success(bus):
    bus.down = bool(bus.objects)
    with pytest.raises(BusError):
        adapter(bus).remove_all_bonds()


def test_while_locked_no_phone_connects_and_nothing_pairs():
    bus = Bus(1); rec = Recorder()
    a = BluezAdapter(bus, NoPcm()); a.attach(rec); a.locked = True; a.start()
    bus.connect(1)
    assert rec.events == [] and (dev_path(1), IF_DEVICE, "Disconnect") in bus.calls
    with pytest.raises(Rejected):
        bus.agent[2]("AuthorizeService", dev_path(1), ())
    with pytest.raises(BusError):
        a.set_pairable(True)
    a.set_pairable(False)


def test_a_hung_bluetoothd_stalls_neither_start_nor_health(tmp_path):
    release = threading.Event()

    class Hung(Bus):
        def call(self, path, interface, method, signature="", args=()):
            if method == "RemoveDevice":
                release.wait(30)
            return super().call(path, interface, method, signature, args)

    bonds.request(str(tmp_path))
    bus = Hung(3); svc = service(tmp_path, bus)
    t0 = time.monotonic()
    svc.start()
    try:
        assert time.monotonic() - t0 < 10 and svc.bond_reset_pending and svc.source.locked
        first = svc._bond_thread
        svc.remove_bonds_if_pending()
        assert svc._bond_thread is first                                    # never two attempts at once
        assert svc.health()["status"] != "failed"
        release.set()
        attempted(svc)
        assert bonded(bus) == [] and not svc.bond_reset_pending
    finally:
        release.set()
        svc.stop()


# ---------------------------------------------------------------- reset paths and the request
def test_factory_reset_records_the_request_and_other_actions_do_not(tmp_path):
    setup_device(tmp_path)
    R.reset_owner_password(str(tmp_path)); R.network_reset(str(tmp_path))
    assert not bonds.pending(str(tmp_path))
    R.factory_reset(str(tmp_path))
    assert bonds.pending(str(tmp_path))


def test_cancelled_reset_requests_nothing_and_says_so_in_both_languages(tmp_path, capsys):
    setup_device(tmp_path)
    assert R.main(["--data", str(tmp_path), "factory-reset"]) == 3
    err = capsys.readouterr().err
    assert "ALL Bluetooth pairings" in err and "ALLE Bluetooth-Kopplungen" in err
    assert not bonds.pending(str(tmp_path)) and (tmp_path / "settings.json").exists()
    assert R.main(["--data", str(tmp_path), "factory-reset", "--yes"]) == 0
    out = capsys.readouterr().out
    assert "NOT removed yet" in out and "NOCH NICHT entfernt" in out and bonds.pending(str(tmp_path))


def test_nothing_is_reset_when_the_request_cannot_be_stored(tmp_path, monkeypatch):
    setup_device(tmp_path)
    def full(d): raise OSError(28, "No space left on device")
    monkeypatch.setattr(bonds, "request", full)
    with pytest.raises(OSError):
        R.factory_reset(str(tmp_path))
    assert (tmp_path / "settings.json").exists()


def test_the_boot_request_path_records_it_and_the_status_file_claims_no_removal(tmp_path):
    data, boot = tmp_path / "data", tmp_path / "boot"; data.mkdir(); boot.mkdir()
    setup_device(data)
    (boot / "hifi-recovery").write_text("factory-reset")
    bootfiles.run(str(data), str(boot), iterations=1000, log=lambda m: None)
    assert bonds.pending(str(data)) and "not yet confirmed" in (boot / "hifi-status.txt").read_text()
    bonds.clear(str(data))
    bootfiles.run(str(data), str(boot), iterations=1000, log=lambda m: None)
    assert "not yet confirmed" not in (boot / "hifi-status.txt").read_text()


# ---------------------------------------------------------------- the service
def test_the_service_removes_the_bonds_at_start_and_then_allows_pairing(tmp_path):
    bonds.request(str(tmp_path))
    bus = Bus(3); svc = service(tmp_path, bus)
    svc.start()
    try:
        attempted(svc)
        assert bonded(bus) == [] and not bonds.pending(str(tmp_path)) and not svc.source.locked
        assert "bluetooth_reset_pending" not in svc.status()["degraded"] and svc.open_pairing()
        assert any("3 Bluetooth pairing(s) removed" in m for _, m in svc.logs.recent())
    finally:
        svc.stop()


def test_failure_stays_pending_and_locked_and_the_watch_loop_retries(tmp_path, monkeypatch):
    monkeypatch.setattr(SV, "THERMAL_CHECK_S", 0.1)
    bonds.request(str(tmp_path))
    bus = Bus(2); bus.stuck.add(dev_path(2)); svc = service(tmp_path, bus)
    svc.start()
    try:
        attempted(svc)
        assert bonds.pending(str(tmp_path)) and svc.source.locked
        assert "bluetooth_reset_pending" in svc.status()["degraded"] and svc.open_pairing() is False
        assert svc.status()["headline"] == "bluetooth_reset"                # never "ready" while phones are refused
        assert not svc.runtime.pairing.is_open()
        assert not any("pairing(s) removed" in m for _, m in svc.logs.recent())
        bus.stuck.clear()
        end = time.monotonic() + 10
        while svc.bond_reset_pending and time.monotonic() < end:
            time.sleep(0.05)
        assert not bonds.pending(str(tmp_path)) and bonded(bus) == [] and not svc.source.locked
    finally:
        svc.stop()


def test_no_success_until_the_request_is_cleared(tmp_path, monkeypatch):
    bonds.request(str(tmp_path))
    svc = service(tmp_path, Bus(1))
    def readonly(d): raise OSError(30, "Read-only file system")
    monkeypatch.setattr(bonds, "clear", readonly)
    svc.start()
    try:
        attempted(svc)
        assert any("not removed yet" in f["detail"] for f in svc.logs.faults())
        assert svc.bond_reset_pending and svc.source.locked
        assert not any("pairing(s) removed" in m for _, m in svc.logs.recent())
    finally:
        svc.stop()


def test_without_a_source_it_stays_pending(tmp_path):
    bonds.request(str(tmp_path))
    svc = service(tmp_path, Bus(), source=False)
    svc.start()
    try:
        assert svc.bond_reset_pending and bonds.pending(str(tmp_path))
    finally:
        svc.stop()


def test_ordinary_start_restart_and_settings_changes_never_remove_bonds(tmp_path):
    bus = Bus(2)
    for name in ("one", "two"):
        svc = service(tmp_path, bus)
        svc.start()
        svc.store.update({"device_name": name, "audio_allowed": False})
        svc.remove_bonds_if_pending()
        svc.stop()
    assert len(bonded(bus)) == 2 and bus.removed_via == []


def test_an_installation_on_a_shared_host_leaves_its_bonds_and_says_so(tmp_path):
    bonds.request(str(tmp_path))
    bus = Bus(2); svc = service(tmp_path, bus, own=False)
    svc.start()
    try:
        assert len(bonded(bus)) == 2 and bus.removed_via == [] and not svc.source.locked
        assert any("NOT removed" in f["detail"] for f in svc.logs.faults()) and not os.path.exists(tmp_path / bonds.MARKER)
    finally:
        svc.stop()


def test_only_the_appliance_unit_claims_the_hosts_bluetooth():
    assert "--own-bluetooth" in (ROOT / "packaging/systemd/hifi-bridge.service").read_text()
    assert "--own-bluetooth" not in (ROOT / "hwkit/pi-setup/hifi-bridge-pilot.service").read_text()
    assert AP.parser().parse_args(["--data", "x"]).own_bluetooth is False


@pytest.mark.parametrize("lang,refused,warning", [
    ("en", "Pairing is not possible yet", "old Bluetooth pairings are not removed yet"),
    ("de", "Koppeln ist noch nicht möglich", "alten Bluetooth-Kopplungen sind noch nicht entfernt")])
def test_the_webui_shows_the_pending_removal_in_both_languages(ui, lang, refused, warning):
    finish_wizard(ui)
    ui.svc.store.update({"language": lang})
    ui.svc.bond_reset_pending = True
    page = ui.c.get("/").body
    assert warning in page and 'data-headline="bluetooth_reset"' in page and "headline.bluetooth_reset" not in page.split("<h1")[1][:80]
    r = ui.c.post("/pairing/open")
    assert r.status == 303 and refused in ui.c.get("/").body and not ui.svc.runtime.pairing.is_open()
