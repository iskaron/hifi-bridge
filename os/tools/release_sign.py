#!/usr/bin/env python3
"""Offline release signing tool (docs/RELEASE_SIGNING.md). Runs INSIDE the btbridge-os container started by scripts/release_sign.sh
(no network, read-only root file system, no capabilities); the real keys are never needed for building an image.

  init            create the offline release CA and a codeSigning signing certificate (both keys encrypted) in an EMPTY directory
  fingerprint     show subject, validity and SHA-256 fingerprints of a key directory or a certificate
  export-public   write the PUBLIC files (CA, signing certificate, manifest public key, fingerprints) for transport
  resign          replace the development signature of a RAUC bundle by the release signature (payload untouched, checked)
  sign-manifest   sign a flash manifest (ECDSA P-256 / SHA-256, what the flash tool verifies)
  verify          independent verification with PUBLIC material only (bundle signature, payload dm-verity, manifest signature)
  check-ca        validate a public CA certificate against an expected fingerprint (used by the release build)
  import-public   controlled import of the PUBLIC CA / manifest key into the repository's trust directories

Every command refuses on the first doubt; nothing is overwritten; private keys are written only by `init` and never printed. Passphrases
come from the terminal (never from the command line); `--passphrase-file` exists for the throw-away rehearsal and for hardware-less tests.
"""
from __future__ import annotations

import argparse
import datetime as dt
import getpass
import hashlib
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

CA_KEY, CA_PEM, LEAF_KEY, LEAF_PEM, FPS = "release-ca.key", "release-ca.pem", "release-signing.key", "release-signing.pem", "FINGERPRINTS.txt"
COMPAT_RE = re.compile(r"^hifi-bridge-(rpi3|rpi4|rpizero2w)$")
VERSION_RE = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z]+(\.[0-9A-Za-z]+)*)?$")    # SemVer without build metadata
PLAIN_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,199}$")
DEV_WORDS = re.compile(r"\bdev(elopment)?\b|not for release|temporary|throw-?away|rehearsal", re.I)
MIN_PASS = 12
IO = Path(os.environ.get("RELEASE_IO_DIR", "/io"))
KEYS = Path(os.environ.get("RELEASE_KEYS_DIR", "/keys"))


class Refuse(Exception):
    pass


def die(msg: str) -> "None":
    raise Refuse(msg)


# ----------------------------------------------------------------------------------------------------------- helpers
def colon(h: str) -> str:
    h = h.upper()
    return ":".join(h[i:i + 2] for i in range(0, len(h), 2))


def norm_fp(text: str) -> str:
    h = re.sub(r"[\s:]", "", text or "").lower()
    if not re.fullmatch(r"[0-9a-f]{64}", h):
        die("a fingerprint must be 64 hexadecimal digits (colons allowed)")
    return h


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def cert_fp(cert: x509.Certificate) -> str:
    return hashlib.sha256(cert.public_bytes(serialization.Encoding.DER)).hexdigest()


def spki_der(pub) -> bytes:
    return pub.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)


def spki_fp(pub) -> str:
    return hashlib.sha256(spki_der(pub)).hexdigest()


def spki_pem(pub) -> bytes:
    return pub.public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)


def subject(cert: x509.Certificate) -> str:
    return cert.subject.rfc4514_string()


def now_utc() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def not_before(c):
    return c.not_valid_before_utc


def not_after(c):
    return c.not_valid_after_utc


def io_path(name: str, must_exist: bool, base: Path | None = None) -> Path:
    """A plain file name inside the mounted I/O directory (no paths, no traversal, no symlink escape)."""
    base = base or IO
    if not PLAIN_NAME.match(name or ""):
        die(f"'{name}' is not a plain file name (letters, digits, . _ + - only; no directory part)")
    p = base / name
    if p.is_symlink():
        die(f"{name} is a symbolic link")
    if must_exist and not p.is_file():
        die(f"{name} not found in {base}")
    if not must_exist and p.exists():
        die(f"{name} already exists in {base} - nothing is overwritten (move it away deliberately)")
    return p


def read_cert(path: Path, what: str) -> x509.Certificate:
    raw = path.read_bytes()
    if len(raw) > 65536:
        die(f"{what}: file is unreasonably large")
    if b"PRIVATE KEY" in raw:
        die(f"{what}: the file contains a PRIVATE KEY - public material only")
    n = raw.count(b"BEGIN CERTIFICATE")
    if n != 1:
        die(f"{what}: must contain exactly one certificate (has {n})")
    try:
        return x509.load_pem_x509_certificate(raw)
    except ValueError:
        die(f"{what}: not a PEM certificate")


def ext(cert, cls):
    try:
        return cert.extensions.get_extension_for_class(cls)
    except x509.ExtensionNotFound:
        return None


