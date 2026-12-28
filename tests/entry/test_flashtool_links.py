"""The EN and DE download links name exactly the packages of the PUBLISHED flash tool release, not of an unreleased source version.

Change PUBLISHED together with the links, in a docs change made only after that release is public."""
import pathlib
import re

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
PUBLISHED = "0.1.0-beta.1"
ASSETS = ("windows-x64-setup.exe", "macos-arm64.dmg", "macos-x86_64.dmg", "linux-x86_64.tar.gz")
RELEASES = "https://github.com/iskaron/hifi-bridge/releases"


@pytest.mark.parametrize("name", ["README.md", "README.de.md"])
def test_readme_links_the_published_flash_tool_packages(name):
    text = (ROOT / name).read_text(encoding="utf-8")
    tag = f"flashtool-v{PUBLISHED}"
    assert f"{RELEASES}/tag/{tag}" in text
    links = re.findall(rf"{re.escape(RELEASES)}/(?:download|tag)/flashtool-v[^)\s]+", text)
    want = [f"{RELEASES}/tag/{tag}"] + [f"{RELEASES}/download/{tag}/hifi-bridge-flash-{PUBLISHED}-{a}" for a in ASSETS]
    assert sorted(links) == sorted(want)
