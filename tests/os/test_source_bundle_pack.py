"""os/tools/pack_source_bundle.py (UNIT, generated fixtures): the public tar gets safe, consistent modes whatever the private bundle directory
looks like, inner upstream archives are carried byte-for-byte, and the written tar is verified against the directory (Opus final review L5)."""
import gzip
import hashlib
import os
import sys
import tarfile

import pytest

from oshelpers import REPO

sys.path.insert(0, os.path.join(REPO, "os", "tools"))
import generator_gate as GG  # noqa: E402
import pack_source_bundle as PK  # noqa: E402


def sha(b):
    return hashlib.sha256(b).hexdigest()


INNER = gzip.compress(b"inner upstream archive, must never be touched" * 100, mtime=0)


@pytest.fixture
def bundle(tmp_path):
    b = tmp_path / "bundle-x"
    (b / "toolchain").mkdir(parents=True)
    (b / "legal-info").mkdir()
    os.chmod(b, 0o700)
    os.chmod(b / "toolchain", 0o700)
    files = {"MANIFEST.json": (b"{}", 0o600), "SHA256SUMS": (b"x\n", 0o644), "hifi-bridge-abc.tar.gz": (INNER, 0o600),
             "toolchain/README.txt": (b"r", 0o664), "toolchain/run.sh": (b"#!/bin/sh\n", 0o750), "legal-info/a": (b"a", 0o4755),
             "legal-info/world": (b"w", 0o666)}
    for rel, (data, mode) in files.items():
        (b / rel).write_bytes(data)
        os.chmod(b / rel, mode)
    return b


def members(path):
    with tarfile.open(path) as t:
        return {m.name: m for m in t}


def test_modes_owner_and_top_directory_are_normalised(bundle, tmp_path):
    out = tmp_path / "out" / "x.tar"
    out.parent.mkdir()
    assert PK.main(["--src", str(bundle), "--out", str(out), "--name", "pub-name"]) == 0
    ms = members(out)
    assert sorted(ms) == sorted(["pub-name"] + [f"pub-name/{p}" for p in (
        "MANIFEST.json", "SHA256SUMS", "hifi-bridge-abc.tar.gz", "toolchain", "toolchain/README.txt", "toolchain/run.sh", "legal-info", "legal-info/a",
        "legal-info/world")])
    for n, m in ms.items():
        assert (m.uid, m.gid, m.uname, m.gname) == (0, 0, "", ""), n
        assert m.mode == (0o755 if m.isdir() or n.endswith(("run.sh", "legal-info/a")) else 0o644), (n, oct(m.mode))   # no 0600/0700/0666; 04755 -> 0755
    assert tarfile.open(out).extractfile("pub-name/hifi-bridge-abc.tar.gz").read() == INNER                 # inner archive unchanged
    assert (tmp_path / "out" / "x.tar.sha256").read_text() == f"{sha(out.read_bytes())}  x.tar\n"


def test_default_top_directory_is_the_bundle_name_and_listing_is_sorted(bundle, tmp_path):
    out = tmp_path / "y.tar"
    assert PK.main(["--src", str(bundle), "--out", str(out)]) == 0
    names = [m.name for m in tarfile.open(out)]
    assert names[0] == "bundle-x" and names[1:] == sorted(names[1:]) and {n.split("/")[0] for n in names} == {"bundle-x"}


@pytest.mark.parametrize("what", ["symlink", "hardlink", "fifo"])
def test_a_bundle_with_links_or_special_files_is_refused_and_nothing_is_written(bundle, tmp_path, what):
    if what == "symlink":
        os.symlink("MANIFEST.json", bundle / "l")
    elif what == "hardlink":
        os.link(bundle / "MANIFEST.json", bundle / "h")
    else:
        os.mkfifo(bundle / "f")
    out = tmp_path / "z.tar"
    assert PK.main(["--src", str(bundle), "--out", str(out)]) == 2
    assert not out.exists() and not (tmp_path / "z.tar.sha256").exists()


def test_an_existing_output_or_sidecar_is_never_overwritten(bundle, tmp_path):
    out = tmp_path / "o.tar"
    out.write_bytes(b"precious")
    assert PK.main(["--src", str(bundle), "--out", str(out)]) == 2 and out.read_bytes() == b"precious"
    out.unlink()
    (tmp_path / "o.tar.sha256").write_text("keep")
    assert PK.main(["--src", str(bundle), "--out", str(out)]) == 2 and (tmp_path / "o.tar.sha256").read_text() == "keep" and not out.exists()


def test_bad_arguments_exit_2(bundle, tmp_path):
    assert PK.main(["--src", str(bundle), "--out", str(bundle / "inside.tar")]) == 2          # output inside the source
    assert PK.main(["--src", str(bundle), "--out", str(tmp_path / "x.tgz")]) == 2
    assert PK.main(["--src", str(bundle), "--out", str(tmp_path / "x.tar"), "--name", "a/b"]) == 2
    assert PK.main(["--src", str(tmp_path / "missing"), "--out", str(tmp_path / "x.tar")]) == 2