def is_p256(pub) -> bool:
    return isinstance(pub, ec.EllipticCurvePublicKey) and pub.curve.name == "secp256r1"


def ca_problems(cert: x509.Certificate, min_days: int = 0, strict: bool = False) -> list[str]:
    """strict: also refuse a development/temporary-looking name (used wherever a CA becomes a trust anchor: check-ca, import-public)."""
    p = []
    if not is_p256(cert.public_key()):
        p.append("the key is not ECDSA P-256")
    bc = ext(cert, x509.BasicConstraints)
    if bc is None or not bc.value.ca:
        p.append("not a CA certificate (basicConstraints CA:TRUE missing)")
    elif not bc.critical:
        p.append("basicConstraints is not critical")
    ku = ext(cert, x509.KeyUsage)
    if ku is None or not ku.value.key_cert_sign:
        p.append("keyUsage keyCertSign missing")
    try:
        cert.verify_directly_issued_by(cert)
    except Exception:                                                   # noqa: BLE001 - any failure means: not self-signed
        p.append("not self-signed (a root CA is expected)")
    if cert.signature_hash_algorithm is None or cert.signature_hash_algorithm.name != "sha256":
        p.append("signature hash is not SHA-256")
    t = now_utc()
    if t < not_before(cert):
        p.append("not yet valid")
    elif t > not_after(cert):
        p.append("expired")
    elif (not_after(cert) - t).days < min_days:
        p.append(f"expires in {(not_after(cert) - t).days} days (minimum {min_days})")
    if strict and DEV_WORDS.search(subject(cert)):
        p.append("the subject looks like a development/temporary CA")
    return p


def leaf_problems(cert: x509.Certificate, ca: x509.Certificate, min_days: int = 0) -> list[str]:
    p = []
    if not is_p256(cert.public_key()):
        p.append("the key is not ECDSA P-256")
    bc = ext(cert, x509.BasicConstraints)
    if bc is not None and bc.value.ca:
        p.append("the signing certificate is a CA")
    eku = ext(cert, x509.ExtendedKeyUsage)
    if eku is None or ExtendedKeyUsageOID.CODE_SIGNING not in eku.value:
        p.append("extendedKeyUsage codeSigning missing (RAUC check-purpose=codesign would refuse it)")
    ku = ext(cert, x509.KeyUsage)
    if ku is None or not ku.value.digital_signature:
        p.append("keyUsage digitalSignature missing")
    try:
        cert.verify_directly_issued_by(ca)
    except Exception:                                                   # noqa: BLE001
        p.append("not issued by the release CA")
    t = now_utc()
    if t < not_before(cert) or t > not_after(cert):
        p.append("not valid now")
    elif (not_after(cert) - t).days < min_days:
        p.append(f"expires in {(not_after(cert) - t).days} days (minimum {min_days})")
    return p


def refuse_on(problems: list[str], what: str) -> None:
    if problems:
        die(f"{what}: " + "; ".join(problems))


def run(argv: list[str], env_extra: dict | None = None, check: bool = True, cwd: str | None = None) -> subprocess.CompletedProcess:
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": "/tmp", "LC_ALL": "C", **(env_extra or {})}
    r = subprocess.run(argv, env=env, capture_output=True, text=True, cwd=cwd)
    if check and r.returncode:
        tail = (r.stderr or r.stdout).strip().splitlines()[-3:]
        die(f"{argv[0]} {argv[1] if len(argv) > 1 else ''} failed: " + " | ".join(tail))
    return r


def passphrase(args, confirm: bool = False) -> str:
    pf = getattr(args, "passphrase_file", None)
    if pf:
        text = Path(pf).read_text()
        pw = text[:-1] if text.endswith("\n") else text
    elif sys.stdin.isatty():
        pw = getpass.getpass("Passphrase for the release key: ")
        if confirm and getpass.getpass("Repeat the passphrase: ") != pw:
            die("the passphrases differ")
    else:
        die("no terminal for the passphrase prompt (run through scripts/release_sign.sh in a terminal)")
    if confirm and (len(pw) < MIN_PASS):
        die(f"the passphrase needs at least {MIN_PASS} characters")
    if not pw or "\n" in pw:
        die("empty passphrase or a line break in it")
    return pw


def rauc_conf(tmp: Path, keyring: Path, compatible: str = "hifi-bridge-rpi3") -> Path:
    p = tmp / f"system-{hashlib.sha256(str(keyring).encode()).hexdigest()[:8]}.conf"     # one file per keyring (they must not overwrite each other)
    p.write_text(f"[system]\ncompatible={compatible}\nbootloader=noop\n\n[keyring]\npath={keyring}\ncheck-purpose=codesign\ncheck-crl=false\n")
    return p


