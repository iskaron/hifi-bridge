"""os/tools/source_bundle_identity.py, build-input binding (UNIT, generated fixtures): the commit's defconfig/fragment, rootfs overlay, firmware files,
release CA, boot script, U-Boot fragment, patches and the legal-info bridge tarball must be what the build output retains (Opus review F3/F4/F8).
Overlay symlinks are compared by lstat/readlink and never followed."""
import io
import os
import shutil
import sys
import tarfile

import pytest

from oshelpers import REPO

sys.path.insert(0, os.path.join(REPO, "os", "tools"))
import source_bundle_identity as SI  # noqa: E402

BOARD = "rpi3_64"
DEFCONFIG = 'BR2_aarch64=y\n# BR2_X is not set\nBR2_ROOTFS_OVERLAY="$(BR2_EXTERNAL_HIFI_BRIDGE_PATH)/board/hifi-bridge/overlay"\nBR2_JLEVEL=9\n'
FRAGMENT = 'BR2_PACKAGE_HIFI_BRIDGE_UPDATE_TRUST_OFFICIAL=y\n'
CONFIG = (DEFCONFIG.replace("BR2_JLEVEL=9", "BR2_JLEVEL=3") + FRAGMENT + 'BR2_PACKAGE_RPI_FIRMWARE_CONFIG_FILE="$(BR2_EXTERNAL_HIFI_BRIDGE_PATH)/board/hifi-bridge/firmware/config.txt"\n'
          'BR2_PACKAGE_RPI_FIRMWARE_CMDLINE_FILE="$(BR2_EXTERNAL_HIFI_BRIDGE_PATH)/board/hifi-bridge/firmware/cmdline.txt"\n'
          'BR2_PACKAGE_HIFI_BRIDGE_OFFICIAL_UPDATE_CA="$(BR2_EXTERNAL_HIFI_BRIDGE_PATH)/board/hifi-bridge/keys/release-ca.pem"\n'
          'BR2_PACKAGE_HOST_UBOOT_TOOLS_BOOT_SCRIPT_SOURCE="$(BR2_EXTERNAL_HIFI_BRIDGE_PATH)/board/hifi-bridge/uboot/boot.cmd"\n'
          'BR2_TARGET_UBOOT_CONFIG_FRAGMENT_FILES="$(BR2_EXTERNAL_HIFI_BRIDGE_PATH)/board/hifi-bridge/uboot/uboot.fragment"\n')
BRIDGE = {"LICENSE": b"agpl", "btbridge/__init__.py": b'__version__ = "1.0.0-beta.1"\n'}


def w(p, data, mode=0o644):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data if isinstance(data, bytes) else data.encode())
    p.chmod(mode)


@pytest.fixture
def fx(tmp_path):
    ext, out, br = tmp_path / "ext", tmp_path / "out", tmp_path / "bridge"
    b = ext / "board/hifi-bridge"
    w(ext / f"configs/hifi_bridge_{BOARD}_defconfig", DEFCONFIG)
    w(ext / "fragments/release-build.fragment", FRAGMENT)
    w(b / "overlay/etc/a.conf", "a\n")
    w(b / "overlay/usr/libexec/x.sh", "#!/bin/sh\n", 0o755)
    os.symlink("a.conf", b / "overlay/etc/link.conf")
    w(b / "firmware/config.txt", "cfg\n")
    w(b / "firmware/cmdline.txt", "cmd\n")
    w(b / "uboot/fw_env.config", "fw\n")
    w(b / "uboot/boot.cmd", "echo boot\n")
    w(b / "uboot/uboot.fragment", "CONFIG_A=y\nCONFIG_B=y\n")
    w(b / "keys/release-ca.pem", "CA\n")
    w(ext / "patches/libubootenv/0001-x.patch", "patch\n")
    for rel, data in BRIDGE.items():
        w(br / rel, data)
    t = out / "target"
    w(t / "etc/a.conf", "a\n")
    w(t / "usr/libexec/x.sh", "#!/bin/sh\n", 0o755)
    os.symlink("a.conf", t / "etc/link.conf")
    w(t / "etc/fw_env.config", "fw\n")
    w(t / "etc/rauc/keyring.pem", "CA\n")
    w(out / "images/rpi-firmware/config.txt", "cfg\n")
    w(out / "images/rpi-firmware/cmdline.txt", "cmd\n")
    w(out / "images/boot.scr", b"H" * 72 + b"echo boot\n")
    w(out / "build/uboot-2026.01/.config", "CONFIG_A=y\nCONFIG_B=y\nCONFIG_C=y\n")
    w(out / "legal-info/sources/libubootenv-0.3.7/0001-x.patch", "patch\n")
    w(out / "build/libubootenv-0.3.7/.applied_patches_list", "/buildroot/package/libubootenv/0001-y.patch\n/work/os/br2-external/patches/libubootenv/0001-x.patch\n")
    w(out / ".config", CONFIG)
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w:gz") as tf:
        for rel, data in BRIDGE.items():
            ti = tarfile.TarInfo("hifi-bridge-1.0.0-beta.1/" + rel)
            ti.size = len(data)
            tf.addfile(ti, io.BytesIO(data))
    w(out / "legal-info/sources/hifi-bridge-1.0.0-beta.1/hifi-bridge-1.0.0-beta.1.tar.gz", raw.getvalue())
    return ext, out, br


