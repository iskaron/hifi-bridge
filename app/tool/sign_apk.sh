#!/usr/bin/env bash
# Runs offline in the Flutter image. No Gradle or Flutter code runs with the signing key.
set -euo pipefail
umask 077
sdk=${ANDROID_HOME:-${ANDROID_SDK_ROOT:?Missing Android SDK}}
tools=$(find "$sdk/build-tools" -mindepth 1 -maxdepth 1 -type d | sort -V | tail -1)
export PATH="$tools:$PATH"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
key="$work/signing.p12"
case "$1" in
  probe)
    APK_PASSWORD=$(od -An -N24 -tx1 /dev/urandom | tr -d " \n")
    export APK_PASSWORD
    keytool -genkeypair -keystore "$key" -storetype PKCS12 -alias hifi-bridge \
      -storepass:env APK_PASSWORD -keyalg RSA -keysize 3072 -validity 1 -dname "CN=Disposable CI test"
    expected=$(keytool -exportcert -keystore "$key" -alias hifi-bridge -storepass:env APK_PASSWORD | sha256sum | cut -d' ' -f1)
    ;;
  release)
    : "${APK_PASSWORD:?Missing password}" "${APK_CERT_SHA256:?Missing certificate pin}"
    expected=${APK_CERT_SHA256,,}
    [[ "$expected" =~ ^[0-9a-f]{64}$ && "$expected" != "$(cat /src/android/debug-signing-cert.sha256)" ]] || {
      echo "Provide a 64-digit SHA-256 pin for a non-debug release certificate"; exit 1;
    }
    printf '%s' "${APK_P12_BASE64:?Missing PKCS12}" | base64 -d > "$key"
    unset APK_P12_BASE64
    ;;
  *) exit 2 ;;
esac
[[ "$VERSION" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ && "$CODE" =~ ^[1-9][0-9]*$ ]]
name="hifi-bridge-android-$VERSION-$CODE.apk"
cd /out
zipalign -P 16 -f 4 /input/unsigned.apk "$work/aligned.apk"
apksigner sign --ks "$key" --ks-type PKCS12 --ks-key-alias hifi-bridge \
  --ks-pass env:APK_PASSWORD --key-pass env:APK_PASSWORD --v4-signing-enabled false \
  --out "$name" "$work/aligned.apk"
unset APK_PASSWORD
zipalign -c -P 16 4 "$name"
apksigner verify --verbose --print-certs "$name" > "$work/verify"
actual=$(sed -n 's/^Signer #1 certificate SHA-256 digest: //p' "$work/verify")
[[ "$actual" == "$expected" ]] || { echo "Wrong APK signer"; exit 1; }
grep -q '^Number of signers: 1$' "$work/verify"
aapt dump badging "$name" > "$work/badging"
grep -Fq "package: name='net.cativa.apps.hifi_bridge' versionCode='$CODE' versionName='$VERSION'" "$work/badging" || {
  echo "APK package or version differs from the requested release"; exit 1;
}
if grep -q '^application-debuggable' "$work/badging"; then echo 'Refusing debuggable APK'; exit 1; fi
echo "Verified production package $VERSION ($CODE), certificate SHA-256 $actual"
sha256sum "$name" > SHA256SUMS
sha256sum -c SHA256SUMS
chmod 644 "$name" SHA256SUMS
