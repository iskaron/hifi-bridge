"""Offline release signing tool (os/tools/release_sign.py, docs/RELEASE_SIGNING.md) with the REAL RAUC 1.13 host tool and OpenSSL, THROW-AWAY keys
only (created per test in tmp_path; nothing official exists). The wrapper script and the container isolation are exercised separately by
scripts/test_release_rehearsal.sh. Run in btbridge-os (scripts/run_os.sh)."""
import datetime as dt
import hashlib
import importlib.util
import json
import os
import re
import subprocess
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from oshelpers import REPO, make_ca, sh

spec = importlib.util.spec_from_file_location("release_sign", Path(REPO) / "os/tools/release_sign.py")
RS = importlib.util.module_from_spec(spec)
spec.loader.exec_module(RS)

PW = "throw-away-passphrase-1"
VERSION = "1.0.0-beta.1"
COMPAT = "hifi-bridge-rpi3"
BUNDLE = f"hifi-bridge-{COMPAT}-{VERSION}.raucb"
IMAGE = f"hifi-bridge-{COMPAT}-{VERSION}.img"


@pytest.fixture(autouse=True)
def need_tools():
    for t in ("openssl", "rauc"):
        if subprocess.run(["sh", "-c", f"command -v {t}"], capture_output=True).returncode:
            pytest.skip(f"{t} missing - run in btbridge-os (scripts/run_os.sh)")


class World:
    def __init__(self, tmp: Path, monkeypatch):
        self.tmp = tmp
        self.keys, self.io, self.ca_dir, self.fk_dir, self.reject = (tmp / n for n in ("keys", "io", "repo-ca", "repo-fk", "reject"))
        for d in (self.keys, self.io, self.ca_dir, self.fk_dir, self.reject):
            d.mkdir()
        self.pf = tmp / "pass"
        self.pf.write_text(PW + "\n")
        monkeypatch.setattr(RS, "KEYS", self.keys)
        monkeypatch.setattr(RS, "IO", self.io)
        monkeypatch.setenv("RELEASE_REPO_CA_DIR", str(self.ca_dir))
        monkeypatch.setenv("RELEASE_REPO_KEYS_DIR", str(self.fk_dir))
        monkeypatch.setenv("RELEASE_REJECT_DIR", str(self.reject))

    def tool(self, *argv, expect: int = 0, match: str | None = None, capsys=None):
        rc = RS.main(list(argv))
        out = capsys.readouterr() if capsys else None
        assert rc == expect, (argv, rc, out)
        if match:
            assert out is not None and re.search(match, out.err + out.out, re.S), (argv, match, out)
        return out

    def init(self, capsys, name="1 Test", **kw):
        extra = [x for k, v in kw.items() for x in (f"--{k.replace('_', '-')}", str(v))]
        return self.tool("init", "--passphrase-file", str(self.pf), "--ca-name", name, *extra, capsys=capsys)

    def dev_bundle(self, version=VERSION, compat=COMPAT, name=None, size=400_000, purpose="codeSigning"):
        dev = make_ca(self.tmp, "dev" + (name or ""), purpose=purpose)
        d = self.tmp / f"content{name or ''}"
        d.mkdir(exist_ok=True)
        (d / "rootfs.ext4").write_bytes(os.urandom(size))
        (d / "manifest.raucm").write_text(f"[update]\ncompatible={compat}\nversion={version}\n\n[bundle]\nformat=verity\n\n[image.rootfs]\nfilename=rootfs.ext4\n")
        conf = self.tmp / f"dev{name or ''}.conf"
        keyring = f"[keyring]\npath={dev['ca']}\ncheck-purpose=codesign\n" if purpose == "codeSigning" else ""     # RAUC itself refuses to sign otherwise
        conf.write_text(f"[system]\ncompatible={compat}\nbootloader=noop\n{keyring}")
        out = self.io / (name or BUNDLE)
        sh("rauc", f"--conf={conf}", "bundle", f"--cert={dev['cert']}", f"--key={dev['key']}", str(d), str(out))
        (self.io / f"dev-ca{name or ''}.pem").write_bytes(Path(dev["ca"]).read_bytes())
        return out, f"dev-ca{name or ''}.pem"

    def manifest(self, version=VERSION, compat=COMPAT, size=300_000):
        img = self.io / f"hifi-bridge-{compat}-{version}.img"
        img.write_bytes(os.urandom(size))
        m = {"format": "hifi-bridge-image/1", "compatible": compat, "version": version, "image": img.name, "size": size,
             "sha256": hashlib.sha256(img.read_bytes()).hexdigest(), "slot": {"file": "hifi-provision.json", "offset": 8192, "size": 4096}}
        mp = self.io / (img.name + ".manifest.json")
        mp.write_text(json.dumps(m, indent=1, sort_keys=True) + "\n")
        return img.name, mp.name

    def ca_fp(self):
        return RS.colon(RS.cert_fp(x509.load_pem_x509_certificate((self.keys / "release-ca.pem").read_bytes())))


