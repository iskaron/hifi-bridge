#!/usr/bin/env python3
"""Gate for a source bundle that is made by a LATER generator commit for an image built from an EARLIER source commit
(Python stdlib + git; used by scripts/os_source_bundle.sh).

    generator_gate.py --repo DIR --commit SOURCE --generator GENERATOR

Passes (exit 0) only if SOURCE and GENERATOR are full lower-case commit ids of this repository, SOURCE is an ancestor of GENERATOR, and the two
trees differ ONLY in files of the packaging itself: scripts/os_source_bundle.sh, the tools of os/tools/ that it runs, its tests
(tests/os/test_source_bundle*.py, tests/os/test_bootlin*.py) and docs/<name>.md. The comparison is a plain tree-to-tree `git diff --raw -z
--no-renames`: a rename shows up as delete + add and BOTH paths must be allowed, additions and deletions count like modifications, and an
entry that is a symlink, a gitlink (submodule) or changes its type, before or after, is refused. Anything else exits 2 with the reason.
SOURCE == GENERATOR needs no gate."""
import argparse
import os
import re
import subprocess
import sys

COMMIT = re.compile(r"[0-9a-f]{40}")
ALLOWED_EXACT = frozenset(["scripts/os_source_bundle.sh"] + [f"os/tools/{n}.py" for n in (
    "toolchain_runtime", "source_bundle_identity", "bootlin_sources", "verify_upstream_tree", "generator_gate", "toolchain_select",
    "sbom_check", "bundle_dest", "pack_source_bundle")])
ALLOWED_PATTERNS = (re.compile(r"tests/os/test_(source_bundle|bootlin)[A-Za-z0-9_]*\.py"), re.compile(r"docs/[A-Za-z0-9_.-]+\.md"))
REGULAR = ("000000", "100644", "100755")        # absent / regular file / executable


def allowed(path):
    return path in ALLOWED_EXACT or any(p.fullmatch(path) for p in ALLOWED_PATTERNS)


def git(repo, *args):
    env = dict(os.environ, GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_SYSTEM="/dev/null", GIT_CONFIG_NOSYSTEM="1", LC_ALL="C")
    return subprocess.run(["git", "-C", repo, "-c", "core.quotepath=off", *args], capture_output=True, env=env)


def check(repo, commit, generator):
    """List of reasons why the pair is refused (empty = accepted)."""
    for what, c in (("source commit", commit), ("generator commit", generator)):
        if not COMMIT.fullmatch(c or ""):
            return [f"the {what} must be a full 40-digit lower-case commit id"]
        if git(repo, "cat-file", "-e", c + "^{commit}").returncode != 0:
            return [f"unknown {what} {c}"]
    if commit == generator:
        return []
    if git(repo, "merge-base", "--is-ancestor", commit, generator).returncode != 0:
        return [f"the source commit is not an ancestor of the generator commit {generator[:12]}"]
    r = git(repo, "diff", "--raw", "-z", "--no-renames", "--no-textconv", "--no-ext-diff", "--ignore-submodules=none", commit, generator)
    if r.returncode != 0:
        return ["git diff failed: " + r.stderr.decode(errors="replace").strip()]
    parts = r.stdout.decode("utf-8", "surrogateescape").split("\0")
    problems = []
    i = 0
    while i + 1 < len(parts) and parts[i].startswith(":"):
        meta, path = parts[i][1:].split(), parts[i + 1]
        i += 2
        if len(meta) < 5:
            problems.append(f"cannot parse the diff entry for {path}")
            continue
        old_mode, new_mode, status = meta[0], meta[1], meta[4][0]
        if not allowed(path):
            problems.append(f"{status} {path}: not a packaging file")
        elif old_mode not in REGULAR or new_mode not in REGULAR:
            problems.append(f"{status} {path}: mode {old_mode} -> {new_mode} (only regular files are accepted)")
    if i + 1 < len(parts) and parts[i]:
        problems.append("unexpected git diff output")
    return problems


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    for k in ("repo", "commit", "generator"):
        ap.add_argument("--" + k, required=True)
    a = ap.parse_args(argv)
    problems = check(a.repo, a.commit, a.generator)
    for p in problems[:40]:
        print("generator_gate: " + p, file=sys.stderr)
    if problems:
        print("generator_gate: refused - only the packaging script, its tools, tests and docs/<name>.md may differ from the source commit", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