def test_a_tar_that_differs_from_the_directory_is_detected_and_removed(bundle, tmp_path, monkeypatch):
    real = PK.write_tar

    def corrupt(src, out, top, items):
        d = real(src, out, top, items)
        # flip one byte of the last data block region of the written file: the read-back must notice
        with open(out, "r+b") as f:
            f.seek(1024 + 512)
            b = f.read(1)
            f.seek(1024 + 512)
            f.write(bytes([b[0] ^ 0xFF]))
        return d
    monkeypatch.setattr(PK, "write_tar", corrupt)
    out = tmp_path / "bad.tar"
    assert PK.main(["--src", str(bundle), "--out", str(out)]) == 1
    assert not out.exists() and not (tmp_path / "bad.tar.sha256").exists()


def test_verify_flags_unsafe_modes_owners_and_extra_members(bundle, tmp_path):
    items = PK.collect(str(bundle))
    bad = tmp_path / "evil.tar"
    with tarfile.open(bad, "w") as t:
        for name, mode, uid in (("bundle-x", 0o755, 0), ("bundle-x/MANIFEST.json", 0o600, 1000), ("bundle-x/../escape", 0o644, 0), ("other/x", 0o644, 0)):
            ti = tarfile.TarInfo(name)
            ti.mode, ti.uid = mode, uid
            if name == "bundle-x":
                ti.type = tarfile.DIRTYPE
            t.addfile(ti)
        t.addfile(tarfile.TarInfo("bundle-x/MANIFEST.json"))      # duplicate
    text = "\n".join(PK.verify(str(bad), str(bundle), "bundle-x", items))
    for needle in ("file mode 0o600", "owner 1000", "unsafe or foreign member name", "duplicate member", "missing in the tar"):
        assert needle in text


def test_the_generator_gate_accepts_the_packer_as_a_packaging_file():
    assert GG.allowed("os/tools/pack_source_bundle.py") and GG.allowed("tests/os/test_source_bundle_pack.py")
    assert not GG.allowed("os/tools/image_check.py") and not GG.allowed("os/tools/pack_source_bundle.sh")


# ---- L4: documentation must say what the script does (a copy, not hard links) -------------------------------------------------------

def test_docs_and_script_agree_that_legal_info_is_a_copy_not_hard_links():
    script = open(os.path.join(REPO, "scripts", "os_source_bundle.sh")).read()
    assert "cp -a \"$OUT/legal-info\" legal-info" in script and "cp -al" not in script and "--link" not in script \
        and not any(line.lstrip().startswith(("ln ", "cp -l")) for line in script.splitlines())
    for rel in ("scripts/os_source_bundle.sh", "docs/IMAGE_BUILD.md", "docs/IMAGE_LICENSING.md"):
        for n, line in enumerate(open(os.path.join(REPO, rel)).read().splitlines(), 1):
            if "legal-info" in line.lower() and "hard" in line.lower():
                assert "not hard" in line.lower(), f"{rel}:{n} still claims hard links: {line.strip()[:100]}"
    assert "HIFI_SOURCE_BUNDLE_TAR" in script and "pack_source_bundle.py" in script


# ---- I3 (documented limit) and I4 (exactly one glibc source directory) -------------------------------------------------------------------

def test_toolchain_runtime_inventories_only_files_directly_in_the_directories(tmp_path):
    """I3: the limit is documented and pinned: a file in a SUBDIRECTORY is not claimed as toolchain runtime (no invented ownership)."""
    import toolchain_runtime as TR
    t = tmp_path / "target"
    (t / "usr/lib/gconv").mkdir(parents=True)
    (t / "usr/lib/libc.so.6").write_bytes(b"x")
    (t / "usr/lib/gconv/UTF-16.so").write_bytes(b"x")
    names = {"usr/lib": {"libc.so.6", "UTF-16.so"}}
    assert TR.runtime_files(names, set(), str(t)) == ["/usr/lib/libc.so.6"]
    assert "KNOWN LIMIT" in TR.__doc__ and "subdirectories" in TR.__doc__
    assert "subdirectories" in open(os.path.join(REPO, "docs", "IMAGE_LICENSING.md")).read()


def _guard_snippet():
    lines = open(os.path.join(REPO, "scripts", "os_source_bundle.sh")).read().splitlines()
    a = next(i for i, ln in enumerate(lines) if ln.startswith("gl_dirs=("))
    b = next(i for i, ln in enumerate(lines) if ln.startswith('gl_dir="${gl_dirs[0]}"'))
    return "\n".join(lines[a:b + 1])


