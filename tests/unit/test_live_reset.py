"""UNIT (FAKE BlueZ bus, simulated network system, temporary directories): a factory reset while the bridge service runs
(DECISIONS #150). No real service is restarted and no device is touched; "restart" is a second in-process ``appliance.run``."""
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from test_factory_reset_bonds import Bus, NoPcm, bonded
from test_netagent import HOTSPOT, WIFI, Rig, call, root  # noqa: F401  (fixture)
from test_recovery import setup_device

from btbridge import appliance as AP
from btbridge import bonds, bootfiles, livereset
from btbridge import recovery as R
from btbridge import service as SV
from btbridge.adapters.bluez import BluezAdapter
from btbridge.config import ConfigStore
from btkit import ports
from btbridge.net import netconfig as N

ROOT = Path(__file__).resolve().parents[2]


def wait(cond, t=20):
    end = time.monotonic() + t
    while not cond():
        if time.monotonic() > end:
            return False
        time.sleep(0.05)
    return True


def free_port():
    return str(ports.free_port())


class Supervisor:
    """Stands in for systemd Restart=always: runs the appliance again whenever it asks for a restart."""

    def __init__(self, data, bus, own=True):
        args = ["--data", str(data), "--http-port", free_port(), "--https-port", "0", "--stream-port", "0", "--source", "none",
                "--advertise-host", "127.0.0.1", "--thermal-path", "", "--no-mdns", "--no-mqtt"] + (["--own-bluetooth"] if own else [])
        self.args, self.bus = AP.parser().parse_args(args), bus
        self.done, self.services, self.codes = threading.Event(), [], []
        self.thread = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        while not self.done.is_set() and len(self.codes) < 4:
            rc = AP.run(self.args, BluezAdapter(self.bus, NoPcm()), ready=lambda s, u: self.services.append(s), done=self.done)
            self.codes.append(rc)
            if rc != AP.RESTART_EXIT:
                return

    def __enter__(self):
        self.thread.start()
        assert wait(lambda: self.services)
        return self

    def __exit__(self, *a):
        self.done.set()
        self.thread.join(20)
        assert not self.thread.is_alive()


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    monkeypatch.setenv("NOTIFY_SOCKET", "")
    monkeypatch.setattr(R, "RESTART_WAIT_S", 20.0)
    monkeypatch.setattr(R, "BONDS_WAIT_S", 10.0)


def cli(data, *args):
    return R.main(["--data", str(data), *args])


def test_console_reset_restarts_the_running_appliance_exactly_once(tmp_path, capsys):
    setup_device(tmp_path)
    bus = Bus(3)
    with Supervisor(tmp_path, bus) as sup:
        assert livereset.running(str(tmp_path)) == livereset.APPLIANCE
        assert cli(tmp_path, "factory-reset", "--yes") == 0
        time.sleep(1.5)                                                     # would show a restart loop
        new = sup.services[-1]
        assert sup.codes == [AP.RESTART_EXIT] and len(sup.services) == 2
        assert bonded(bus) == [] and not bonds.pending(str(tmp_path)) and livereset.request(str(tmp_path)) is None
        assert not new.auth.has_password() and new.store.get("device_name") == "Hi-Fi Bridge"
    out = capsys.readouterr().out
    assert (tmp_path / "setup-code.txt").read_text().strip() in out and "pairings removed" in out
    assert sup.codes == [AP.RESTART_EXIT, 0]


def test_what_the_old_process_still_writes_is_removed_before_the_new_one_reads(tmp_path, monkeypatch):
    setup_device(tmp_path)
    stop = SV.ApplianceService.stop

    def stale_write_then_stop(self):
        if self.restart_requested.is_set():
            self.store.update({"device_name": "stale"})
            self.auth.store.set_secret("admin_password_hash", "stale")
        stop(self)

    monkeypatch.setattr(SV.ApplianceService, "stop", stale_write_then_stop)
    with Supervisor(tmp_path, Bus(1)) as sup:
        assert cli(tmp_path, "factory-reset", "--yes") == 0
        assert wait(lambda: len(sup.services) == 2)                        # the CLI can return before the new one is ready
        new = sup.services[-1]
        assert new.store.get("device_name") == "Hi-Fi Bridge" and not new.auth.has_password()


