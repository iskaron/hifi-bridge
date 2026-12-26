"""Exercise the signing preflight in Docker without an Apple account or key."""
import datetime
import hashlib
import plistlib
import runpy
import uuid

import pytest

from conftest import ROOT

prepare = runpy.run_path(str(ROOT / "app/tool/ios_profile.py"))["prepare"]
TEAM = "TESTTEAM01"
BUNDLE = "org.example.test"
CERT = b"fixture only"
FINGERPRINT = hashlib.sha1(CERT).hexdigest().upper()


@pytest.fixture
def profile(tmp_path):
    (tmp_path / "identities").write_text(f'  1) {FINGERPRINT} "Apple Distribution: Test ({TEAM})"')
    return {
        "Name": "Hi-Fi Bridge App Store",
        "UUID": str(uuid.uuid4()).upper(),
        "TeamIdentifier": [TEAM],
        "Platform": ["iOS"],
        "ExpirationDate": datetime.datetime(2099, 1, 1),
        "Entitlements": {"application-identifier": f"{TEAM}.{BUNDLE}", "get-task-allow": False},
        "DeveloperCertificates": [CERT],
    }


def test_export_preserves_version_and_selects_only_matching_identity(tmp_path, profile):
    (tmp_path / "profile.plist").write_bytes(plistlib.dumps(profile))
    prepare(tmp_path, TEAM, BUNDLE)
    options = plistlib.loads((tmp_path / "ExportOptions.plist").read_bytes())
    assert options["method"] == "app-store-connect"
    assert options["destination"] == "export"
    assert options["manageAppVersionAndBuildNumber"] is False
    assert options["provisioningProfiles"] == {BUNDLE: profile["Name"]}
    assert (tmp_path / "profile-name").read_text() == profile["Name"]
    assert (tmp_path / "uuid").read_text() == profile["UUID"]
    assert options["signingCertificate"] == FINGERPRINT


@pytest.mark.parametrize("change", [
    {"DeveloperCertificates": [b"other"]},
    {"TeamIdentifier": ["OTHER"]},
    {"Entitlements": {"application-identifier": f"{TEAM}.other", "get-task-allow": False}},
    {"Entitlements": {"application-identifier": f"{TEAM}.{BUNDLE}", "get-task-allow": True}},
    {"ExpirationDate": datetime.datetime(2000, 1, 1)},
    {"ProvisionedDevices": ["phone"]},
    {"ProvisionsAllDevices": True},
    {"Platform": ["OSX"]},
    {"UUID": "../bad"},
    {"Name": ""},
    {"Name": "Profile\nOTHER_CFLAGS = bad"},
    {"Name": "$(TEAM_ID)"},
])
def test_reject_wrong_profile_before_install(tmp_path, profile, change):
    profile.update(change)
    (tmp_path / "profile.plist").write_bytes(plistlib.dumps(profile))
    with pytest.raises(ValueError):
        prepare(tmp_path, TEAM, BUNDLE)
    assert not (tmp_path / "uuid").exists()


verify_export = runpy.run_path(str(ROOT / "app/tool/ios_profile.py"))["verify_export"]


@pytest.fixture
def exported(tmp_path, profile):
    (tmp_path / "profile.plist").write_bytes(plistlib.dumps(profile))
    prepare(tmp_path, TEAM, BUNDLE)
    (tmp_path / "embedded.plist").write_bytes(plistlib.dumps({"UUID": profile["UUID"].lower()}))
    info = {"CFBundleIdentifier": BUNDLE, "CFBundleShortVersionString": "1.0", "CFBundleVersion": "13"}
    (tmp_path / "Info.plist").write_bytes(plistlib.dumps(info, fmt=plistlib.FMT_BINARY))
    (tmp_path / "entitlements.plist").write_bytes(plistlib.dumps(profile["Entitlements"]))
    return tmp_path


def test_verify_export_with_debug_disabled_or_unclaimed(exported, profile):
    verify_export(exported, TEAM, BUNDLE, exported, "1.0+13")
    del profile["Entitlements"]["get-task-allow"]
    (exported / "entitlements.plist").write_bytes(plistlib.dumps(profile["Entitlements"]))
    verify_export(exported, TEAM, BUNDLE, exported, "1.0+13")


@pytest.mark.parametrize("filename,field,value,error", [
    ("entitlements", "get-task-allow", True, "debug"),
    ("entitlements", "get-task-allow", "false", "debug"),
    ("entitlements", "application-identifier", "other", "application identifier"),
    ("embedded", "UUID", str(uuid.uuid4()), "UUID"),
    ("Info", "CFBundleIdentifier", "other", "bundle identifier"),
    ("Info", "CFBundleVersion", "14", "version"),
])
def test_export_rejects_mismatch(exported, filename, field, value, error):
    path = exported / f"{filename}.plist"
    data = plistlib.loads(path.read_bytes())
    data[field] = value
    path.write_bytes(plistlib.dumps(data))
    with pytest.raises(ValueError, match=error):
        verify_export(exported, TEAM, BUNDLE, exported, "1.0+13")
