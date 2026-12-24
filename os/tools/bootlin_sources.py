#!/usr/bin/env python3
"""Fetch the corresponding source and licence files of the Bootlin toolchain's RUNTIME components (Python stdlib only; network needed).

    bootlin_sources.py --summary summary.csv --dest DIR [--base URL]

The toolchain tarball's summary.csv names every component with version and source archive. The image takes its runtime files from
glibc (LGPL-2.1+) and gcc-final (libgcc_s, libstdc++, libatomic, libgomp: GPL-3.0+ with the GCC Runtime Library Exception 3.1), so exactly
those two components are mirrored from Bootlin's published directories `sources/<package>-<version>/` and `licenses/<package>-<version>/`
into DIR/sources/... and DIR/licenses/...: every file of the directory (archive, patches, series). Every download is checked against the
announced Content-Length and the archives are read to the end (tar integrity). Nothing is guessed: a missing directory, an archive that the
summary names but the directory lacks, or a size mismatch is an error (exit 1)."""
import argparse
import csv
import io
import os
import re
import sys
import tarfile
import urllib.request

BASE = "https://toolchains.bootlin.com/downloads/releases"
RUNTIME_PACKAGES = ("glibc", "gcc-final")


def plan(summary_text):
    """[(directory name, source archive, [licence files])] for the runtime packages, from summary.csv (rows of one package are merged)."""
    out = {}
    for row in csv.DictReader(io.StringIO(summary_text)):
        pkg = row["PACKAGE"]
        if pkg not in RUNTIME_PACKAGES:
            continue
        key = f"{pkg}-{row['VERSION']}"
        ent = out.setdefault(key, {"archive": row["SOURCE ARCHIVE"], "licences": []})
        if ent["archive"] != row["SOURCE ARCHIVE"]:
            raise ValueError(f"{key}: two different source archives in summary.csv")
        for lic in row["LICENSE FILES"].split():
            if lic not in ent["licences"]:
                ent["licences"].append(lic)
    missing = [p for p in RUNTIME_PACKAGES if not any(k.startswith(p + "-") for k in out)]
    if missing:
        raise ValueError("summary.csv has no row for " + ", ".join(missing))
    return [(k, v["archive"], sorted(v["licences"])) for k, v in sorted(out.items())]


def index_files(html):
    """File names linked from an Apache directory index (no sort links, no sub-directories, no parent)."""
    return [h for h in re.findall(r'href="([^"?/][^"?]*)"', html) if not h.endswith("/")]


def fetch(url, dest):
    with urllib.request.urlopen(url, timeout=120) as r, open(dest, "wb") as f:
        want = int(r.headers.get("Content-Length", "-1"))
        n = 0
        while True:
            b = r.read(1 << 20)
            if not b:
                break
            f.write(b)
            n += len(b)
    if want >= 0 and n != want:
        raise IOError(f"{url}: got {n} bytes, announced {want}")
    if n == 0:
        raise IOError(f"{url}: empty")
    return n


def check_archive(path):
    if re.search(r"\.tar(\.(gz|xz|bz2))?$|\.tgz$", path):
        with tarfile.open(path) as t:
            for _ in t:
                pass


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--summary", required=True)
    ap.add_argument("--dest", required=True)
    ap.add_argument("--base", default=BASE)
    a = ap.parse_args(argv)
    try:
        items = plan(open(a.summary, errors="replace").read())
        for key, archive, lics in items:
            for kind in ("sources", "licenses"):
                url = f"{a.base}/{kind}/{key}/"
                with urllib.request.urlopen(url, timeout=60) as r:
                    names = index_files(r.read().decode("utf-8", "replace"))
                if kind == "sources" and archive not in names:
                    raise IOError(f"{url} does not list the source archive {archive}")
                if kind == "licenses":
                    lost = [lic for lic in lics if lic not in names]
                    if lost:
                        raise IOError(f"{url} lacks licence files {lost}")
                d = os.path.join(a.dest, kind, key)
                os.makedirs(d, exist_ok=True)
                for n in names:
                    p = os.path.join(d, n)
                    size = fetch(url + n, p)
                    check_archive(p)
                    print(f"bootlin_sources: {kind}/{key}/{n} {size} bytes")
    except (OSError, ValueError, tarfile.TarError) as e:
        print(f"bootlin_sources: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
