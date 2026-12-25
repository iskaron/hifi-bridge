"""Source-bundle packaging tools (UNIT, generated fixtures only): os/tools/toolchain_runtime.py and os/tools/source_bundle_identity.py.

Regression for the 1.0.0-beta.1 source bundle: a CLEAN Buildroot build records the external Bootlin toolchain in
packages-file-list.txt (`toolchain-external-bootlin,./usr/lib/libc.so.6`, 22 paths), an incremental one does not. The old script treated
every recorded file as owned by a package and found no toolchain runtime at all ("no toolchain runtime files found in the target")."""
import json
import os
import sys

import pytest

from oshelpers import REPO

sys.path.insert(0, os.path.join(REPO, "os", "tools"))
import source_bundle_identity as SI  # noqa: E402
import toolchain_runtime as TR  # noqa: E402

TCDIR = "aarch64--glibc--stable-2025.08-1"
SYSROOT = f"{TCDIR}/aarch64-buildroot-linux-gnu/sysroot"
RUNTIME = ["ld-linux-aarch64.so.1", "libc.so.6", "libgcc_s.so.1", "libm.so.6", "libstdc++.so.6", "libatomic.so.1"]
LISTING = [f"{TCDIR}/README.txt", f"{SYSROOT}/usr/bin/ldd", f"{SYSROOT}/usr/bin/getconf", f"{SYSROOT}/usr/bin/", f"{SYSROOT}/sbin/ldconfig", f"{SYSROOT}/usr/lib/", f"{SYSROOT}/usr/lib/crtn.o", f"{SYSROOT}/usr/include/stdio.h",
           f"{SYSROOT}/usr/lib/subdir/libnot.so"] + [f"{SYSROOT}/lib/{n}" for n in RUNTIME] + [f"{SYSROOT}/lib64/libc.so.6"]


def make_target(tmp, extra=(), runtime=RUNTIME, with_ldd=True):
    lib = tmp / "target" / "usr" / "lib"
    lib.mkdir(parents=True)
    for n in list(runtime) + ["libglib-2.0.so.0", "libbluetooth.so.3"] + list(extra):
        (lib / n).write_text("x")
    (tmp / "target" / "usr" / "bin").mkdir()
    for n in (["ldd"] if with_ldd else []) + ["busybox", "python3"]:        # python3: not a toolchain name; busybox: owned by a real package
        (tmp / "target" / "usr" / "bin" / n).write_text("x")
    (lib / "libc-link.so").symlink_to("libc.so.6")
    (lib / "subdir").mkdir()
    return tmp / "target"


def run(tmp, packages, target, *extra):
    listing = tmp / "listing"
    listing.write_text("\n".join(LISTING) + "\n")
    pk = tmp / "packages-file-list.txt"
    pk.write_text("\n".join(packages) + ("\n" if packages else ""))
    return TR.main(["--tc-listing", str(listing), "--tcdir", TCDIR, "--packages", str(pk), "--target", str(target), *extra])


INCREMENTAL = ["glib2,./usr/lib/libglib-2.0.so.0", "bluez5_utils,./usr/lib/libbluetooth.so.3", "busybox,./bin/busybox"]
CLEAN = INCREMENTAL + [f"toolchain-external-bootlin,./usr/lib/{n}" for n in RUNTIME] + ["toolchain-external-bootlin,./usr/bin/ldd",
                                                                                         "toolchain,./etc/nsswitch.conf"]


@pytest.mark.parametrize("name,packages", [("incremental build: toolchain not recorded", INCREMENTAL),
                                           ("clean build: toolchain-external-bootlin records its files", CLEAN)])
def test_runtime_list_is_the_same_with_and_without_toolchain_ownership(tmp_path, capsys, name, packages):
    assert run(tmp_path, packages, make_target(tmp_path)) == 0
    # 7 files: the 6 library files in /usr/lib and glibc's /usr/bin/ldd (Opus review F7: ldd was missing, 21 -> 22 paths in the real image)
    assert sorted(capsys.readouterr().out.split()) == sorted(["/usr/bin/ldd"] + ["/usr/lib/" + n for n in RUNTIME])