def run(fx):
    ext, out, br = fx
    p, covered, ok = SI.check_inputs(str(ext), str(out), BOARD, DEFCONFIG, FRAGMENT)
    return p + SI.check_legal_bridge(str(out), str(br)), covered, ok


def test_a_matching_output_passes_and_reports_what_it_bound(fx):
    p, covered, ok = run(fx)
    assert p == []
    assert any("overlay: 3" in x for x in ok) and any("config:" in x for x in ok) and any("patches: 1" in x for x in ok)
    assert {"board/hifi-bridge/overlay/etc/a.conf", "board/hifi-bridge/uboot/boot.cmd", "patches/libubootenv/0001-x.patch"} <= covered


def mutate_overlay_bytes(fx):
    w(fx[1] / "target/etc/a.conf", "changed\n")


def mutate_overlay_mode(fx):
    (fx[1] / "target/usr/libexec/x.sh").chmod(0o644)


def mutate_overlay_missing(fx):
    os.unlink(fx[1] / "target/etc/a.conf")


def mutate_symlink_target(fx):
    os.unlink(fx[1] / "target/etc/link.conf")
    os.symlink("elsewhere", fx[1] / "target/etc/link.conf")


def mutate_symlink_replaced_by_file(fx):
    os.unlink(fx[1] / "target/etc/link.conf")
    w(fx[1] / "target/etc/link.conf", "a\n")


def mutate_file_replaced_by_symlink(fx):
    """The target holds a symlink where the commit has a regular file with the same content: a followed link would look identical."""
    os.unlink(fx[1] / "target/etc/a.conf")
    w(fx[1] / "elsewhere", "a\n")
    os.symlink(fx[1] / "elsewhere", fx[1] / "target/etc/a.conf")


def mutate_config_line(fx):
    w(fx[1] / ".config", CONFIG.replace("BR2_aarch64=y\n", ""))


def mutate_config_not_set_line(fx):
    w(fx[1] / ".config", CONFIG.replace("# BR2_X is not set", "BR2_X=y"))


def mutate_overlay_is_two_dirs(fx):
    w(fx[1] / ".config", CONFIG.replace('overlay"', 'overlay /tmp/other"'))


def mutate_firmware(fx):
    w(fx[1] / "images/rpi-firmware/cmdline.txt", "other\n")


def mutate_ca(fx):
    w(fx[1] / "target/etc/rauc/keyring.pem", "OTHER CA\n")


def mutate_boot_script(fx):
    w(fx[1] / "images/boot.scr", b"H" * 72 + b"echo other\n")


def mutate_uboot_fragment(fx):
    w(fx[1] / "build/uboot-2026.01/.config", "CONFIG_A=y\n")


