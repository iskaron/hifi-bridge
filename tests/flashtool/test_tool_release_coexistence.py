"""UNIT (no network): flash-tool releases live in the SAME GitHub repository as the firmware releases. A tool release (tag ``flashtool-v...``,
newer date, its own assets) must never appear in the firmware catalogue, never change the pre-release handling and never be mistaken for an
image. The asset names of the published firmware 1.0.0-beta.1 are the real ones."""
import io
import json
import re
from pathlib import Path

import pytest

from hififlash import __version__
from hififlash import boards as B
from hififlash import catalog as C

pytestmark = pytest.mark.usefixtures("no_subprocess")
ROOT = Path(__file__).resolve().parents[2]
BASE = "hifi-bridge-hifi-bridge-rpi3-1.0.0-beta.1"
FIRMWARE_ASSETS = [BASE + ".img", BASE + ".img.manifest.json", BASE + ".img.manifest.json.sig", BASE + ".raucb",
                   "hifi-bridge-1.0.0-beta.1-source-bundle-r5.tar", "hifi-bridge-1.0.0-beta.1.sbom.cdx.json", "release-ca.pem",
                   "release-signing.pem", "manifest-signing.pub.pem", "FINGERPRINTS.txt", "NOTICE.txt", "SHA256SUMS"]
TOOL_ASSETS = [f"hifi-bridge-flash-{__version__}-linux-x86_64.tar.gz", f"hifi-bridge-flash-{__version__}-windows-x64-setup.exe",
               f"hifi-bridge-flash-{__version__}-macos-arm64.dmg", f"hifi-bridge-flash-{__version__}-macos-x86_64.dmg", "SHA256SUMS"]


def release(tag, names, prerelease, published, draft=False):
    return {"tag_name": tag, "prerelease": prerelease, "draft": draft, "published_at": published,
            "assets": [{"name": n, "size": 10, "browser_download_url": f"https://example.invalid/{tag}/{n}"} for n in names]}


def opener_for(releases):
    class R(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    return lambda req, timeout=0: R(json.dumps(releases).encode())


def entries(releases):
    return C.list_entries("https://example.invalid/releases", opener=opener_for(releases))


FW = release("v1.0.0-beta.1", FIRMWARE_ASSETS, True, "2026-12-25T10:00:00Z")


def test_the_real_beta_asset_list_gives_exactly_one_signed_pre_release_entry():
    [e] = entries([FW])
    assert (e.release, e.prerelease, e.image.name, e.signature is not None) == ("v1.0.0-beta.1", True, BASE + ".img", True)
    assert e.manifest.name == BASE + ".img.manifest.json" and e.signature.name == BASE + ".img.manifest.json.sig"


@pytest.mark.parametrize("tool_prerelease", [True, False])
def test_a_newer_tool_release_in_the_same_repository_does_not_change_the_catalogue(tool_prerelease):
    tool = release(f"flashtool-v{__version__}", TOOL_ASSETS, tool_prerelease, "2027-01-15T10:00:00Z")      # GitHub lists the newest first
    for listing in ([tool, FW], [FW, tool]):
        [e] = entries(listing)
        assert (e.release, e.prerelease, e.image.name) == ("v1.0.0-beta.1", True, BASE + ".img")


def test_a_tool_release_alone_gives_an_empty_catalogue():
    assert entries([release(f"flashtool-v{__version__}", TOOL_ASSETS, False, "2027-01-15T10:00:00Z")]) == []


def test_a_draft_tool_release_is_ignored_and_no_tool_asset_is_ever_an_image_of_any_board():
    assert entries([release("flashtool-v9", TOOL_ASSETS, False, "x", draft=True), FW])[0].release == "v1.0.0-beta.1"
    for board in B.BOARDS:
        assert not any(n.startswith(f"hifi-bridge-{board.compatible}-") for n in TOOL_ASSETS)


def test_the_tool_asset_names_cannot_be_read_as_an_image_name_for_any_board():
    for compat in ("hifi-bridge-rpi3", "hifi-bridge-rpi4", "hifi-bridge-rpi-zero2w"):
        assert not any(n.startswith(f"hifi-bridge-{compat}-") for n in TOOL_ASSETS)
    assert all(C.NAME_RE.match(n) for n in TOOL_ASSETS)


def test_the_tool_version_is_one_value_everywhere():
    assert re.fullmatch(r"\d+\.\d+\.\d+(-(alpha|beta|rc)\.\d+)?", __version__)
    iss = (ROOT / "flashtool/packaging/windows/installer.iss").read_text()
    assert f'#define AppVersion "{__version__}"' in iss                                      # the manual-compile default; CI passes /DAppVersion
    assert "-windows-x64-setup" in iss and "/DAppVersion=$Version" in (ROOT / "flashtool/packaging/windows/build.ps1").read_text()
    for script, pattern in (("linux/build.sh", "hifi-bridge-flash-$VERSION-linux-$ARCH.tar.gz"),
                            ("macos/build.sh", "hifi-bridge-flash-$VERSION-macos-$ARCH-unsigned.app.tar.gz")):
        assert pattern in (ROOT / "flashtool/packaging" / script).read_text()
