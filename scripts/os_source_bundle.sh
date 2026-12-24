#!/usr/bin/env bash
# PREPARATION of the source provision of a later public release (DECISIONS #125, OPEN_QUESTIONS #75, docs/IMAGE_LICENSING.md section 6).
# Assembles, for ONE built board, what a release's source bundle needs, under the git-ignored lab directory. NEVER published by this
# script; nothing leaves the host. Run after scripts/os_build.sh <board> (incl. `legal`).
#
#   scripts/os_source_bundle.sh <board> [--no-overlay-source]
#
# Contents of $HIFI_LAB/source-bundle/<board>-<commit12>/:
#   legal-info/                     Buildroot `make legal-info` of the build (a full copy, `cp -a`, not hard links: needs the disk space, leaves the build output untouched): sources, patches, licence
#                                   texts, manifest.csv, host-*, buildroot.config, legal-info.sha256
#   buildroot-<commit>.tar.gz       the Buildroot source itself at the pinned commit (legal-info does not save it; GPL-2.0+)
#   hifi-bridge-<commit>.tar.gz     this repository at the bundled commit (`git archive`: tracked files only - never secrets/, .lab/)
#   linux-overlays-<commit>.tar.gz  raspberrypi/linux at the commit the PREBUILT device-tree overlays of rpi-firmware were built from
#                                   (extra/git_hash; NOT our kernel commit, whose source is in legal-info/sources/linux-custom)
#                                   [--no-overlay-source: only a pointer]
#   toolchain/                      Bootlin toolchain metadata (README.txt, summary.csv, buildroot.config from the toolchain tarball), the
#                                   runtime files the image takes from it, licence texts for them (LGPL-2.1, GPL-3.0, GCC Runtime Library
#                                   Exception 3.1 - copied from Debian's common licences / libgcc-s1 copyright in btbridge-os) and the
#                                   pointers to Bootlin's own licences/ and sources/
#   MANIFEST.json, SHA256SUMS       commits, versions, URLs and the sha256 of every file outside legal-info/ (legal-info is covered by its
#                                   own legal-info.sha256, whose hash is in the manifest)
# Source commit vs generator (a bundle for an ALREADY BUILT image, made later with a fixed script): HIFI_SOURCE_COMMIT=<40 hex> names the
# commit the image was built from. It must be an ancestor of HEAD (the generator); HEAD may differ from it ONLY in the packaging files that
# os/tools/generator_gate.py allows (this script, its tools, their tests, docs/<name>.md; renames/deletes/symlinks are refused); a dirty tree is
# refused in that case. The commit must match the real build output ($OUT must be *-release): bridge/ equals the tree Buildroot synced, and
# the defconfig+fragment, rootfs overlay (bytes, modes, symlinks), firmware files, release CA, boot script, U-Boot fragment, patches and the
# legal-info bridge tarball, the board's common/<board> fragments (every BR2 line is in .config) and the radio firmware list radio-<compatible>.txt
# (target firmware == the list, no Synaptics file on rpi3) equal what the output retains (os/tools/source_bundle_identity.py; the report lists the os/br2-external files that
# have no counterpart in the output and are therefore NOT bound). The archive, manifest and paths name the SOURCE commit;
# MANIFEST.json["generator"] records the generator commit.
# Destination: $HIFI_LAB/source-bundle/<name> is always NEW (mode 0700, os/tools/bundle_dest.py): an existing path is refused, never replaced.
#   HIFI_SOURCE_BUNDLE_DEST=<name> chooses the name (default <board>-<commit12>).
#   HIFI_SOURCE_BUNDLE_TAR=<path ending in .tar> additionally packs the finished bundle into one public tar (+ .sha256), see below.
# Also in the bundle: sbom.cdx.json (Buildroot CycloneDX SBOM of the build, copied byte-identical from $OUT/hifi, structure and coverage of
# legal-info/manifest.csv checked by os/tools/sbom_check.py), build-binding.json, and for the toolchain: the archive chosen from the build
# configuration and verified against Buildroot's pin (os/tools/toolchain_select.py), runtime sources with per-file provenance
# (toolchain/bootlin-provenance.json: gcc sha512 and patches pinned by Buildroot; the glibc snapshot and the overlay source are compared with the
# named upstream git commits, upstream-verification-*.json). HIFI_NO_UPSTREAM_VERIFY=1 skips the git comparison (recorded as not verified).
# Host side: read-only `git archive`/`git rev-parse`/`git diff` only. Everything else in Docker (btbridge-os). Refuses a dirty working tree (the
# bundle must correspond to a commit) unless HIFI_SOURCE_BUNDLE_DIRTY=1 (then marked "dirty" in the manifest; never for a release).
set -euo pipefail
cd "$(dirname "$0")/.."
REPO="$PWD"
BOARD="${1:?usage: os_source_bundle.sh <rpi3_64|rpi4_64|rpizero2w_64> [--no-overlay-source]}"
case "$BOARD" in rpi3_64|rpi4_64|rpizero2w_64) ;; *) echo "os_source_bundle: unknown board $BOARD" >&2; exit 2 ;; esac
OVERLAY_SOURCE=1
[ "${2:-}" = "--no-overlay-source" ] && OVERLAY_SOURCE=0
LAB="${HIFI_LAB:-$REPO/.lab}"
OUT="${HIFI_OS_OUT:-$LAB/br-out/$BOARD}"
PINNED=679b9ead7620bbf193620d1ebf56f53c1764d37a
# shellcheck source=lib/common.sh
. scripts/lib/common.sh
hb_require
hb_ensure_images btbridge-os:dev

