"""UNIT (FAKE BlueZ bus, simulated RAUC): the first start of an appliance must never depend on Bluetooth for its WebUI, an update that
loses Bluetooth must still roll back, and a console reset made during the start is not lost. No real adapter, service or card."""
import threading
import time

from fakes_bluez import ADAPTER, FakeBus
from fakes_ota import FakeRaucClient
from test_factory_reset_bonds import NoPcm
from test_recovery import setup_device

from btbridge import appliance as AP
from btbridge import livereset
from btbridge import recovery as R
from btbridge import service as SV
from btbridge.adapters.bluez import BluezAdapter
from btbridge.adapters.bluez.bus import IF_ADAPTER, BusError, ServiceAppeared, ServiceVanished
from btbridge.ota import health as H
from btbridge.ota.manager import StateFile


class Bus(FakeBus):
    """``bluetoothd`` False: AgentManager and objects are missing. ``adapter`` False: no hci0 (no firmware, no chip)."""

    def __init__(self, bluetoothd=True, adapter=True):
        super().__init__({ADAPTER: {IF_ADAPTER: {}}})
        self.bluetoothd, self.adapter, self.registrations = bluetoothd, adapter, 0

    def register_agent(self, path, capability, handler):
        super().register_agent(path, capability, handler)
        self._register()

    def reregister_agent(self):
        self._register()

    def _register(self):
        if not self.bluetoothd:
            raise BusError("org.bluez is not running")
        self.registrations += 1

    def managed_objects(self):
        if not self.bluetoothd:
            raise BusError("org.bluez is not running")
        return self.objects if self.adapter else {}

    def set_property(self, path, interface, name, signature, value):
        if not (self.bluetoothd and self.adapter):
            raise BusError("org.freedesktop.DBus.Error.UnknownObject")
        super().set_property(path, interface, name, signature, value)


def service(tmp_path, bus):
    return SV.ApplianceService(str(tmp_path), source=BluezAdapter(bus, NoPcm()), stream_port=0, advertise_host="x", echo=None,
                               auth_iterations=1000)


def wait(cond, t=10):
    end = time.monotonic() + t
    while not cond():
        if time.monotonic() > end:
            return False
        time.sleep(0.05)
    return True


def test_the_service_starts_without_bluetooth_shows_it_and_recovers(tmp_path, monkeypatch):
    monkeypatch.setattr(SV, "THERMAL_CHECK_S", 0.1)
    bus = Bus(bluetoothd=False, adapter=False)
    svc = service(tmp_path, bus)
    svc.start()
    try:
        h = svc.health()
        assert h["status"] == "degraded" and "bluetooth_unavailable" in h["degraded"]          # served, not crashed, not restarted
        assert any("Bluetooth is not available" in f["detail"] for f in svc.logs.faults())
        svc.store.update({"setup_complete": True, "lms_host": "10.0.0.5", "target_player": "aa:bb:cc:dd:ee:ff"})
        assert svc.status()["headline"] == "bluetooth_unavailable"                               # never "ready"
        bus.bluetoothd = True                                                                    # daemon up, still no adapter
        time.sleep(0.8)
        assert svc.bluetooth_unavailable()
        bus.adapter = True
        assert wait(lambda: not svc.bluetooth_unavailable())
        assert "bluetooth_unavailable" not in svc.health()["degraded"]
        assert (ADAPTER, IF_ADAPTER, "Alias", svc.store.get("device_name")) in bus.props        # the name is applied late too
        assert (ADAPTER, IF_ADAPTER, "Pairable", False) in bus.props                            # and pairing starts closed
    finally:
        svc.stop()


def test_bluez_vanishing_and_returning_is_tracked(tmp_path):
    bus = Bus()
    svc = service(tmp_path, bus)
    svc.start()
    try:
        assert not svc.bluetooth_unavailable()
        bus.emit(ServiceVanished())
        assert svc.bluetooth_unavailable()
        bus.emit(ServiceAppeared())
        assert not svc.bluetooth_unavailable() and bus.registrations == 2
    finally:
        svc.stop()


def health_run(tmp_path, phase, degraded, monkeypatch):
    ota = tmp_path / "ota"
    with StateFile(str(ota)).edit() as st:
        st["phase"] = phase
        st["install"] = {"kind": "update", "from_slot": "B", "to_slot": "A", "from_version": "0.3.1-dev", "to_version": "0.3.2-dev",
                         "boot_id": "before"}
    monkeypatch.setattr(H, "bridge_healthy",
                        lambda url, timeout=5.0, need_bluetooth=False: not (need_bluetooth and "bluetooth_unavailable" in degraded))
    rauc = FakeRaucClient()
    t = [0.0]
    rc = H.run(str(tmp_path), rauc, data_mount="", timeout=10, version="0.3.2-dev", current_boot=lambda: "now", log=lambda m: None,
               clock=lambda: t[0], sleep=lambda s: t.__setitem__(0, t[0] + s))
    return rc, [m[0] for m in rauc.marks]


def test_a_trial_boot_without_bluetooth_is_marked_bad(tmp_path, monkeypatch):
    assert health_run(tmp_path, "rebooting", ["bluetooth_unavailable"], monkeypatch) == (1, ["bad"])


def test_a_trial_boot_with_bluetooth_is_marked_good(tmp_path, monkeypatch):
    assert health_run(tmp_path, "rebooting", [], monkeypatch) == (0, ["good"])


def test_an_established_slot_without_bluetooth_is_still_confirmed(tmp_path, monkeypatch):
    """A fresh card has one slot: not confirming it would spend its attempts over a radio problem the owner can see in the WebUI."""
    assert health_run(tmp_path, "idle", ["bluetooth_unavailable"], monkeypatch) == (0, ["good"])


def test_a_console_reset_during_the_start_still_restarts(tmp_path, monkeypatch):
    monkeypatch.setenv("NOTIFY_SOCKET", "")
    setup_device(tmp_path)
    real = AP.ApplianceService
    seen = {}

    def reset_then_construct(*a, **k):
        if "rc" not in seen:
            seen["rc"] = True
            R.factory_reset(str(tmp_path))                       # after the start completed pending work, before the data is read
        return real(*a, **k)

    monkeypatch.setattr(AP, "ApplianceService", reset_then_construct)
    args = AP.parser().parse_args(["--data", str(tmp_path), "--http-port", "0", "--https-port", "0", "--stream-port", "0", "--source",
                                   "none", "--advertise-host", "127.0.0.1", "--thermal-path", "", "--no-mdns", "--no-mqtt",
                                   "--own-bluetooth"])
    done, out = threading.Event(), []
    t = threading.Thread(target=lambda: out.append(AP.run(args, None, done=done)), daemon=True)
    t.start()
    try:
        assert wait(lambda: out, 20) and out == [AP.RESTART_EXIT]
    finally:
        done.set()
        t.join(10)


def test_a_boot_partition_reset_under_the_service_lock_leaves_no_request(tmp_path):
    data, boot = tmp_path / "data", tmp_path / "boot"; data.mkdir(); boot.mkdir()
    setup_device(data)
    lock = livereset.ServiceLock(str(data))
    assert lock.acquire(livereset.APPLIANCE)                     # a test Pi: the service itself processes /boot
    try:
        (boot / "hifi-recovery").write_text("factory-reset")
        assert R.boot_request(str(data), str(boot)) == "factory-reset"
        assert livereset.request(str(data)) is None              # or the next start would wipe the new setup
    finally:
        lock.release()