def rauc_info(conf: Path, bundle: Path, keyring: Path | None = None, check: bool = True) -> dict | None:
    argv = ["rauc", f"--conf={conf}", "info", "--output-format=json-2"] + ([f"--keyring={keyring}"] if keyring else []) + [str(bundle)]
    r = run(argv, check=False)
    if r.returncode:
        if check:
            die(f"RAUC refuses {bundle.name}: " + (r.stderr.strip().splitlines() or ["?"])[-1])
        return None
    try:
        return json.loads(r.stdout)
    except ValueError:
        die("RAUC printed no JSON")


def verity_root(fh, size: int, salt: bytes, bs: int = 4096) -> str:
    """dm-verity (version 1, SHA-256, 4096-byte blocks) root hash of the first `size` bytes of `fh`, streamed (a bundle can be hundreds of MB);
    computed here to check the payload independently of RAUC."""
    level = []
    left = size
    while left:
        block = fh.read(bs)
        if len(block) != min(bs, left):
            die("the bundle ended inside the payload (truncated)")
        level.append(hashlib.sha256(salt + block).digest())
        left -= len(block)
    while True:
        blob = b"".join(level)
        blob += b"\0" * (-len(blob) % bs)
        if len(blob) == bs:
            return hashlib.sha256(salt + blob).hexdigest()
        level = [hashlib.sha256(salt + blob[i:i + bs]).digest() for i in range(0, len(blob), bs)]


def check_payload(bundle: Path, info: dict) -> str:
    """A verity bundle is squashfs + hash tree + CMS signature + 8-byte signature size; RAUC's `info` checks only the signed manifest, so the
    payload is verified here against the signed verity root hash (the device's dm-verity does the same at install time)."""
    b = info.get("bundle") or {}
    if b.get("format") != "verity":
        die("not a verity bundle")
    total = bundle.stat().st_size
    with open(bundle, "rb") as fh:
        if total < 16:
            die("the bundle is too short")
        fh.seek(total - 8)
        sig = int.from_bytes(fh.read(8), "big")
        size = total - 8 - sig - int(b["verity-size"])
        if sig <= 0 or size <= 0 or size % 4096:
            die("the bundle layout is inconsistent (truncated or modified)")
        fh.seek(0)
        root = verity_root(fh, size, bytes.fromhex(b["verity-salt"]))
    if root != b["verity-hash"]:
        die("the payload does not match the signed dm-verity hash - the bundle was modified")
    return root


def bundle_identity(info: dict) -> dict:
    return {"compatible": info["update"]["compatible"], "version": info["update"]["version"], "images": info["images"],
            "manifest-hash": info["manifest-hash"], "bundle": info["bundle"]}


def check_name_and_version(compatible: str, version: str, expect_version: str | None, what: str) -> None:
    if not COMPAT_RE.match(compatible):
        die(f"{what}: compatible '{compatible}' is not an official board")
    if not VERSION_RE.match(version):
        die(f"{what}: version '{version}' is not a release version (x.y.z or x.y.z-pre.release)")
    if re.search(r"(^|[-.])dev($|[-.])", version):
        die(f"{what}: version '{version}' is a development version - never sign it for release")
    if expect_version is not None and version != expect_version:
        die(f"{what}: version is '{version}' but '{expect_version}' was expected")


def load_keypair(keys: Path, pw: str, min_days: int = 1):
    ca = read_cert(keys / CA_PEM, "release CA")
    leaf = read_cert(keys / LEAF_PEM, "signing certificate")
    refuse_on(ca_problems(ca, min_days), "release CA")
    refuse_on(leaf_problems(leaf, ca, min_days), "signing certificate")
    if not (keys / LEAF_KEY).is_file():                                  # the CA key is NOT needed for signing: it can stay in cold storage
        die(f"{LEAF_KEY} missing in the key directory")
    try:
        key = serialization.load_pem_private_key((keys / LEAF_KEY).read_bytes(), pw.encode())
    except (ValueError, TypeError):
        die("wrong passphrase, or the signing key is damaged")
    if spki_der(key.public_key()) != spki_der(leaf.public_key()):
        die("the signing key does not belong to the signing certificate")
    return ca, leaf