[ -f "$OUT/legal-info/manifest.csv" ] || { echo "os_source_bundle: no legal-info in $OUT (run scripts/os_build.sh $BOARD build legal)" >&2; exit 2; }
br_commit=$(git -C "$LAB/buildroot" rev-parse HEAD)
[ "$br_commit" = "$PINNED" ] || { echo "os_source_bundle: $LAB/buildroot is at $br_commit, not the pinned $PINNED" >&2; exit 2; }
generator=$(git rev-parse HEAD)
commit="${HIFI_SOURCE_COMMIT:-$generator}"
dirty=false
idtmp=$(mktemp -d "${TMPDIR:-/tmp}/hifi-srcid.XXXXXX"); trap 'rm -rf "$idtmp"' EXIT          # our own directory, the only thing removed
[[ "$commit" =~ ^[0-9a-f]{40}$ ]] || { echo "os_source_bundle: HIFI_SOURCE_COMMIT must be a full 40-digit lower-case commit id" >&2; exit 2; }
git cat-file -e "$commit^{commit}" 2>/dev/null || { echo "os_source_bundle: unknown source commit $commit" >&2; exit 2; }
git archive "$commit" bridge os/br2-external | tar -x -C "$idtmp"
version=$(git show "$commit:bridge/btbridge/__init__.py" | sed -n 's/^__version__ = "\(.*\)"/\1/p')
compat=$(git show "$commit:os/br2-external/configs/hifi_bridge_${BOARD}_defconfig" | sed -n 's/^BR2_PACKAGE_HIFI_BRIDGE_COMPATIBLE="\(.*\)"/\1/p')
if [ -z "$version" ] || [ -z "$compat" ]; then echo "os_source_bundle: cannot read version / compatible string of $commit" >&2; exit 2; fi
[ -s "$OUT/hifi/sbom.cdx.json" ] || { echo "os_source_bundle: no SBOM in $OUT/hifi (run scripts/os_build.sh $BOARD sbom)" >&2; exit 2; }
if [ "$commit" != "$generator" ]; then
	[ "${HIFI_SOURCE_BUNDLE_DIRTY:-0}" != 1 ] || { echo "os_source_bundle: HIFI_SOURCE_BUNDLE_DIRTY is not accepted together with a separate source commit" >&2; exit 2; }
	python3 -I os/tools/generator_gate.py --repo "$REPO" --commit "$commit" --generator "$generator" || exit 2
	[[ "$OUT" == *-release ]] || { echo "os_source_bundle: a separate source commit is only accepted for a release build output (*-release)" >&2; exit 2; }
	python3 -I os/tools/source_bundle_identity.py --src-bridge "$idtmp/bridge" --built-bridge "$OUT/build/hifi-bridge-$version" \
		--build-info "$OUT/target/etc/hifi-bridge/build-info.json" --version "$version" --compatible "$compat" --variant release \
		--src-ext "$idtmp/os/br2-external" --out "$OUT" --board "$BOARD" --report "$idtmp/build-binding.json" \
		|| { echo "os_source_bundle: the build output in $OUT does not belong to commit $commit - refusing" >&2; exit 2; }
fi
if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
	[ "${HIFI_SOURCE_BUNDLE_DIRTY:-0}" = 1 ] || { echo "os_source_bundle: uncommitted changes - commit first (or HIFI_SOURCE_BUNDLE_DIRTY=1 for a trial)" >&2; exit 2; }
	dirty=true
