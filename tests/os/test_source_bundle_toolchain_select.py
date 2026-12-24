"""os/tools/toolchain_select.py (UNIT, fixtures): the toolchain archive is chosen from the build configuration and the Buildroot pin, never as
"the first *.tar.xz" (Opus review F6)."""
import hashlib
import json
import os
import sys

import pytest

from oshelpers import REPO

sys.path.insert(0, os.path.join(REPO, "os", "tools"))
import toolchain_select as TS  # noqa: E402

NAME = "aarch64--glibc--stable-2025.08-1.tar.xz"
CONFIG = "BR2_TOOLCHAIN_EXTERNAL=y\nBR2_TOOLCHAIN_EXTERNAL_BOOTLIN=y\nBR2_TOOLCHAIN_EXTERNAL_BOOTLIN_AARCH64_GLIBC_STABLE=y\n# BR2_TOOLCHAIN_EXTERNAL_BOOTLIN_AARCH64_MUSL_STABLE is not set\n"


def setup(tmp, data=b"toolchain", name=NAME, pin=None, config=CONFIG, decoys=("a-first.tar.xz", "0-decoy.tar.xz"), downloads=None):
    dl = tmp / "dl"
    dl.mkdir()
    for d in decoys:                                            # sort before / after the real one: `ls | head -1` would pick a decoy
        (dl / d).write_bytes(b"decoy")
    (dl / name).write_bytes(data)
    br = tmp / "br" / os.path.dirname(TS.HASH_FILE)
    br.mkdir(parents=True)
    (tmp / "br" / TS.HASH_FILE).write_text(f"# c\nsha256  {pin or hashlib.sha256(data).hexdigest()}  {name}\n")
    (tmp / "si.json").write_text(json.dumps({TS.PKG: {"downloads": downloads if downloads is not None else [{"source": name}]}}))
    (tmp / "config").write_text(config)
    return ["--show-info", str(tmp / "si.json"), "--config", str(tmp / "config"), "--dl-dir", str(dl), "--buildroot", str(tmp / "br")]


def test_the_build_toolchain_is_selected_among_decoys(tmp_path, capsys):
    assert TS.main(setup(tmp_path)) == 0
    name, sha, path = capsys.readouterr().out.strip().split("\t")
    assert name == NAME and sha == hashlib.sha256(b"toolchain").hexdigest() and path.endswith("/" + NAME)


@pytest.mark.parametrize("what", ["pin", "config-variant", "config-two-variants", "config-not-bootlin", "two-downloads", "no-download",
                                  "traversal-name", "missing-file", "name-not-in-hash", "symlink"])
def test_everything_ambiguous_or_inconsistent_is_refused(tmp_path, capsys, what):
    kw = {}
    if what == "pin":
        kw["pin"] = "0" * 64
    elif what == "config-variant":
        kw["config"] = CONFIG.replace("AARCH64_GLIBC_STABLE", "AARCH64_GLIBC_BLEEDING_EDGE")
    elif what == "config-two-variants":
        kw["config"] = CONFIG + "BR2_TOOLCHAIN_EXTERNAL_BOOTLIN_AARCH64_MUSL_STABLE=y\n"
    elif what == "config-not-bootlin":
        kw["config"] = CONFIG.replace("BR2_TOOLCHAIN_EXTERNAL_BOOTLIN=y\n", "")
    elif what == "two-downloads":
        kw["downloads"] = [{"source": NAME}, {"source": "x.tar.xz"}]
    elif what == "no-download":
        kw["downloads"] = []
    elif what == "traversal-name":
        kw["downloads"] = [{"source": "../" + NAME}]
    args = setup(tmp_path, **kw)
    dl = tmp_path / "dl"
    if what == "missing-file":
        (dl / NAME).unlink()
    elif what == "name-not-in-hash":
        (tmp_path / "br" / TS.HASH_FILE).write_text("sha256  " + "1" * 64 + "  other.tar.xz\n")
    elif what == "symlink":
        (dl / NAME).unlink()
        os.symlink(dl / "a-first.tar.xz", dl / NAME)
    assert TS.main(args) == 1
    assert "toolchain_select:" in capsys.readouterr().err


def test_a_single_decoy_with_the_wrong_name_is_never_taken_when_the_real_one_is_missing(tmp_path):
    args = setup(tmp_path)
    os.unlink(tmp_path / "dl" / NAME)
    assert TS.main(args) == 1