# ----------------------------------------------------------------------------------------------------------- commands
def cmd_init(a) -> None:
    keys = KEYS
    if any(keys.iterdir()):
        die("the key directory is not empty - init only works in a new, empty directory")
    pw = passphrase(a, confirm=True)
    env = {"HB_PASS": pw}
    os.chmod(keys, 0o700)
    serial = secrets.randbits(120) | (1 << 119)
    cn = f"Hi-Fi Bridge Release CA {a.ca_name}"
    leaf_cn = f"Hi-Fi Bridge Release Signing {a.ca_name}"
    org = "/O=Hi-Fi Bridge"
    gen = ["openssl", "genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256", "-aes-256-cbc", "-pass", "env:HB_PASS"]
    run(gen + ["-out", str(keys / CA_KEY)], env)
    run(["openssl", "req", "-x509", "-new", "-key", str(keys / CA_KEY), "-passin", "env:HB_PASS", "-sha256", "-days", str(a.ca_days),
         "-subj", f"{org}/CN={cn}", "-set_serial", str(serial), "-addext", "basicConstraints=critical,CA:TRUE,pathlen:0",
         "-addext", "keyUsage=critical,keyCertSign,cRLSign", "-addext", "subjectKeyIdentifier=hash", "-out", str(keys / CA_PEM)], env)
    run(gen + ["-out", str(keys / LEAF_KEY)], env)
    with tempfile.TemporaryDirectory(dir="/tmp") as t:
        tmp = Path(t)
        (tmp / "ext").write_text("basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature\nextendedKeyUsage=codeSigning\n"
                                 "subjectKeyIdentifier=hash\nauthorityKeyIdentifier=keyid\n")
        run(["openssl", "req", "-new", "-key", str(keys / LEAF_KEY), "-passin", "env:HB_PASS", "-subj", f"{org}/CN={leaf_cn}",
             "-out", str(tmp / "leaf.csr")], env)
        run(["openssl", "x509", "-req", "-in", str(tmp / "leaf.csr"), "-CA", str(keys / CA_PEM), "-CAkey", str(keys / CA_KEY),
             "-passin", "env:HB_PASS", "-set_serial", str(secrets.randbits(120) | (1 << 119)), "-days", str(a.leaf_days), "-sha256",
             "-extfile", str(tmp / "ext"), "-out", str(keys / LEAF_PEM)], env)
    ca, leaf = load_keypair(keys, pw, min_days=30)
    selftest(keys, pw)
    write_fingerprints(keys / FPS, ca, leaf)
    for f in (CA_KEY, LEAF_KEY, CA_PEM, LEAF_PEM, FPS):
        os.chmod(keys / f, 0o400 if f.endswith(".key") else 0o444)
    print("release keys created and self-tested (RAUC signs and verifies a throw-away bundle with them).")
    show(ca, leaf)
    print("\nNEXT: 1. make the offline backup NOW (docs/RELEASE_SIGNING.md section 4) and test-restore it.\n"
          "      2. write the two fingerprints above on paper/hand over by a second channel: they are what the public import is checked against.")


def selftest(keys: Path, pw: str) -> None:
    """The real RAUC signs a tiny bundle with the new key and checks it against the new CA (purpose codesign); then it must refuse a CA that is not ours."""
    with tempfile.TemporaryDirectory(dir="/tmp") as t:
        tmp = Path(t)
        (tmp / "c").mkdir()
        (tmp / "c" / "rootfs.ext4").write_bytes(os.urandom(300000))
        (tmp / "c" / "manifest.raucm").write_text("[update]\ncompatible=hifi-bridge-rpi3\nversion=0.0.0-selftest\n\n[bundle]\nformat=verity\n\n"
                                                    "[image.rootfs]\nfilename=rootfs.ext4\n")
        conf = rauc_conf(tmp, keys / CA_PEM)
        run(["rauc", f"--conf={conf}", "bundle", f"--cert={keys / LEAF_PEM}", f"--key={keys / LEAF_KEY}", str(tmp / "c"), str(tmp / "b.raucb")],
            {"RAUC_KEY_PASSPHRASE": pw})
        info = rauc_info(conf, tmp / "b.raucb", keys / CA_PEM)
        check_payload(tmp / "b.raucb", info)
        other = tmp / "other-ca.pem"
        run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-noenc", "-keyout", str(tmp / "o.key"),
             "-out", str(other), "-days", "2", "-subj", "/CN=selftest other CA", "-addext", "basicConstraints=critical,CA:TRUE",
             "-addext", "keyUsage=critical,keyCertSign"])
        if rauc_info(conf, tmp / "b.raucb", other, check=False) is not None:
            die("selftest: RAUC accepted a bundle against a foreign CA - do not use this setup")


def show(ca: x509.Certificate, leaf: x509.Certificate | None = None) -> None:
    def one(label: str, c: x509.Certificate) -> None:
        print(f"{label}\n  subject     : {subject(c)}\n  valid       : {not_before(c):%Y-%m-%d} .. {not_after(c):%Y-%m-%d} "
              f"({(not_after(c) - now_utc()).days} days left)\n  serial      : {c.serial_number:x}\n  SHA-256 (cert): {colon(cert_fp(c))}")
    one("RELEASE CA (goes into the images as the trust anchor)", ca)
    if leaf is not None:
        one("SIGNING CERTIFICATE (codeSigning; signs bundles and flash manifests)", leaf)
        print(f"  SHA-256 (public key, flash tool key): {colon(spki_fp(leaf.public_key()))}")


