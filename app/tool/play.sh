#!/usr/bin/env bash
# Called only by the protected Google Play job. No token goes into an artifact or URL.
set -euo pipefail
[[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ && "$CODE" =~ ^[1-9][0-9]*$ ]]
package=net.cativa.apps.hifi_bridge
host=https://androidpublisher.googleapis.com
base=androidpublisher/v3/applications/$package
api=$host/$base

request() {
  printf 'Authorization: Bearer %s\n' "${PLAY_TOKEN:?Missing access token}" |
    curl --silent --show-error --fail-with-body --connect-timeout 20 --max-time 300 --header @- "$@"
}

case "$MODE" in
  internal)
    file="signed/hifi-bridge-$VERSION-$CODE.aab"
    digest=$(sha256sum "$file" | cut -d' ' -f1)
    edit=$(request -H 'Content-Type: application/json' -d '{}' "$api/edits" | jq -er .id)
    [[ "$edit" =~ ^[a-zA-Z0-9_-]+$ ]]
    # Do not commit partial changes on failure.
    trap 'request -X DELETE "$api/edits/$edit" >/dev/null || true' EXIT
    result=$(request -H 'Content-Type: application/octet-stream' --data-binary "@$file" \
      "$host/upload/$base/edits/$edit/bundles?uploadType=media")
    jq -e --arg code "$CODE" --arg digest "$digest" \
      '(.versionCode | tostring) == $code and .sha256 == $digest' <<< "$result" >/dev/null
    payload=$(jq -n --arg code "$CODE" \
      '{track:"internal", releases:[{status:"completed", versionCodes:[$code]}]}')
    request -X PUT -H 'Content-Type: application/json' -d "$payload" \
      "$api/edits/$edit/tracks/internal" | jq -e '.track == "internal"' >/dev/null
    request -X POST "$api/edits/$edit:commit" >/dev/null
    trap - EXIT
    echo "Internal test release committed for $VERSION ($CODE)"
    ;;
  download)
    # Fetch only an unambiguous universal APK. A missing APK may still be processing.
    id=$(request "$api/generatedApks/$CODE" | jq -er '
      [.generatedApks[] | .generatedUniversalApk.downloadId // empty] |
      if length == 1 then .[0] else error("Expected one universal APK from Google Play") end')
    id=$(jq -rn --arg id "$id" '$id|@uri')
    mkdir verified
    name="hifi-bridge-android-$VERSION-$CODE.apk"
    request "$api/generatedApks/$CODE/downloads/$id:download?alt=media" -o "verified/$name"
    unset PLAY_TOKEN
    # Public Play app signing certificate, not the upload certificate.
    pin=202db3fc506837af2ce0ce00f925a46a36187dd85c4c9b98d4c84ced4654d94e
    docker run --rm --network none -v "$PWD/verified:/apk:ro" -w /apk \
      "$FLUTTER_IMAGE" bash -euo pipefail -c '
        tools=$(find "$ANDROID_HOME/build-tools" -mindepth 1 -maxdepth 1 -type d | sort -V | tail -1)
        "$tools/apksigner" verify --print-certs "$1" > /tmp/verify
        grep -Fxi "Signer #1 certificate SHA-256 digest: $2" /tmp/verify
        "$tools/aapt" dump badging "$1" > /tmp/pkg
        q=$(printf "\\047")
        grep -F "package: name=${q}$3${q} versionCode=${q}$4${q} versionName=${q}$5${q}" /tmp/pkg
      ' _ "$name" "$pin" "$package" "$CODE" "$VERSION"
    (cd verified && sha256sum "$name" > SHA256SUMS)
    ;;
  *) echo "Unsupported action" >&2; exit 2 ;;
esac
