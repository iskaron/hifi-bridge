#!/usr/bin/env bash
# Unit suite on Python 3.14 (the Buildroot image's version) - compatibility, not a replacement for the 3.11 lab runs.
set -uo pipefail
cd "$(dirname "$0")/.." || exit 1
# shellcheck source=lib/common.sh
. scripts/lib/common.sh
hb_require
hb_ensure_images btbridge-py314:dev
# The encoder is part of the test setup (the image ships lame): an older local image without it is rebuilt, never run silently.
if ! docker run --rm --network none btbridge-py314:dev sh -c 'command -v lame' >/dev/null 2>&1; then
  hb_build_image btbridge-py314:dev "the local image has no lame encoder (DLNA playback tests)" || exit 1
  docker run --rm --network none btbridge-py314:dev sh -c 'command -v lame' >/dev/null 2>&1 || { echo "run_py314: no lame in btbridge-py314:dev" >&2; exit 1; }
fi
docker run --rm -e HIFI_REQUIRE_LAME=1 -v "$PWD":/work btbridge-py314:dev python3 -W error::DeprecationWarning -m pytest -p no:cacheprovider -q tests/unit "$@"