def write_fingerprints(path: Path, ca, leaf) -> None:
    path.write_text("Hi-Fi Bridge release keys - PUBLIC fingerprints (SHA-256)\n"
                    f"release CA certificate : {colon(cert_fp(ca))}\n  {subject(ca)}\n  valid until {not_after(ca):%Y-%m-%d}\n"
                    f"signing certificate    : {colon(cert_fp(leaf))}\n  {subject(leaf)}\n  valid until {not_after(leaf):%Y-%m-%d}\n"
                    f"flash manifest key     : {colon(spki_fp(leaf.public_key()))}   (SHA-256 of the DER public key)\n")


def cmd_fingerprint(a) -> None:
    if a.cert:
        c = read_cert(io_path(a.cert, True), a.cert)
        show(c)
        return
    ca = read_cert(KEYS / CA_PEM, "release CA")
    leaf = read_cert(KEYS / LEAF_PEM, "signing certificate")
    show(ca, leaf)
    problems = leaf_problems(leaf, ca) + ["CA: " + x for x in ca_problems(ca)]
    print("\nstatus: " + ("OK" if not problems else "PROBLEMS: " + "; ".join(problems)))
    if problems:
        raise Refuse("the key directory has problems (see above)")


def cmd_export_public(a) -> None:
    ca = read_cert(KEYS / CA_PEM, "release CA")
    leaf = read_cert(KEYS / LEAF_PEM, "signing certificate")
    refuse_on(ca_problems(ca), "release CA")
    refuse_on(leaf_problems(leaf, ca), "signing certificate")
    out = IO / a.out_dir
    if not PLAIN_NAME.match(a.out_dir) or out.exists():
        die(f"'{a.out_dir}' must be a new plain directory name inside the I/O directory")
    out.mkdir()
    (out / "release-ca.pem").write_bytes(ca.public_bytes(serialization.Encoding.PEM))
    (out / "release-signing.pem").write_bytes(leaf.public_bytes(serialization.Encoding.PEM))
    (out / "manifest-signing.pub.pem").write_bytes(spki_pem(leaf.public_key()))
    write_fingerprints(out / FPS, ca, leaf)
    for f in out.iterdir():
        if b"PRIVATE" in f.read_bytes():
            raise Refuse(f"internal error: {f.name} contains private material")      # cannot happen; defence in depth
    print(f"public files written to {a.out_dir}/ : release-ca.pem release-signing.pem manifest-signing.pub.pem {FPS}")
    show(ca, leaf)


def cmd_resign(a) -> None:
    src, devca = io_path(a.input, True), io_path(a.dev_ca, True)
    out = io_path(a.out, False)
    if a.out == a.input:
        die("input and output must differ")
    want = norm_fp(a.expect_sha256)
    got = sha256_file(src)
    if got != want:
        die(f"the input bundle's SHA-256 is {got}, not the expected {want} - not signing it")
    pw = passphrase(a)
    ca, leaf = load_keypair(KEYS, pw, min_days=a.min_days)
    dev = read_cert(devca, "development CA")
    if cert_fp(dev) == cert_fp(ca):
        die("the 'development CA' is the release CA - mixed-up files")
    with tempfile.TemporaryDirectory(dir=str(IO)) as t:
        tmp = Path(t)
        dev_conf, rel_conf = rauc_conf(tmp, devca), rauc_conf(tmp, KEYS / CA_PEM)
        if rauc_info(dev_conf, src, KEYS / CA_PEM, check=False) is not None:
            die("the input is already signed by the release CA - nothing to do")
        before = rauc_info(dev_conf, src, devca)                         # the input must carry a valid DEVELOPMENT signature
        check_name_and_version(before["update"]["compatible"], before["update"]["version"], a.expect_version, "input bundle")
        check_payload(src, before)
        part = tmp / "resigned.raucb"
        # RAUC checks the payload of the INPUT only with exclusive access, which it grants on tmpfs/overlay but, in a container, not on a bind-mounted
        # disk file system (found by CI: "unable to find mounted device for bundle"). So RAUC reads a copy on the container's tmpfs; the copy is
        # compared with the pinned SHA-256 again. The output is written next to the final name, never to the tmpfs.
        with tempfile.TemporaryDirectory(dir="/tmp") as t2:
            work_in = Path(t2) / "input.raucb"
            shutil.copyfile(src, work_in)
            if sha256_file(work_in) != want:
                die("the copy of the input bundle differs from the pinned SHA-256 (disk or memory problem) - not signing it")
            run(["rauc", f"--conf={dev_conf}", "resign", f"--cert={KEYS / LEAF_PEM}", f"--key={KEYS / LEAF_KEY}",
                 f"--signing-keyring={KEYS / CA_PEM}", str(work_in), str(part)], {"RAUC_KEY_PASSPHRASE": pw})
        after = rauc_info(rel_conf, part, KEYS / CA_PEM)
        if bundle_identity(before) != bundle_identity(after):
            die("the re-signed bundle differs from the input in more than the signature - discarded")
        root = check_payload(part, after)
        if rauc_info(rel_conf, part, devca, check=False) is not None:
            die("the re-signed bundle is still accepted by the development CA - discarded")
        os.link(part, out)                                               # never overwrites (link fails if it exists)
    final = sha256_file(out)
    (IO / (a.out + ".sha256")).write_text(f"{final}  {a.out}\n")
    print(f"re-signed: {a.out}\n  compatible   : {after['update']['compatible']}\n  version      : {after['update']['version']}\n"
          f"  input sha256 : {got}\n  output sha256: {final}\n  payload verity root: {root} (unchanged)\n"
          f"  signer       : {subject(leaf)}  cert {colon(cert_fp(leaf))}\n"
          f"checked: accepted by the release CA, refused by the development CA, identical payload and metadata.\n"
          f"NEXT: verify it independently on another machine (release_sign.sh verify), then publish.")