@pytest.fixture
def w(tmp_path, monkeypatch):
    return World(tmp_path, monkeypatch)


def second_ca(w, monkeypatch, capsys, name="2 Other"):
    """A second, unrelated throw-away release CA in its own key directory (the tool's module globals are pointed at it only while it is created)."""
    d = w.tmp / f"keys-{name.split()[0]}"
    d.mkdir()
    with monkeypatch.context() as m:
        m.setattr(RS, "KEYS", d)
        assert RS.main(["init", "--passphrase-file", str(w.pf), "--ca-name", name]) == 0
    capsys.readouterr()
    return d


def fake_private_key(kind: str) -> bytes:
    """A PEM-shaped block that is NOT a key (assembled at run time so that secret scanners do not mistake the test source for a leak)."""
    return ("-----" + "BEGIN " + kind + "-----\nAAAA\n-----" + "END " + kind + "-----\n").encode()


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def resign_args(w, bundle, devca, out="release.raucb", version=VERSION, expect=None, **kw):
    return ["resign", "--in", bundle, "--dev-ca", devca, "--out", out, "--expect-version", version, "--expect-sha256", expect or sha(w.io / bundle),
            "--passphrase-file", str(w.pf), *[x for k, v in kw.items() for x in (f"--{k.replace('_', '-')}", str(v))]]


# ----------------------------------------------------------------------------------------------- the whole flow
def test_full_flow_with_a_throw_away_ca(w, capsys):
    w.init(capsys)
    assert sorted(p.name for p in w.keys.iterdir()) == ["FINGERPRINTS.txt", "release-ca.key", "release-ca.pem", "release-signing.key", "release-signing.pem"]
    for key in ("release-ca.key", "release-signing.key"):
        text = (w.keys / key).read_text()
        assert "ENCRYPTED PRIVATE KEY" in text and oct((w.keys / key).stat().st_mode & 0o777) == "0o400"       # encrypted at rest, read-only
    w.tool("fingerprint", capsys=capsys, match="status: OK")
    w.tool("export-public", capsys=capsys)
    pub = w.io / "public"
    assert sorted(p.name for p in pub.iterdir()) == ["FINGERPRINTS.txt", "manifest-signing.pub.pem", "release-ca.pem", "release-signing.pem"]
    assert not any(b"PRIVATE KEY" in p.read_bytes() for p in pub.iterdir())
    for n in ("release-ca.pem", "release-signing.pem", "manifest-signing.pub.pem"):
        (w.io / n).write_bytes((pub / n).read_bytes())

    bundle, devca = w.dev_bundle()
    w.tool(*resign_args(w, BUNDLE, devca, out="release-" + BUNDLE), capsys=capsys, match="output sha256")
    rel = w.io / ("release-" + BUNDLE)
    assert (w.io / (rel.name + ".sha256")).read_text() == f"{sha(rel)}  {rel.name}\n"
    img, man = w.manifest()
    w.tool("sign-manifest", "--manifest", man, "--image", img, "--expect-version", VERSION, "--passphrase-file", str(w.pf), capsys=capsys)
    base = ["verify", "--ca", "release-ca.pem", "--expect-ca-sha256", w.ca_fp(), "--expect-version", VERSION]
    w.tool(*base, "--bundle", rel.name, "--manifest", man, "--sig", man + ".sig", "--signing-cert", "release-signing.pem", "--image", img,
           capsys=capsys, match="VERIFIED.*bundle and manifest agree")
    w.tool(*base, "--manifest", man, "--sig", man + ".sig", "--manifest-key", "manifest-signing.pub.pem", capsys=capsys, match="VERIFIED")
    # payload and metadata of the re-signed bundle equal the development bundle's; the signature is the release one
    conf = RS.rauc_conf(w.tmp, w.io / "release-ca.pem")
    a = RS.rauc_info(conf, w.io / BUNDLE, w.io / devca)
    b = RS.rauc_info(conf, rel, w.io / "release-ca.pem")
    assert RS.bundle_identity(a) == RS.bundle_identity(b)
    assert RS.rauc_info(conf, rel, w.io / devca, check=False) is None                  # development CA refuses the release bundle
    assert RS.rauc_info(conf, w.io / BUNDLE, w.io / "release-ca.pem", check=False) is None
    # the CA is acceptable as a trust anchor only when it does not look like a development CA and lives long enough
    w.tool("check-ca", "--file", "release-ca.pem", "--expect-sha256", w.ca_fp(), capsys=capsys, match="release CA OK")


