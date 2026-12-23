#!/usr/bin/env bash
# REHEARSAL of the offline release signing (gate K-2, docs/RELEASE_SIGNING.md) with a THROW-AWAY CA, through the real wrapper
# scripts/release_sign.sh in the locked-down container (no network): init -> dev-signed bundle -> resign -> manifest signature ->
# independent verify, and the refusals that matter (manipulation, wrong CA, development CA, wrong passphrase, overwrite, mix-ups).
# Everything lives in one temporary directory OUTSIDE the repository, removed at the end. No real key exists or is touched; the passphrase
# below is public and only protects the throw-away keys. Needs Docker and the btbridge-os image; builds nothing.
set -uo pipefail
cd "$(dirname "$0")/.." || exit 2
REPO="$PWD"
# shellcheck source=lib/common.sh
. scripts/lib/common.sh
hb_require
IMAGE="${HIFI_RELEASE_IMAGE:-btbridge-os:dev}"
docker image inspect "$IMAGE" >/dev/null 2>&1 || { echo "rehearsal: image $IMAGE missing (scripts/run_os.sh builds it)" >&2; exit 2; }
W=$(mktemp -d "${TMPDIR:-/tmp}/hifi-rehearsal.XXXXXX")
[ "${HIFI_REHEARSAL_KEEP:-0}" = 1 ] || trap 'rm -rf "$W"' EXIT
chmod 700 "$W"
mkdir -p "$W/io" "$W/dev"
PASS="$W/pass"; printf 'rehearsal-only-passphrase-1\n' > "$PASS"; chmod 600 "$PASS"
printf 'a-different-wrong-passphrase\n' > "$W/wrong"; chmod 600 "$W/wrong"
KEYS="$W/keys"; IO="$W/io"
F=0; N=0
trust_snapshot() { (cd "$REPO" && find os/br2-external/board/hifi-bridge/keys flashtool/hififlash/keys -type f -exec sha256sum {} + | sort); }
TRUST_BEFORE=$(trust_snapshot)
ok()   { N=$((N + 1)); echo "ok   $*"; }
fail() { N=$((N + 1)); F=$((F + 1)); echo "FAIL $*"; }
rs() { "$REPO/scripts/release_sign.sh" "$@"; }
must_pass()   { local n=$1; shift; if out=$("$@" 2>&1); then ok "$n"; else fail "$n: $out"; fi; }
must_refuse() {	# name, regex the refusal message must match (the right reason, not just any failure), command...
	local n=$1 re=$2; shift 2; out=$("$@" 2>&1); rc=$?
	if [ $rc -ne 0 ] && echo "$out" | grep -qE -- "$re"; then ok "refused: $n"; else fail "$n was NOT refused for the right reason (rc=$rc, wanted /$re/): $out"; fi
}

echo "### throw-away development material (a dev CA, a dev-signed bundle, a fake card image and its manifest)"
docker run --rm --network none -u "$(id -u):$(id -g)" -e HOME=/tmp -e PYTHONPATH=/app/bridge:/app/flashtool --tmpfs /tmp:rw,size=256m \
	-v "$W/dev:/out" -v "$REPO/bridge:/app/bridge:ro" -v "$REPO/flashtool:/app/flashtool:ro" "$IMAGE" bash -c '
set -euo pipefail; umask 077; cd /tmp
openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -noenc -keyout dca.key -out /out/dev-ca.pem -days 30 -subj "/CN=Hi-Fi Bridge DEV update CA rehearsal" \
  -addext basicConstraints=critical,CA:TRUE -addext keyUsage=critical,keyCertSign,cRLSign 2>/dev/null
printf "basicConstraints=CA:FALSE\nkeyUsage=critical,digitalSignature\nextendedKeyUsage=codeSigning\n" > ext
openssl req -newkey ec -pkeyopt ec_paramgen_curve:P-256 -noenc -keyout dl.key -subj /CN=dev-sign -out dl.csr 2>/dev/null
openssl x509 -req -in dl.csr -CA /out/dev-ca.pem -CAkey dca.key -CAcreateserial -out dl.pem -days 20 -extfile ext 2>/dev/null
mkdir c; head -c 2500000 /dev/urandom > c/rootfs.ext4
printf "[update]\ncompatible=hifi-bridge-rpi3\nversion=1.0.0-beta.1\n\n[bundle]\nformat=verity\n\n[image.rootfs]\nfilename=rootfs.ext4\n" > c/manifest.raucm
printf "[system]\ncompatible=hifi-bridge-rpi3\nbootloader=noop\n[keyring]\npath=/out/dev-ca.pem\ncheck-purpose=codesign\n" > s.conf
rauc --conf=s.conf bundle --cert=dl.pem --key=dl.key c /out/hifi-bridge-hifi-bridge-rpi3-1.0.0-beta.1.raucb >/dev/null 2>&1
head -c 1500000 /dev/urandom > /out/hifi-bridge-hifi-bridge-rpi3-1.0.0-beta.1.img
python3 - <<PY
import hashlib
from hififlash import manifest as M
p = "/out/hifi-bridge-hifi-bridge-rpi3-1.0.0-beta.1.img"; d = open(p, "rb").read()
m = {"format": M.FORMAT, "compatible": "hifi-bridge-rpi3", "version": "1.0.0-beta.1", "image": p.split("/")[-1], "size": len(d),
     "sha256": hashlib.sha256(d).hexdigest(), "slot": {"file": "hifi-provision.json", "offset": 8192, "size": 4096}}