def test_files_owned_by_a_real_package_are_not_toolchain_runtime(tmp_path, capsys):
    # libm.so.6 is (wrongly) also claimed by a real package, the toolchain claims it too: the real owner wins
    packages = CLEAN + ["somepkg,./usr/lib/libm.so.6"]
    assert run(tmp_path, packages, make_target(tmp_path)) == 0
    out = capsys.readouterr().out.split()
    assert "/usr/lib/libm.so.6" not in out and "/usr/lib/libc.so.6" in out and "/usr/bin/ldd" in out
    assert "/usr/lib/libglib-2.0.so.0" not in out and "/usr/lib/libc-link.so" not in out      # not a toolchain name, not listed


def test_ldd_owned_by_a_real_package_is_not_toolchain_runtime(tmp_path, capsys):
    packages = CLEAN + ["busybox,./usr/bin/ldd"]
    target = make_target(tmp_path)
    assert run(tmp_path, packages, target) == 1           # ldd is required by default: owned by a real package -> incomplete
    assert "missing ldd" in capsys.readouterr().err
    assert run(tmp_path, packages, target, "--require", "libc.so.6") == 0
    assert "/usr/bin/ldd" not in capsys.readouterr().out.split()


def test_tools_that_are_not_in_the_target_or_not_in_the_sysroot_are_not_listed(tmp_path, capsys):
    assert run(tmp_path, CLEAN, make_target(tmp_path)) == 0
    out = capsys.readouterr().out.split()
    assert not any(x in out for x in ("/usr/bin/getconf", "/usr/bin/busybox", "/usr/bin/python3", "/usr/sbin/ldconfig"))


def test_an_empty_runtime_list_is_refused(tmp_path, capsys):
    target = make_target(tmp_path, runtime=[], with_ldd=False)
    assert run(tmp_path, INCREMENTAL, target) == 1
    assert "no toolchain runtime files" in capsys.readouterr().err


def test_runtime_files_all_owned_by_real_packages_are_refused(tmp_path, capsys):
    assert run(tmp_path, [f"somepkg,./usr/lib/{n}" for n in RUNTIME], make_target(tmp_path)) == 1


@pytest.mark.parametrize("missing", ["ld-linux-aarch64.so.1", "libc.so.6", "libgcc_s.so.1", "ldd"])
def test_an_incomplete_runtime_list_is_refused(tmp_path, capsys, missing):
    target = make_target(tmp_path, runtime=[n for n in RUNTIME if n != missing], with_ldd=missing != "ldd")
    assert run(tmp_path, CLEAN, target) == 1
    assert missing in capsys.readouterr().err


def test_required_names_can_be_chosen(tmp_path):
    assert run(tmp_path, CLEAN, make_target(tmp_path, runtime=["libm.so.6"], with_ldd=False), "--require", "libm.so.6") == 0


# ---- build identity -------------------------------------------------------------------------------------------------------------

def tree(root, files):
    for rel, data in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(data)
    return root


SRC = {"LICENSE": "agpl", "btbridge/__init__.py": '__version__ = "1.0.0-beta.1"\n', "btbridge/core/a.py": "a=1\n"}
INFO = {"version": "1.0.0-beta.1", "compatible": "hifi-bridge-rpi3", "variant": "release"}


def ident(tmp, built_files, info=INFO, src_files=SRC, version="1.0.0-beta.1", compat="hifi-bridge-rpi3", variant="release"):
    src = tree(tmp / "src", src_files)
    built = tree(tmp / "built", built_files)
    (tmp / "build-info.json").write_text(json.dumps(info))
    return SI.check(str(src), str(built), str(tmp / "build-info.json"), version, compat, variant)


def test_identical_tree_with_buildroot_bookkeeping_matches(tmp_path):
    built = {**SRC, ".stamp_built": "", ".files-list.txt": "x", "tmp.AbC123": ""}
    assert ident(tmp_path, built) == []