@pytest.mark.parametrize("dirs,ok", [([], False), (["glibc-2.41-70-gaaa"], True), (["glibc-2.41-70-gaaa", "glibc-2.40-gbbb"], False)])
def test_exactly_one_glibc_source_directory_is_required(tmp_path, dirs, ok):
    import subprocess
    (tmp_path / "toolchain/sources").mkdir(parents=True)
    (tmp_path / "toolchain/sources/gcc-final-14.3.0").mkdir()
    for d in dirs:
        (tmp_path / "toolchain/sources" / d).mkdir()
    r = subprocess.run(["bash", "-c", "set -euo pipefail\n" + _guard_snippet() + '\necho "picked=$gl_dir"'], cwd=tmp_path, capture_output=True, text=True)
    if ok:
        assert r.returncode == 0 and r.stdout.strip() == f"picked=toolchain/sources/{dirs[0]}"
    else:
        assert r.returncode == 1 and "expected exactly one" in r.stdout and "picked" not in r.stdout
    assert "head -n 1" not in open(os.path.join(REPO, "scripts", "os_source_bundle.sh")).read().split("gl_dirs=(")[1].split("gl_commit=")[0]


# ---- Opus R4 N2: the error cleanup removes only what THIS run created ------------------------------------------------------------------

def test_an_output_created_by_someone_else_after_the_existence_check_is_never_removed(bundle, tmp_path, monkeypatch):
    out = tmp_path / "late.tar"
    real = PK.collect

    def collect_then_race(src):
        items = real(src)
        out.write_bytes(b"created by someone else after the existence check")      # between lexists() and open(out, "xb")
        return items
    monkeypatch.setattr(PK, "collect", collect_then_race)
    assert PK.main(["--src", str(bundle), "--out", str(out)]) == 1
    assert out.read_bytes() == b"created by someone else after the existence check" and not (tmp_path / "late.tar.sha256").exists()


def test_a_sidecar_created_by_someone_else_during_a_failing_run_is_kept(bundle, tmp_path, monkeypatch):
    out, side = tmp_path / "bad.tar", tmp_path / "bad.tar.sha256"
    real = PK.write_tar

    def corrupt(src, o, top, items):
        d = real(src, o, top, items)
        side.write_text("foreign sidecar")
        with open(o, "r+b") as f:
            f.seek(1024 + 512)
            b = f.read(1)
            f.seek(1024 + 512)
            f.write(bytes([b[0] ^ 0xFF]))
        return d
    monkeypatch.setattr(PK, "write_tar", corrupt)
    assert PK.main(["--src", str(bundle), "--out", str(out)]) == 1
    assert not out.exists() and side.read_text() == "foreign sidecar"               # our own broken tar is gone, the foreign file stays


def test_an_output_swapped_for_another_file_before_the_cleanup_is_left_in_place(bundle, tmp_path, monkeypatch):
    out = tmp_path / "swap.tar"
    real = PK.write_tar

    def corrupt_and_swap(src, o, top, items):
        d = real(src, o, top, items)
        os.unlink(o)
        with open(o, "wb") as f:                                                     # a different file (new inode) under the same name
            f.write(b"foreign replacement")
        return d
    monkeypatch.setattr(PK, "write_tar", corrupt_and_swap)
    assert PK.main(["--src", str(bundle), "--out", str(out)]) == 1                  # verification fails: the content is not our tar
    assert out.read_bytes() == b"foreign replacement"


def test_an_output_replaced_by_a_symlink_is_not_followed_or_removed(bundle, tmp_path, monkeypatch):
    target = tmp_path / "precious.txt"
    target.write_text("precious")
    out = tmp_path / "link.tar"
    real = PK.write_tar

    def swap_link(src, o, top, items):
        d = real(src, o, top, items)
        os.unlink(o)
        os.symlink(str(target), o)
        return d
    monkeypatch.setattr(PK, "write_tar", swap_link)
    assert PK.main(["--src", str(bundle), "--out", str(out)]) == 1
    assert os.path.islink(out) and target.read_text() == "precious"                  # neither the link nor its target was removed


def test_a_sidecar_that_appears_before_it_is_written_keeps_the_foreign_file_and_removes_only_our_tar(bundle, tmp_path, monkeypatch):
    out, side = tmp_path / "ok.tar", tmp_path / "ok.tar.sha256"
    real = PK.verify

    def verify_then_race(*a, **k):
        r = real(*a, **k)
        side.write_text("foreign sidecar")
        return r
    monkeypatch.setattr(PK, "verify", verify_then_race)
    assert PK.main(["--src", str(bundle), "--out", str(out)]) == 1
    assert side.read_text() == "foreign sidecar" and not out.exists()


def test_a_good_run_is_unchanged_and_writes_a_matching_sidecar(bundle, tmp_path):
    out = tmp_path / "good.tar"
    assert PK.main(["--src", str(bundle), "--out", str(out)]) == 0
    assert out.exists() and (tmp_path / "good.tar.sha256").read_text().split()[0] == sha(out.read_bytes())