open(p + ".manifest.json", "wb").write(M.dumps(m))
PY
chmod -R go+rX /out' || { echo "rehearsal: could not create the development material" >&2; exit 2; }
B=hifi-bridge-hifi-bridge-rpi3-1.0.0-beta.1.raucb; IMG=hifi-bridge-hifi-bridge-rpi3-1.0.0-beta.1.img; MAN=$IMG.manifest.json
cp "$W/dev/$B" "$W/dev/$IMG" "$W/dev/$MAN" "$W/dev/dev-ca.pem" "$IO/"
INSHA=$(sha256sum "$IO/$B" | cut -d' ' -f1)

echo "### 1. create the throw-away release CA and signing certificate"
must_pass "init" rs init --keys "$KEYS" --ca-name "1 REHEARSAL throw-away" --passphrase-file "$PASS"
must_refuse "init into a non-empty key directory" 'not empty' rs init --keys "$KEYS" --passphrase-file "$PASS"
must_refuse "a key directory with mode 755" 'has mode 755' bash -c "chmod 755 '$KEYS'; '$REPO/scripts/release_sign.sh' fingerprint --keys '$KEYS'; r=\$?; chmod 700 '$KEYS'; exit \$r"
must_refuse "a key directory inside the repository" 'inside the repository' rs init --keys "$REPO/.keys-rehearsal-should-never-exist" --passphrase-file "$PASS"
rm -rf "$REPO/.keys-rehearsal-should-never-exist"
must_refuse "a passphrase on the command line" 'never accepted on the command line' rs init --keys "$W/k2" --passphrase hunter2
must_pass "fingerprint" rs fingerprint --keys "$KEYS"
must_pass "export-public" rs export-public --keys "$KEYS" --io "$IO"
if grep -rl "PRIVATE" "$IO/public" >/dev/null 2>&1; then fail "public export contains private material"; else ok "public export has no private material"; fi
must_refuse "export-public over an existing directory" 'must be a new plain directory' rs export-public --keys "$KEYS" --io "$IO"
CAFP=$(sed -n 's/^release CA certificate : //p' "$IO/public/FINGERPRINTS.txt")
[ -n "$CAFP" ] || { echo "rehearsal: no CA fingerprint in the public export" >&2; exit 2; }
cp "$IO/public/release-ca.pem" "$IO/release-ca.pem"; cp "$IO/public/release-signing.pem" "$IO/release-signing.pem"; cp "$IO/public/manifest-signing.pub.pem" "$IO/manifest-signing.pub.pem"

echo "### 2. re-sign the development bundle"
R=(--keys "$KEYS" --io "$IO" --in "$B" --dev-ca dev-ca.pem --out "release-$B" --expect-version 1.0.0-beta.1)
must_refuse "resign with a wrong expected SHA-256" 'not the expected' rs resign "${R[@]}" --expect-sha256 "$(printf '0%.0s' $(seq 64))" --passphrase-file "$PASS"
must_refuse "resign with a wrong expected version" 'expected' rs resign --keys "$KEYS" --io "$IO" --in "$B" --dev-ca dev-ca.pem --out "release-$B" --expect-version 1.0.0 --expect-sha256 "$INSHA" --passphrase-file "$PASS"
must_refuse "resign with a wrong passphrase" 'wrong passphrase' rs resign "${R[@]}" --expect-sha256 "$INSHA" --passphrase-file "$W/wrong"
must_refuse "resign when the 'development CA' is the release CA" 'mixed-up files' rs resign --keys "$KEYS" --io "$IO" --in "$B" --dev-ca release-ca.pem --out "release-$B" --expect-version 1.0.0-beta.1 --expect-sha256 "$INSHA" --passphrase-file "$PASS"
must_pass "resign" rs resign "${R[@]}" --expect-sha256 "$INSHA" --passphrase-file "$PASS"
must_refuse "resign over an existing output" 'already exists' rs resign "${R[@]}" --expect-sha256 "$INSHA" --passphrase-file "$PASS"
RB=release-$B
RSHA=$(sha256sum "$IO/$RB" | cut -d' ' -f1)
must_refuse "resign of an already release-signed bundle" 'already signed by the release CA' rs resign --keys "$KEYS" --io "$IO" --in "$RB" --dev-ca dev-ca.pem --out again-$B --expect-version 1.0.0-beta.1 --expect-sha256 "$RSHA" --passphrase-file "$PASS"

