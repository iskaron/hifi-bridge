#!/usr/bin/env bash
# The build must refuse a missing or foreign signing key instead of making one.
# Works on a throw-away copy of the app inside a container; the real key is only
# read. Usage: tool/test_signing.sh <running flutter container with app at /work>
set -euo pipefail
docker exec "${1:?container}" bash -c '
  set -euo pipefail
  d=$(mktemp -d); trap "rm -rf \"$d\"" EXIT
  cd /work && tar --exclude=./build --exclude=./dist --exclude=./screenshots -cf - . | tar -xf - -C "$d"
  cd "$d/android"
  run() { timeout 500 ./gradlew -q :app:validateSigningDebug >"$d/log" 2>&1; }
  expect() { if run; then echo "FAIL: $1: build accepted"; exit 1; fi
    grep -q "$2" "$d/log" || { echo "FAIL: $1"; tail -20 "$d/log"; exit 1; }
    echo "ok: $1"; }
  run || { tail -20 "$d/log"; exit 1; }; echo "ok: pinned key accepted"
  rm ../.signing/debug.keystore
  expect "missing key refused" "Signing key missing"
  test ! -e ../.signing/debug.keystore; echo "ok: no key generated"
  keytool -genkeypair -keystore ../.signing/debug.keystore -storepass android -keypass android \
    -alias androiddebugkey -keyalg RSA -keysize 2048 -validity 1 -dname CN=other >/dev/null 2>&1
  expect "foreign key refused" "does not match"
'
