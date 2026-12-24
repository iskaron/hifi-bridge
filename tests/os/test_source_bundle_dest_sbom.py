"""os/tools/bundle_dest.py and os/tools/sbom_check.py (UNIT, fixtures): DEST refusal (Opus F8) and the SBOM that goes into the source bundle."""
import copy
import json
import os
import stat
import sys

import pytest

from oshelpers import REPO

sys.path.insert(0, os.path.join(REPO, "os", "tools"))
import bundle_dest as BD  # noqa: E402
import sbom_check as SC  # noqa: E402


# ---- DEST -------------------------------------------------------------------------------------------------------------------------

def test_a_new_name_creates_a_0700_directory(tmp_path):
    p = BD.make(str(tmp_path / "sb"), "rpi3_64-a99aec6e5883-20261224")
    assert os.path.isdir(p) and stat.S_IMODE(os.stat(p).st_mode) == 0o700 and stat.S_IMODE(os.stat(tmp_path / "sb").st_mode) == 0o700


def test_an_existing_directory_is_refused_and_untouched(tmp_path):
    p = BD.make(str(tmp_path / "sb"), "x")
    open(os.path.join(p, "keep"), "w").write("data")
    with pytest.raises(ValueError, match="exists"):
        BD.make(str(tmp_path / "sb"), "x")
    assert open(os.path.join(p, "keep")).read() == "data"


@pytest.mark.parametrize("kind", ["file", "symlink", "dangling-symlink"])
def test_an_existing_file_or_symlink_of_that_name_is_refused(tmp_path, kind):
    root = tmp_path / "sb"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    if kind == "file":
        (root / "x").write_text("f")
    elif kind == "symlink":
        os.symlink(outside, root / "x")
    else:
        os.symlink(tmp_path / "nowhere", root / "x")
    with pytest.raises(ValueError, match="exists"):
        BD.make(str(root), "x")
    assert os.listdir(outside) == [] and not os.path.exists(tmp_path / "nowhere")


@pytest.mark.parametrize("name", ["", ".", "..", "../x", "a/b", ".hidden", "a b", "x\n", "a" * 200, "~", "-rf"[0:0] + "/abs"])
def test_bad_names_are_refused(tmp_path, name):
    with pytest.raises(ValueError):
        BD.make(str(tmp_path / "sb"), name)


def test_a_symlinked_root_is_refused(tmp_path):
    (tmp_path / "real").mkdir()
    os.symlink(tmp_path / "real", tmp_path / "sb")
    with pytest.raises(ValueError, match="symlink"):
        BD.make(str(tmp_path / "sb"), "x")
    assert os.listdir(tmp_path / "real") == []


def test_cli_exit_codes(tmp_path, capsys):
    assert BD.main(["--root", str(tmp_path / "r"), "--name", "n"]) == 0
    assert BD.main(["--root", str(tmp_path / "r"), "--name", "n"]) == 2
    assert "exists" in capsys.readouterr().err


# ---- SBOM -------------------------------------------------------------------------------------------------------------------------

GOOD = {"bomFormat": "CycloneDX", "specVersion": "1.6", "metadata": {"component": {"bom-ref": "hifi-bridge-rpi3_64", "name": "hifi-bridge-rpi3_64", "version": "1.0.0-beta.1"}},
        "components": [{"bom-ref": "avahi", "name": "avahi", "version": "0.8"}, {"bom-ref": "dbus", "name": "dbus", "version": "1.14.10"}],
        "dependencies": [{"ref": "hifi-bridge-rpi3_64", "dependsOn": ["avahi", "dbus"]}, {"ref": "avahi", "dependsOn": ["dbus"]}]}
ROWS = [{"PACKAGE": "avahi", "VERSION": "0.8"}, {"PACKAGE": "dbus", "VERSION": "1.14.10"}]


def test_a_good_sbom_passes():
    p, info = SC.check(GOOD, ROWS, "hifi-bridge-rpi3_64", "1.0.0-beta.1")
    assert p == [] and info["components"] == 2 and info["manifest_packages_in_sbom"] == 2


def mut(f):
    d = copy.deepcopy(GOOD)
    f(d)
    return d


@pytest.mark.parametrize("sbom,what", [
    (mut(lambda d: d.update(bomFormat="SPDX")), "bomFormat"),
    (mut(lambda d: d.update(specVersion="2.0")), "specVersion"),
    (mut(lambda d: d["metadata"].pop("component")), "metadata.component"),
    (mut(lambda d: d.update(components=[])), "empty"),
    (mut(lambda d: d["components"].pop()), "not in the SBOM"),
    (mut(lambda d: d["components"][1].update(version="9.9")), "not in the SBOM"),
    (mut(lambda d: d["components"][1].update(**{"bom-ref": "avahi"})), "duplicate"),
    (mut(lambda d: d["components"][0].pop("name")), "without name/bom-ref"),
    (mut(lambda d: d["dependencies"][0]["dependsOn"].append("ghost")), "unknown component"),
    ([], "not a JSON object")])
def test_every_structural_or_coverage_defect_is_refused(sbom, what):
    p, _ = SC.check(sbom, ROWS, "hifi-bridge-rpi3_64", "1.0.0-beta.1")
    assert p and any(what in x for x in p), p


def test_a_component_without_version_is_fine_but_cannot_cover_a_manifest_package():
    d = mut(lambda d: d["components"].append({"bom-ref": "skeleton", "name": "skeleton"}))
    assert SC.check(d, ROWS)[0] == []
    assert SC.check(d, ROWS + [{"PACKAGE": "skeleton", "VERSION": "1.0"}])[0]


def test_project_and_version_must_match():
    assert SC.check(GOOD, ROWS, "other", None)[0] and SC.check(GOOD, ROWS, None, "2.0")[0]


def test_cli(tmp_path, capsys):
    (tmp_path / "s.json").write_text(json.dumps(GOOD))
    (tmp_path / "m.csv").write_text('"PACKAGE","VERSION"\n"avahi","0.8"\n"dbus","1.14.10"\n')
    assert SC.main(["--sbom", str(tmp_path / "s.json"), "--manifest", str(tmp_path / "m.csv"), "--report", str(tmp_path / "r.json")]) == 0
    assert json.load(open(tmp_path / "r.json"))["components"] == 2
    (tmp_path / "s.json").write_text("{not json")
    assert SC.main(["--sbom", str(tmp_path / "s.json"), "--manifest", str(tmp_path / "m.csv")]) == 1