echo "### 3. sign the flash manifest"
M=(--keys "$KEYS" --io "$IO" --manifest "$MAN" --image "$IMG" --expect-version 1.0.0-beta.1)
must_refuse "manifest without the image" '--image' rs sign-manifest --keys "$KEYS" --io "$IO" --manifest "$MAN" --expect-version 1.0.0-beta.1 --passphrase-file "$PASS"
must_refuse "manifest for another version" 'expected' rs sign-manifest --keys "$KEYS" --io "$IO" --manifest "$MAN" --image "$IMG" --expect-version 1.0.0 --passphrase-file "$PASS"
cp "$IO/$IMG" "$IO/tampered.img"; printf 'X' | dd of="$IO/tampered.img" bs=1 seek=100 conv=notrunc 2>/dev/null
must_pass "sign-manifest" rs sign-manifest "${M[@]}" --passphrase-file "$PASS"
must_refuse "sign-manifest over an existing signature" 'already exists' rs sign-manifest "${M[@]}" --passphrase-file "$PASS"
mkdir -p "$W/t"; cp "$IO/$MAN" "$W/t/"
cp "$IO/$MAN" "$IO/tampered.manifest.json"
must_refuse "image that does not match the manifest" 'does not match|is called' rs sign-manifest --keys "$KEYS" --io "$IO" --manifest tampered.manifest.json --image tampered.img --expect-version 1.0.0-beta.1 --passphrase-file "$PASS"

