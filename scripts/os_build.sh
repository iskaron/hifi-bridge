#!/usr/bin/env bash
# Internal DEVELOPMENT image build for one board, in Docker (btbridge-os). Hardware-free: builds only, nothing is flashed or booted.
#
#   scripts/os_build.sh <board> [step ...]      board: rpi3_64 | rpi4_64 | rpizero2w_64
#   steps (default: build legal sbom):
#     build   configure (committed defconfig + fragments/dev-build.fragment) and `make` (incremental; the bridge package is always
#             re-synced from the working tree)
#     legal   `make legal-info` (licence texts, sources, manifest.csv)
#     sbom    `make show-info` -> show-info.json, CycloneDX SBOM (utils/generate-cyclonedx), licence policy report
#     clean   remove the board's output directory first (download cache and ccache are kept)
#     retarget  before `build`: delete the target tree, every .stamp_target_installed and packages-file-list.txt, so `make` reinstalls
#             every package into a fresh target WITHOUT recompiling (after REMOVING a package from the configuration: Buildroot never
#             uninstalls its files; used in P2 for the removed target uboot-tools). A release is built with `clean` instead.
#
# Environment (all optional):
#   HIFI_LAB        lab directory on the host filesystem (default: <repo>/.lab); Buildroot source in $HIFI_LAB/buildroot
#   HIFI_OS_OUT     output directory (default: $HIFI_LAB/br-out/<board>)
#   HIFI_OS_JOBS    BR2_JLEVEL (default 3)    HIFI_OS_CPUS (default 3)    HIFI_OS_MEM (default 8g)
#   HIFI_OS_MIN_FREE_GB   refuse to start below this much free space on the output filesystem (default 40)
#   HIFI_OS_CCACHE=0    build without the shared ccache (reproducibility check: every object compiled again)
#   HIFI_OS_REBUILD "pkg ..."   `make <pkg>-dirclean` before building (after a configuration change of an already built package;
#                   Buildroot does not notice those by itself)
#
# OFFICIAL RELEASE build (docs/RELEASE_SIGNING.md section 7): scripts/os_build.sh rpi3_64 --release [--check-only] [step ...]
#   Only for rpi3_64 (the one board that ran on hardware). Refuses unless ALL of this holds: a clean tracked tree; the version in
#   bridge/btbridge/__init__.py equals $HIFI_RELEASE_VERSION and is a release version (no -dev); the committed PUBLIC release CA
#   (board/hifi-bridge/keys/release-ca.pem) is tracked, valid, not development-looking and has the SHA-256 given in $HIFI_RELEASE_CA_SHA256
#   (written down by the owner when the CA was made); the flash tool's public manifest key is committed. It then builds FROM CLEAN
#   (`clean build legal sbom`), without ccache, with update trust "official" (fragments/release-build.fragment), in $HIFI_LAB/br-out/<board>-release,
#   without the development CA. --check-only stops after the checks (no Buildroot, no build). No private key is read or mounted.
#
# Results: $OUT/images/hifi-bridge-<compatible>-<version>-development.img (+ .manifest.json), $OUT/legal-info/, $OUT/hifi/
# (show-info.json, sbom.cdx.json, licences.md, build-times.tsv, logs/). Check them with scripts/os_check_image.sh <board>.
# The update trust is "own" with the temporary development CA from scripts/os_dev_ca.sh; only its PUBLIC certificate is mounted.
set -euo pipefail
cd "$(dirname "$0")/.."
REPO="$PWD"
BOARD="${1:?usage: os_build.sh <rpi3_64|rpi4_64|rpizero2w_64> [build|legal|sbom|clean|retarget ...]}"
shift
case "$BOARD" in rpi3_64|rpi4_64|rpizero2w_64) ;; *) echo "os_build: unknown board $BOARD" >&2; exit 2 ;; esac
RELEASE=0 CHECK_ONLY=0 ARGS=()
for a in "$@"; do
	case "$a" in --release) RELEASE=1 ;; --check-only) CHECK_ONLY=1 ;; *) ARGS+=("$a") ;; esac
