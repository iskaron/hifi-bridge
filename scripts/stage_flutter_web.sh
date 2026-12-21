#!/usr/bin/env bash
# Stage the web build of the shared Flutter configuration for an image: scripts/stage_flutter_web.sh <flutter build web dir> [dest]
# (default dest bridge/flutter-web, installed by os/br2-external/package/hifi-bridge to /usr/lib/hifi-bridge/flutter-web).
# Copies only what the CanvasKit renderer of a non-WASM build loads (canvaskit/ and canvaskit/chromium/; flutter.js picks one of
# them), the app, its assets with the licence notices and the bundled fonts. Left out: skwasm/wimp/experimental renderers, debug
# symbols, the unused service worker. Fails without the licence files or above the size budget.
set -euo pipefail
SRC=${1:?usage: stage_flutter_web.sh <build/web> [dest]}
DEST=${2:-bridge/flutter-web}
BUDGET_KIB=20480
for f in index.html flutter.js flutter_bootstrap.js main.dart.js splash.css assets/NOTICES fallback-fonts/LICENSE.txt \
         canvaskit/canvaskit.js canvaskit/canvaskit.wasm canvaskit/chromium/canvaskit.js canvaskit/chromium/canvaskit.wasm; do
  [ -f "$SRC/$f" ] || { echo "stage_flutter_web: missing $f in $SRC" >&2; exit 2; }
done
grep -q 'renderer":"canvaskit"' "$SRC/flutter_bootstrap.js" || { echo "stage_flutter_web: not a CanvasKit build" >&2; exit 2; }
grep -q '/api/target/' "$SRC/main.dart.js" || { echo "stage_flutter_web: build is not the session-based web entry" >&2; exit 2; }
umask 022
rm -rf "$DEST"
mkdir -p "$DEST/canvaskit/chromium"
for f in index.html flutter.js flutter_bootstrap.js main.dart.js splash.css manifest.json version.json favicon.png; do
  [ -f "$SRC/$f" ] && cp "$SRC/$f" "$DEST/$f"
done
cp -r "$SRC/assets" "$SRC/fallback-fonts" "$DEST/"
[ -d "$SRC/icons" ] && cp -r "$SRC/icons" "$DEST/"
cp "$SRC/canvaskit/canvaskit.js" "$SRC/canvaskit/canvaskit.wasm" "$DEST/canvaskit/"
cp "$SRC/canvaskit/chromium/canvaskit.js" "$SRC/canvaskit/chromium/canvaskit.wasm" "$DEST/canvaskit/chromium/"
find "$DEST" -name '*.symbols' -delete
chmod -R u=rwX,go=rX "$DEST"
size=$(du -sk "$DEST" | cut -f1)
[ "$size" -le "$BUDGET_KIB" ] || { echo "stage_flutter_web: $size KiB > budget $BUDGET_KIB KiB" >&2; exit 3; }
(cd "$DEST" && find . -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS)
echo "stage_flutter_web: $DEST $size KiB ($(wc -l < "$DEST/SHA256SUMS") files, budget $BUDGET_KIB KiB)"
