#!/usr/bin/env python3
"""Compare a downloaded source tarball with the tree of an exactly named upstream git commit (Python stdlib + git; network needed).

    verify_upstream_tree.py --tarball FILE --url GIT_URL --commit 40-HEX --workdir EMPTY_DIR --report FILE

`git fetch --depth 1 <url> <commit>` into a fresh repository below --workdir, `git archive <commit>`, and a comparison with the tarball
(first path component stripped, which is the only difference a source mirror may legitimately introduce; a tarball with several top
directories, members outside it, duplicate/colliding paths or traversal is reported as NOT identical): same set of regular files,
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


class TarLayoutError(ValueError):
    """The tarball's structure is not a clean single-top-directory tree (a mirror's tarball never has these)."""


def _components(name):
    """Path components of a member name; '.' and empty components (a//b, ./a) are dropped, '..' and absolute names are refused."""
    if name.startswith("/") or "\0" in name:
        raise TarLayoutError(f"unsafe member name {name!r}")
    parts = [c for c in name.split("/") if c not in ("", ".")]
    if ".." in parts:
        raise TarLayoutError(f"path traversal in member name {name!r}")
    return parts


def entries(tf, strip):
    """{path: (kind, exec bit, sha256 or link target)} of the regular files and symlinks of an open tarfile.

    The first `strip` components must be ONE directory prefix shared by every member (a legitimate header of that root directory itself is
    accepted and ignored); anything else raises TarLayoutError instead of being dropped or merged silently: a member outside the prefix or a
    non-directory shorter than it (it would be lost by the strip), a second top directory, '..'/absolute names, the same path twice
    (also spelt differently, e.g. a/b and a//b or ./a/b), a path that is both a file/symlink and a directory or the parent of another entry."""
    out, dirs, seen, prefix = {}, set(), set(), None
    short = []
    for m in tf:
        if m.name == "pax_global_header" or m.type in (tarfile.XGLTYPE, tarfile.XHDTYPE):
            continue
        parts = _components(m.name)
        if len(parts) <= strip:
            if not m.isdir():
                raise TarLayoutError(f"non-directory member {m.name!r} is not below the {strip} stripped component(s): it would be lost")
            short.append((m.name, tuple(parts)))
            continue
        head = tuple(parts[:strip])
        if prefix is None:
            prefix = head
        elif head != prefix:
            raise TarLayoutError(f"member {m.name!r} is outside the single top directory {'/'.join(prefix)!r}")
        rel = "/".join(parts[strip:])
        if rel in seen:
            raise TarLayoutError(f"duplicate path {rel!r} (member {m.name!r})")
        seen.add(rel)
        if m.isdir():
            dirs.add(rel)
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
    for name, parts in short:       # a root-directory header must be (a prefix of) the top directory, not a second directory
        if prefix is not None and parts != prefix[:len(parts)]:
            raise TarLayoutError(f"directory header {name!r} is outside the single top directory {'/'.join(prefix)!r}")
    for rel in out:
        bits = rel.split("/")
        for i in range(1, len(bits)):
            if "/".join(bits[:i]) in out:
                raise TarLayoutError(f"{rel!r} lies below {'/'.join(bits[:i])!r}, which is a file or symlink")
    for d in dirs:
        if d in out:
            raise TarLayoutError(f"{d!r} is both a directory and a file/symlink")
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
        try:
            with tarfile.open(a.tarball) as tt:
                ours = entries(tt, a.strip)
        except TarLayoutError as e:        # the mirror's tarball is malformed: NOT identical (1), distinct from "could not verify" (3)
            rep = {"tarball": os.path.basename(a.tarball), "upstream_url": a.url, "commit": a.commit, "identical": False,
                   "differences": [f"tarball layout: {e}"], "differences_total": 1}
            with open(a.report, "w") as f:
                json.dump(rep, f, indent=1)
            print(json.dumps(rep, indent=1))
            return 1
    except (subprocess.CalledProcessError, RuntimeError, tarfile.TarError, TarLayoutError, OSError) as e:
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