done
[ "$RELEASE" = 1 ] || [ "$CHECK_ONLY" = 0 ] || { echo "os_build: --check-only needs --release" >&2; exit 2; }
STEPS="${ARGS[*]:-build legal sbom}"
[ "$RELEASE" = 0 ] || STEPS="clean build legal sbom"
LAB="${HIFI_LAB:-$REPO/.lab}"
OUT="${HIFI_OS_OUT:-$LAB/br-out/$BOARD}"
FRAGMENT=dev-build.fragment
if [ "$RELEASE" = 1 ]; then
	FRAGMENT=release-build.fragment
	[ "${#ARGS[@]}" -eq 0 ] || { echo "os_build: --release runs the fixed steps 'clean build legal sbom'; no other steps may be given" >&2; exit 2; }
	[ "$BOARD" = rpi3_64 ] || { echo "os_build: --release is only offered for rpi3_64 (the other boards never ran on hardware)" >&2; exit 2; }
	OUT="${HIFI_OS_OUT:-$LAB/br-out/$BOARD-release}"
	rdie() { echo "os_build: RELEASE refused: $*" >&2; exit 4; }
	[ -z "$(git status --porcelain --untracked-files=normal)" ] || rdie "the working tree is not clean (tracked changes or untracked files); build a release from a clean checkout of the release commit"
	version=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' bridge/btbridge/__init__.py)
	[ -n "${HIFI_RELEASE_VERSION:-}" ] || rdie "set HIFI_RELEASE_VERSION to the version you intend to release (e.g. 1.0.0-beta.1)"
	[ "$version" = "$HIFI_RELEASE_VERSION" ] || rdie "bridge/btbridge/__init__.py says '$version', not '$HIFI_RELEASE_VERSION'"
	[[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z]+(\.[0-9A-Za-z]+)*)?$ ]] || rdie "'$version' is not a release version (x.y.z or x.y.z-beta.1)"
	[[ "$version" =~ (^|[-.])dev($|[-.]) ]] && rdie "'$version' is a development version"
	CA=os/br2-external/board/hifi-bridge/keys/release-ca.pem
	git ls-files --error-unmatch "$CA" >/dev/null 2>&1 || rdie "$CA is not committed - the official CA must be imported (scripts/release_sign.sh import-public) and committed first"
	git ls-files --error-unmatch flashtool/hififlash/keys/hifi-bridge-release.pem >/dev/null 2>&1 \
		|| rdie "the flash tool's public manifest key flashtool/hififlash/keys/hifi-bridge-release.pem is not committed (import it together with the CA)"
	[ -n "${HIFI_RELEASE_CA_SHA256:-}" ] || rdie "set HIFI_RELEASE_CA_SHA256 to the release CA's SHA-256 fingerprint as the owner wrote it down"
	# shellcheck source=lib/common.sh
	. scripts/lib/common.sh
	hb_require
	docker image inspect btbridge-os:dev >/dev/null 2>&1 || rdie "image btbridge-os:dev is missing (run scripts/run_os.sh once)"
	docker run --rm --network none -u "$(id -u):$(id -g)" -e HOME=/tmp -v "$REPO/os/tools/release_sign.py:/app/release_sign.py:ro" \
		-v "$REPO/$CA:/io/release-ca.pem:ro" btbridge-os:dev python3 /app/release_sign.py check-ca --file release-ca.pem \
		--expect-sha256 "$HIFI_RELEASE_CA_SHA256" --min-days 365 || rdie "the committed release CA is not the expected one (or not fit)"
	echo "os_build: RELEASE checks passed: $version at $(git rev-parse --short=12 HEAD), CA fingerprint as expected"
	[ "$CHECK_ONLY" = 0 ] || exit 0
	case "$OUT" in "$LAB/br-out/$BOARD") rdie "the release output directory must not be the development one" ;; esac
	export HIFI_OS_CCACHE=0
fi
JOBS="${HIFI_OS_JOBS:-3}"; CPUS="${HIFI_OS_CPUS:-3}"; MEM="${HIFI_OS_MEM:-8g}"; MIN_FREE="${HIFI_OS_MIN_FREE_GB:-40}"
PINNED=679b9ead7620bbf193620d1ebf56f53c1764d37a

[ -d "$LAB/buildroot/configs" ] || HIFI_LAB="$LAB" scripts/os_fetch_buildroot.sh
[ "$(cat "$LAB/buildroot/.git/HEAD" 2>/dev/null)" = "$PINNED" ] || { echo "os_build: $LAB/buildroot is not at the pinned commit $PINNED" >&2; exit 2; }
# shellcheck source=lib/common.sh
. scripts/lib/common.sh
hb_require
hb_ensure_images btbridge-os:dev

if [[ " $STEPS " == *" clean "* ]]; then
	echo "os_build: removing $OUT"
	rm -rf "$OUT"
fi
mkdir -p "$OUT/hifi/logs" "$LAB/br-dl" "$LAB/br-ccache"
free_gb=$(df --output=avail -BG "$OUT" | tail -1 | tr -dc 0-9)
if [ "$free_gb" -lt "$MIN_FREE" ]; then
	echo "os_build: only ${free_gb} GB free on the output filesystem (minimum $MIN_FREE) - refusing to build" >&2
	exit 3
fi
if [ "$RELEASE" = 0 ]; then HIFI_LAB="$LAB" scripts/os_dev_ca.sh; fi

