"""Local recovery (no network path): reset the owner password, reset the network settings or factory-reset the configuration.

Authority = local access: a console on the device, or physical access to the SD card's boot partition (P8, docs/PHASE2B_PLAN.md).
Never reachable from the WebUI or MQTT.

    python3 -m btbridge.recovery --data /var/lib/hifi-bridge reset-owner-password
    python3 -m btbridge.recovery --data /var/lib/hifi-bridge factory-reset --yes
    python3 -m btbridge.recovery --data /var/lib/hifi-bridge network-reset          # broken static address / wrong Wi-Fi (docs/NETWORK.md)
    python3 -m btbridge.recovery --data /var/lib/hifi-bridge boot-request --boot /boot     # processes /boot/hifi-recovery once

Factory reset removes ONLY the bridge's own known files in the data directory (settings, secrets, certificates, journals, faults, setup code,
network configuration); it never deletes the directory itself or anything it does not know. It also requests the removal of all
Bluetooth bonds, which the bridge service carries out through BlueZ (``btbridge.bonds``).

A boot request runs **exactly once** and is **power-cut safe** (review decision on P8): a journal in the data directory (which the factory
reset deliberately keeps) records "running" before the action and "done" after it; the request file is removed only after "done". A power
cut before "done" repeats the (idempotent) action on the next boot; a power cut after "done" only removes the file. The journal is cleared
once the request file is gone, so the same request can be placed again later.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time

from . import bonds, livereset

CONFIRM_TEXT = (
    "refusing without --yes. A factory reset removes all settings, secrets and certificates AND, on the appliance, ALL Bluetooth "
    "pairings (every phone must pair again).\n"
    "Abgebrochen ohne --yes. Ein Werksreset entfernt alle Einstellungen, Geheimnisse und Zertifikate UND auf der Appliance ALLE "
    "Bluetooth-Kopplungen (jedes Telefon muss neu gekoppelt werden).")
BONDS_TEXT = (
    "Bluetooth pairings are NOT removed yet: restart the device or the bridge service; the appliance then removes them and refuses "
    "phones and pairing until none is left. Other installations keep the host's pairings (remove them with bluetoothctl).")
BONDS_TEXT_DE = (
    "Bluetooth-Kopplungen sind NOCH NICHT entfernt: Gerät oder Bridge-Dienst neu starten; die Appliance entfernt sie dann und lehnt "
    "bis dahin Telefone und Kopplung ab. Andere Installationen behalten die Kopplungen des Rechners (mit bluetoothctl entfernen).")

OWN_FILES = ("settings.json", "secrets.json", "api_tokens.json", "session.json", "faults.jsonl", "setup-code.txt", "network.json", "provision-journal.json",
             "faults-respawn.log",
             "network.pending.json")
OWN_CERT_FILES = ("ca.key", "ca.crt", "server.key", "server.crt", "custom.key", "custom.crt", "state.json")
REQUEST_FILE, STATUS_FILE, JOURNAL = "hifi-recovery", "hifi-status.txt", "recovery-journal.json"
ACTIONS = ("reset-owner-password", "factory-reset", "network-reset")


def network_reset(data_dir: str) -> str:
    """Forget the client Wi-Fi and every static address (Ethernet and Wi-Fi back to DHCP/automatic IPv6); keep the regulatory country
    and the owner-known hotspot credentials, so the setup hotspot can open (docs/NETWORK.md). Idempotent. Returns a status text that
    never contains a password."""
    from .net import netconfig
    path = os.path.join(data_dir, netconfig.FILE_NAME)
    try:
        old, note = netconfig.load(path), ""
    except netconfig.NetConfigError:
        old, note = netconfig.defaults(), " The old network file was unreadable; no setup hotspot credentials could be kept."
    new = netconfig.reset_network(old)
    netconfig.write_private(path, new)
    try:
        os.unlink(os.path.join(data_dir, netconfig.PENDING_NAME))
    except FileNotFoundError:
        pass
    hs = new["hotspot"]
    where = (f"Without Ethernet the setup hotspot '{hs['ssid']}' opens after about 15 s: join it with its password and open "
             f"http://{netconfig.HOTSPOT_ADDRESS}/" if hs else "No setup hotspot is configured: connect the device by Ethernet (DHCP)")
    return f"network reset: Wi-Fi client and static addresses removed, DHCP everywhere. {where}.{note}"


def reset_owner_password(data_dir: str) -> str:
    from .config import ConfigStore
    from .webui.auth import Auth
    store = ConfigStore(data_dir)
    return Auth(store).reset_with_new_setup_code()


def factory_reset(data_dir: str, live: bool = True) -> list[str]:
    """Removes the bridge's own files and requests the removal of all Bluetooth bonds (carried out by the service, ``bonds``).
    While a service runs, it also leaves the request that restarts it and repeats the removal (``livereset``). Raises on failure;
    a failed reset never restarts anything. ``live=False``: a boot-partition request, processed before anything reads the data."""
    bonds.request(data_dir)                                # first: a power cut must not leave a reset device that keeps its bonds
    if not live or livereset.running(data_dir) is None:
        return _remove_own_files(data_dir)
    ident = f"{time.time_ns()}-{os.getpid()}"
    livereset.mark(data_dir, "running", ident)             # killed from here on: the next start completes the confirmed reset
    try:
        removed = _remove_own_files(data_dir)
    except Exception:
        livereset.clear(data_dir)
        raise
    livereset.mark(data_dir, "done", ident)
    return removed


def finish_pending(data_dir: str, log=print) -> str:
    """Start of the service or boot step, BEFORE anything reads the data: none | finished | failed. Never raises (a failure must
    not become a restart loop); a failed request stays and is retried at the next start."""
    if livereset.request(data_dir) is None:
        return "none"
    try:
        bonds.request(data_dir)
        removed = _remove_own_files(data_dir)
        livereset.clear(data_dir)
    except OSError as e:
        log(f"factory reset: could not be completed ({type(e).__name__}: {e}); retried at the next start")
        return "failed"
    log(f"factory reset completed at start: {len(removed)} file(s) written by the old process removed")
    return "finished"


def _remove_own_files(data_dir: str) -> list[str]:
    removed = []
    for name in OWN_FILES:
        p = os.path.join(data_dir, name)
        if os.path.isfile(p):
            os.unlink(p)
            removed.append(name)
    certs = os.path.join(data_dir, "certs")
    for name in OWN_CERT_FILES:
        p = os.path.join(certs, name)
        if os.path.isfile(p):
            os.unlink(p)
            removed.append(f"certs/{name}")
    if os.path.isdir(certs) and not os.listdir(certs):
        os.rmdir(certs)
    for name in os.listdir(data_dir) if os.path.isdir(data_dir) else []:
        if name.startswith(("settings.json.corrupt-", "secrets.json.corrupt-")):
            os.unlink(os.path.join(data_dir, name))
            removed.append(name)
    from .ota.manager import forget_owner_data             # pre-update snapshots hold copies of the secrets (docs/OTA.md section 6)
    removed += forget_owner_data(data_dir)
    return removed


def _fsync_dir(d: str) -> None:
    try:
        fd = os.open(d, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def _write_atomic(path: str, text: str, mode: int = 0o644) -> None:
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, "w") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)
    _fsync_dir(os.path.dirname(path) or ".")


def _write_status(boot_dir: str, text: str) -> None:
    _write_atomic(os.path.join(boot_dir, STATUS_FILE), text)


def _journal_path(data_dir: str) -> str:
    return os.path.join(data_dir, JOURNAL)


def _read_journal(data_dir: str) -> dict:
    try:
        with open(_journal_path(data_dir)) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def _set_journal(data_dir: str, j: dict | None) -> None:
    if j is None:
        try:
            os.unlink(_journal_path(data_dir))
        except OSError:
            pass
        return
    _write_atomic(_journal_path(data_dir), json.dumps(j), 0o600)


def _remove_request(req: str) -> None:
    os.unlink(req)
    _fsync_dir(os.path.dirname(req) or ".")


def boot_request(data_dir: str, boot_dir: str, hooks: dict | None = None) -> str:
    """Process a recovery request file on the boot partition exactly once (see module doc). Returns
    none | reset-owner-password | factory-reset | already-done | unknown. ``hooks`` lets tests inject a crash at a named step."""
    hooks = hooks or {}
    req = os.path.join(boot_dir, REQUEST_FILE)
    if not os.path.isfile(req):
        if _read_journal(data_dir):
            _set_journal(data_dir, None)                   # the request is gone: the same request may be placed again later
        return "none"
    with open(req, "rb") as fh:
        raw = fh.read()
    digest = hashlib.sha256(raw).hexdigest()
    action = raw.decode("utf-8", "replace").strip().lower()
    j = _read_journal(data_dir)
    stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    if j.get("state") == "done" and j.get("digest") == digest:
        _remove_request(req)                               # power cut after the action: finish without repeating it
        _set_journal(data_dir, None)
        return "already-done"
    if action not in ACTIONS:
        _write_status(boot_dir, f"{stamp} unknown recovery request ignored (use 'reset-owner-password', 'network-reset' or 'factory-reset').\n")
        _remove_request(req)
        return "unknown"
    os.makedirs(data_dir, exist_ok=True)
    _set_journal(data_dir, {"state": "running", "digest": digest, "action": action, "at": stamp})
    hooks.get("after_running", lambda: None)()
    if action == "reset-owner-password":
        code = reset_owner_password(data_dir)
        text = (f"{stamp} owner password reset. New one-time setup code: {code}\n"
                f"   It becomes invalid as soon as a new owner password is set.\n")
    elif action == "network-reset":
        text = f"{stamp} {network_reset(data_dir)}\n"
    else:
        removed = factory_reset(data_dir, live=False)
        text = (f"{stamp} factory reset: {len(removed)} file(s) removed. A new setup code is created on the next start.\n"
                f"   {BONDS_TEXT}\n")
    hooks.get("after_action", lambda: None)()
    _write_status(boot_dir, text)
    _set_journal(data_dir, {"state": "done", "digest": digest, "action": action, "at": stamp})
    hooks.get("after_done", lambda: None)()
    _remove_request(req)
    _set_journal(data_dir, None)
    return action


def write_boot_status(boot_dir: str, lines: list[str]) -> None:
    """Device status for the owner on the boot partition (name, CA fingerprint; a one-time setup code only while needed). Written
    only when the lines differ from the file's (time stamps ignored): an ordinary boot causes no FAT write (DECISIONS #121), and the
    time stamps then tell when the status last changed."""
    try:
        with open(os.path.join(boot_dir, STATUS_FILE), encoding="utf-8") as fh:
            old = [ln.split(" ", 1)[1] if " " in ln else ln for ln in fh.read().splitlines()]
    except (OSError, ValueError):
        old = None
    if old == list(lines):
        return
    stamp = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())
    _write_status(boot_dir, "".join(f"{stamp} {line}\n" for line in lines))


RESTART_WAIT_S, BONDS_WAIT_S = 90.0, 30.0


def _wait(cond, timeout: float) -> bool:
    end = time.monotonic() + timeout
    while not cond():
        if time.monotonic() >= end:
            return False
        time.sleep(0.2)
    return True


def _report_reset(data_dir: str, kind: str | None) -> int:
    """After a successful console reset: what happens to a running service. 0 = nothing left to do or confirmed, 5 = the restart
    was not seen, 6 = restarted but the pairings are not confirmed removed. ``kind``: the service that was running BEFORE the reset."""
    if kind == livereset.SHARED:
        print("The bridge service is still running with the OLD settings in memory: restart it now. This installation shares the "
              "host's Bluetooth: its pairings are kept.\n"
              "Der Bridge-Dienst läuft noch mit den ALTEN Einstellungen: jetzt neu starten. Diese Installation teilt sich das "
              "Bluetooth des Rechners: dessen Kopplungen bleiben erhalten.")
        return 0
    code_file = os.path.join(data_dir, "setup-code.txt")
    if kind is None:
        print(BONDS_TEXT)
        print(BONDS_TEXT_DE)
        return 0
    print("restarting the bridge service / Bridge-Dienst wird neu gestartet ...", flush=True)
    if not _wait(lambda: livereset.request(data_dir) is None and livereset.running(data_dir) == livereset.APPLIANCE
                 and os.path.isfile(code_file), RESTART_WAIT_S):
        print("ERROR: the settings were removed, but the restarted bridge service was not seen. Restart the device.\n"
              "FEHLER: Die Einstellungen sind entfernt, aber der neu gestartete Dienst wurde nicht beobachtet. Gerät neu starten.",
              file=sys.stderr)
        return 5
    with open(code_file) as fh:
        print(f"bridge service restarted. New setup code / neuer Einrichtungscode: {fh.read().strip()}")
    print("Network settings are reset as well (Ethernet with DHCP). hifi-status.txt is updated at the next boot.")
    if not _wait(lambda: not bonds.pending(data_dir), BONDS_WAIT_S):
        print("WARNING: the Bluetooth pairings are NOT confirmed removed yet; the service keeps retrying and refuses phones.\n"
              "WARNUNG: Die Bluetooth-Kopplungen sind noch NICHT bestätigt entfernt; der Dienst versucht es weiter.", file=sys.stderr)
        return 6
    print("all Bluetooth pairings removed / alle Bluetooth-Kopplungen entfernt")
    return 0


def _drop_to(uid: int, gid: int) -> None:
    os.setgroups([])
    os.setgid(gid)
    os.setuid(uid)


def run_as_data_owner(data_dir: str) -> str | None:
    """Act as the owner of the data directory. Run as root on the console, the CLI used to leave root-owned files that the
    service (user hifi-bridge) could not read: the next start moved secrets.json aside and the printed setup code was useless
    (review M8). Root drops to the owner; any other user is refused. Returns an error text, or None."""
    st = os.stat(data_dir)
    euid = os.geteuid()
    if euid == st.st_uid:
        return None
    if euid == 0:
        _drop_to(st.st_uid, st.st_gid)
        return None
    return (f"refusing: {data_dir} belongs to uid {st.st_uid}, this process runs as uid {euid}; "
            "run as root (the tool switches to the data owner) or as the data owner")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="btbridge.recovery", description="local recovery (console / SD card only)")
    ap.add_argument("--data", required=True)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("reset-owner-password")
    fr = sub.add_parser("factory-reset"); fr.add_argument("--yes", action="store_true", help="confirm")
    br = sub.add_parser("boot-request"); br.add_argument("--boot", required=True)
    sub.add_parser("network-reset")
    a = ap.parse_args(argv)
    if not os.path.isdir(a.data):
        print(f"data directory not found: {a.data}", file=sys.stderr)
        return 2
    err = run_as_data_owner(a.data)
    if err:
        print(err, file=sys.stderr)
        return 4
    if a.cmd == "reset-owner-password":
        print(f"owner password removed; new setup code: {reset_owner_password(a.data)}")
    elif a.cmd == "factory-reset":
        if not a.yes:
            print(CONFIRM_TEXT, file=sys.stderr)
            return 3
        try:
            kind = livereset.running(a.data)
            removed = factory_reset(a.data)
        except OSError as e:
            print(f"ERROR: factory reset FAILED or incomplete ({type(e).__name__}: {e}); nothing was restarted. Fix the cause and "
                  f"run it again.\nFEHLER: Werksreset fehlgeschlagen oder unvollständig; nichts wurde neu gestartet.", file=sys.stderr)
            return 1
        print(f"factory reset: removed {len(removed)} file(s): {', '.join(removed) or '-'}")
        return _report_reset(a.data, kind)
    elif a.cmd == "network-reset":
        print(network_reset(a.data))
    else:
        print(f"recovery request: {boot_request(a.data, a.boot)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
