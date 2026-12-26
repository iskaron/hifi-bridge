#!/usr/bin/env bash
# Run only from app/ on a disposable GitHub-hosted Mac.
set -euo pipefail
umask 077
: "${RUNNER_TEMP:?}"
work="$RUNNER_TEMP/ios-signing"
kc="$work/distribution.keychain-db"
profiles="$HOME/Library/Developer/Xcode/UserData/Provisioning Profiles"
legacy="$HOME/Library/MobileDevice/Provisioning Profiles"
team=MX8L23ZDL2
bundle=net.cativa.apps.hifiBridge
archive="$work/Runner.xcarchive"

prepare() {
  : "${DIST_P12:?}" "${DIST_PASSWORD:?}" "${STORE_PROFILE:?}"
  mkdir -p "$work" "$profiles" "$legacy"
  printf '%s' "$DIST_P12" | base64 -D > "$work/identity.p12"
  printf '%s' "$STORE_PROFILE" | base64 -D > "$work/store.mobileprovision"
  unset DIST_P12 STORE_PROFILE
  security cms -D -i "$work/store.mobileprovision" > "$work/profile.plist"
  local pass
  pass=$(openssl rand -hex 32)
  security create-keychain -p "$pass" "$kc"
  security set-keychain-settings -lut 3600 "$kc"
  security unlock-keychain -p "$pass" "$kc"
  security import "$work/identity.p12" -k "$kc" -P "$DIST_PASSWORD" -T /usr/bin/codesign -T /usr/bin/security
  unset DIST_PASSWORD
  rm -f "$work/identity.p12"
  security set-key-partition-list -S apple-tool:,apple:,codesign: -s -k "$pass" "$kc" >/dev/null
  security list-keychains -d user -s "$kc" "$HOME/Library/Keychains/login.keychain-db"
  security find-identity -v -p codesigning "$kc" > "$work/identities"
  python3 tool/ios_profile.py "$work" "$team" "$bundle"
  local uuid profile_name
  profile_name=$(cat "$work/profile-name")
  uuid=$(cat "$work/uuid")
  # Use the Xcode user data directory and support tools using the legacy location.
  for directory in "$profiles" "$legacy"; do
    cp "$work/store.mobileprovision" "$directory/$uuid.mobileprovision"
    cmp "$work/store.mobileprovision" "$directory/$uuid.mobileprovision"
  done
  # Runner-specific settings. Do not assign a provisioning profile to all pods.
  cat >> ios/Flutter/Release.xcconfig <<EOF

DEVELOPMENT_TEAM = $team
CODE_SIGN_STYLE = Manual
CODE_SIGN_IDENTITY[sdk=iphoneos*] = Apple Distribution
PROVISIONING_PROFILE_SPECIFIER = $profile_name
EOF
}

export_ipa() {
  xcodebuild -quiet -workspace ios/Runner.xcworkspace -scheme Runner \
    -configuration Release -destination 'generic/platform=iOS' \
    -archivePath "$archive" archive
  xcodebuild -exportArchive -archivePath "$archive" \
    -exportPath "$work/export" -exportOptionsPlist "$work/ExportOptions.plist"
}

verify() {
  local ipa app version number file cert
  set -- "$work/export/"*.ipa
  test "$#" -eq 1 && test -f "$1" || exit 1
  ipa=$1
  ditto -x -k "$ipa" "$work/unpacked"
  app="$work/unpacked/Payload/Runner.app"
  codesign --verify --deep --strict --verbose=2 "$app"
  # With no optional prefix, codesign writes the signing leaf to codesign0.
  (cd "$work" && codesign -d --extract-certificates "$app")
  test -s "$work/codesign0"
  cert=$(shasum -a 1 "$work/codesign0" | cut -d' ' -f1)
  test "$cert" = "$(cat "$work/fingerprint")"
  codesign -d --entitlements :- "$app" > "$work/entitlements.plist"
  test "$(/usr/libexec/PlistBuddy -c 'Print :application-identifier' "$work/entitlements.plist")" = "$team.$bundle"
  test "$(/usr/libexec/PlistBuddy -c 'Print :get-task-allow' "$work/entitlements.plist")" = false
  security cms -D -i "$app/embedded.mobileprovision" > "$work/embedded.plist"
  test "$(/usr/libexec/PlistBuddy -c 'Print :UUID' "$work/embedded.plist")" = "$(cat "$work/uuid")"
  test "$(/usr/libexec/PlistBuddy -c 'Print :CFBundleIdentifier' "$app/Info.plist")" = "$bundle"
  version=$(/usr/libexec/PlistBuddy -c 'Print :CFBundleShortVersionString' "$app/Info.plist")
  number=$(/usr/libexec/PlistBuddy -c 'Print :CFBundleVersion' "$app/Info.plist")
  test "$version+$number" = "$(awk '$1 == "version:" {print $2}' pubspec.yaml)"
  for lang in de en; do
    cmp "legal/$lang/privacy.md" "$app/Frameworks/App.framework/flutter_assets/legal/$lang/privacy.md"
  done
  file="hifi-bridge-$version-$number.ipa"
  mkdir -p build/ios/verified
  cp "$ipa" "build/ios/verified/$file"
  (cd build/ios/verified && shasum -a 256 "$file" > SHA256SUMS && shasum -a 256 -c SHA256SUMS)
  echo "Verified $bundle $version ($number) · local App Store Connect export only" >> "$GITHUB_STEP_SUMMARY"
}

cleanup() {
  if test -f "$work/uuid"; then
    local uuid
    uuid=$(cat "$work/uuid")
    if [[ "$uuid" =~ ^[0-9A-Fa-f-]{36}$ ]]; then
      rm -f "$profiles/$uuid.mobileprovision" "$legacy/$uuid.mobileprovision"
    fi
  fi
  if test -f "$kc"; then security delete-keychain "$kc"; fi
  rm -rf "$work"
}

case "${1:-}" in
  prepare) prepare ;;
  export) export_ipa ;;
  verify) verify ;;
  cleanup) cleanup ;;
  *) exit 2 ;;
esac
