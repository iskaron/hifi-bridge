"""A factory reset while the bridge service is running (DECISIONS #150).

The running service holds old settings in memory and could write them back. So:

* the service holds an exclusive lock on ``service.lock`` for its lifetime; the file says whether it runs on the dedicated
  appliance (``--own-bluetooth``);
* a factory reset made under that lock leaves ``reset-finish.json`` (state ``running``, then ``done`` after success);
* on the appliance the service sees ``done`` and exits; the supervisor restarts it. Elsewhere nothing is restarted;
* whoever starts next (service or boot step) repeats the deletion BEFORE anything reads the data, which removes whatever the old
  process still wrote, and then drops the request.

A reset from the boot partition happens before any service runs: no lock, no request, no restart.
"""
from __future__ import annotations

import fcntl
import json
import os
import time

LOCK, REQUEST = "service.lock", "reset-finish.json"
APPLIANCE, SHARED = "appliance", "shared"


class ServiceLock:
    def __init__(self, data_dir: str):
        self.path = os.path.join(data_dir, LOCK)
        self.fh = None

    def acquire(self, kind: str, timeout: float = 5.0) -> bool:
        """False when another process keeps it (a reset tool only holds it for an instant)."""
        os.makedirs(os.path.dirname(self.path), mode=0o700, exist_ok=True)
        fh = os.fdopen(os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600), "r+")
        end = time.monotonic() + timeout
        while True:
            try:
                fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() >= end:
                    fh.close()
                    return False
                time.sleep(0.05)
        if fh.read() != kind:                               # written only when it changes (no write per start, DECISIONS #121)
            fh.seek(0)
            fh.truncate()
            fh.write(kind)
            fh.flush()
        self.fh = fh
        return True

    def release(self) -> None:
        if self.fh is not None:
            self.fh.close()                                 # closing drops the lock
            self.fh = None


def running(data_dir: str) -> str | None:
    """``appliance`` or ``shared`` while a bridge service holds the data directory, else None."""
    try:
        fh = open(os.path.join(data_dir, LOCK))
    except FileNotFoundError:
        return None
    with fh:
        try:
            fcntl.flock(fh, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except OSError:
            return APPLIANCE if fh.read() == APPLIANCE else SHARED
        return None


def mark(data_dir: str, state: str, ident: str) -> None:
    path = os.path.join(data_dir, REQUEST)
    fd = os.open(path + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump({"state": state, "id": ident}, fh)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(path + ".tmp", path)


def request(data_dir: str) -> dict | None:
    """The pending request; a damaged file counts as an interrupted one."""
    try:
        with open(os.path.join(data_dir, REQUEST)) as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return {}


def clear(data_dir: str) -> None:
    try:
        os.unlink(os.path.join(data_dir, REQUEST))
    except FileNotFoundError:
        pass
