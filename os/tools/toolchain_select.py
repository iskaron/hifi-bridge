#!/usr/bin/env python3
"""Select THE external toolchain archive a Buildroot build used, and verify it against Buildroot's pin (Python stdlib only; used by
scripts/os_source_bundle.sh).

    toolchain_select.py --show-info show-info.json --config .config --dl-dir DIR --buildroot DIR

Instead of "the first *.tar.xz in the download directory" (Opus review F6): the archive name comes from the build's own `make show-info`
(package toolchain-external-bootlin, its single download), must agree with the toolchain symbol of the build's .config
(BR2_TOOLCHAIN_EXTERNAL_BOOTLIN_<ARCH>_<LIBC>_<STABLE|BLEEDING_EDGE>=y, exactly one), must be a plain file of --dl-dir (other archives there are
ignored), and its sha256 must equal the entry of the pinned Buildroot checkout's toolchain-external-bootlin.hash for exactly that name.
Prints `<name><TAB><sha256><TAB><path>` and exits 0, otherwise a reason on stderr and exit 1."""
import argparse
import hashlib
import json
import os
import re
import sys

PKG = "toolchain-external-bootlin"
HASH_FILE = "toolchain/toolchain-external/toolchain-external-bootlin/toolchain-external-bootlin.hash"
SAFE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]*\.tar\.xz")


class Refused(Exception):
    pass


def download_name(show_info):
    pkg = show_info.get(PKG)
    if not isinstance(pkg, dict):
        raise Refused(f"show-info has no package {PKG}")
    dl = pkg.get("downloads")
    if not isinstance(dl, list) or len(dl) != 1 or not isinstance(dl[0], dict) or not isinstance(dl[0].get("source"), str):
        raise Refused(f"{PKG} must have exactly one download in show-info")
    name = dl[0]["source"]
    if not SAFE.fullmatch(name):
        raise Refused(f"unsafe or unexpected toolchain archive name {name!r}")
    return name


def config_prefix(config_text):
    """`<arch>--<libc>--<stable|bleeding-edge>-` from exactly one BR2_TOOLCHAIN_EXTERNAL_BOOTLIN_<ARCH>_<LIBC>_<KIND>=y symbol."""
    lines = config_text.splitlines()
    if "BR2_TOOLCHAIN_EXTERNAL_BOOTLIN=y" not in lines:
        raise Refused(".config does not select the Bootlin external toolchain")
    syms = [m.groups() for m in (re.fullmatch(r"BR2_TOOLCHAIN_EXTERNAL_BOOTLIN_([A-Z0-9]+)_(GLIBC|MUSL|UCLIBC)_(STABLE|BLEEDING_EDGE)=y", ln)
                                 for ln in lines) if m]
    if len(syms) != 1:
        raise Refused(f".config must select exactly one Bootlin toolchain variant, found {len(syms)}")
    arch, libc, kind = syms[0]
    return f"{arch.lower()}--{libc.lower()}--{kind.lower().replace('_', '-')}-"


def pinned_sha256(hash_text, name):
    found = [f[1].lower() for f in (ln.split() for ln in hash_text.splitlines() if not ln.lstrip().startswith("#"))
             if len(f) == 3 and f[0] == "sha256" and f[2] == name]
    if len(found) != 1:
        raise Refused(f"the pinned Buildroot hash file has {len(found)} sha256 entries for {name}, expected 1")
    return found[0]


def select(show_info_path, config_path, dl_dir, buildroot):
    try:
        with open(show_info_path) as f:
            name = download_name(json.load(f))
        with open(config_path, errors="replace") as f:
            prefix = config_prefix(f.read())
        if not name.startswith(prefix):
            raise Refused(f"show-info names {name}, the .config selects {prefix}*")
        path = os.path.join(dl_dir, name)
        if os.path.islink(path) or not os.path.isfile(path):
            raise Refused(f"{path} is not a regular file")
        with open(os.path.join(buildroot, HASH_FILE), errors="replace") as f:
            pin = pinned_sha256(f.read(), name)
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for b in iter(lambda: f.read(1 << 20), b""):
                h.update(b)
    except (OSError, ValueError) as e:
        raise Refused(str(e))
    if h.hexdigest() != pin:
        raise Refused(f"{name}: sha256 {h.hexdigest()} differs from Buildroot's pin {pin}")
    return name, pin, path


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    for k in ("show-info", "config", "dl-dir", "buildroot"):
        ap.add_argument("--" + k, required=True)
    a = ap.parse_args(argv)
    try:
        print("\t".join(select(a.show_info, a.config, a.dl_dir, a.buildroot)))
    except Refused as e:
        print(f"toolchain_select: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
