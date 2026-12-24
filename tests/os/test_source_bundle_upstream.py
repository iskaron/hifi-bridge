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


# ---- M1 (Opus final review): the strip must neither lose nor merge paths -----------------------------------------------------------

def raw_tar(members):
    """members: [(name, type, data)] written in this order, no normalisation (tarfile.open(mode='w') keeps duplicate/odd names)."""
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w") as t:
        for name, typ, data in members:
            ti = tarfile.TarInfo(name)
            ti.type = typ
            ti.mode = 0o755 if typ == tarfile.DIRTYPE else 0o644
            if typ == tarfile.REGTYPE:
                ti.size = len(data)
                t.addfile(ti, io.BytesIO(data))
            else:
                if typ in (tarfile.SYMTYPE, tarfile.LNKTYPE):
                    ti.linkname = data
                t.addfile(ti)
    raw.seek(0)
    return tarfile.open(fileobj=raw, mode="r")


F, D, S = tarfile.REGTYPE, tarfile.DIRTYPE, tarfile.SYMTYPE


def test_legitimate_root_directory_headers_are_accepted_and_ignored():
    for root in ("top/", "top", "./top/", "./"):
        members = [(root, D, b""), ("top/a.c", F, b"x"), ("top/sub/", D, b""), ("top/sub/b.c", F, b"y")]
        if root == "./":
            members = [("./", D, b"")] + members          # "./" next to a real top directory: still only a header of the root
        got = VU.entries(raw_tar(members), 1)
        assert sorted(got) == ["a.c", "sub/b.c"], root
    # a git-archive style tree (strip 0) with a pax header and a '.'-less layout
    assert sorted(VU.entries(raw_tar([("a.c", F, b"x"), ("d/", D, b""), ("d/e", F, b"y")]), 0)) == ["a.c", "d/e"]


def test_dot_slash_prefixed_members_are_normalised_not_duplicated():
    got = VU.entries(raw_tar([("./top/a.c", F, b"x"), ("./top/sub/b.c", F, b"y")]), 1)
    assert sorted(got) == ["a.c", "sub/b.c"]


@pytest.mark.parametrize("members,why", [
    ([("README", F, b"lost by the old strip"), ("top/a.c", F, b"x")], "non-directory member"),          # was silently dropped
    ([("top/a.c", F, b"x"), ("other/b.c", F, b"y")], "outside the single top directory"),            # was merged into one tree
    ([("top/a.c", F, b"x"), ("other/", D, b"")], "directory header"),                                 # second top directory, empty
    ([("top/a.c", F, b"x"), ("top/a.c", F, b"changed")], "duplicate path"),                           # was: last one wins
    ([("top/a.c", F, b"x"), ("top//a.c", F, b"changed")], "duplicate path"),                          # same path, other spelling
    ([("top/a.c", F, b"x"), ("top/./a.c", F, b"changed")], "duplicate path"),
    ([("top/a.c", F, b"x"), ("top/a.c", S, "b")], "duplicate path"),
    ([("top/d/", D, b""), ("top/d/", D, b"")], "duplicate path"),
    ([("top/../a.c", F, b"x")], "traversal"),
    ([("top/a/../../b.c", F, b"x")], "traversal"),
    ([("/etc/passwd", F, b"x")], "unsafe member name"),
    ([("top/a", F, b"x"), ("top/a/b", F, b"y")], "is a file or symlink"),                              # file and directory with one name
    ([("top/a", S, "elsewhere"), ("top/a/b", F, b"y")], "is a file or symlink"),                       # write-through-symlink shape
    ([("top/a", F, b"x"), ("top/a/", D, b"")], "duplicate path"),
])
def test_malformed_tarball_layouts_are_refused(members, why):
    with pytest.raises(VU.TarLayoutError, match=why):
        VU.entries(raw_tar(members), 1)


def test_strip_zero_refuses_traversal_and_duplicates_too():
    with pytest.raises(VU.TarLayoutError):
        VU.entries(raw_tar([("a", F, b"1"), ("a", F, b"2")]), 0)
    with pytest.raises(VU.TarLayoutError):
        VU.entries(raw_tar([("../a", F, b"1")]), 0)


def test_hardlink_members_stay_visible_as_differences():
    got = VU.entries(raw_tar([("top/a", F, b"x"), ("top/b", tarfile.LNKTYPE, "top/a")]), 1)
    assert got["b"][0].startswith("other-")
    assert VU.compare(got, VU.entries(raw_tar([("a", F, b"x"), ("b", F, b"x")]), 0))


def test_a_malformed_tarball_is_not_identical_exit_1_with_a_report(tmp_path, monkeypatch):
    """main(): a layout error in the tarball is a verdict (1, report says not identical), never 0 and never 'could not verify' (3)."""
    tarball = tmp_path / "bad.tar"
    with tarfile.open(tarball, "w") as t:
        for n in ("top/a.c", "top/a.c"):
            ti = tarfile.TarInfo(n)
            ti.size = 1
            t.addfile(ti, io.BytesIO(b"x"))
    git_tar = io.BytesIO()
    with tarfile.open(fileobj=git_tar, mode="w") as t:
        ti = tarfile.TarInfo("a.c")
        ti.size = 1
        t.addfile(ti, io.BytesIO(b"x"))
    git_tar.seek(0)

    class Done:
        def __init__(self, out=""):
            self.stdout = out

    class Proc:
        stdout = git_tar

        def wait(self):
            return 0

    def fake_run(cmd, **kw):
        return Done("a" * 40 + "\n")

    monkeypatch.setattr(VU.subprocess, "run", fake_run)
    monkeypatch.setattr(VU.subprocess, "Popen", lambda *a, **k: Proc())
    rep = tmp_path / "r.json"
    rc = VU.main(["--tarball", str(tarball), "--commit", "a" * 40, "--url", "https://x/y.git", "--workdir", str(tmp_path / "w"), "--report", str(rep)])
    assert rc == 1
    import json
    r = json.loads(rep.read_text())
    assert r["identical"] is False and "duplicate path" in r["differences"][0]