def mutate_patch_bytes(fx):
    w(fx[1] / "legal-info/sources/libubootenv-0.3.7/0001-x.patch", "other patch\n")


def mutate_patch_not_applied(fx):
    w(fx[1] / "build/libubootenv-0.3.7/.applied_patches_list", "/buildroot/package/libubootenv/0001-y.patch\n")


def mutate_legal_bridge(fx):
    out = fx[1]
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w:gz") as tf:
        for rel, data in {**BRIDGE, "btbridge/__init__.py": b"changed"}.items():
            ti = tarfile.TarInfo("hifi-bridge-1.0.0-beta.1/" + rel)
            ti.size = len(data)
            tf.addfile(ti, io.BytesIO(data))
    w(out / "legal-info/sources/hifi-bridge-1.0.0-beta.1/hifi-bridge-1.0.0-beta.1.tar.gz", raw.getvalue())


def mutate_no_config(fx):
    os.unlink(fx[1] / ".config")


@pytest.mark.parametrize("mut", [mutate_overlay_bytes, mutate_overlay_mode, mutate_overlay_missing, mutate_symlink_target, mutate_symlink_replaced_by_file,
                                 mutate_file_replaced_by_symlink, mutate_config_line, mutate_config_not_set_line, mutate_overlay_is_two_dirs,
                                 mutate_firmware, mutate_ca, mutate_boot_script, mutate_uboot_fragment, mutate_patch_bytes, mutate_patch_not_applied,
                                 mutate_legal_bridge, mutate_no_config], ids=lambda f: f.__name__)
def test_every_mismatch_between_commit_and_build_output_is_refused(fx, mut):
    assert run(fx)[0] == []
    mut(fx)
    assert run(fx)[0], mut.__name__


def test_jlevel_and_ccache_lines_do_not_count(fx):
    ext, out, _ = fx
    w(ext / f"configs/hifi_bridge_{BOARD}_defconfig", DEFCONFIG + "BR2_CCACHE=y\n")
    p, _, _ = SI.check_inputs(str(ext), str(out), BOARD, DEFCONFIG + "BR2_CCACHE=y\n", FRAGMENT)
    assert p == []


def test_cli_prints_the_unbound_files_and_exits_1_on_a_mismatch(fx6, tmp_path, capsys):
    fx = fx6                                                            # + L6 inputs: fragments, radio list and firmware are part of the CLI run now
    ext, out, br = fx
    w(tmp_path / "bi.json", '{"version": "1.0.0-beta.1", "compatible": "c", "variant": "release"}')
    built = tmp_path / "built"
    shutil.copytree(br, built)
    w(ext / "Config.in", "x\n")                                        # a tracked file with no counterpart in the output
    args = ["--src-bridge", str(br), "--built-bridge", str(built), "--build-info", str(tmp_path / "bi.json"), "--version", "1.0.0-beta.1",
            "--compatible", "c", "--variant", "release", "--src-ext", str(ext), "--out", str(out), "--board", BOARD, "--report", str(tmp_path / "rep.json")]
    assert SI.main(args) == 0
    import json
    rep = json.load(open(tmp_path / "rep.json"))
    assert "Config.in" in rep["not_bound_to_the_build_output"]
    assert not {"fragments/common.fragment", "fragments/rpi3_64.fragment", "board/hifi-bridge/firmware/radio-hifi-bridge-rpi3.txt"} & set(rep["not_bound_to_the_build_output"])
    assert any("radio firmware:" in v for v in rep["verified"]) and any("fragments/common.fragment" in v for v in rep["verified"])
    mutate_overlay_bytes(fx)
    assert SI.main(args[:-2]) == 1
    assert "differs" in capsys.readouterr().err
    w(out / "target/etc/a.conf", "a\n")                                  # overlay restored; now only the radio firmware is wrong
    w(out / "target/usr/lib/firmware/brcm/a.bin", b"tampered")
    assert SI.main(args[:-2]) == 1
    assert "radio firmware brcm/a.bin differs" in capsys.readouterr().err


