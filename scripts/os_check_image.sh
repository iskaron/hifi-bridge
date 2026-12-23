#!/usr/bin/env bash
# All static checks of a BUILT development image (after scripts/os_build.sh), in Docker. Hardware-free: nothing is booted, no host block
# device or loop mount is used. The card image is taken apart inside the container (sfdisk/dd, mtools, debugfs rdump as container root so
# owners and modes are the image's; the extracted trees stay in the container and disappear with it).
#
#   scripts/os_check_image.sh <board>       board: rpi3_64 | rpi4_64 | rpizero2w_64
#   scripts/os_check_image.sh rpi3_64 --release     the image of `os_build.sh rpi3_64 --release` ($HIFI_RELEASE_VERSION required): expects the release
#                                           variant, the committed official CA as the only keyring entry and no development CA; writes nothing into the repository
#
# Checks (os/tools/image_check.py): identity (development variant), MBR layout and slot sizes, manifest + provisioning slot, boot FAT
# (firmware, U-Boot, config.txt), kernel in the slot, read-only root (fstab, bootargs, /var overlay), data partition + bind mounts, RAUC
# (system.conf, keyring = public dev CA only, fw_env vs. U-Boot's CONFIG_ENV_SIZE), both U-Boot environment copies (content, serials,
# defaults, Linux-side default /etc/u-boot-initial-env, U-Boot's compiled-in default, the corruption matrix with the image's libubootenv
# compiled from the same source + patches, previous uboot-tools as INFO comparison, boot.scr fail-safe), per-board radio and boot
# firmware + licence texts, root-owned boot FAT and its only writer,
# users locked, no remote login, setuid list, bridge + bytecode, enabled units, `systemd-analyze verify --root` and offline `security` of
# our units, network/firewall/resolved/firmware facts, sizes; the persistence rule (journald volatile + bounded, no core dumps, allow-list
# of persistent paths from os/storage.json, unit/tmpfiles write paths, OTA staging cleanup) and the card layout of DECISIONS #120 (partition
# sizes, fits a 2 GB card, the fresh data partition holds one update, slot headroom).
# Then the secret scan (os/tools/secret_scan.py) over the rootfs tree, the boot tree and the RAW card image, and a file manifest of the
# rootfs (os/tools/tree_manifest.py) for reproducibility comparisons.
#
# Results: $OUT/hifi/check/ (image-check.{json,md}, secret-scan.json, rootfs-manifest.tsv, boot-manifest.tsv). Copied as evidence (with
# the build's SBOM, licence report and legal-info manifest.csv) to
# reports/evidence/os_image_<board>.md and reports/evidence/os_secret_scan_<board>.json. Exit code: non-zero if any check fails.
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
REPO="$PWD"
# shellcheck source=lib/common.sh
. scripts/lib/common.sh
hb_require
hb_ensure_images btbridge-os:dev
BOARD="${1:?usage: os_check_image.sh <rpi3_64|rpi4_64|rpizero2w_64> [--release]}"
RELEASE=0
case "${2:-}" in "") ;; --release) RELEASE=1 ;; *) echo "os_check_image: unknown argument ${2}" >&2; exit 2 ;; esac
LAB="${HIFI_LAB:-$REPO/.lab}"
OUT="${HIFI_OS_OUT:-$LAB/br-out/$BOARD}"
CAMOUNT=(-v "$LAB/dev-update-ca/ca.pem":/devca/ca.pem:ro) CAARGS="--dev-ca /devca/ca.pem"
if [ "$RELEASE" = 1 ]; then
	[ -n "${HIFI_RELEASE_VERSION:-}" ] || { echo "os_check_image: --release needs HIFI_RELEASE_VERSION (the version you intend to release)" >&2; exit 2; }
	OUT="${HIFI_OS_OUT:-$LAB/br-out/$BOARD-release}"
	CAMOUNT=(-v "$REPO/os/br2-external/board/hifi-bridge/keys/release-ca.pem":/relca/ca.pem:ro)
	CAARGS="--release-ca /relca/ca.pem --expect-version $HIFI_RELEASE_VERSION"
	[ ! -f "$LAB/dev-update-ca/ca.pem" ] || { CAMOUNT+=(-v "$LAB/dev-update-ca/ca.pem":/devca/ca.pem:ro); CAARGS="$CAARGS --dev-ca /devca/ca.pem"; }
fi
[ -d "$OUT/images" ] || { echo "os_check_image: no build in $OUT (run scripts/os_build.sh $BOARD)" >&2; exit 2; }
mkdir -p "$OUT/hifi/check"
name="hifi-os-check-$BOARD"
docker rm -f "$name" >/dev/null 2>&1 || true
docker run --rm --name "$name" --network none --cpus=2 --memory=4g -e BOARD="$BOARD" -e LABEL="${HIFI_EVIDENCE_LABEL:-}" -e HOST_UID="$(id -u)" -e HOST_GID="$(id -g)" \
	-v "$REPO":/work:ro -v "$OUT":/out "${CAMOUNT[@]}" -e CAARGS="$CAARGS" btbridge-os:dev bash -c '
