#!/usr/bin/env bash
# Kotlin unit tests (widgets, Bluetooth link; Robolectric) in a disposable container. The app is copied from a
# read-only mount: nothing is written to the tree. No signing key is needed or used (unit tests sign nothing).
set -euo pipefail
APP=$(cd "$(dirname "$0")/.." && pwd)
FLUTTER_IMAGE=${FLUTTER_IMAGE:-ghcr.io/cirruslabs/flutter@sha256:46691e311715845de03a3ba4753a475476936805b29431b1f00f1816981033f8}
docker run --rm --name "hifi-widgets-test-$$" -v "$APP:/src:ro" "$FLUTTER_IMAGE" timeout 1500 bash -c '
  set -euo pipefail
  git config --global --add safe.directory "*"
  mkdir /tmp/app
  tar -C /src --exclude=./.signing --exclude=./build --exclude=./dist --exclude=./screenshots --exclude=./.dart_tool \
      --exclude=./android/.gradle --exclude=./android/local.properties -cf - . | tar -xf - -C /tmp/app
  cd /tmp/app
  flutter pub get
  # installed up front: Gradle fetching the platform in the middle of a first build has failed before
  sdkmanager "platforms;android-37.0" > /dev/null
  # writes android/local.properties and the Gradle wrapper, which are not tracked
  flutter build apk --config-only --debug
  cd android
  # Maven repositories sometimes refuse a fresh machine for a while (HTTP 429). Only a failed download is tried
  # again, never a failed test.
  for try in 1 2 3; do
    ./gradlew --no-daemon :app:testDebugUnitTest 2>&1 | tee /tmp/gradle.log && break
    [ "$try" != 3 ] && grep -qE "Could not (GET|HEAD|download)" /tmp/gradle.log || exit 1
    echo "download failed, waiting before attempt $((try + 1))"
    sleep $((try * 60))
  done
  cd ..
  total() { cat build/app/test-results/testDebugUnitTest/*.xml | grep -o "<testsuite [^>]*>" | grep -o " $1=\"[0-9]*\"" | grep -o "[0-9]*" | paste -sd+ | bc; }
  echo "Kotlin unit tests: $(total tests) run, $(total failures) failures, $(total errors) errors, $(total skipped) skipped"
  [ "$(total tests)" -gt 0 ]
'