def test_rauc_reads_a_copy_on_tmpfs_not_the_disk_file(w, capsys, monkeypatch):
    """CI found: RAUC refuses to check the payload of a bundle on a bind-mounted disk file system in a container ("unable to find mounted device").
    The tool must hand RAUC a copy under /tmp (tmpfs in the real container) and still produce the same result."""
    w.init(capsys)
    bundle, devca = w.dev_bundle()
    seen = []
    real = RS.run

    def spy(argv, *a, **k):
        if argv[:1] == ["rauc"] and "resign" in argv:
            seen.append([x for x in argv if x.endswith(".raucb")])
        return real(argv, *a, **k)
    monkeypatch.setattr(RS, "run", spy)
    w.tool(*resign_args(w, BUNDLE, devca), capsys=capsys)
    assert len(seen) == 1 and seen[0][0].startswith("/tmp/") and not seen[0][0].startswith(str(w.io)) and seen[0][1].startswith(str(w.io))


def test_routine_signing_needs_no_ca_key(w, capsys):
    """The recommended routine: the CA key goes to cold storage; the signing directory holds the leaf key and the two certificates only."""
    w.init(capsys)
    os.chmod(w.keys, 0o700)
    (w.keys / "release-ca.key").unlink()
    bundle, devca = w.dev_bundle()
    w.tool(*resign_args(w, BUNDLE, devca), capsys=capsys)
    w.tool("fingerprint", capsys=capsys, match="status: OK")
    os.chmod(w.keys / "release-signing.key", 0o600)
    (w.keys / "release-signing.key").unlink()
    w.tool(*resign_args(w, BUNDLE, devca, out="again.raucb"), expect=2, match="release-signing.key missing", capsys=capsys)


def test_the_flash_tool_accepts_what_the_tool_signed(w, capsys):
    from hififlash import keystore as K, manifest as M
    w.init(capsys)
    img, man = w.manifest()
    w.tool("sign-manifest", "--manifest", man, "--image", img, "--expect-version", VERSION, "--passphrase-file", str(w.pf), capsys=capsys)
    w.tool("export-public", capsys=capsys)
    store_dir = w.tmp / "official"
    store_dir.mkdir()
    (store_dir / "hifi-bridge-release.pem").write_bytes((w.io / "public/manifest-signing.pub.pem").read_bytes())
    keys = K.KeyStore(str(w.tmp / "custom"), official_dir=str(store_dir))
    raw, sig = (w.io / man).read_bytes(), (w.io / (man + ".sig")).read_bytes()
    assert M.verify_signature(raw, sig, {k.name: k.pem for k in keys.keys()}) == "hifi-bridge-release"
    fp = re.search(r"flash manifest key\s+: ([0-9A-F:]+)", (w.io / "public/FINGERPRINTS.txt").read_text()).group(1)
    assert keys.keys()[0].fingerprint == fp                                           # the fingerprint the owner writes down is the flash tool's


