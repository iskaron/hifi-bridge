"""os/tools/verify_upstream_tree.py (UNIT, in-memory tarballs; the git fetch itself needs the network and is exercised by the real bundle run)."""
import io
import os
import sys
import tarfile

import pytest

from oshelpers import REPO

sys.path.insert(0, os.path.join(REPO, "os", "tools"))
import verify_upstream_tree as VU  # noqa: E402


def tar_of(entries, prefix=""):
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w") as t:
        for name, (kind, data, mode) in entries.items():
            ti = tarfile.TarInfo(prefix + name)
            ti.mode = mode
            if kind == "file":
                ti.size = len(data)
                t.addfile(ti, io.BytesIO(data))
            else:
                ti.type = tarfile.SYMTYPE
                ti.linkname = data
                t.addfile(ti)
    raw.seek(0)
    return tarfile.open(fileobj=raw, mode="r")


BASE = {"a.c": ("file", b"int a;", 0o644), "run.sh": ("file", b"#!/bin/sh", 0o755), "l": ("link", "a.c", 0o777)}


def test_a_mirror_tarball_with_a_top_directory_equals_the_commit_tree():
    assert VU.compare(VU.entries(tar_of(BASE, "glibc-1.0/"), 1), VU.entries(tar_of(BASE), 0)) == []


@pytest.mark.parametrize("change,what", [
    (lambda e: e.update({"a.c": ("file", b"int b;", 0o644)}), "differs: a.c"),
    (lambda e: e.update({"run.sh": ("file", b"#!/bin/sh", 0o644)}), "differs: run.sh"),
    (lambda e: e.update({"l": ("link", "other", 0o777)}), "differs: l"),
    (lambda e: e.update({"extra.txt": ("file", b"x", 0o644)}), "only in the tarball: extra.txt"),
    (lambda e: e.pop("a.c"), "only in the commit: a.c")])
def test_every_difference_is_reported(change, what):
    mirror = dict(BASE)
    change(mirror)
    diffs = VU.compare(VU.entries(tar_of(mirror, "x/"), 1), VU.entries(tar_of(BASE), 0))
    assert diffs and what in diffs[0]


def test_bad_arguments_exit_2_without_touching_the_workdir(tmp_path, capsys):
    base = ["--tarball", "t", "--commit", "0" * 40, "--workdir", str(tmp_path / "w"), "--report", str(tmp_path / "r")]
    assert VU.main(base + ["--url", "http://insecure.example/x.git"]) == 2
    assert VU.main(["--tarball", "t", "--commit", "abc", "--url", "https://x/y.git", "--workdir", str(tmp_path / "w"), "--report", "r"]) == 2
    (tmp_path / "full").mkdir()
    (tmp_path / "full" / "f").write_text("x")
    assert VU.main(["--tarball", "t", "--commit", "0" * 40, "--url", "https://x/y.git", "--workdir", str(tmp_path / "full"), "--report", "r"]) == 2
    assert not (tmp_path / "w").exists() and (tmp_path / "full" / "f").read_text() == "x"


def test_an_unreachable_upstream_is_exit_3_not_a_pass(tmp_path, capsys):
    # a local, empty directory is no https URL, so git cannot fetch: NOT verified (3), never 0
    rc = VU.main(["--tarball", str(tmp_path / "none.tar"), "--commit", "1" * 40, "--url", "https://127.0.0.1:9/none.git",
                  "--workdir", str(tmp_path / "w"), "--report", str(tmp_path / "r.json")])
    assert rc == 3 and not (tmp_path / "r.json").exists()
