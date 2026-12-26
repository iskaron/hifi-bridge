"""Check a decoded distribution profile against the temporary signing keychain."""
import datetime
import hashlib
from pathlib import Path
import plistlib
import re
import sys
import uuid


def prepare(work, team, bundle):
    profile = plistlib.loads((work / "profile.plist").read_bytes())
    rights = profile["Entitlements"]
    if (profile["TeamIdentifier"] != [team]
            or rights["application-identifier"] != f"{team}.{bundle}"
            or rights.get("get-task-allow") is not False
            or "iOS" not in profile["Platform"]
            or "ProvisionedDevices" in profile
            or profile.get("ProvisionsAllDevices")
            or profile["ExpirationDate"].replace(tzinfo=datetime.timezone.utc)
            <= datetime.datetime.now(datetime.timezone.utc)):
        raise ValueError("Expected a current App Store profile for this team and bundle")
    profile_id = str(uuid.UUID(profile["UUID"])).upper()
    # Xcode's profile specifier is inserted into Runner's xcconfig.
    name = profile.get("Name", "")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ._()-]{0,127}", name) or name != name.strip():
        raise ValueError("Missing or unsafe App Store profile name")
    certificate, = profile["DeveloperCertificates"]
    # SHA-1 is the keychain identity selector reported by security find-identity.
    fingerprint = hashlib.sha1(certificate).hexdigest()
    identities = (work / "identities").read_text()
    if not re.search(r'\b' + fingerprint.upper() + r' "Apple Distribution: ', identities):
        raise ValueError("No matching Apple Distribution identity with private key")
    (work / "profile-name").write_text(name, encoding="utf-8")
    (work / "uuid").write_text(profile_id)
    (work / "fingerprint").write_text(fingerprint)
    options = {
        "method": "app-store-connect",
        "destination": "export",
        "teamID": team,
        "signingStyle": "manual",
        "signingCertificate": fingerprint.upper(),
        "provisioningProfiles": {bundle: name},
        "manageAppVersionAndBuildNumber": False,
    }
    (work / "ExportOptions.plist").write_bytes(plistlib.dumps(options))


def verify_export(work, team, bundle, app, expected_version):
    rights = plistlib.loads((work / "entitlements.plist").read_bytes())
    if rights.get("application-identifier") != f"{team}.{bundle}":
        raise ValueError("Signed application identifier mismatch")
    # The profile must explicitly forbid debugging. The signed app may
    # omit this entitlement entirely, but must never request it.
    if rights.get("get-task-allow", False) is not False:
        raise ValueError("Invalid or enabled debug entitlement")
    embedded = plistlib.loads((work / "embedded.plist").read_bytes())
    if uuid.UUID(embedded["UUID"]) != uuid.UUID((work / "uuid").read_text()):
        raise ValueError("Embedded profile UUID mismatch")
    info = plistlib.loads((app / "Info.plist").read_bytes())
    if info.get("CFBundleIdentifier") != bundle:
        raise ValueError("Exported bundle identifier mismatch")
    version = info["CFBundleShortVersionString"]
    number = info["CFBundleVersion"]
    if f"{version}+{number}" != expected_version:
        raise ValueError(f"Exported version {version}+{number} differs from {expected_version}")


if __name__ == "__main__":
    if len(sys.argv) == 4:
        prepare(Path(sys.argv[1]), sys.argv[2], sys.argv[3])
    elif len(sys.argv) == 6:
        verify_export(Path(sys.argv[1]), sys.argv[2], sys.argv[3], Path(sys.argv[4]), sys.argv[5])
    else:
        raise SystemExit("Expected work, team, bundle and optionally app and expected version")
