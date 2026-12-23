"""Environment of a packaged (PyInstaller) build.

The bootloader puts the package's own library folder into LD_LIBRARY_PATH, and every program the tool starts would inherit it: lsblk and
umount (the helper), pkexec and the browser (the GUI) would load the BUNDLED libmount/libblkid/libcrypto instead of the system's and can
fail on a newer distribution. The running process does not need the variable any more, so the entry points restore the user's value."""
from __future__ import annotations

import os
import sys


def restore_library_path(env=os.environ, frozen: bool | None = None, platform: str = sys.platform) -> None:
    frozen = getattr(sys, "frozen", False) if frozen is None else frozen
    if not (frozen and platform.startswith("linux")):
        return
    original = env.pop("LD_LIBRARY_PATH_ORIG", None)       # the bootloader's copy of the user's own value, if there was one
    if original is None:
        env.pop("LD_LIBRARY_PATH", None)
    else:
        env["LD_LIBRARY_PATH"] = original