def test_ext_options_must_come_together(fx, tmp_path):
    ext, out, br = fx
    w(tmp_path / "bi.json", "{}")
    assert SI.main(["--src-bridge", str(br), "--built-bridge", str(br), "--build-info", str(tmp_path / "bi.json"), "--version", "v", "--compatible", "c",
                    "--variant", "release", "--src-ext", str(ext)]) == 2


# ---- L6 (Opus final review): common.fragment, <board>.fragment, radio firmware list, absence of Synaptics -------------------------------------

COMMON = "BR2_INIT_SYSTEMD=y\nBR2_PACKAGE_LAME=y\n# BR2_PACKAGE_RAUC_STREAMING is not set\nBR2_JLEVEL=9\n"
BOARDFRAG = 'BR2_PACKAGE_HIFI_BRIDGE_COMPATIBLE="hifi-bridge-rpi3"\n'
FW_A, FW_B = b"firmware-a", b"nvram-b"


@pytest.fixture
def fx6(fx):
    ext, out, br = fx
    b = ext / "board/hifi-bridge/firmware"
    w(ext / "fragments/common.fragment", COMMON)
    w(ext / f"fragments/{BOARD}.fragment", BOARDFRAG)
    w(b / "radio-hifi-bridge-rpi3.txt",
      "# comment\nbrcm/a.bin file %s cypress\nbrcm/a.alias.bin link a.bin cypress\ncypress/b.txt file %s cypress\n" % (SI.hashlib.sha256(FW_A).hexdigest(), SI.hashlib.sha256(FW_B).hexdigest()))
    fw = out / "target/usr/lib/firmware"
    w(fw / "brcm/a.bin", FW_A)
    os.symlink("a.bin", fw / "brcm/a.alias.bin")
    w(fw / "cypress/b.txt", FW_B)
    w(fw / "regulatory.db", b"outside the radio directories: not part of the list")
    os.symlink("usr/lib", out / "target/lib")
    cfg = (out / ".config").read_text()
    # .config prints "BR2_X=y" lines but no line at all for the not-set symbol whose dependency is unmet (Kconfig behaviour)
    (out / ".config").write_text(cfg + 'BR2_INIT_SYSTEMD=y\nBR2_PACKAGE_LAME=y\nBR2_PACKAGE_HIFI_BRIDGE_COMPATIBLE="hifi-bridge-rpi3"\n')
    return ext, out, br


def run6(fx):
    return SI.check_fragments_and_radio(str(fx[0]), str(fx[1]), BOARD)


def test_fragments_and_radio_list_are_bound_when_the_output_matches(fx6):
    p, covered, ok = run6(fx6)
    assert p == []
    assert covered == {"fragments/common.fragment", f"fragments/{BOARD}.fragment", "board/hifi-bridge/firmware/radio-hifi-bridge-rpi3.txt"}
    assert any("3 entries" in x and "exactly the 3" in x for x in ok) and any("synaptics" in x for x in ok)
    assert any("3 lines of fragments/common.fragment" in x for x in ok)         # BR2_JLEVEL is a build-host choice, not a requirement


