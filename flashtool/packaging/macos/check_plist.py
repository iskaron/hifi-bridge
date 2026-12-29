#!/usr/bin/env python3
"""Fail unless the built .app is an ordinary foreground app (Dock, Cmd-Tab, menu bar) that starts the GUI.

PyInstaller adds LSBackgroundOnly=true when the last executable of the bundle is a console program (our write helper), so the
finished Info.plist is checked, not the spec. Usage: check_plist.py <Info.plist>
"""
from __future__ import annotations

import plistlib
import sys


def check(path: str) -> list[str]:
    with open(path, "rb") as f:
        info = plistlib.load(f)
    problems = [f"{key} must be false, is {info.get(key)!r}" for key in ("LSBackgroundOnly", "LSUIElement") if info.get(key) is not False]
    if info.get("CFBundleExecutable") != "hifi-bridge-flash":
        problems.append(f"CFBundleExecutable must be the GUI hifi-bridge-flash, is {info.get('CFBundleExecutable')!r}")
    return problems


if __name__ == "__main__":
    bad = check(sys.argv[1])
    for line in bad:
        print(line, file=sys.stderr)
    sys.exit(1 if bad else 0)
