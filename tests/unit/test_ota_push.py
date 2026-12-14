"""UNIT (real HTTP/HTTPS WebUI, FAKE RAUC): scripts/ota_push.py, the operator's client of the existing owner web interface. No device."""
import importlib.util
import os
import threading
import time
from pathlib import Path

import pytest
from test_webui import PW, ui  # noqa: F401  (fixture)
from test_webui_update import u  # noqa: F401  (fixture: update service with a FAKE RAUC)

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("ota_push", ROOT / "scripts/ota_push.py")
P = importlib.util.module_from_spec(spec)
spec.loader.exec_module(P)


@pytest.fixture
def cli(u, tmp_path):  # noqa: F811
    pw = tmp_path / "pw"
    pw.write_text(PW + "\n"); pw.chmod(0o600)
    out = []

    def call(*args):
        del out[:]
        rc = P.main(["--url", f"http://127.0.0.1:{u.port}", "--password-file", str(pw), "--interval", "0.05", "--timeout", "10", *args],
                    out=out.append)
        return rc, " ".join(out)

    bundle = tmp_path / "hifi-bridge-hifi-bridge-rpi3-0.4.0.raucb"
    bundle.write_bytes(b"bundle-bytes" * 100)
    u.rauc.bundles[u.svc.ota.bundle_path] = {"compatible": "hifi-bridge-rpi3", "version": "0.4.0"}
    return type("C", (), dict(u=u, call=staticmethod(call), bundle=str(bundle), pw=pw))


def test_push_install_restart_confirms_the_new_version(cli, capsys):
    u = cli.u
    assert cli.call("status") [0] == 0
    rc, out = cli.call("push", cli.bundle)
    assert rc == 0 and "0.4.0" in out and "Nothing is installed" in out and u.rauc.installs == []
    assert cli.call("install", "--expect-version", "0.9.9")[0] == 1 and u.rauc.installs == []       # wrong version: refused
    rc, out = cli.call("install", "--expect-version", "0.4.0")
    assert rc == 0 and len(u.rauc.installs) == 1

    def device_comes_back():
        time.sleep(0.3)
        u.svc.ota.version = "0.4.0"
        with u.svc.ota.state.edit() as st:
            st["phase"], st["result"] = "idle", {"kind": "updated", "from_version": "0.3.0", "to_version": "0.4.0"}

    u.svc.ota.reboot_fn = lambda: threading.Thread(target=device_comes_back, daemon=True).start()
    rc, out = cli.call("restart", "--expect-version", "0.4.0")
    assert rc == 0 and "passed its health check" in out
    assert PW not in out + capsys.readouterr().err


def test_a_rollback_is_exit_code_3(cli):
    u = cli.u
    assert cli.call("push", cli.bundle)[0] == 0 and cli.call("install", "--expect-version", "0.4.0")[0] == 0

    def rolled_back():
        with u.svc.ota.state.edit() as st:
            st["phase"], st["result"] = "idle", {"kind": "rolled_back", "from_version": "0.3.0", "to_version": "0.4.0"}

    u.svc.ota.reboot_fn = rolled_back
    rc, out = cli.call("restart", "--expect-version", "0.4.0")
    assert rc == 3 and "NOT updated" in out


def test_a_failed_installation_reports_the_error_not_the_start_message(cli, capsys):
    cli.u.rauc.plan = {"result": 1, "error": "Failed mounting bundle"}
    assert cli.call("push", cli.bundle)[0] == 0
    assert cli.call("install", "--expect-version", "0.4.0")[0] == 1
    err = capsys.readouterr().err
    assert "install_failed" in err and "Installation started" not in err


def test_refused_uploads_change_nothing(cli, capsys):
    assert cli.call("push", cli.bundle, "--sha256", "0" * 64)[0] == 1
    cli.u.rauc.bundles.clear()                                              # RAUC rejects the signature
    assert cli.call("push", cli.bundle)[0] == 1
    assert cli.u.rauc.installs == [] and cli.u.svc.ota.info()["staged"] is None
    assert cli.call("restart", "--expect-version", "0.4.0")[0] == 1
    assert "nothing is waiting" in capsys.readouterr().err


def test_credentials_and_transport_are_guarded(cli, tmp_path, capsys):
    cli.pw.chmod(0o644)
    assert cli.call("status")[0] == 1
    cli.pw.chmod(0o600)
    cli.pw.write_text("not the password\n")
    assert cli.call("status")[0] == 1
    assert P.main(["--url", "http://192.168.1.9", "--password-file", str(cli.pw), "status"]) == 1
    assert P.main(["--url", "https://192.168.1.9", "--password-file", str(cli.pw), "status"]) == 1      # no CA
    err = capsys.readouterr().err
    assert "readable by others" in err and "login refused" in err and "use https" in err and "--ca is required" in err


def test_https_is_verified_against_the_device_ca_only(tmp_path, monkeypatch, capsys):
    from test_appliance_updates import args, free, start
    from btbridge.net.certs import CertManager
    monkeypatch.setenv("NOTIFY_SOCKET", "")
    port = free()
    a = args(tmp_path)
    a.https_port = int(port)
    svc, done, t = start(a)
    try:
        svc.auth.complete_setup("c", open(svc.auth.code_file).read(), PW)
        pw = tmp_path / "pw"; pw.write_text(PW + "\n"); pw.chmod(0o600)
        ca = tmp_path / "data" / "certs" / "ca.crt"
        other = tmp_path / "other"; other.mkdir()
        CertManager(str(other), "deadbeef").ensure_ca()
        base = ["--url", f"https://127.0.0.1:{port}", "--password-file", str(pw)]
        assert P.main([*base, "--ca", str(ca), "status"]) == 1                  # the certificate does not name this address
        assert "CERTIFICATE_VERIFY_FAILED" in capsys.readouterr().err
        base += ["--server-name", "hifi-bridge.local"]
        assert P.main([*base, "--ca", str(other / "certs" / "ca.crt"), "status"]) == 1
        assert "CERTIFICATE_VERIFY_FAILED" in capsys.readouterr().err
        assert P.main([*base, "--ca", str(ca), "status"]) == 1                  # TLS and login fine; this run has no update service
        assert "no update service" in capsys.readouterr().err
    finally:
        done.set(); t.join(10)