@pytest.mark.parametrize("what,built,expect", [
    ("modified", {**SRC, "btbridge/core/a.py": "a=2\n"}, "differs"),
    ("missing", {k: v for k, v in SRC.items() if k != "LICENSE"}, "missing"),
    ("extra", {**SRC, "btbridge/evil.py": "1"}, "only in the build")])
def test_modified_missing_and_extra_files_are_refused(tmp_path, what, built, expect):
    assert any(expect in p for p in ident(tmp_path, built))


def test_non_empty_tmp_file_and_nested_dotfile_are_extra(tmp_path):
    assert any("only in the build" in p for p in ident(tmp_path, {**SRC, "tmp.AbC123": "data"}))


def test_nested_dotfile_is_extra(tmp_path):
    assert any("only in the build" in p for p in ident(tmp_path, {**SRC, "btbridge/.hidden": ""}))


@pytest.mark.parametrize("key,value", [("version", "1.0.0-beta.2"), ("compatible", "hifi-bridge-rpi4"), ("variant", "development")])
def test_build_info_must_match_the_stated_identity(tmp_path, key, value):
    assert any(key in p for p in ident(tmp_path, SRC, info={**INFO, key: value}))


def test_unreadable_build_info_is_refused(tmp_path):
    tree(tmp_path / "src", SRC)
    tree(tmp_path / "built", SRC)
    assert SI.check(str(tmp_path / "src"), str(tmp_path / "built"), str(tmp_path / "nope.json"), "1", "c", "release")


# ---- Bootlin runtime sources (plan and index parsing only: the download itself needs the network and is run by the bundle script) ----
sys.path.insert(0, os.path.join(REPO, "os", "tools"))
import bootlin_sources as BS  # noqa: E402

SUMMARY = '''"PACKAGE","VERSION","LICENSE","LICENSE FILES","SOURCE ARCHIVE","SOURCE SITE","DEPENDENCIES WITH LICENSES"
"gcc-final","14.3.0","GPL-3.0-with-GCC-exception","COPYING.RUNTIME","gcc-14.3.0.tar.xz","https://x","glibc"
"glibc","2.41-70-gabc","GPL-2.0+","COPYING COPYING.LIB LICENSES","glibc-2.41-70-gabc.tar.gz","https://y","linux-headers"
"gdb","15.2","GPL","COPYING","gdb-15.2.tar.xz","https://z",""
"gcc-final","14.3.0","GPL-2.0","COPYING COPYING3 COPYING.LIB COPYING.RUNTIME","gcc-14.3.0.tar.xz","https://x","glibc"
"gcc-initial","14.3.0","GPL-2.0","COPYING","gcc-14.3.0.tar.xz","https://x",""
'''


def test_bootlin_plan_takes_only_the_runtime_components_and_merges_rows():
    assert BS.plan(SUMMARY) == [
        ("gcc-final-14.3.0", "gcc-14.3.0.tar.xz", ["COPYING", "COPYING.LIB", "COPYING.RUNTIME", "COPYING3"]),
        ("glibc-2.41-70-gabc", "glibc-2.41-70-gabc.tar.gz", ["COPYING", "COPYING.LIB", "LICENSES"])]


def test_bootlin_plan_refuses_a_summary_without_a_runtime_component():
    with pytest.raises(ValueError, match="glibc"):
        BS.plan(SUMMARY.replace('"glibc"', '"other"'))


def test_bootlin_plan_refuses_two_archives_for_one_component():
    bad = SUMMARY.replace('"gcc-14.3.0.tar.xz","https://x","glibc"\n"glibc"', '"gcc-14.3.1.tar.xz","https://x","glibc"\n"glibc"', 1)
    with pytest.raises(ValueError, match="two different"):
        BS.plan(bad)


def test_bootlin_index_lists_files_only():
    html = '<a href="?C=N;O=D">Name</a><a href="/downloads/releases/">Parent</a><a href="sub/">sub</a><a href="series">series</a><a href="gcc-14.3.0.tar.xz">x</a>'
    assert BS.index_files(html) == ["series", "gcc-14.3.0.tar.xz"]