fi
free_gb=$(df --output=avail -BG "$LAB" | tail -1 | tr -dc 0-9)
[ "$free_gb" -ge 30 ] || { echo "os_source_bundle: only ${free_gb} GB free in $LAB (keep >= 30 GB)" >&2; exit 3; }
dest_name="${HIFI_SOURCE_BUNDLE_DEST:-$BOARD-${commit:0:12}}"
DEST=$(python3 -I os/tools/bundle_dest.py --root "$LAB/source-bundle" --name "$dest_name") || exit 2      # new, 0700, never an existing path
mkdir -m 0700 "$DEST/toolchain"
[ ! -f "$idtmp/build-binding.json" ] || cp "$idtmp/build-binding.json" "$DEST/build-binding.json"
echo "os_source_bundle: $BOARD source ${commit:0:12}, generator ${generator:0:12} (dirty=$dirty) -> $DEST"
# read-only git: tracked files of the commit only (secrets/ and .lab/ are not tracked)
git archive --format=tar.gz --prefix="hifi-bridge-${commit:0:12}/" -o "$DEST/hifi-bridge-$commit.tar.gz" "$commit"
git -C "$LAB/buildroot" archive --format=tar.gz --prefix="buildroot-$br_commit/" -o "$DEST/buildroot-$br_commit.tar.gz" "$br_commit"

name="hifi-source-bundle-$BOARD-$$"        # unique: nothing else is ever removed
kc=$(git show "$commit:os/br2-external/configs/hifi_bridge_${BOARD}_defconfig" | sed -n "s/.*github,raspberrypi,linux,\([0-9a-f]*\)).*/\1/p")
docker run --rm --name "$name" --cpus=2 --memory=2g -u "$(id -u):$(id -g)" -e HOME=/tmp \
	-e BOARD="$BOARD" -e COMMIT="$commit" -e GENERATOR="$generator" -e KC="$kc" -e BR_COMMIT="$br_commit" -e DIRTY="$dirty" -e OVERLAY_SOURCE="$OVERLAY_SOURCE" \
	-e BUILD_VERSION="$version" -e NO_UPSTREAM_VERIFY="${HIFI_NO_UPSTREAM_VERIFY:-0}" \
	-e DEST="/lab/${DEST#"$LAB"/}" -e OUT="/lab/${OUT#"$LAB"/}" \
	-v "$LAB":/lab -v "$LAB/buildroot":/buildroot:ro -v "$REPO":/work:ro btbridge-os:dev bash -c '
set -euo pipefail
cd "$DEST"
verify_dir=$(mktemp -d /lab/.srcbundle-verify.XXXXXX); trap "rm -rf \"\${verify_dir:?}\"" EXIT      # our own scratch directory, the only thing removed
# a copy, not hard links: the build output stays untouched (no link-count or ctime changes)
cp -a "$OUT/legal-info" legal-info
# SBOM of the build: byte-identical copy, structure and coverage of legal-info/manifest.csv checked
cp "$OUT/hifi/sbom.cdx.json" sbom.cdx.json
cmp "$OUT/hifi/sbom.cdx.json" sbom.cdx.json
python3 -I /work/os/tools/sbom_check.py --sbom sbom.cdx.json --manifest legal-info/manifest.csv --project "hifi-bridge-$BOARD" --version "$BUILD_VERSION" --report sbom-check.json
# Bootlin toolchain: THE archive of this build (build configuration + Buildroot pin, not the first *.tar.xz), metadata from it, the runtime
# files the image takes from it, licence texts and sources
sel=$(python3 -I /work/os/tools/toolchain_select.py --show-info "$OUT/hifi/show-info.json" --config "$OUT/.config" \
	--dl-dir /lab/br-dl/toolchain-external-bootlin --buildroot /buildroot)
