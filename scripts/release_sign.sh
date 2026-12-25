#!/usr/bin/env bash
# Offline RELEASE signing wrapper (docs/RELEASE_SIGNING.md). Runs os/tools/release_sign.py in a locked-down btbridge-os container:
# no network, read-only root file system, no capabilities, only the directories it needs. It NEVER builds or pulls an image (the offline
# machine has none of that: load it once with `docker load`), never touches the repository's secrets/ or .keys/, and never prints a key.
#
#   scripts/release_sign.sh init          --keys DIR [--ca-days N] [--leaf-days N] [--ca-name TEXT]
#   scripts/release_sign.sh fingerprint   --keys DIR | --io DIR --cert FILE
#   scripts/release_sign.sh export-public --keys DIR --io DIR [--out-dir NAME]
#   scripts/release_sign.sh resign        --keys DIR --io DIR --in FILE --dev-ca FILE --out FILE --expect-sha256 HEX --expect-version V
#   scripts/release_sign.sh sign-manifest --keys DIR --io DIR --manifest FILE (--image FILE | --no-image-check) --expect-version V
#   scripts/release_sign.sh verify        --io DIR --ca FILE [--expect-ca-sha256 HEX] [--bundle F] [--manifest F --sig F
#                                          (--manifest-key F | --signing-cert F)] [--image F] [--expect-version V]       (public files only)
#   scripts/release_sign.sh check-ca      --io DIR --file FILE --expect-sha256 HEX [--min-days N]                          (public files only)
#   scripts/release_sign.sh import-public --io DIR --ca FILE --expect-ca-sha256 HEX [--manifest-key F --expect-key-sha256 HEX]
#                                          (the ONLY command that writes into the repository: the two public trust directories)
# --keys DIR : the private key directory (mode 0700, owned by you, OUTSIDE any git work tree). --io DIR : directory with the files named by the
# other options (plain file names inside it) and the place where results are written. Optional: --passphrase-file FILE (throw-away
# rehearsals only: mode 0600, outside the repository); without it the passphrase is asked on the terminal.
# HIFI_RELEASE_TMPFS (default 1536m) and HIFI_RELEASE_MEMORY (3g): the container's scratch space (a copy of the input bundle lives there) and memory limit;
# raise them for a bundle larger than about 700 MB.
set -euo pipefail
cd "$(dirname "$0")/.."
REPO="$PWD"
# shellcheck source=lib/common.sh
. scripts/lib/common.sh
hb_require            # Docker pre-flight (engine version) only: this script never builds or pulls an image
IMAGE="${HIFI_RELEASE_IMAGE:-btbridge-os:dev}"
die() { echo "release_sign: $*" >&2; exit 2; }
[ $# -ge 1 ] || { sed -n '2,19p' "$0"; exit 2; }
CMD=$1; shift
case "$CMD" in init|fingerprint|export-public|resign|sign-manifest|verify|check-ca|import-public) ;; -h|--help) sed -n '2,19p' "$0"; exit 0 ;; *) die "unknown command '$CMD'" ;; esac

KEYS="" IO="" PASSFILE="" ARGS=()
while [ $# -gt 0 ]; do
	case "$1" in
		--keys) KEYS=${2:?--keys needs a directory}; shift 2 ;;
		--io) IO=${2:?--io needs a directory}; shift 2 ;;
		--passphrase-file) PASSFILE=${2:?}; shift 2 ;;
		--passphrase|--password|--pass) die "passphrases are never accepted on the command line (process list, shell history)" ;;
		*) ARGS+=("$1"); shift ;;
	esac
done