def manifest_checks(raw: bytes, expect_version: str | None, image: Path | None) -> dict:
    sys.path[:0] = ["/app/bridge", "/app/flashtool"]
    from hififlash import manifest as M                                  # the flash tool's own parser
    try:
        m = M.load(raw)
    except M.ManifestError as e:
        die(f"manifest: {e}")
    check_name_and_version(m["compatible"], m["version"], expect_version, "manifest")
    if not re.fullmatch(r"[0-9a-f]{64}", m["sha256"]):
        die("manifest: sha256 is not lower-case hex")
    if not PLAIN_NAME.match(m["image"]) or not m["image"].startswith(f"hifi-bridge-{m['compatible']}-{m['version']}"):
        die("manifest: image name does not match compatible/version (hifi-bridge-<compatible>-<version>...)")
    if image is not None:
        if image.name != m["image"]:
            die(f"the image file is called {image.name}, the manifest says {m['image']}")
        if image.stat().st_size != m["size"] or sha256_file(image) != m["sha256"]:
            die("the image does not match the manifest's size/sha256")
    return m


def verify_sig_both_ways(raw: bytes, sig: bytes, pub_pem: bytes, tmp: Path) -> None:
    """The flash tool's verifier AND `openssl dgst -verify` must both accept - two implementations."""
    sys.path[:0] = ["/app/bridge", "/app/flashtool"]
    from hififlash import manifest as M
    try:
        M.verify_signature(raw, sig, {"release": pub_pem})
    except M.ManifestError as e:
        die(f"manifest signature: {e}")
    (tmp / "m").write_bytes(raw)
    (tmp / "s").write_bytes(sig)
    (tmp / "p").write_bytes(pub_pem)
    r = run(["openssl", "dgst", "-sha256", "-verify", str(tmp / "p"), "-signature", str(tmp / "s"), str(tmp / "m")], check=False)
    if r.returncode:
        die("manifest signature: openssl does not accept it")


