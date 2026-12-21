#!/usr/bin/env bash
# Analyze and test in disposable containers; nothing is installed on the host.
# Starts this repository's bridge (read-only mount, simulated phone, no
# Bluetooth, LMS or mDNS) on an internal network for test/real_bridge_test.dart.
set -euo pipefail
APP=$(cd "$(dirname "$0")/.." && pwd)
FLUTTER_IMAGE=${FLUTTER_IMAGE:-ghcr.io/cirruslabs/flutter@sha256:46691e311715845de03a3ba4753a475476936805b29431b1f00f1816981033f8}
BRIDGE_IMAGE=${BRIDGE_IMAGE:-btbridge-lab:dev}  # built by the repo's docker/
RUN=hifi-app-test-$$-$(date +%s)
NET=$RUN-net BRIDGE=$RUN-bridge SDK=$RUN-flutter

docker image inspect "$BRIDGE_IMAGE" >/dev/null
cleanup() {
  docker rm -f "$BRIDGE" "$SDK" >/dev/null 2>&1 || true
  docker network rm "$NET" >/dev/null 2>&1 || true
}
trap cleanup EXIT

docker network create --internal "$NET" >/dev/null
docker run -d --name "$BRIDGE" --network "$NET" -v "$APP/../bridge:/bridge:ro" \
  -v "$APP/../testkit:/testkit:ro" -e PYTHONPATH=/bridge:/testkit -e PYTHONDONTWRITEBYTECODE=1 "$BRIDGE_IMAGE" \
  timeout 900 python3 -m btbridge.appliance --data /tmp/data --source sim \
  --no-mqtt --no-mdns --thermal-path "" >/dev/null
docker run -d --name "$SDK" -v "$APP:/work" -v "$APP/../bridge/btbridge/webui/i18n:/bridge/btbridge/webui/i18n:ro" -w /work "$FLUTTER_IMAGE" \
  sleep 900 >/dev/null
# The SDK image runs as root: give the files back afterwards.
in_sdk() { docker exec "$@"; }
restore() { docker exec "$SDK" chown -R "$(id -u):$(id -g)" /work; }

in_sdk "$SDK" sh -c 'git config --global --add safe.directory "*"
  timeout 300 flutter pub get' || { restore; exit 1; }
docker network connect "$NET" "$SDK"

code=""
for _ in $(seq 60); do
  code=$(docker exec "$BRIDGE" cat /tmp/data/setup-code.txt 2>/dev/null) && break
  sleep 1
done
ip=$(docker inspect -f "{{(index .NetworkSettings.Networks \"$NET\").IPAddress}}" "$BRIDGE")
[ -n "$code" ] && [ -n "$ip" ] || { docker logs "$BRIDGE" >&2; restore; exit 1; }
in_sdk "$SDK" sh -c "timeout 60 sh -c 'until curl -sf -m 2 -o /dev/null http://$ip:8080/healthz; do sleep 1; done'" \
  || { docker logs "$BRIDGE" >&2; restore; exit 1; }

status=0
in_sdk -e HIFI_BRIDGE_HOST="$ip" -e HIFI_BRIDGE_SETUP_CODE="$code" "$SDK" \
  sh -c 'dart format --output=none --set-exit-if-changed lib test test_support &&
         timeout 300 flutter analyze && timeout 300 flutter test -r expanded' \
  || status=$?
restore
exit $status