# ----------------------------------------------------------------------------------------------- init
def test_init_refuses_a_signing_certificate_that_is_about_to_expire(w, capsys):
    w.tool("init", "--passphrase-file", str(w.pf), "--leaf-days", "10", expect=2, match="expires in", capsys=capsys)


def test_init_refuses_a_used_directory_a_weak_passphrase_and_a_missing_terminal(w, capsys):
    (w.keys / "something").write_text("x")
    w.tool("init", "--passphrase-file", str(w.pf), expect=2, match="not empty", capsys=capsys)
    (w.keys / "something").unlink()
    w.pf.write_text("short\n")
    w.tool("init", "--passphrase-file", str(w.pf), expect=2, match="at least 12", capsys=capsys)
    w.pf.write_text(PW + "\n")
    w.tool("init", expect=2, match="no terminal", capsys=capsys)                        # stdin is not a tty under pytest
    assert list(w.keys.iterdir()) == []


def test_ca_and_leaf_are_what_the_trust_chain_needs(w, capsys):
    w.init(capsys)
    ca = x509.load_pem_x509_certificate((w.keys / "release-ca.pem").read_bytes())
    leaf = x509.load_pem_x509_certificate((w.keys / "release-signing.pem").read_bytes())
    assert RS.ca_problems(ca, 3000, strict=True) == [] and RS.leaf_problems(leaf, ca, 700) == []
    assert ca.extensions.get_extension_for_class(x509.BasicConstraints).value.path_length == 0
    assert (leaf.not_valid_after_utc - leaf.not_valid_before_utc).days in (730, 731)
    assert ExtendedKeyUsageOID.CODE_SIGNING in leaf.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
    assert leaf.public_key().curve.name == "secp256r1" and ca.public_key().curve.name == "secp256r1"


# ----------------------------------------------------------------------------------------------- refusals
def test_resign_refusals(w, capsys):
    w.init(capsys)
    bundle, devca = w.dev_bundle()
    ok = resign_args(w, BUNDLE, devca)
    w.tool(*resign_args(w, BUNDLE, devca, expect="0" * 64), expect=2, match="not signing it", capsys=capsys)
    w.tool(*resign_args(w, BUNDLE, devca, version="1.0.1"), expect=2, match="was expected", capsys=capsys)
    w.tool(*ok[:ok.index("--out") + 1], "../escape.raucb", *ok[ok.index("--out") + 2:], expect=2, match="plain file name", capsys=capsys)
    w.tool(*resign_args(w, BUNDLE, devca, out=BUNDLE), expect=2, match="already exists|must differ", capsys=capsys)
    w.pf.write_text("a wrong passphrase!!\n")
    w.tool(*ok, expect=2, match="wrong passphrase", capsys=capsys)
    w.pf.write_text(PW + "\n")
    assert not (w.io / "release.raucb").exists()                                         # nothing half-written
    w.tool(*ok, capsys=capsys)
    w.tool(*ok, expect=2, match="already exists", capsys=capsys)
    link = w.io / "link.raucb"
    link.symlink_to(w.io / BUNDLE)
    w.tool(*resign_args(w, "link.raucb", devca, out="x.raucb"), expect=2, match="symbolic link", capsys=capsys)
    assert [p.name for p in w.io.iterdir() if p.name.startswith(".") or p.is_dir()] == []   # temporary directories are removed