def cmd_sign_manifest(a) -> None:
    mpath = io_path(a.manifest, True)
    sigpath = io_path(a.manifest + ".sig", False)
    raw = mpath.read_bytes()
    image = io_path(a.image, True) if a.image else None
    m = manifest_checks(raw, a.expect_version, image)
    if image is None and not a.no_image_check:
        die("give --image (the manifest is checked against the real image) or, deliberately, --no-image-check")
    pw = passphrase(a)
    ca, leaf = load_keypair(KEYS, pw, min_days=a.min_days)
    with tempfile.TemporaryDirectory(dir=str(IO)) as t:
        tmp = Path(t)
        run(["openssl", "dgst", "-sha256", "-sign", str(KEYS / LEAF_KEY), "-passin", "env:HB_PASS", "-out", str(tmp / "sig"), str(mpath)],
            {"HB_PASS": pw})
        sig = (tmp / "sig").read_bytes()
        verify_sig_both_ways(raw, sig, spki_pem(leaf.public_key()), tmp)
        tampered = bytearray(raw)
        tampered[len(tampered) // 2] ^= 1                                # a changed manifest must NOT verify with this signature
        try:
            verify_sig_both_ways(bytes(tampered), sig, spki_pem(leaf.public_key()), tmp)
            die("internal check failed: a modified manifest was accepted")
        except Refuse:
            pass
        os.link(tmp / "sig", sigpath)
    print(f"signed: {a.manifest}.sig  (version {m['version']}, {m['compatible']}, image {m['image']})\n"
          f"  manifest sha256: {hashlib.sha256(raw).hexdigest()}\n  signature sha256: {sha256_file(sigpath)}\n"
          f"  flash manifest key: {colon(spki_fp(leaf.public_key()))}\n"
          "checked: the flash tool's verifier and openssl accept it; a modified manifest is refused.")


def cmd_verify(a) -> None:
    """PUBLIC material only: no key directory is needed (or mounted)."""
    ca = read_cert(io_path(a.ca, True), "release CA")
    refuse_on(ca_problems(ca), "release CA")
    if a.expect_ca_sha256 and cert_fp(ca) != norm_fp(a.expect_ca_sha256):
        die(f"the CA's fingerprint is {colon(cert_fp(ca))}, not the expected one")
    if not a.expect_ca_sha256:
        print("WARNING: no --expect-ca-sha256 given - the CA file is taken as it is. Compare its fingerprint yourself.")
    done, bundle_info, mani = [], None, None
    with tempfile.TemporaryDirectory(dir="/tmp") as t:
        tmp = Path(t)
        if a.bundle:
            b = io_path(a.bundle, True)
            conf = rauc_conf(tmp, io_path(a.ca, True))
            bundle_info = rauc_info(conf, b, io_path(a.ca, True))
            check_name_and_version(bundle_info["update"]["compatible"], bundle_info["update"]["version"], a.expect_version, "bundle")
            root = check_payload(b, bundle_info)
            side = IO / (a.bundle + ".sha256")
            if side.is_file():
                if side.read_text().split()[0] != sha256_file(b):
                    die("the bundle does not match its .sha256 file")
                done.append("bundle SHA-256 equals its .sha256 file")
            done.append(f"bundle signature valid for the release CA (codeSigning), payload equals the signed dm-verity root {root[:16]}...")
        if a.manifest:
            if not (a.sig and (a.manifest_key or a.signing_cert)):
                die("--manifest needs --sig and --manifest-key (or --signing-cert)")
            raw = io_path(a.manifest, True).read_bytes()
            mani = manifest_checks(raw, a.expect_version, io_path(a.image, True) if a.image else None)
            if a.signing_cert:
                leaf = read_cert(io_path(a.signing_cert, True), "signing certificate")
                refuse_on(leaf_problems(leaf, ca), "signing certificate")
                pub = spki_pem(leaf.public_key())
                done.append("signing certificate chains to the release CA (codeSigning)")
            else:
                pub = io_path(a.manifest_key, True).read_bytes()
            verify_sig_both_ways(raw, io_path(a.sig, True).read_bytes(), pub, tmp)
            done.append("manifest signature valid (flash tool verifier and openssl)")
            if a.image:
                done.append("image matches the manifest (size, sha256)")
        elif a.image or a.sig or a.manifest_key or a.signing_cert:
            die("--image/--sig/--manifest-key/--signing-cert need --manifest")
    if not (a.bundle or a.manifest):
        die("nothing to verify: give --bundle and/or --manifest")
    if bundle_info and mani:
        if (bundle_info["update"]["version"], bundle_info["update"]["compatible"]) != (mani["version"], mani["compatible"]):
            die("bundle and manifest are for different versions/boards")
        done.append("bundle and manifest agree on version and board")
    print("VERIFIED\n  " + "\n  ".join(done))


def cmd_check_ca(a) -> None:
    c = read_cert(io_path(a.file, True), "release CA")
    if cert_fp(c) != norm_fp(a.expect_sha256):
        die(f"the CA's SHA-256 is {colon(cert_fp(c))}, which is not the expected fingerprint")
    refuse_on(ca_problems(c, a.min_days, strict=True), "release CA")
    print(f"release CA OK: {subject(c)}  {colon(cert_fp(c))}")


def cmd_import_public(a) -> None:
    ca_dir, key_dir = Path(os.environ.get("RELEASE_REPO_CA_DIR", "/repo-ca")), Path(os.environ.get("RELEASE_REPO_KEYS_DIR", "/repo-flashkeys"))
    ca = read_cert(io_path(a.ca, True), "release CA")
    if cert_fp(ca) != norm_fp(a.expect_ca_sha256):
        die(f"the CA's SHA-256 is {colon(cert_fp(ca))}, not the fingerprint you gave - NOT imported")
    refuse_on(ca_problems(ca, a.min_days, strict=True), "release CA")
    reject = Path(os.environ.get("RELEASE_REJECT_DIR", "/reject"))       # public development CAs mounted by the wrapper
    for rej in sorted(reject.glob("*")) if reject.is_dir() else []:
        try:
            known = cert_fp(read_cert(rej, "reject"))
        except Refuse:
            continue                                                     # an unreadable list entry cannot match anything
        if known == cert_fp(ca):
            die(f"this is a known DEVELOPMENT CA ({rej.name}) - NOT imported")
    pem = ca.public_bytes(serialization.Encoding.PEM)
    plan = [(ca_dir / "release-ca.pem", pem, "release CA (image trust anchor)")]
    if a.manifest_key:
        raw = io_path(a.manifest_key, True).read_bytes()
        if b"PRIVATE" in raw or raw.count(b"BEGIN PUBLIC KEY") != 1:
            die("manifest key: exactly one PEM public key, no private material")
        try:
            pub = serialization.load_pem_public_key(raw)
        except ValueError:
            die("manifest key: not a PEM public key")
        if not is_p256(pub):
            die("manifest key: not ECDSA P-256")
        if not a.expect_key_sha256 or spki_fp(pub) != norm_fp(a.expect_key_sha256):
            die(f"the manifest key's fingerprint is {colon(spki_fp(pub))}; give it with --expect-key-sha256 (as the owner wrote it down) - NOT imported")
        plan.append((key_dir / "hifi-bridge-release.pem", spki_pem(pub), "flash manifest key"))
    elif a.expect_key_sha256:
        die("--expect-key-sha256 without --manifest-key")
    for dest, data, what in plan:                                        # check everything first, write afterwards
        if dest.exists() and dest.read_bytes() != data:
            die(f"{dest.name} already exists with different content - a changed trust anchor is a deliberate, reviewed change; nothing imported")
    for dest, data, what in plan:
        if dest.exists():
            print(f"unchanged: {dest.name} ({what}) is already imported")
            continue
        dest.write_bytes(data)
        print(f"imported : {dest.name} ({what})")
    print(f"CA fingerprint {colon(cert_fp(ca))}\nNEXT: review `git diff`, run the tests, commit the PUBLIC files (never anything else).")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="release_sign", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    def add(name, fn, **kw):
        p = sub.add_parser(name, **kw)
        p.set_defaults(fn=fn)
        return p
    p = add("init", cmd_init)
    p.add_argument("--passphrase-file")
    p.add_argument("--ca-days", type=int, default=3650)
    p.add_argument("--leaf-days", type=int, default=730)
    p.add_argument("--ca-name", default="1", help="suffix of the common name (e.g. the CA generation)")
    p = add("fingerprint", cmd_fingerprint)
    p.add_argument("--cert")
    add("export-public", cmd_export_public).add_argument("--out-dir", default="public")
    p = add("resign", cmd_resign)
    p.add_argument("--in", dest="input", required=True)
    p.add_argument("--dev-ca", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--expect-sha256", required=True, help="SHA-256 of the input bundle as recorded by the build (compared before signing)")
    p.add_argument("--expect-version", required=True)
    p.add_argument("--min-days", type=int, default=30, help="refuse to sign when the signing certificate expires sooner")
    p.add_argument("--passphrase-file")
    p = add("sign-manifest", cmd_sign_manifest)
    p.add_argument("--manifest", required=True)
    p.add_argument("--image")
    p.add_argument("--no-image-check", action="store_true")
    p.add_argument("--expect-version", required=True)
    p.add_argument("--min-days", type=int, default=30)
    p.add_argument("--passphrase-file")
    p = add("verify", cmd_verify)
    p.add_argument("--ca", required=True)
    p.add_argument("--expect-ca-sha256")
    p.add_argument("--bundle")
    p.add_argument("--manifest")
    p.add_argument("--sig")
    p.add_argument("--manifest-key")
    p.add_argument("--signing-cert")
    p.add_argument("--image")
    p.add_argument("--expect-version")
    p = add("check-ca", cmd_check_ca)
    p.add_argument("--file", required=True)
    p.add_argument("--expect-sha256", required=True)
    p.add_argument("--min-days", type=int, default=0)
    p = add("import-public", cmd_import_public)
    p.add_argument("--ca", required=True)
    p.add_argument("--expect-ca-sha256", required=True)
    p.add_argument("--manifest-key")
    p.add_argument("--expect-key-sha256")
    p.add_argument("--min-days", type=int, default=365)
    return ap


def main(argv=None) -> int:
    a = build_parser().parse_args(argv)
    try:
        a.fn(a)
    except Refuse as e:
        print(f"release_sign: REFUSED: {e}", file=sys.stderr)
        return 2
    except (OSError, KeyError, ValueError) as e:
        print(f"release_sign: ERROR: {type(e).__name__}: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
