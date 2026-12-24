#!/usr/bin/env python3
"""List the external-toolchain runtime files that an image really contains (Python stdlib only; used by scripts/os_source_bundle.sh).

    toolchain_runtime.py --tc-listing FILE --tcdir NAME --packages packages-file-list.txt --target TARGET_DIR [--require NAME]...

A file counts as toolchain runtime if it lies directly in <target>/usr/lib, is named like a file of the toolchain sysroot
(lib, lib64, usr/lib in the toolchain tarball listing) and is not owned by a *real* package. Buildroot's packages-file-list.txt
(lines `package,./path`) records the external toolchain itself (`toolchain-external-*`, `toolchain`) in a clean build but not in an
incremental one; both forms must give the same answer, so those two owners are ignored, every other owner still removes the file.
Refuses (exit 1, message on stderr) an empty list and a list that misses a --require name (default: the glibc loader, libc, libgcc_s):
an incomplete list would silently under-declare the licence obligations of the source bundle."""
import argparse
import os
import re
import sys

DEFAULT_REQUIRED = ("ld-linux-aarch64.so.1", "libc.so.6", "libgcc_s.so.1")


def toolchain_names(listing_lines, tcdir):
    """Base names of the files in the toolchain sysroot's lib, lib64 and usr/lib (from `tar tJf` output)."""
    pat = re.compile("^" + re.escape(tcdir) + r"/aarch64-buildroot-linux-gnu/sysroot/(?:lib|lib64|usr/lib)/([^/]+)$")
    return {m.group(1) for m in (pat.match(ln.rstrip("\n")) for ln in listing_lines) if m}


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
    out = []
    lib = os.path.join(target, "usr", "lib")
    for fn in sorted(os.listdir(lib)):
        p = os.path.join(lib, fn)
        if (os.path.isfile(p) or os.path.islink(p)) and fn in names and f"usr/lib/{fn}" not in owned:
            out.append(f"/usr/lib/{fn}")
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
