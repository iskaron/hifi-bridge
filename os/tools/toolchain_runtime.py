#!/usr/bin/env python3
"""List the external-toolchain runtime files that an image really contains (Python stdlib only; used by scripts/os_source_bundle.sh).

    toolchain_runtime.py --tc-listing FILE --tcdir NAME --packages packages-file-list.txt --target TARGET_DIR [--require NAME]...

KNOWN LIMIT (Opus final review I3, documented, not extended): only files directly in those directories are inventoried, NOT files in their
subdirectories (e.g. usr/lib/gconv). Deciding who owns such a file needs more than the name match used here; claiming it would risk a wrong
ownership. For the rpi3_64 beta.1 image the toolchain sysroot has 2 such subdirectories and the target holds 0 files below them that no real
package owns (checked against packages-file-list.txt).

A file counts as toolchain runtime if it lies directly in <target>/usr/lib, usr/bin or usr/sbin, is named like a file of the matching
toolchain sysroot directory (lib, lib64, usr/lib -> usr/lib; usr/bin -> usr/bin; usr/sbin, sbin -> usr/sbin in the toolchain tarball
listing) and is not owned by a *real* package. This includes glibc's own tools that Buildroot installs from the external toolchain
(/usr/bin/ldd). Buildroot's packages-file-list.txt
(lines `package,./path`) records the external toolchain itself (`toolchain-external-*`, `toolchain`) in a clean build but not in an
incremental one; both forms must give the same answer, so those two owners are ignored, every other owner still removes the file.
Refuses (exit 1, message on stderr) an empty list and a list that misses a --require name (default: the glibc loader, libc, libgcc_s):
an incomplete list would silently under-declare the licence obligations of the source bundle."""
import argparse
import os
import re
import sys

DEFAULT_REQUIRED = ("ld-linux-aarch64.so.1", "libc.so.6", "libgcc_s.so.1", "ldd")
# toolchain sysroot directory -> directory of the target it is installed into
SYSROOT_DIRS = {"lib": "usr/lib", "lib64": "usr/lib", "usr/lib": "usr/lib", "usr/bin": "usr/bin", "usr/sbin": "usr/sbin", "sbin": "usr/sbin"}


def toolchain_names(listing_lines, tcdir):
    """{target directory: base names} of the files in the toolchain sysroot's lib, lib64, usr/lib, usr/bin, usr/sbin, sbin (from `tar tJf`)."""
    pat = re.compile("^" + re.escape(tcdir) + r"/aarch64-buildroot-linux-gnu/sysroot/(lib|lib64|usr/lib|usr/bin|usr/sbin|sbin)/([^/]+)$")
    out = {}
    for ln in listing_lines:
        m = pat.match(ln.rstrip("\n"))
        if m:
            out.setdefault(SYSROOT_DIRS[m.group(1)], set()).add(m.group(2))
    return out


def is_toolchain_owner(name):
    return name == "toolchain" or name.startswith("toolchain-external")


def owned_by_real_packages(packages_lines):
    """Paths (without leading ./) owned by a package that is not the toolchain itself."""
    owned = set()
    for ln in packages_lines:
        pkg, _, path = ln.rstrip("\n").partition(",")
        if path and not is_toolchain_owner(pkg):
            owned.add(path[2:] if path.startswith("./") else path)
    return owned


def runtime_files(names, owned, target):
    """Sorted /<dir>/<name> paths of target files named like a sysroot file of the same directory and owned by no real package."""
    out = []
    for d in sorted(names):
        full = os.path.join(target, d)
        if not os.path.isdir(full) or os.path.islink(full):
            continue
        for fn in sorted(os.listdir(full)):
            p = os.path.join(full, fn)
            if (os.path.isfile(p) or os.path.islink(p)) and fn in names[d] and f"{d}/{fn}" not in owned:
                out.append(f"/{d}/{fn}")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--tc-listing", required=True)
    ap.add_argument("--tcdir", required=True)
    ap.add_argument("--packages", required=True)
    ap.add_argument("--target", required=True)
    ap.add_argument("--require", action="append", default=None)
    a = ap.parse_args(argv)
    names = toolchain_names(open(a.tc_listing, errors="replace"), a.tcdir)
    owned = owned_by_real_packages(open(a.packages, errors="replace"))
    files = runtime_files(names, owned, a.target)
    if not files:
        print("toolchain_runtime: no toolchain runtime files found in the target", file=sys.stderr)
        return 1
    have = {f.rsplit("/", 1)[1] for f in files}
    missing = [r for r in (a.require or DEFAULT_REQUIRED) if r not in have]
    if missing:
        print(f"toolchain_runtime: incomplete runtime list, missing {', '.join(missing)}", file=sys.stderr)
        return 1
    print("\n".join(files))
    return 0


if __name__ == "__main__":
    sys.exit(main())
