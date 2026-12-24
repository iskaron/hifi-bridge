#!/usr/bin/env python3
"""Compare a downloaded source tarball with the tree of an exactly named upstream git commit (Python stdlib + git; network needed).

    verify_upstream_tree.py --tarball FILE --url GIT_URL --commit 40-HEX --workdir EMPTY_DIR --report FILE

`git fetch --depth 1 <url> <commit>` into a fresh repository below --workdir, `git archive <commit>`, and a comparison with the tarball
(first path component stripped, which is the only difference a source mirror may legitimately introduce): same set of regular files,
same bytes (sha256), same executable bit, same symlink targets. The result is written to --report as JSON and printed. Exit 0 only if
the trees are identical, 1 if they differ, 3 if the upstream commit could not be fetched or read (then NOTHING is verified), 2 on bad arguments.

What this proves: the tarball content equals what the named commit of the named upstream repository contains. What it does not prove:
that the URL's operator is the upstream author, or anything about files that a mirror added outside the tree (they would show up as
differences here). The commit id is the independent pin; a tarball hash taken from the same mirror is not."""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tarfile


def entries(tf, strip):
    """{path: (kind, exec bit, sha256 or link target)} of the regular files and symlinks of an open tarfile."""
    out = {}
    for m in tf:
        parts = m.name.split("/")
        if m.isdir() or m.name == "pax_global_header" or m.type in (tarfile.XGLTYPE, tarfile.XHDTYPE):
            continue
        rel = "/".join(parts[strip:])
        if not rel:
            continue
        if m.issym():
            out[rel] = ("symlink", 0, m.linkname)
        elif m.isreg():
            h = hashlib.sha256()
            f = tf.extractfile(m)
            for b in iter(lambda: f.read(1 << 20), b""):
                h.update(b)
            out[rel] = ("file", 1 if m.mode & 0o111 else 0, h.hexdigest())
        else:
            out[rel] = (f"other-{m.type!r}", 0, "")
    return out


def compare(a, b):
    """Differences between two entry maps (a = tarball, b = git)."""
    diffs = [f"only in the tarball: {p}" for p in sorted(set(a) - set(b))]
    diffs += [f"only in the commit: {p}" for p in sorted(set(b) - set(a))]
    diffs += [f"differs: {p} (tarball {a[p]}, commit {b[p]})" for p in sorted(set(a) & set(b)) if a[p] != b[p]]
    return diffs


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    for k in ("tarball", "url", "commit", "workdir", "report"):
        ap.add_argument("--" + k, required=True)
    ap.add_argument("--strip", type=int, default=1)
    a = ap.parse_args(argv)
    if not re.fullmatch(r"[0-9a-f]{40}", a.commit) or not a.url.startswith("https://"):
        print("verify_upstream_tree: --commit must be 40 lower-case hex digits and --url https://", file=sys.stderr)
        return 2
    if os.path.exists(a.workdir) and os.listdir(a.workdir):
        print("verify_upstream_tree: --workdir must be empty or new", file=sys.stderr)
        return 2
    os.makedirs(a.workdir, exist_ok=True)
    git = ["git", "-C", a.workdir]
    try:
        subprocess.run(["git", "init", "-q", a.workdir], check=True)
        subprocess.run(git + ["fetch", "-q", "--depth", "1", a.url, a.commit], check=True)
        got = subprocess.run(git + ["rev-parse", "FETCH_HEAD^{commit}"], check=True, capture_output=True, text=True).stdout.strip()
        if got != a.commit:
            raise RuntimeError(f"fetched {got}, asked for {a.commit}")
        # a mirror's tarball is made by `git archive`; compare with the same
        proc = subprocess.Popen(git + ["archive", "--format=tar", a.commit], stdout=subprocess.PIPE)
        with tarfile.open(fileobj=proc.stdout, mode="r|") as tg:
            theirs = entries(tg, 0)
        if proc.wait() != 0:
            raise RuntimeError("git archive failed")
        with tarfile.open(a.tarball) as tt:
            ours = entries(tt, a.strip)
    except (subprocess.CalledProcessError, RuntimeError, tarfile.TarError, OSError) as e:
        print(f"verify_upstream_tree: could not verify: {e}", file=sys.stderr)
        return 3
    diffs = compare(ours, theirs)
    rep = {"tarball": os.path.basename(a.tarball), "upstream_url": a.url, "commit": a.commit, "files_in_tarball": len(ours),
           "files_in_commit": len(theirs), "identical": not diffs, "differences": diffs[:50], "differences_total": len(diffs)}
    with open(a.report, "w") as f:
        json.dump(rep, f, indent=1)
    print(json.dumps(rep, indent=1))
    return 0 if not diffs else 1


if __name__ == "__main__":
    sys.exit(main())