def test_cancelled_and_other_commands_never_restart(tmp_path):
    setup_device(tmp_path)
    with Supervisor(tmp_path, Bus(2)) as sup:
        assert cli(tmp_path, "factory-reset") == 3
        assert cli(tmp_path, "network-reset") == 0
        assert cli(tmp_path, "reset-owner-password") == 0
        time.sleep(1.5)
        assert sup.codes == [] and livereset.request(str(tmp_path)) is None and not bonds.pending(str(tmp_path))


def test_a_failed_reset_is_reported_and_does_not_restart(tmp_path, monkeypatch, capsys):
    setup_device(tmp_path)

    def fails(data):
        raise OSError(30, "Read-only file system")

    with Supervisor(tmp_path, Bus(2)) as sup:
        monkeypatch.setattr(R, "_remove_own_files", fails)
        assert cli(tmp_path, "factory-reset", "--yes") == 1
        time.sleep(1.5)
        assert sup.codes == [] and livereset.request(str(tmp_path)) is None
    assert "FAILED" in capsys.readouterr().err


def test_a_completion_that_fails_at_start_is_visible_and_does_not_loop(tmp_path, monkeypatch):
    setup_device(tmp_path)
    livereset.mark(str(tmp_path), "done", "1")

    def fails(data):
        raise OSError(30, "Read-only file system")

    monkeypatch.setattr(R, "_remove_own_files", fails)
    with Supervisor(tmp_path, Bus()) as sup:
        time.sleep(1.5)
        assert sup.codes == [] and "factory_reset_incomplete" in sup.services[0].health()["degraded"]
        assert livereset.request(str(tmp_path)) is not None                  # retried at the next start


def test_a_shared_host_is_neither_restarted_nor_loses_pairings(tmp_path, capsys):
    setup_device(tmp_path)
    bus = Bus(2)
    with Supervisor(tmp_path, bus, own=False) as sup:
        assert cli(tmp_path, "factory-reset", "--yes") == 0
        time.sleep(1.5)
        assert sup.codes == [] and len(bonded(bus)) == 2 and bus.removed_via == []
    assert "pairings are kept" in capsys.readouterr().out


def test_a_restart_that_is_not_seen_is_an_error(tmp_path, monkeypatch, capsys):
    setup_device(tmp_path)
    monkeypatch.setattr(R, "RESTART_WAIT_S", 0.5)
    lock = livereset.ServiceLock(str(tmp_path))
    assert lock.acquire(livereset.APPLIANCE)                                 # a hung service that never reacts
    try:
        assert cli(tmp_path, "factory-reset", "--yes") == 5
    finally:
        lock.release()
    assert "Restart the device" in capsys.readouterr().err
    assert R.finish_pending(str(tmp_path)) == "finished" and bonds.pending(str(tmp_path))


def test_unconfirmed_pairing_removal_after_the_restart_is_reported(tmp_path, monkeypatch, capsys):
    setup_device(tmp_path)
    monkeypatch.setattr(R, "BONDS_WAIT_S", 1.0)
    bus = Bus(1)
    bus.stuck = {p for p in bonded(bus)}
    with Supervisor(tmp_path, bus) as sup:
        assert cli(tmp_path, "factory-reset", "--yes") == 6
        assert sup.codes == [AP.RESTART_EXIT] and bonds.pending(str(tmp_path))
    assert "NOT confirmed removed" in capsys.readouterr().err