stamp=$(date -u +%Y%m%dT%H%M%SZ)
log="$OUT/hifi/logs/$stamp.log"
echo "os_build: $BOARD steps [$STEPS], jobs $JOBS, cpus $CPUS, memory $MEM, ${free_gb} GB free; log $log"
name="hifi-os-build-$BOARD"
docker rm -f "$name" >/dev/null 2>&1 || true
DEVCA_MOUNT=()
[ "$RELEASE" = 1 ] || DEVCA_MOUNT=(-v "$LAB/dev-update-ca/ca.pem":/devca/ca.pem:ro)       # a release build never sees the development CA
set +e
docker run --rm --name "$name" --cpus="$CPUS" --memory="$MEM" -u "$(id -u):$(id -g)" -e HOME=/tmp \
	-e BOARD="$BOARD" -e FRAGMENT="$FRAGMENT" -e JOBS="$JOBS" -e STEPS="$STEPS" -e REBUILD="${HIFI_OS_REBUILD:-}" -e CCACHE="${HIFI_OS_CCACHE:-1}" \
	-v "$REPO":/work:ro -v "$LAB/buildroot":/buildroot:ro -v "$OUT":/out -v "$LAB/br-dl":/dl -v "$LAB/br-ccache":/ccache \
	"${DEVCA_MOUNT[@]}" \
	btbridge-os:dev bash -c '
set -euo pipefail
EXT=/work/os/br2-external; B=/buildroot; O=/out
times=$O/hifi/build-times.tsv
[ -s $times ] || printf "step\tstart_utc\tseconds\tresult\n" > $times
step() {	# name command...
	local n=$1; shift; local t0; t0=$(date +%s); echo "=== $n ($(date -u +%FT%TZ))"
	if "$@"; then r=ok; else r=FAILED; fi
	printf "%s\t%s\t%s\t%s\n" "$n" "$(date -u -d @$t0 +%FT%TZ)" "$(( $(date +%s) - t0 ))" "$r" >> $times
	[ $r = ok ]
}
retarget() {
	rm -rf $O/target $O/build/packages-file-list.txt $O/build/packages-file-list-staging.txt $O/build/packages-file-list-host.txt
	find $O/build -mindepth 2 -maxdepth 2 -name .stamp_target_installed -delete
	# packages-file-list.txt is the concatenation of every build/*/.files-list.txt: a removed package would stay in it (found in P2)
	find $O/build -mindepth 2 -maxdepth 2 -name .files-list.txt -delete
	rm -rf $O/build/hifi-bridge-*		# the local bridge package is re-synced from the working tree
}
configure() {
	cp $EXT/fragments/$FRAGMENT /tmp/dev.fragment
	if [ "$CCACHE" = 0 ]; then sed -i "/^BR2_CCACHE/d" /tmp/dev.fragment; echo "# BR2_CCACHE is not set" >> /tmp/dev.fragment; fi
	cat $EXT/configs/hifi_bridge_${BOARD}_defconfig /tmp/dev.fragment > /tmp/merged
	echo "BR2_JLEVEL=$JOBS" >> /tmp/merged
	make -s -C $B O=$O BR2_EXTERNAL=$EXT BR2_DEFCONFIG=/tmp/merged defconfig
	# an unmet dependency would silently drop a dev-build line (same rule as scripts/os_defconfigs.sh)
	while IFS= read -r l; do
		[[ "$l" =~ ^BR2_ ]] || continue
		grep -qxF "$l" $O/.config || { echo "configure: dropped by Kconfig: $l" >&2; return 1; }
	done < /tmp/dev.fragment
}
build() {
	# local package: re-sync the bridge sources from the working tree on every build
	for p in $REBUILD; do make -C $O $p-dirclean; done
	if ls $O/build/hifi-bridge-*/.stamp_target_installed >/dev/null 2>&1; then make -C $O hifi-bridge-rebuild; fi
	make -C $O
}
sbom() {
	make -s -C $O show-info > $O/hifi/show-info.json
	# the tool runs `make -C <buildroot> print-version`, which needs a writable O= (the tree is mounted read-only) and caches the
	# SPDX licence schema in $BR2_DL_DIR/cyclonedx
	BR2_DL_DIR=/dl MAKEFLAGS="O=/tmp/print-version" python3 $B/utils/generate-cyclonedx -i $O/hifi/show-info.json -o $O/hifi/sbom.cdx.json \
		--project-name "hifi-bridge-$BOARD" --project-version "$(sed -n "s/^VERSION_ID=//p" $O/target/usr/lib/os-release)"
	python3 /work/os/tools/license_report.py $O/hifi/show-info.json $BOARD $O/hifi/licences.md
}
for s in $STEPS; do
	case $s in
		clean) ;;
		retarget) step retarget retarget ;;
		build) step configure configure; step build build ;;
		legal) step legal-info make -C $O legal-info ;;
		sbom) step sbom sbom ;;
		*) echo "unknown step $s" >&2; exit 2 ;;
	esac
done
echo "=== done ($(date -u +%FT%TZ))"
' 2>&1 | tee "$log" | grep --line-buffered -E '^(===|>>>|ERROR|make: \*\*\*|configure: dropped|hifi-bridge post-|post-image:)'
rc=${PIPESTATUS[0]}
set -e
echo "os_build: $BOARD exit code $rc (log $log)"
exit "$rc"
