"""UNIT/INTEGRATION (loopback only): the version string 1.0.0-beta.1 through every place that parses or embeds a version on the flash/bundle path:
the catalogue (asset names, pre-release flag), the manifest check, the bundle name rule of scripts/os_bundle.sh and the image name rule of
post-image.sh. Nothing here builds an image."""
import re
from pathlib import Path

import pytest

import flashfixtures as F
from hififlash import boards as B
from hififlash import catalog as C
from hififlash import images as I
from hififlash.keystore import KeyStore

pytestmark = pytest.mark.usefixtures("no_subprocess")
ROOT = Path(__file__).resolve().parents[2]
VERSION = "1.0.0-beta.1"


def test_a_beta_image_is_listed_as_pre_release_and_passes_the_manifest_check(tmp_path):
    server = F.ReleaseServer()
    try:
        key, pub = F.keypair()
        d = tmp_path / "official"
        d.mkdir()
        (d / "hifi-bridge.pem").write_bytes(pub)
        store = KeyStore(str(tmp_path / "custom"), official_dir=str(d))
        im = F.image(tmp_path, "hifi-bridge-rpi3", VERSION, key=key)
        assert im["name"] == f"hifi-bridge-hifi-bridge-rpi3-{VERSION}.img"             # the name post-image.sh gives a release image (no variant suffix)
        server.publish(f"v{VERSION}", [im], prerelease=True)
        entries = C.list_entries(server.base + "/releases")
        assert [(e.release, e.prerelease, e.signature is not None) for e in entries] == [(f"v{VERSION}", True, True)]
        raw, sig = C.fetch_manifest(entries[0])
        m, who = I.check_manifest(raw, sig, store, B.by_id("rpi3"))
        assert m["version"] == VERSION and who.kind == "official"
        assert C.NAME_RE.match(entries[0].image.name) and C.NAME_RE.match(entries[0].manifest.name)
    finally:
        server.close()


def test_the_bundle_version_rule_of_os_bundle_accepts_the_beta_and_still_refuses_garbage():
    rule = re.search(r'\[\[ "\$VERSION" =~ (\^\[[^\]]+\]\+\$) \]\]', (ROOT / "scripts/os_bundle.sh").read_text()).group(1)   # a POSIX class that Python reads the same
    assert re.fullmatch(rule[1:-1], VERSION)
    for bad in ("1.0.0 beta", "1.0.0/../x", "1.0.0;rm", ""):
        assert not re.fullmatch(rule[1:-1], bad), bad


def test_post_image_names_a_release_image_without_a_variant_suffix():
    text = (ROOT / "os/br2-external/board/hifi-bridge/post-image.sh").read_text()
    assert 'suffix=""' in text and '[ "$variant" != release ] && suffix="-$variant"' in text
    assert 'img="${BINARIES_DIR}/hifi-bridge-${compat}-${version}${suffix}.img"' in text