def test_a_reset_killed_half_way_is_completed_by_the_next_start_only(tmp_path):
    setup_device(tmp_path)
    livereset.mark(str(tmp_path), "running", "1")
    svc = SV.ApplianceService(str(tmp_path), stream_port=0, advertise_host="x", echo=None, auth_iterations=1000, own_bluetooth=True)
    svc.check_factory_reset()
    assert not svc.restart_requested.is_set()                               # neither half done nor one that was there at start
    livereset.mark(str(tmp_path), "done", "1")
    svc.check_factory_reset()
    assert not svc.restart_requested.is_set()
    assert R.finish_pending(str(tmp_path)) == "finished" and ConfigStore(str(tmp_path)).secret("admin_password_hash") is None
    assert bonds.pending(str(tmp_path)) and R.finish_pending(str(tmp_path)) == "none"


def test_the_boot_partition_reset_leaves_no_restart_request(tmp_path):
    data, boot = tmp_path / "data", tmp_path / "boot"; data.mkdir(); boot.mkdir()
    setup_device(data)
    (boot / "hifi-recovery").write_text("factory-reset")
    assert bootfiles.run(str(data), str(boot), log=lambda m: None)["recovery"] == "factory-reset"
    assert livereset.request(str(data)) is None and livereset.running(str(data)) is None


def test_the_lock_tells_who_holds_the_data_directory(tmp_path):
    assert livereset.running(str(tmp_path)) is None
    a, b = livereset.ServiceLock(str(tmp_path)), livereset.ServiceLock(str(tmp_path))
    assert a.acquire(livereset.SHARED) and not b.acquire(livereset.APPLIANCE, timeout=0.1)
    probe = ("import sys; from btbridge import livereset; print(livereset.running(sys.argv[1]))")
    out = subprocess.run([sys.executable, "-c", probe, str(tmp_path)], capture_output=True, text=True, timeout=30,
                         env={**os.environ, "PYTHONPATH": str(ROOT / "bridge")})
    assert out.stdout.strip() == "shared"
    a.release()
    assert livereset.running(str(tmp_path)) is None


def test_the_supervisors_restart_after_the_restart_exit_code():
    unit = (ROOT / "packaging/systemd/hifi-bridge.service").read_text()
    assert "Restart=always" in unit and "SuccessExitStatus" not in unit and "RestartPreventExitStatus" not in unit
    assert AP.RESTART_EXIT != 0


def test_the_network_agent_applies_the_defaults_only_after_the_file_is_gone(root):  # noqa: F811
    r = Rig(root, N.validate({"country": "DE", "wifi": WIFI, "hotspot": HOTSPOT}))
    try:
        r.advance(4)
        assert r.agent.status()["state"] == "connected"
        assert call(r.path, b'{"op": "reset"}\n') == {"error": "mismatch"} and r.agent.status()["state"] == "connected"
        os.unlink(os.path.join(r.data, N.FILE_NAME))
        assert call(r.path, b'{"op": "reset"}\n') == {"ok": True}
        r.advance(2)
        assert r.agent.status()["state"] == "off" and r.agent.manager.cfg == N.defaults() and r.agent.manager.trial is None
    finally:
        r.close()


@pytest.mark.parametrize("answer", [{"ok": True}, {"error": "forbidden"}])
def test_the_completing_start_resets_the_network_agent_and_reports_failure(tmp_path, monkeypatch, answer):
    from btbridge.net import netclient
    setup_device(tmp_path)
    livereset.mark(str(tmp_path), "done", "1")
    asked = []
    monkeypatch.setattr(netclient.AgentClient, "available", lambda self: True)

    def fake(self, op, **kw):
        asked.append(op)
        return answer if op == "reset" else {"managed": True}

    monkeypatch.setattr(netclient.AgentClient, "call", fake)
    with Supervisor(tmp_path, Bus()) as sup:
        svc = sup.services[0]
        assert asked.count("reset") == 1
        assert svc.network_reset_pending == ("error" in answer)
        assert ("network_reset_pending" in svc.health()["degraded"]) == ("error" in answer)
