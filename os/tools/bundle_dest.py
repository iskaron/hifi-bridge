#!/usr/bin/env python3
"""Create the destination directory of a source bundle: NEW, mode 0700, never an existing path (stdlib only; used by scripts/os_source_bundle.sh).

    bundle_dest.py --root DIR --name NAME

NAME must be a plain name ([A-Za-z0-9._-], not starting with `.`, no separators). DIR (created 0700 if missing) must not be a symlink. The
directory DIR/NAME is made with a single mkdir, so an existing directory, file or (dangling) symlink of that name is refused instead of
replaced or followed. Prints the path; exit 2 with a reason otherwise. Nothing is ever removed."""
import argparse
import os
import re
import sys


def make(root, name):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,120}", name or ""):
        raise ValueError(f"bad bundle name {name!r}")
    if os.path.islink(root):
        raise ValueError(f"{root} is a symlink")
    os.makedirs(root, mode=0o700, exist_ok=True)
    if not os.path.isdir(root):
        raise ValueError(f"{root} is not a directory")
    path = os.path.join(os.path.realpath(root), name)
    try:
        os.mkdir(path, 0o700)
    except FileExistsError:
        raise ValueError(f"{path} exists - choose a new name (nothing is replaced)")
    os.chmod(path, 0o700)
    return path


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--root", required=True)
    ap.add_argument("--name", required=True)
    a = ap.parse_args(argv)
    try:
        print(make(a.root, a.name))
    except (OSError, ValueError) as e:
        print(f"bundle_dest: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