echo "### 4. independent verification with PUBLIC files only (no key directory is mounted)"
V=(--io "$IO" --ca release-ca.pem --expect-ca-sha256 "$CAFP" --expect-version 1.0.0-beta.1)
VM=(--manifest "$MAN" --sig "$MAN.sig" --signing-cert release-signing.pem --image "$IMG")
must_pass "verify bundle + manifest + image (signing certificate)" rs verify "${V[@]}" --bundle "$RB" "${VM[@]}"
must_pass "verify manifest with the bare public key" rs verify "${V[@]}" --manifest "$MAN" --sig "$MAN.sig" --manifest-key manifest-signing.pub.pem
must_refuse "the development-signed bundle against the release CA" 'RAUC refuses' rs verify "${V[@]}" --bundle "$B"
must_refuse "the release bundle against the development CA" 'RAUC refuses' rs verify --io "$IO" --ca dev-ca.pem --bundle "$RB"
must_refuse "a different expected CA fingerprint" 'not the expected one' rs verify --io "$IO" --ca release-ca.pem --expect-ca-sha256 "$(printf 'ab%.0s' $(seq 32))" --bundle "$RB"
must_refuse "another expected version" 'expected' rs verify --io "$IO" --ca release-ca.pem --expect-version 1.0.1 --bundle "$RB"
# manipulation: one byte in the payload, in the signature, truncation, appended data
python3 - "$IO" "$RB" <<'PY'
import sys, shutil
io, rb = sys.argv[1:]
d = bytearray(open(f"{io}/{rb}", "rb").read())
def put(name, data): open(f"{io}/{name}", "wb").write(bytes(data))
t = bytearray(d); t[len(t) // 3] ^= 1; put("flip-payload.raucb", t)
t = bytearray(d); t[-100] ^= 1; put("flip-signature.raucb", t)
put("truncated.raucb", d[:-4096]); put("appended.raucb", bytes(d) + b"\0" * 64)
m = bytearray(open(f"{io}/{rb.replace('release-', '').replace('.raucb', '.img')}.manifest.json", "rb").read()); m[len(m) // 2] ^= 1
put("flip.manifest.json", m)
s = bytearray(open(f"{io}/{rb.replace('release-', '').replace('.raucb', '.img')}.manifest.json.sig", "rb").read()); s[10] ^= 1
put("flip.sig", s)
PY
for f in flip-payload flip-signature truncated appended; do must_refuse "manipulated bundle ($f)" 'dm-verity|RAUC refuses|layout|truncated' rs verify "${V[@]}" --bundle "$f.raucb"; done
must_refuse "manipulated manifest" 'signature' rs verify "${V[@]}" --manifest flip.manifest.json --sig "$MAN.sig" --signing-cert release-signing.pem
must_refuse "manipulated manifest signature" 'signature' rs verify "${V[@]}" --manifest "$MAN" --sig flip.sig --signing-cert release-signing.pem
must_refuse "manifest signature of a foreign key" 'signature|public key' rs verify "${V[@]}" --manifest "$MAN" --sig "$MAN.sig" --manifest-key release-signing.pem
must_refuse "image that differs from the manifest" 'does not match|manifest' rs verify "${V[@]}" --manifest "$MAN" --sig "$MAN.sig" --signing-cert release-signing.pem --image tampered.img
must_refuse "nothing to verify" 'nothing to verify' rs verify "${V[@]}"
must_refuse "verify with a key directory" 'does not use --keys' rs verify "${V[@]}" --keys "$KEYS" --bundle "$RB"

echo "### 5. the controlled public import refuses (it must never write in this rehearsal)"
must_refuse "import with a wrong fingerprint" 'not the fingerprint you gave' rs import-public --io "$IO" --ca release-ca.pem --expect-ca-sha256 "$(printf 'cd%.0s' $(seq 32))"
must_refuse "import of a rehearsal/throw-away CA (name check, 365 days validity rule)" 'development/temporary|expires' rs import-public --io "$IO" --ca release-ca.pem --expect-ca-sha256 "$CAFP"
must_refuse "import of the development CA" 'development|expires|known' rs import-public --io "$IO" --ca dev-ca.pem --expect-ca-sha256 "$(rs fingerprint --io "$IO" --cert dev-ca.pem | sed -n 's/.*SHA-256 (cert): //p')"
[ "$(trust_snapshot)" = "$TRUST_BEFORE" ] && ok "the repository's trust directories are untouched" || fail "the repository's trust directories changed"

echo "### 6. the official release build refuses unless everything is in order (--check-only: no Buildroot, no build)"
K7="$W/k7"; IO7="$W/io7"; mkdir -p "$IO7"
must_pass "second throw-away CA with a plain name (init)" rs init --keys "$K7" --ca-name 7 --passphrase-file "$PASS"
must_pass "second CA export" rs export-public --keys "$K7" --io "$IO7"
FP7=$(sed -n 's/^release CA certificate : //p' "$IO7/public/FINGERPRINTS.txt")
G="$W/guard"; mkdir -p "$G/scripts" "$G/bridge/btbridge" "$G/os/tools" "$G/os/br2-external/board/hifi-bridge/keys" "$G/flashtool/hififlash/keys"
cp "$REPO/scripts/os_build.sh" "$G/scripts/"; cp -r "$REPO/scripts/lib" "$G/scripts/lib"; cp "$REPO/os/tools/release_sign.py" "$G/os/tools/"
printf '__version__ = "1.0.0-beta.1"\n' > "$G/bridge/btbridge/__init__.py"
cp "$IO7/public/release-ca.pem" "$G/os/br2-external/board/hifi-bridge/keys/release-ca.pem"
cp "$IO7/public/manifest-signing.pub.pem" "$G/flashtool/hififlash/keys/hifi-bridge-release.pem"
g() { git -C "$G" -c user.name=rehearsal -c user.email=rehearsal@example.invalid "$@"; }
g init -q -b main && g add -A && g commit -q -m rehearsal
build_check() { ( cd "$G" && env HIFI_RELEASE_VERSION="${GVER:-1.0.0-beta.1}" HIFI_RELEASE_CA_SHA256="${GFP:-$FP7}" scripts/os_build.sh "${GBOARD:-rpi3_64}" --release --check-only ); }
must_pass "release checks pass for the committed CA, the version and a clean tree" build_check
GVER=1.0.1 must_refuse "a version other than the intended one" 'not .1.0.1' build_check
GFP="$(printf 'ef%.0s' $(seq 32))" must_refuse "another CA fingerprint than the owner wrote down" 'not the expected one' build_check
GBOARD=rpi4_64 must_refuse "a board that never ran on hardware" 'only offered for rpi3_64' build_check
printf '__version__ = "1.0.0-dev"\n' > "$G/bridge/btbridge/__init__.py"; g commit -qam dev
GVER=1.0.0-dev must_refuse "a development version" 'development version' build_check
printf '__version__ = "1.0.0-beta.1"\n' > "$G/bridge/btbridge/__init__.py"; g commit -qam back
echo scratch > "$G/untracked.txt"
must_refuse "an unclean tree (untracked file)" 'not clean' build_check
rm "$G/untracked.txt"
g rm -q flashtool/hififlash/keys/hifi-bridge-release.pem; g commit -qm "drop flash key"
must_refuse "a release without the flash tool's public key" 'manifest key' build_check
g reset -q --hard HEAD~1
g rm -q os/br2-external/board/hifi-bridge/keys/release-ca.pem; g commit -qm "drop CA"
must_refuse "a release without a committed CA" 'not committed' build_check
g reset -q --hard HEAD~1
must_pass "release checks pass again after restoring" build_check

echo "### $N checks, $F failed"
[ "$F" -eq 0 ]