tcname=$(printf %s "$sel" | cut -f1); tcsha=$(printf %s "$sel" | cut -f2); tc=$(printf %s "$sel" | cut -f3)
[ -n "$tcname" ] && [ -n "$tcsha" ] && [ -f "$tc" ] || { echo "os_source_bundle: toolchain selection failed"; exit 1; }
[ "$(sha256sum < "$tc" | cut -d" " -f1)" = "$tcsha" ] || { echo "os_source_bundle: toolchain archive hash changed while reading"; exit 1; }
tcdir=${tcname%.tar.xz}
tar xJf "$tc" -C toolchain --strip-components=1 "$tcdir/README.txt" "$tcdir/summary.csv" "$tcdir/buildroot.config"
# runtime files the image takes from the toolchain: in the target, named like a file of the toolchain sysroot (lib, usr/lib, usr/bin, usr/sbin),
# owned by no REAL package (a clean build records the external toolchain itself in packages-file-list.txt, an incremental one does not:
# os/tools/toolchain_runtime.py ignores that owner, refuses an empty or incomplete list - the glibc loader, libc, libgcc_s and ldd are required)
tar tJf "$tc" > /tmp/tc-listing
python3 -I /work/os/tools/toolchain_runtime.py --tc-listing /tmp/tc-listing --tcdir "$tcdir" --packages "$OUT/build/packages-file-list.txt" \
	--target "$OUT/target" > toolchain/files-in-image.txt
cp /usr/share/common-licenses/LGPL-2.1 toolchain/LGPL-2.1.txt
cp /usr/share/common-licenses/GPL-3 toolchain/GPL-3.0.txt
awk "/^GCC RUNTIME LIBRARY EXCEPTION/{f=1} f{print} f && /requirements of the license of GCC\\./{exit}" /usr/share/doc/libgcc-s1/copyright \
	> toolchain/GCC-RUNTIME-LIBRARY-EXCEPTION-3.1.txt
