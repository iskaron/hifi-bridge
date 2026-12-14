"""Removal of ALL Bluetooth bonds after a factory reset (DECISIONS #148).

The factory reset itself runs without access to BlueZ (console tool as the data owner, or the boot step before ``bluetoothd`` is up)
and the bond store ``/var/lib/bluetooth`` belongs to root. So the reset only records the request in the data directory; the bridge
service removes the bonds through BlueZ (``Adapter1.RemoveDevice``) at its next start. The request is cleared only when BlueZ
confirms that no bond is left; until then the bridge refuses phones and pairing and retries. Only an installation that owns the
host's Bluetooth does this (``appliance --own-bluetooth``, set by the appliance image's unit).
"""
from __future__ import annotations

import json
import os
import time

MARKER = "bond-wipe.json"


def _path(data_dir: str) -> str:
    return os.path.join(data_dir, MARKER)


def _sync_dir(data_dir: str) -> None:
    fd = os.open(data_dir, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def request(data_dir: str) -> None:
    """Record the wish durably. Raises OSError when it cannot be stored (the factory reset then fails instead of claiming success)."""
    os.makedirs(data_dir, mode=0o700, exist_ok=True)
    tmp = _path(data_dir) + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump({"requested_at": int(time.time())}, fh)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, _path(data_dir))
    _sync_dir(data_dir)


def pending(data_dir: str) -> bool:
    return os.path.lexists(_path(data_dir))             # the content does not matter: a damaged marker still means "remove"


def clear(data_dir: str) -> None:
    try:
        os.unlink(_path(data_dir))
    except FileNotFoundError:
        return
    _sync_dir(data_dir)
