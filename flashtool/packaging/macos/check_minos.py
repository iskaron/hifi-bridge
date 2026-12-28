#!/usr/bin/env python3
"""Fail if any Mach-O file in a macOS .app needs a newer macOS than LSMinimumSystemVersion (runs on a Mac, uses `vtool`).

The build runner may be newer than the oldest supported macOS; this keeps the declared minimum true whatever it is.
Usage: check_minos.py <app> <minimum>
"""
from __future__ import annotations

import pathlib
import subprocess
import sys

MAGIC = (b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xca\xfe\xba\xbf")


def version(text: str) -> tuple[int, ...]:
    parts = [int(x) for x in text.split(".")]
    return tuple(parts + [0] * (3 - len(parts)))


def vtool(path: str) -> str:
    return subprocess.run(["vtool", "-show-build", path], check=True, capture_output=True, text=True).stdout


def needed(output: str) -> list[str]:
    """The minimum macOS of every architecture: LC_BUILD_VERSION says `minos`, the older LC_VERSION_MIN_MACOSX says `version`."""
    found, old = [], False
    for line in output.splitlines():
        words = line.split()
        if len(words) != 2:
            continue
        if words[0] == "cmd":
            old = words[1] == "LC_VERSION_MIN_MACOSX"
        elif words[0] == "minos" or (old and words[0] == "version"):
            found.append(words[1])
    return found


def check(app: str, minimum: str, show=vtool) -> list[str]:
    """Problems, empty if every Mach-O file runs on `minimum`. A file without a readable minimum is a problem too."""
    problems, count = [], 0
    for path in sorted(pathlib.Path(app).rglob("*")):
        if path.is_symlink() or not path.is_file():
            continue
        with open(path, "rb") as f:
            if f.read(4) not in MAGIC:
                continue
        count += 1
        versions = needed(show(str(path)))
        if not versions:
            problems.append(f"{path}: no minimum macOS found")
        problems += [f"{path}: needs macOS {v}" for v in versions if version(v) > version(minimum)]
    if not count:
        problems.append(f"{app}: no Mach-O file found")
    else:
        print(f"checked {count} Mach-O files against macOS {minimum}")
    return problems


if __name__ == "__main__":
    bad = check(sys.argv[1], sys.argv[2])
    for line in bad:
        print(line, file=sys.stderr)
    sys.exit(1 if bad else 0)