grep -q "No Weakening of GCC Copyleft" toolchain/GCC-RUNTIME-LIBRARY-EXCEPTION-3.1.txt || { echo "GCC exception text not found"; exit 1; }
cat > toolchain/SOURCES.txt <<EOF
Toolchain: $tcdir (Bootlin, https://toolchains.bootlin.com), tarball $tcname sha256 $tcsha
The tarball was chosen from the build configuration (make show-info + .config) and its sha256 equals the pin in toolchain-external-bootlin.hash
of the pinned Buildroot checkout (a hash Buildroot took from Bootlin; it is an independent pin only to the extent that the Buildroot checkout is).
The image contains the toolchain runtime files listed in files-in-image.txt (glibc: LGPL-2.1+, incl. /usr/bin/ldd; libgcc_s/libstdc++/libatomic:
GPL-3.0+ with the GCC Runtime Library Exception 3.1). Versions of every toolchain component: summary.csv.
Corresponding source and licence texts of the runtime components (glibc, gcc-final) were downloaded from Bootlin by os/tools/bootlin_sources.py
into sources/ and licenses/ (directories sources/PACKAGE-VERSION/ and licenses/PACKAGE-VERSION/ of
https://toolchains.bootlin.com/downloads/releases/, versions from summary.csv): the source archive, the series file with the patches it lists,
and the licence files named in summary.csv. Not downloaded: files of those directories that no aarch64 build uses (the xtensa overlay).
Provenance PER FILE is in bootlin-provenance.json (size, sha256, completeness evidence, and what pins the file):
  * gcc-14.3.0.tar.xz: sha512 pin from Buildroot package/gcc/gcc.hash (copied by Buildroot from gcc.gnu.org), verified;
  * gcc patches: byte-equal to package/gcc/14.3.0/ of the pinned Buildroot checkout; the series file itself has no pin;
  * glibc snapshot: Buildroot pins another snapshot, so there is NO vendor checksum for this file; its content is compared with the upstream git
    commit named in its version (upstream-verification-glibc.json), which shows the tree is that commit, not who published the file;
  * licence files: sha256 pins from Buildroot where the version matches (gcc), informational only where it does not (glibc).
Other toolchain components (binutils, gdb, linux-headers, build tools) are not part of the image.
The licence texts LGPL-2.1.txt, GPL-3.0.txt and GCC-RUNTIME-LIBRARY-EXCEPTION-3.1.txt were copied from Debian (btbridge-os:
/usr/share/common-licenses, /usr/share/doc/libgcc-s1/copyright).
EOF
python3 -I /work/os/tools/bootlin_sources.py --summary toolchain/summary.csv --dest toolchain --buildroot /buildroot
# a tarball against the upstream git commit it names; exit 3 of the tool = could not fetch (recorded as NOT VERIFIED), 1 = differs (fatal)
upstream() {	# <label> <tarball> <git url> <commit> <report>
	local rc=0
	python3 -I /work/os/tools/verify_upstream_tree.py --tarball "$2" --url "$3" --commit "$4" --workdir "${verify_dir:?}/$1" --report "$5" >/dev/null || rc=$?
	case $rc in
		0) echo "os_source_bundle: $1 equals upstream commit ${4:0:12}" ;;
		3) printf "{\"tarball\": \"%s\", \"upstream_url\": \"%s\", \"commit\": \"%s\", \"identical\": null, \"status\": \"NOT VERIFIED: upstream commit could not be fetched or read\"}\n" "$(basename "$2")" "$3" "$4" > "$5"
		   echo "os_source_bundle: $1 NOT verified against upstream (fetch failed)" ;;
		*) echo "os_source_bundle: $1 DIFFERS from upstream commit ${4:0:12} (see $5)"; exit 1 ;;
	esac
	rm -rf "${verify_dir:?}/${1:?}"
}
skip_upstream() {	# <tarball> <git url> <commit> <report>
	printf "{\"tarball\": \"%s\", \"upstream_url\": \"%s\", \"commit\": \"%s\", \"identical\": null, \"status\": \"NOT VERIFIED: skipped (HIFI_NO_UPSTREAM_VERIFY)\"}\n" "$(basename "$1")" "$2" "$3" > "$4"
}
# exactly ONE glibc source directory (summary.csv names one version); none or several is an error, never "the first one"
gl_dirs=(toolchain/sources/glibc-*)
{ [ "${#gl_dirs[@]}" -eq 1 ] && [ -d "${gl_dirs[0]}" ]; } || { echo "os_source_bundle: expected exactly one toolchain/sources/glibc-* directory, found: ${gl_dirs[*]}"; exit 1; }
gl_dir="${gl_dirs[0]}"
gl_commit=$(basename "$gl_dir" | sed -n "s/.*-g\([0-9a-f]\{40\}\)$/\1/p")
[ -n "$gl_commit" ] || { echo "os_source_bundle: no commit id in the glibc source directory name"; exit 1; }
if [ "$NO_UPSTREAM_VERIFY" = 1 ]; then skip_upstream "$gl_dir/$(basename "$gl_dir").tar.gz" https://sourceware.org/git/glibc.git "$gl_commit" upstream-verification-glibc.json
else upstream glibc "$gl_dir/$(basename "$gl_dir").tar.gz" https://sourceware.org/git/glibc.git "$gl_commit" upstream-verification-glibc.json; fi
# source of the PREBUILT device-tree overlays (rpi-firmware extra/git_hash), not our kernel commit
ov=$(cat "$OUT"/build/rpi-firmware-*/extra/git_hash)
[[ "$ov" =~ ^[0-9a-f]{40}$ ]] || { echo "os_source_bundle: bad overlay commit id"; exit 1; }
kc="$KC"
ov_file=""
if [ "$OVERLAY_SOURCE" = 1 ]; then
	ov_file="linux-overlays-$ov.tar.gz"
	wget -q -O "$ov_file.part" "https://github.com/raspberrypi/linux/archive/$ov.tar.gz" || { rm -f "./$ov_file.part"; echo "os_source_bundle: overlay source download failed"; exit 1; }
	tar tzf "$ov_file.part" > /dev/null || { rm -f "./$ov_file.part"; echo "os_source_bundle: overlay source archive damaged"; exit 1; }
	mv "$ov_file.part" "$ov_file"
	if [ "$NO_UPSTREAM_VERIFY" = 1 ]; then skip_upstream "$ov_file" https://github.com/raspberrypi/linux.git "$ov" upstream-verification-dt-overlays.json
	else upstream dt-overlays "$ov_file" https://github.com/raspberrypi/linux.git "$ov" upstream-verification-dt-overlays.json; fi
fi
python3 -I - "$ov" "$kc" "$ov_file" "$tcname" "$tcsha" <<"PY"
import hashlib, json, os, sys, datetime
ov, kc, ov_file, tc, tcsha = sys.argv[1:]
commit, brc = os.environ["COMMIT"], os.environ["BR_COMMIT"]
def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()
def load(p):
    return json.load(open(p)) if os.path.isfile(p) else None
files = {}
for dp, dns, fns in os.walk("."):
    if dp == "./legal-info" or dp.startswith("./legal-info/"):
        continue
    for fn in fns:
        p = os.path.relpath(os.path.join(dp, fn), ".")
        if p not in ("MANIFEST.json", "SHA256SUMS"):
            files[p] = sha(p)