@pytest.mark.parametrize("version,compat,why", [("1.0.0-dev", COMPAT, "development version"), ("0.3.22-dev", COMPAT, "development version"),
                                                ("1.0.0-beta.1+build5", COMPAT, "not a release version"), ("1.0", COMPAT, "not a release version"),
                                                (VERSION, "hifi-bridge-other", "not an official board")])
def test_resign_refuses_bundles_that_must_never_be_released(w, capsys, version, compat, why):
    w.init(capsys)
    bundle, devca = w.dev_bundle(version=version, compat=compat)
    w.tool(*resign_args(w, BUNDLE, devca, version=version), expect=2, match=why, capsys=capsys)


def test_resign_refuses_when_the_input_is_not_a_development_signed_bundle(w, capsys):
    w.init(capsys)
    bundle, devca = w.dev_bundle()
    other, otherca = w.dev_bundle(name="other.raucb")                                    # signed by ANOTHER CA than the one named
    w.tool(*resign_args(w, BUNDLE, otherca), expect=2, match="RAUC refuses", capsys=capsys)
    nocode, nocodeca = w.dev_bundle(name="nocode.raucb", purpose="emailProtection")
    w.tool(*resign_args(w, "nocode.raucb", nocodeca), expect=2, match="RAUC refuses", capsys=capsys)
    (w.io / "junk.raucb").write_bytes(os.urandom(50_000))
    w.tool(*resign_args(w, "junk.raucb", devca), expect=2, match="RAUC refuses", capsys=capsys)


def test_resign_refuses_an_expiring_signing_certificate(w, capsys):
    w.init(capsys, leaf_days=40)
    w.tool("init", "--passphrase-file", str(w.pf), expect=2, match="not empty", capsys=capsys)
    bundle, devca = w.dev_bundle()
    w.tool(*resign_args(w, BUNDLE, devca, min_days=60), expect=2, match="expires in", capsys=capsys)
    w.tool(*resign_args(w, BUNDLE, devca), capsys=capsys)                                 # the default (30 days) is satisfied