set -uo pipefail
O=/out; C=$O/hifi/check; W=/tmp/chk; T=/work/os/tools
rm -rf $C/*; mkdir -p $W/rootfs $W/boot
img=$(ls -t $O/images/hifi-bridge-*.img 2>/dev/null | head -1)
[ -n "$img" ] || { echo "no card image in $O/images"; exit 2; }
echo "image: $(basename $img) ($(stat -c %s $img) bytes)"
python3 - "$img" "$W" <<PY
import json, subprocess, sys
img, w = sys.argv[1:]
pt = json.loads(subprocess.run(["sfdisk", "--json", img], capture_output=True, text=True, check=True).stdout)["partitiontable"]
with open(img, "rb") as fh:
    for i, p in enumerate(pt["partitions"], 1):
        fh.seek(p["start"] * 512)
        left = p["size"] * 512
        with open(f"{w}/p{i}", "wb") as out:
            while left:
                b = fh.read(min(left, 1 << 22)); out.write(b); left -= len(b)
PY
mcopy -s -n -i $W/p1 "::*" $W/boot/ || exit 3
debugfs -R "rdump / $W/rootfs" $W/p2 2>&1 | grep -v "^debugfs " | head -5
# slot B must be empty on a fresh card (boot.cmd never tries it, RAUC fills it)
if [ -n "$(tr -d "\0" < $W/p3 | head -c 1)" ]; then echo "slot B: NOT EMPTY"; slotb=1; else echo "slot B: all zero"; slotb=0; fi
dumpimage -T script -p 0 -o $W/boot.cmd $W/boot/boot.scr >/dev/null
bootargs=$(sed -n "s/^setenv bootargs \"\(.*\)\"$/\1/p" $W/boot.cmd | tail -1)
ucfg=$(ls -d $O/build/uboot-*/.config 2>/dev/null | grep -v tools | head -1)
# the environment tools of the image for the corruption matrix: libubootenv from the same source + patches, compiled natively (SIMULATED);
# the uboot-tools host build (the implementation of the previous images) runs the same matrix as an INFO comparison
/work/os/tools/build_libubootenv.sh $W/libubootenv || exit 3
cmp=""
[ -x $O/host/bin/fw_printenv ] && { mkdir -p $W/uboot-tools && cp $O/host/bin/fw_printenv $W/uboot-tools/ && ln -s fw_printenv $W/uboot-tools/fw_setenv \
	&& cmp="--compare-fw-printenv $W/uboot-tools/fw_printenv"; }
python3 $T/image_check.py --board $BOARD --image $img --manifest $img.manifest.json --rootfs $W/rootfs --boot $W/boot \
	--config $O/.config --rootfs-img $O/images/rootfs.ext4 --slot-a $W/p2 $CAARGS \
	--file-list $O/build/packages-file-list.txt --uboot-config "$ucfg" --bootargs "$bootargs" \
	--fw-printenv $W/libubootenv/fw_printenv $cmp --boot-script $W/boot.cmd --data-img $W/p4 --label "$LABEL" \
	--json $C/image-check.json --md $C/image-check.md
rc=$?
[ $slotb -eq 0 ] || rc=1
echo "--- secret scan"
python3 $T/secret_scan.py --tree $W/rootfs --tree $W/boot --raw $img --json $C/secret-scan.json; s=$?
python3 $T/tree_manifest.py make $W/rootfs $C/rootfs-manifest.tsv
python3 $T/tree_manifest.py make $W/boot $C/boot-manifest.tsv
sha256sum $img $O/images/rootfs.ext4 $W/p1 $W/p4 | sed "s#$W/##; s#$O/##" > $C/hashes.txt
cp $W/boot.cmd $C/boot.cmd.txt
# evidence label (HIFI_EVIDENCE_LABEL) inside the JSON evidence too: a top-level "evidence" key in the secret scan, a CycloneDX
# metadata property in a copy of the SBOM
if [ -n "$LABEL" ]; then
	python3 - "$LABEL" $C/secret-scan.json $O/hifi/sbom.cdx.json $C/sbom.cdx.json <<"PY"
import json, os, sys
label, scan, sbom, sbom_out = sys.argv[1:]
d = json.load(open(scan)); d = {"evidence": label, **d}; json.dump(d, open(scan, "w"), indent=1)
if os.path.isfile(sbom):
    b = json.load(open(sbom))
    b.setdefault("metadata", {}).setdefault("properties", []).append({"name": "hifi-bridge:evidence", "value": label})
    json.dump(b, open(sbom_out, "w"), indent=2)
PY
fi
chown -R $HOST_UID:$HOST_GID $C
echo "image-check rc=$rc secret-scan rc=$s"
[ $rc -eq 0 ] && [ $s -eq 0 ]'
rc=$?
if [ "$RELEASE" = 1 ]; then echo "os_check_image: $BOARD (release) exit code $rc; results in $OUT/hifi/check (nothing copied into the repository)"; exit $rc; fi
mkdir -p reports/evidence
[ -f "$OUT/hifi/check/image-check.md" ] && cp "$OUT/hifi/check/image-check.md" "reports/evidence/os_image_$BOARD.md"
[ -f "$OUT/hifi/check/secret-scan.json" ] && cp "$OUT/hifi/check/secret-scan.json" "reports/evidence/os_secret_scan_$BOARD.json"
# SBOM, licence policy report and the legal-info manifest of this build (small; legal-info itself is not committed)
if [ -f "$OUT/hifi/check/sbom.cdx.json" ]; then cp "$OUT/hifi/check/sbom.cdx.json" "reports/evidence/os_sbom_$BOARD.cdx.json"
elif [ -f "$OUT/hifi/sbom.cdx.json" ]; then cp "$OUT/hifi/sbom.cdx.json" "reports/evidence/os_sbom_$BOARD.cdx.json"; fi
[ -f "$OUT/hifi/licences.md" ] && cp "$OUT/hifi/licences.md" "reports/evidence/os_licenses_$BOARD.md"
[ -f "$OUT/legal-info/manifest.csv" ] && cp "$OUT/legal-info/manifest.csv" "reports/evidence/os_legal_manifest_$BOARD.csv"
echo "os_check_image: $BOARD exit code $rc"
exit $rc