need_dir() { [ -d "$2" ] || die "$1: '$2' is not a directory"; (cd "$2" && pwd -P); }
outside_repo() {	# a private directory must not be (inside) a git work tree, nor contain the repository
	local d=$1 what=$2
	case "$d/" in "$REPO"/*) die "$what $d is inside the repository $REPO - keys must live outside any git work tree" ;; esac
	case "$REPO/" in "$d"/*) die "$what $d contains the repository" ;; esac
	if git -C "$d" rev-parse --is-inside-work-tree >/dev/null 2>&1; then die "$what $d is inside a git work tree"; fi
}
private_dir() {	# mode 0700, mine
	local d=$1 m o
	m=$(stat -c %a "$d"); o=$(stat -c %u "$d")
	[ "$m" = 700 ] || die "key directory $d has mode $m, must be 700 (chmod 700)"
	[ "$o" = "$(id -u)" ] || die "key directory $d is not owned by you"
	outside_repo "$d" "key directory"
}

DOCKER=(docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges --pids-limit 256 --memory "${HIFI_RELEASE_MEMORY:-3g}"
	-u "$(id -u):$(id -g)" -e HOME=/tmp --tmpfs "/tmp:rw,nosuid,size=${HIFI_RELEASE_TMPFS:-1536m}" -e PYTHONDONTWRITEBYTECODE=1
	-v "$REPO/os/tools/release_sign.py:/app/release_sign.py:ro" -v "$REPO/bridge:/app/bridge:ro" -v "$REPO/flashtool:/app/flashtool:ro"
	-e PYTHONPATH=/app/bridge:/app/flashtool)

docker image inspect "$IMAGE" >/dev/null 2>&1 || die "image $IMAGE is not present. This script never builds or pulls: on a connected machine run scripts/os_build.sh's image build (hb_ensure_images btbridge-os:dev), then 'docker save $IMAGE | gzip > img.tgz', and 'docker load < img.tgz' here"

need_keys=0 need_io=0 io_rw=0
case "$CMD" in
	init) need_keys=1 ;;
	fingerprint) if [ -n "$KEYS" ]; then need_keys=1; else need_io=1; fi ;;
	export-public) need_keys=1; need_io=1; io_rw=1 ;;
	resign|sign-manifest) need_keys=1; need_io=1; io_rw=1 ;;
	verify|check-ca) need_io=1 ;;
	import-public) need_io=1 ;;
esac
if [ "$need_keys" = 1 ]; then
	[ -n "$KEYS" ] || die "$CMD needs --keys DIR"
	if [ "$CMD" = init ] && [ ! -e "$KEYS" ]; then (umask 077; mkdir -p "$KEYS"); fi
	KEYS=$(need_dir --keys "$KEYS"); private_dir "$KEYS"
	DOCKER+=(-v "$KEYS:/keys")
elif [ -n "$KEYS" ]; then die "$CMD does not use --keys (public files only) - refusing so that no private directory is mounted by mistake"; fi
if [ "$need_io" = 1 ]; then
	[ -n "$IO" ] || die "$CMD needs --io DIR"
	IO=$(need_dir --io "$IO")
	if [ -n "$KEYS" ]; then
		[ "$KEYS" != "$IO" ] || die "--keys and --io must be different directories"
		case "$IO/" in "$KEYS"/*) die "--io must not be inside the key directory" ;; esac
		case "$KEYS/" in "$IO"/*) die "the key directory must not be inside --io" ;; esac
	fi
	if [ "$io_rw" = 1 ]; then DOCKER+=(-v "$IO:/io"); else DOCKER+=(-v "$IO:/io:ro"); fi
elif [ -n "$IO" ]; then die "$CMD does not use --io"; fi
if [ -n "$PASSFILE" ]; then
	[ -f "$PASSFILE" ] || die "--passphrase-file: not a file"
	PASSFILE=$(cd "$(dirname "$PASSFILE")" && printf '%s/%s' "$(pwd -P)" "$(basename "$PASSFILE")")
	[ "$(stat -c %a "$PASSFILE")" = 600 ] || die "--passphrase-file must have mode 600"
	outside_repo "$(dirname "$PASSFILE")" "passphrase file directory"
	DOCKER+=(-v "$PASSFILE:/run/passphrase:ro"); ARGS+=(--passphrase-file /run/passphrase)
fi
if [ "$CMD" = import-public ]; then
	CA_DIR="$REPO/os/br2-external/board/hifi-bridge/keys" KEY_DIR="$REPO/flashtool/hififlash/keys"
	[ -d "$CA_DIR" ] && [ -d "$KEY_DIR" ] || die "the repository's trust directories are missing"
	DOCKER+=(-v "$CA_DIR:/repo-ca" -v "$KEY_DIR:/repo-flashkeys")
	# public development CAs that must never be imported as the release CA (they exist only after a development build)
	n=0
	for f in "${HIFI_LAB:-$REPO/.lab}/dev-update-ca/ca.pem" "$REPO/.keys/dev-update/ca.pem"; do
		[ -f "$f" ] && { n=$((n + 1)); DOCKER+=(-v "$f:/reject/dev-ca-$n.pem:ro"); }
	done
fi
if [ -t 0 ] && [ -z "$PASSFILE" ]; then DOCKER+=(-it); else DOCKER+=(-i); fi
exec "${DOCKER[@]}" "$IMAGE" python3 /app/release_sign.py "$CMD" ${ARGS[@]+"${ARGS[@]}"}
