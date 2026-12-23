"""The image check's RELEASE mode (os/tools/image_check.py, scripts/os_check_image.sh --release) on fake target trees made by the real post-build.sh
(no image is built): it accepts exactly the official-release identity and trust, and refuses a development tree, an own/dev keyring, a wrong version
and a pre-release that does not say so."""
import importlib.util
import json
import sys
from pathlib import Path

import pytest

from oshelpers import REPO, make_ca
from test_build_identity import osrel, run

spec = importlib.util.spec_from_file_location("image_check", Path(REPO) / "os/tools/image_check.py")
IC = importlib.util.module_from_spec(spec)
sys.modules["image_check"] = IC
spec.loader.exec_module(IC)
VERSION = "1.0.0-beta.1"


def results(target, cfg_dir, release=None, release_ca=None, dev_ca=None):
    r = IC.Report()
    IC.check_identity(r, str(target), "rpi3_64", release)
    IC.check_rauc(r, str(target), {"BR2_PACKAGE_HIFI_BRIDGE_COMPATIBLE": "hifi-bridge-rpi3"}, dev_ca, release_ca)
    return {c["id"]: c["status"] for c in r.checks}


def official(tmp_path, version=VERSION):
    rel, dev = make_ca(tmp_path, "release"), make_ca(tmp_path, "dev")
    r, t = run(tmp_path, "release", "OFFICIAL", version=version, official=rel["ca"])
    assert r.returncode == 0, r.stderr
    return t, rel, dev


def test_an_official_beta_image_passes(tmp_path, tools):
    t, rel, dev = official(tmp_path)
    s = results(t, tmp_path, VERSION, rel["ca"], dev["ca"])
    for cid in ("identity.release-variant", "identity.release-not-overclaimed", "identity.build-info-release", "rauc.keyring-is-release-ca",
                "rauc.keyring-has-no-dev-ca", "rauc.trust-official", "rauc.keyring-public-only"):
        assert s[cid] == "PASS", (cid, s)


def test_a_stable_version_needs_no_pre_release_wording(tmp_path, tools):
    t, rel, dev = official(tmp_path, "1.0.0")
    assert results(t, tmp_path, "1.0.0", rel["ca"])["identity.release-not-overclaimed"] == "PASS"


def test_release_mode_refuses_what_is_not_an_official_release_image(tmp_path, tools):
    t, rel, dev = official(tmp_path)
    assert results(t, tmp_path, "1.0.0", rel["ca"])["identity.release-variant"] == "FAIL"                  # another version than intended
    other = make_ca(tmp_path, "other")
    assert results(t, tmp_path, VERSION, other["ca"])["rauc.keyring-is-release-ca"] == "FAIL"               # not the committed CA
    r, d = run(tmp_path, "development", own=dev["ca"], version=VERSION)
    s = results(d, tmp_path, VERSION, rel["ca"], dev["ca"])
    assert s["identity.release-variant"] == "FAIL" and s["identity.build-info-release"] == "FAIL"
    assert s["rauc.trust-official"] == "FAIL" and s["rauc.keyring-is-release-ca"] == "FAIL"
    # an image whose keyring ALSO holds the development CA
    kr = Path(t) / "etc/rauc/keyring.pem"
    kr.write_text(kr.read_text() + Path(dev["ca"]).read_text())
    s = results(t, tmp_path, VERSION, rel["ca"], dev["ca"])
    assert s["rauc.keyring-is-release-ca"] == "FAIL" and s["rauc.keyring-has-no-dev-ca"] == "FAIL"


def test_a_pre_release_that_calls_itself_stable_is_refused(tmp_path, tools):
    t, rel, dev = official(tmp_path)
    p = Path(t) / "usr/lib/os-release"
    p.write_text(p.read_text().replace(" (pre-release, not a stable release)", ""))
    assert results(t, tmp_path, VERSION, rel["ca"])["identity.release-not-overclaimed"] == "FAIL"


def test_the_development_check_is_unchanged(tmp_path, tools):
    dev = make_ca(tmp_path, "dev")
    r, t = run(tmp_path, "development", own=dev["ca"])
    s = results(t, tmp_path, None, None, dev["ca"])
    assert s["identity.development-variant"] == "PASS" and s["rauc.keyring-is-dev-ca"] == "PASS" and s["rauc.trust-own"] == "PASS"