li = sum(len(f) for _, _, f in os.walk("legal-info"))
warn = [ln.strip() for ln in open("legal-info/README", errors="replace") if "WARNING" in ln]
prov = load("toolchain/bootlin-provenance.json")
unpinned = sorted(f["path"] for f in prov["files"] if f.get("downloaded", True) and f["pin"] in ("none", "informational-other-version"))
sb = load("sbom-check.json")
m = {"format": "hifi-bridge-source-bundle/1", "published": False,
     "note": "internal preparation for a later public release (OPEN_QUESTIONS #75); not a release, not legal advice",
     "board": os.environ["BOARD"], "created_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
     "repository": {"commit": os.environ["COMMIT"], "dirty": os.environ["DIRTY"] == "true", "archive": f"hifi-bridge-{commit}.tar.gz"},
     "generator": {"commit": os.environ["GENERATOR"], "same_as_source": os.environ["GENERATOR"] == os.environ["COMMIT"],
                   "note": "commit of the packaging script that made this bundle; the firmware source is repository.commit"},
     "buildroot": {"commit": brc, "archive": f"buildroot-{brc}.tar.gz"},
     "kernel": {"repository": "https://github.com/raspberrypi/linux", "commit": kc, "source": "legal-info/sources/linux-custom"},
     "dt_overlays": {"repository": "https://github.com/raspberrypi/linux", "commit": ov,
                     "source": ov_file or f"NOT INCLUDED (--no-overlay-source): https://github.com/raspberrypi/linux/archive/{ov}.tar.gz",
                     "why": "the 358 prebuilt overlays/*.dtbo of rpi-firmware were compiled from this commit, not from our kernel",
                     "upstream_verification": load("upstream-verification-dt-overlays.json")},
     "toolchain": {"tarball": tc, "tarball_sha256": tcsha,
                  "tarball_pin": "equals the sha256 in toolchain-external-bootlin.hash of the pinned Buildroot checkout; chosen from show-info + .config",
                  "runtime_sources": sorted(os.listdir("toolchain/sources")) if os.path.isdir("toolchain/sources") else [],
                  "provenance": "toolchain/bootlin-provenance.json",
                  "files_without_vendor_pin": unpinned,
                  "glibc_upstream_verification": load("upstream-verification-glibc.json"),
                  "pointers": ["https://toolchains.bootlin.com/downloads/releases/sources/",
                               "https://toolchains.bootlin.com/downloads/releases/licenses/"]},
     "sbom": {"file": "sbom.cdx.json", "sha256": sha("sbom.cdx.json"), "source": "Buildroot generate-cyclonedx output of the build, copied byte-identical",
              "source_sha256": sha(os.path.join(os.environ["OUT"], "hifi", "sbom.cdx.json")), "check": sb},
     "build_binding": load("build-binding.json") or {"checked": False, "why": "source commit equals the generator commit; no separate build-output check was made"},
     "legal_info": {"files": li, "legal-info.sha256": sha("legal-info/legal-info.sha256"), "buildroot_warnings": warn},
     "not_covered": ["upstream tarballs (gcc, glibc, kernel, overlay source, legal-info/sources) are not scanned for secrets or licences by this script",
                     "files without a vendor pin are listed in toolchain.files_without_vendor_pin; os/br2-external files that the build output does not retain "
                     "are listed in build_binding.not_bound_to_the_build_output"],
     "files": files}
json.dump(m, open("MANIFEST.json", "w"), indent=1)
with open("SHA256SUMS", "w") as f:
    for p, h in sorted(files.items()):
        f.write(f"{h}  {p}\n")
    f.write(sha("legal-info/legal-info.sha256") + "  legal-info/legal-info.sha256\n")
print(f"bundle: {len(files)} files + legal-info ({li} files); overlays {ov[:8]} vs kernel {kc[:8]}")
PY
' || { echo "os_source_bundle: FAILED - $DEST is incomplete (no MANIFEST.json) and must not be used; it is left for inspection, nothing else was removed" >&2; exit 1; }
# optional public tar (L5): safe modes 0755/0644, owner 0:0, one top directory, inner upstream archives byte-identical, verified against $DEST;
# the file and its .sha256 must not exist yet (os/tools/pack_source_bundle.py)
if [ -n "${HIFI_SOURCE_BUNDLE_TAR:-}" ]; then
	python3 -I os/tools/pack_source_bundle.py --src "$DEST" --out "$HIFI_SOURCE_BUNDLE_TAR" || { echo "os_source_bundle: packing $DEST into $HIFI_SOURCE_BUNDLE_TAR failed" >&2; exit 1; }
fi
du -sh --apparent-size "$DEST" | sed 's/^/os_source_bundle: apparent size /'
echo "os_source_bundle: $DEST/MANIFEST.json (NOT published)"
