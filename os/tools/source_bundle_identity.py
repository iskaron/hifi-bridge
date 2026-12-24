#!/usr/bin/env python3
"""Bind a source bundle to the build output it describes (Python stdlib only; used by scripts/os_source_bundle.sh).

    source_bundle_identity.py --src-bridge DIR --built-bridge DIR --build-info FILE --version V --compatible C --variant release

--src-bridge    the bridge/ tree exported from the SOURCE commit (git archive), --built-bridge the tree Buildroot synced into
                $OUT/build/hifi-bridge-<version>/ from the working tree at build time.
Passes only if every source file exists in the build with identical bytes, the build has no other files than Buildroot's own
bookkeeping (dot files at the top level, empty tmp.* files) and build-info.json carries the stated version, compatible string and
variant. A commit that does not match the real build output is refused, never re-declared."""
import argparse
import hashlib
import json
import os
import sys


def tree(root):
    out = {}
    for dp, _dns, fns in os.walk(root):
        for fn in fns:
            p = os.path.join(dp, fn)
            out[os.path.relpath(p, root)] = p
    return out


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def check(src, built, info, version, compatible, variant):
    problems = []
    s, b = tree(src), tree(built)
    for rel, p in sorted(s.items()):
        if rel not in b:
            problems.append(f"missing in the build: {rel}")
        elif sha(p) != sha(b[rel]):
            problems.append(f"differs from the build: {rel}")
    for rel, p in sorted(b.items()):
        if rel in s or ("/" not in rel and rel.startswith(".")):
            continue
        if "/" not in rel and rel.startswith("tmp.") and os.path.getsize(p) == 0:
            continue
        problems.append(f"only in the build: {rel}")
    try:
        bi = json.load(open(info))
    except (OSError, ValueError) as e:
        return problems + [f"build-info.json unreadable: {e}"]
    for key, want in (("version", version), ("compatible", compatible), ("variant", variant)):
        if bi.get(key) != want:
            problems.append(f"build-info {key} is {bi.get(key)!r}, expected {want!r}")
    return problems


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    for k in ("src-bridge", "built-bridge", "build-info", "version", "compatible", "variant"):
        ap.add_argument("--" + k, required=True)
    a = ap.parse_args(argv)
    probs = check(a.src_bridge, a.built_bridge, a.build_info, a.version, a.compatible, a.variant)
    for p in probs[:40]:
        print("source_bundle_identity: " + p, file=sys.stderr)
    if probs:
        return 1
    print(f"source_bundle_identity: the bridge tree of the source commit equals the built tree ({len(tree(a.src_bridge))} files)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