@pytest.mark.parametrize("mutate,needle", [
    (lambda e, o: (o / ".config").write_text((o / ".config").read_text().replace("BR2_PACKAGE_LAME=y\n", "", 1).replace("BR2_PACKAGE_LAME=y\n", "")), "lacks 1 line(s) of fragments/common.fragment"),
    (lambda e, o: (o / ".config").write_text((o / ".config").read_text() + "BR2_PACKAGE_RAUC_STREAMING=y\n"), "RAUC_STREAMING"),
    (lambda e, o: (o / ".config").write_text((o / ".config").read_text().replace('"hifi-bridge-rpi3"', '"hifi-bridge-rpi4"')), "radio-hifi-bridge-rpi4.txt unreadable"),
    (lambda e, o: w(e / "fragments/rpi3_64.fragment", BOARDFRAG + "BR2_PACKAGE_NOT_BUILT=y\n"), "lacks 1 line(s) of fragments/rpi3_64.fragment"),
    (lambda e, o: w(o / "target/usr/lib/firmware/brcm/a.bin", b"tampered"), "radio firmware brcm/a.bin differs"),
    (lambda e, o: (o / "target/usr/lib/firmware/cypress/b.txt").unlink(), "cypress/b.txt of board/hifi-bridge/firmware/radio-hifi-bridge-rpi3.txt is missing"),
    (lambda e, o: w(o / "target/usr/lib/firmware/cypress/extra.bin", b"x"), "does not list"),
    (lambda e, o: (o / "target/usr/lib/firmware/brcm/a.alias.bin").unlink() or os.symlink("b.txt", o / "target/usr/lib/firmware/brcm/a.alias.bin"), "is not a link to a.bin"),
    (lambda e, o: (o / "target/usr/lib/firmware/brcm/a.bin").unlink() or w(o / "target/usr/lib/firmware/brcm/a.bin", FW_A) or None, None),   # same bytes: still fine
    (lambda e, o: w(o / "target/usr/lib/firmware/synaptics/bt.hcd", b"x"), "Synaptics"),
    (lambda e, o: w(o / "target/usr/share/doc/SYNAPTICS-license.txt", b"x"), "Synaptics path"),
    (lambda e, o: (os.unlink(o / "target/lib"), w(o / "target/lib/firmware/rogue.bin", b"x")), "second firmware tree"),
    (lambda e, o: w(e / "board/hifi-bridge/firmware/radio-hifi-bridge-rpi3.txt", "brcm/a.bin file 00 cypress\nbrcm/a.bin file 11 cypress\n"), "malformed, duplicate"),
    (lambda e, o: w(e / "board/hifi-bridge/firmware/radio-hifi-bridge-rpi3.txt", "synaptics/x.hcd file 00 synaptics-bt\n"), "Synaptics firmware"),
    (lambda e, o: w(e / "board/hifi-bridge/firmware/radio-hifi-bridge-rpi3.txt", "../x file 00 cypress\n"), "malformed"),
])
def test_fragment_radio_and_synaptics_mismatches_are_refused(fx6, mutate, needle):
    ext, out, _ = fx6
    mutate(ext, out)
    p, covered, ok = run6(fx6)
    if needle is None:
        assert p == []
        return
    assert any(needle in x for x in p), p
    assert "board/hifi-bridge/firmware/radio-hifi-bridge-rpi3.txt" not in covered or "fragments" in needle     # a refused list is not reported as bound


def test_other_boards_may_list_synaptics_firmware_but_it_must_match(fx6):
    ext, out, _ = fx6
    (out / ".config").write_text((out / ".config").read_text().replace('"hifi-bridge-rpi3"', '"hifi-bridge-rpi4"'))
    w(ext / f"fragments/{BOARD}.fragment", BOARDFRAG.replace("rpi3", "rpi4"))
    w(ext / "board/hifi-bridge/firmware/radio-hifi-bridge-rpi4.txt", "synaptics/bt.hcd file %s synaptics-bt\n" % SI.hashlib.sha256(b"s").hexdigest())
    p, _, _ = run6(fx6)
    assert any("missing in the target" in x for x in p)
    for q in (out / "target/usr/lib/firmware/brcm", out / "target/usr/lib/firmware/cypress"):
        for f in list(q.iterdir()):
            f.unlink()
    w(out / "target/usr/lib/firmware/synaptics/bt.hcd", b"s")
    assert run6(fx6)[0] == []


def test_main_wires_the_binding_into_the_report(fx6, tmp_path, capsys):
    ext, out, br = fx6
    # main() needs the whole identity inputs; here only that the binding sits between check_inputs and the report is pinned
    p, covered, ok = SI.check_inputs(str(ext), str(out), BOARD, DEFCONFIG, FRAGMENT)
    p3, cov3, _ = run6(fx6)
    assert p3 == [] and not (cov3 & covered) and "fragments/common.fragment" not in covered
    import inspect
    assert "check_fragments_and_radio(a.src_ext, a.out, a.board)" in inspect.getsource(SI.main)