def test_a_tampered_input_bundle_is_not_signed(w, capsys):
    w.init(capsys)
    bundle, devca = w.dev_bundle()
    data = bytearray(bundle.read_bytes())
    data[len(data) // 3] ^= 1                                                            # RAUC's InspectBundle still accepts this (docs/UPDATE_TRUST.md)
    bundle.write_bytes(bytes(data))
    w.tool(*resign_args(w, BUNDLE, devca), expect=2, match="dm-verity", capsys=capsys)


@pytest.mark.parametrize("how", ["payload", "signature", "truncate", "append", "magic"])
def test_verify_refuses_every_manipulation(w, capsys, how):
    w.init(capsys)
    w.tool("export-public", capsys=capsys)
    (w.io / "release-ca.pem").write_bytes((w.io / "public/release-ca.pem").read_bytes())
    bundle, devca = w.dev_bundle()
    w.tool(*resign_args(w, BUNDLE, devca), capsys=capsys)
    rel = bytearray((w.io / "release.raucb").read_bytes())
    t = {"payload": lambda d: d.__setitem__(len(d) // 2, d[len(d) // 2] ^ 1), "signature": lambda d: d.__setitem__(len(d) - 200, d[len(d) - 200] ^ 1),
         "truncate": lambda d: d.__delitem__(slice(-5000, None)), "append": lambda d: d.extend(b"\0" * 100), "magic": lambda d: d.__setitem__(0, d[0] ^ 1)}[how]
    t(rel)
    (w.io / "bad.raucb").write_bytes(bytes(rel))
    w.tool("verify", "--ca", "release-ca.pem", "--bundle", "bad.raucb", expect=2, capsys=capsys)
    w.tool("verify", "--ca", "release-ca.pem", "--bundle", "release.raucb", capsys=capsys)       # the untouched one passes


def test_verify_refuses_wrong_ca_wrong_fingerprint_and_inconsistent_inputs(w, capsys):
    w.init(capsys)
    w.tool("export-public", capsys=capsys)
    (w.io / "release-ca.pem").write_bytes((w.io / "public/release-ca.pem").read_bytes())
    (w.io / "release-signing.pem").write_bytes((w.io / "public/release-signing.pem").read_bytes())
    bundle, devca = w.dev_bundle()
    w.tool(*resign_args(w, BUNDLE, devca), capsys=capsys)
    w.tool("verify", "--ca", devca, "--bundle", "release.raucb", expect=2, match="RAUC refuses", capsys=capsys)
    w.tool("verify", "--ca", "release-ca.pem", "--expect-ca-sha256", "ab" * 32, "--bundle", "release.raucb", expect=2, match="not the expected", capsys=capsys)
    w.tool("verify", "--ca", "release-ca.pem", "--bundle", "release.raucb", "--expect-version", "9.9.9", expect=2, match="was expected", capsys=capsys)
    w.tool("verify", "--ca", "release-ca.pem", "--sig", "x", expect=2, match="nothing to verify|need --manifest", capsys=capsys)
    img, man = w.manifest(version="1.0.0")                                              # another version than the bundle
    w.tool("sign-manifest", "--manifest", man, "--image", img, "--expect-version", "1.0.0", "--passphrase-file", str(w.pf), capsys=capsys)
    w.tool("verify", "--ca", "release-ca.pem", "--bundle", "release.raucb", "--manifest", man, "--sig", man + ".sig", "--signing-cert",
           "release-signing.pem", expect=2, match="different versions", capsys=capsys)
    w.tool("verify", "--ca", "release-ca.pem", "--manifest", man, "--sig", man + ".sig", capsys=capsys, expect=2, match="needs --sig and --manifest-key")


def test_manifest_signing_refusals_and_tamper_detection(w, capsys):
    w.init(capsys)
    w.tool("export-public", capsys=capsys)
    (w.io / "release-ca.pem").write_bytes((w.io / "public/release-ca.pem").read_bytes())
    (w.io / "release-signing.pem").write_bytes((w.io / "public/release-signing.pem").read_bytes())
    img, man = w.manifest()
    args = ["sign-manifest", "--manifest", man, "--image", img, "--expect-version", VERSION, "--passphrase-file", str(w.pf)]
    w.tool("sign-manifest", "--manifest", man, "--expect-version", VERSION, "--passphrase-file", str(w.pf), expect=2, match="--image", capsys=capsys)
    w.tool("sign-manifest", "--manifest", man, "--no-image-check", "--expect-version", VERSION, "--passphrase-file", str(w.pf), capsys=capsys)
    (w.io / (man + ".sig")).unlink()
    w.tool(*args[:-3], "9.9.9", *args[-2:], expect=2, match="was expected", capsys=capsys)
    (w.io / img).write_bytes(b"x" * 300_000)                                              # image no longer the one in the manifest
    w.tool(*args, expect=2, match="does not match the manifest", capsys=capsys)
    (w.io / "junk.manifest.json").write_text("{}")
    w.tool("sign-manifest", "--manifest", "junk.manifest.json", "--no-image-check", "--expect-version", VERSION, "--passphrase-file", str(w.pf),
           expect=2, match="manifest field", capsys=capsys)
    # development version, wrong board
    bad, badman = w.manifest(version="1.0.0-dev")
    w.tool("sign-manifest", "--manifest", badman, "--image", bad, "--expect-version", "1.0.0-dev", "--passphrase-file", str(w.pf),
           expect=2, match="development version", capsys=capsys)


def test_the_key_directory_is_validated_before_any_signing(w, capsys, monkeypatch):
    w.init(capsys)
    bundle, devca = w.dev_bundle()
    other = second_ca(w, monkeypatch, capsys)
    # a signing certificate from a DIFFERENT release CA next to this CA
    os.chmod(w.keys / "release-signing.pem", 0o644)
    (w.keys / "release-signing.pem").write_bytes((other / "release-signing.pem").read_bytes())
    w.tool(*resign_args(w, BUNDLE, devca), expect=2, match="not issued by the release CA", capsys=capsys)


def build_cert(tmp, kind):
    """Hand-made certificates for the validation rules: expired CA, RSA CA, P-384 CA, non-critical/absent basicConstraints, intermediate."""
    now = dt.datetime.now(dt.timezone.utc)
    key = {"rsa": lambda: rsa.generate_private_key(65537, 2048), "p384": lambda: ec.generate_private_key(ec.SECP384R1())}.get(kind, lambda: ec.generate_private_key(ec.SECP256R1()))()
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Test Release CA")])
    b = x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(x509.random_serial_number())
    nb, na = now - dt.timedelta(days=5), now + dt.timedelta(days=4000)
    bc, ku = x509.BasicConstraints(ca=True, path_length=0), x509.KeyUsage(False, False, False, False, False, True, True, False, False)
    if kind == "expired":
        nb, na = now - dt.timedelta(days=100), now - dt.timedelta(days=1)
    if kind == "short":
        na = now + dt.timedelta(days=100)
    if kind == "notca":
        bc = x509.BasicConstraints(ca=False, path_length=None)
    b = b.not_valid_before(nb).not_valid_after(na).add_extension(bc, critical=kind != "noncritical").add_extension(ku, critical=True)
    cert = b.sign(key, hashes.SHA256() if kind != "p384" else hashes.SHA384())
    p = tmp / f"{kind}.pem"
    p.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return p


@pytest.mark.parametrize("kind,why", [("expired", "expired"), ("rsa", "not ECDSA P-256"), ("p384", "not ECDSA P-256"), ("notca", "not a CA"),
                                      ("noncritical", "not critical"), ("short", "expires in")])
def test_import_and_check_refuse_unfit_ca_certificates(w, capsys, kind, why):
    p = build_cert(w.io, kind)
    fp = RS.colon(RS.cert_fp(x509.load_pem_x509_certificate(p.read_bytes())))
    w.tool("import-public", "--ca", p.name, "--expect-ca-sha256", fp, expect=2, match=why, capsys=capsys)
    assert list(w.ca_dir.iterdir()) == []


def test_import_is_controlled(w, capsys, monkeypatch):
    w.init(capsys, name="1 Official")
    w.tool("export-public", capsys=capsys)
    for n in ("release-ca.pem", "manifest-signing.pub.pem"):
        (w.io / n).write_bytes((w.io / "public" / n).read_bytes())
    fp = w.ca_fp()
    keyfp = re.search(r"flash manifest key\s+: ([0-9A-F:]+)", (w.keys / "FINGERPRINTS.txt").read_text()).group(1)
    base = ["import-public", "--ca", "release-ca.pem", "--expect-ca-sha256", fp]
    w.tool("import-public", "--ca", "release-ca.pem", "--expect-ca-sha256", "ab" * 32, expect=2, match="not the fingerprint you gave", capsys=capsys)
    w.tool(*base, "--manifest-key", "manifest-signing.pub.pem", expect=2, match="--expect-key-sha256", capsys=capsys)
    w.tool(*base, "--manifest-key", "manifest-signing.pub.pem", "--expect-key-sha256", "cd" * 32, expect=2, match="NOT imported", capsys=capsys)
    w.tool(*base, "--expect-key-sha256", keyfp, expect=2, match="without --manifest-key", capsys=capsys)
    assert list(w.ca_dir.iterdir()) == [] and list(w.fk_dir.iterdir()) == []
    (w.reject / "dev.pem").write_bytes((w.io / "release-ca.pem").read_bytes())             # pretend it is a known development CA
    w.tool(*base, expect=2, match="known DEVELOPMENT CA", capsys=capsys)
    (w.reject / "dev.pem").unlink()
    w.tool(*base, "--manifest-key", "manifest-signing.pub.pem", "--expect-key-sha256", keyfp, "--min-days", "4000", capsys=capsys, expect=2, match="expires in")
    w.tool(*base, "--manifest-key", "manifest-signing.pub.pem", "--expect-key-sha256", keyfp, capsys=capsys)
    assert (w.ca_dir / "release-ca.pem").read_bytes() == (w.io / "release-ca.pem").read_bytes()
    assert b"PRIVATE" not in (w.fk_dir / "hifi-bridge-release.pem").read_bytes()
    w.tool(*base, "--manifest-key", "manifest-signing.pub.pem", "--expect-key-sha256", keyfp, capsys=capsys, match="unchanged")      # idempotent
    # a different CA must never silently replace the imported one
    other = second_ca(w, monkeypatch, capsys, name="2 Official")
    (w.io / "second-ca.pem").write_bytes((other / "release-ca.pem").read_bytes())
    fp2 = RS.colon(RS.cert_fp(x509.load_pem_x509_certificate((w.io / "second-ca.pem").read_bytes())))
    w.tool("import-public", "--ca", "second-ca.pem", "--expect-ca-sha256", fp2, expect=2, match="already exists with different content", capsys=capsys)


@pytest.mark.parametrize("content,why", [(lambda c, k: c + b"\n" + c, "exactly one certificate"), (lambda c, k: c + k, "PRIVATE KEY"),
                                         (lambda c, k: b"nonsense", "exactly one certificate")])
def test_import_refuses_files_that_are_not_one_clean_public_certificate(w, capsys, content, why):
    w.init(capsys, name="1 Official")
    cert, key = (w.keys / "release-ca.pem").read_bytes(), fake_private_key("ENCRYPTED PRIVATE KEY")
    (w.io / "bad.pem").write_bytes(content(cert, key))
    w.tool("import-public", "--ca", "bad.pem", "--expect-ca-sha256", w.ca_fp(), expect=2, match=why, capsys=capsys)


def test_import_refuses_a_non_p256_or_private_manifest_key(w, capsys):
    w.init(capsys, name="1 Official")
    (w.io / "release-ca.pem").write_bytes((w.keys / "release-ca.pem").read_bytes())
    rsa_pub = rsa.generate_private_key(65537, 2048).public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    (w.io / "rsa.pem").write_bytes(rsa_pub)
    w.tool("import-public", "--ca", "release-ca.pem", "--expect-ca-sha256", w.ca_fp(), "--manifest-key", "rsa.pem", "--expect-key-sha256", "ab" * 32,
           expect=2, match="not ECDSA P-256", capsys=capsys)
    (w.io / "priv.pem").write_bytes(fake_private_key("PRIVATE KEY"))
    w.tool("import-public", "--ca", "release-ca.pem", "--expect-ca-sha256", w.ca_fp(), "--manifest-key", "priv.pem", "--expect-key-sha256", "ab" * 32,
           expect=2, match="no private material", capsys=capsys)
    assert list(w.ca_dir.iterdir()) == []


def test_io_names_cannot_escape(w, capsys):
    for bad in ("../x", "a/b", "/etc/passwd", ".hidden", "x y", ""):
        w.tool("check-ca", "--file", bad, "--expect-sha256", "0" * 64, expect=2, match="plain file name", capsys=capsys)
    w.tool("check-ca", "--file", "nonexistent.pem", "--expect-sha256", "0" * 64, expect=2, match="not found", capsys=capsys)


def test_the_dm_verity_check_matches_rauc_over_several_tree_levels(w, capsys, tmp_path):
    """The root hash computed here equals the one RAUC signs, also for a payload large enough for a three-level hash tree (> 64 MiB)."""
    big, _ = w.dev_bundle(name="big.raucb", size=70 * 1024 * 1024)
    conf = RS.rauc_conf(tmp_path, w.io / "dev-cabig.raucb.pem")
    info = RS.rauc_info(conf, big, w.io / "dev-cabig.raucb.pem")
    assert RS.check_payload(big, info) == info["bundle"]["verity-hash"]
    data = bytearray(big.read_bytes())
    data[50 * 1024 * 1024] ^= 1
    big.write_bytes(bytes(data))
    with pytest.raises(RS.Refuse, match="dm-verity"):
        RS.check_payload(big, info)
