# hifi-bridge companion app

Flutter app (Android, iOS) for the **owner** of one or more bridges, with Android
home screen widgets. It talks to each bridge over HTTPS: no cloud, no Home
Assistant. Guests never need it. German and English, light and dark.

Version 0.4.1 (build 13). Open **⋮ → Privacy policy** before or after pairing.
The English and German policy files in `legal/` ship with the app and also
supply GitHub Pages. Website updates reach installed apps with the next build.

The owner confirmed on a real Pixel (Android 17) that the
Bluetooth setup now offers the bridge and that the widgets work; everything else
under "Not verified" is still open.

## What it does

* Overview: now playing, connected phone, target player, bridge health, playback
  permission, pairing. Phones: pair, confirm, switch, rename, forget. System
  details on their own page.
* Several bridges; found by DNS-SD or entered as `host[:port]`.
* Refreshes every 5 s while in the foreground. Loading, offline, outdated and
  signed-out states are shown as such; a switch shows what the bridge reports.
* Needs firmware 0.3.9-dev or newer. For an older bridge the app asks for an update
  and does not sign in; the widgets say "Sign in in the app".

## Widgets (Android)

| Size | Shows | Actions |
|---|---|---|
| 1x1 | playback permission | toggle |
| 4x1 | name, state, time of that state | toggle, refresh, open app |
| 4x2 | title, permission, phone, state and time | toggle, refresh, open app |

Each widget has its own bridge, chosen when it is placed. There is no service
and nothing runs permanently: a widget fetches on a tap, when configured, and
every 30 minutes (the Android minimum; the system may delay it). The open app
also updates them. So **a widget can be up to about half an hour behind**; it
shows the time of its state, and after 35 minutes "Outdated". A tap on an
outdated, offline or unknown state only refreshes and never switches. No pairing
from widgets: their token cannot manage phones.

## Bluetooth button (this phone)

Two extra widgets, independent of the bridge API: no network, no token, and
they never change the bridge's playback permission.

| Widget | Left | Right |
|---|---|---|
| 1x1 "Bluetooth: this phone" | | connect or disconnect this phone |
| 2x1 "Playback and Bluetooth" | playback permission (as before) | the same button |

**Android SDK 37.0 (Android 17) or later only.** That is the first SDK with
public `BluetoothDevice.connect()`/`disconnect()`. Older phones show "Settings"
and open the Bluetooth settings. No hidden API, no root.

Set up once: tap "Set up", allow "Nearby devices", pick the paired bridge,
confirm, then confirm Android's Companion Device dialog.
The list shows every paired device (alias, the device's own name if different,
the address where names are missing or repeated) and marks the one with media
audio connected. A cancelled or failed confirmation changes nothing and can be
retried. The app then holds one
association and controls only that device. It never switches Bluetooth on or
off, pairs or unpairs.

A tap does what the widget showed. The real state is read first: if it already
matches, is changing or is unavailable, nothing is sent. Success means the A2DP
profile reached the wanted state within 6 s; otherwise the widget shows "Failed"
and the real state. `connect()`/`disconnect()` act on all enabled profiles of
that device; the state shown is A2DP (media audio).

The app compiles against SDK 37.0 (`platforms;android-37.0`); the target SDK is
unchanged.

### Manual test on a Pixel

Needs Android 17 (check Settings, About phone) and the bridge already paired.

1. Install the APK over 0.3.0 or newer. Existing widgets still work.
2. Add the 1x1 widget, tap it, allow "Nearby devices", choose the bridge,
   confirm both dialogs. **If Android finds no device in its dialog, note that.**
3. Tap: "Wait…", then "Linked"; play music and listen. Tap: "Unlinked"; the
   phone speaker plays. Watch for a minute that nothing reconnects by itself.
4. Connect and disconnect in the Bluetooth settings: the widget follows.
5. Turn Bluetooth off: "BT off", tap opens the settings, Bluetooth stays off.
6. Bridge powered off, tap: "Failed" within about 10 s, then "Unlinked".
7. Airplane mode with Bluetooth on, app force-closed: the button still works.
8. Add the 2x1: left changes only the permission, right only the link.
9. With headphones also connected: they stay connected throughout.
10. Deny the permission; remove the association (Settings, Apps, this app) or
    unpair: "Allow" / "Set up", and nothing happens on its own.
11. After a reboot and after an hour idle: tap once; German, dark mode, large
    font, TalkBack.

## Trust model

* A certificate the phone already trusts is validated normally (chain and host
  name). No fallback to pinning.
* A bridge's local CA is pinned per bridge after the owner compared the
  fingerprint ("Secure access" page or `hifi-status.txt`). A custom certificate
  is pinned as that one certificate.
* A changed identity shows both fingerprints; no token or password is sent.
* Before the password is sent, the bridge ID must match the known one.
* No global TLS override, no redirects followed.
* Reverse proxy HTTP Basic login is optional, per bridge, sent only to the
  bridge's configured address. A new address needs the proxy password typed again;
  the settings screen never shows the stored one. LDAP behind that proxy works as Basic.

### Own certificate check

The bridge CA has IP name constraints, which Dart's TLS library rejects. So
`lib/src/trust.dart` checks signature (ECDSA P-256/SHA-256) and validity itself
on the socket, before anything is written. The widgets apply the same rule in
`widget/BridgeClient.kt`, per connection. Host names are not compared for pinned
bridges: the identity is the CA plus the bridge ID.

## Stored on the phone

App tokens, the widgets' token and the proxy login, in the Android Keystore /
iOS Keychain (widgets: AES-GCM with a Keystore key). The owner password is not
stored. `allowBackup` is off.

## Security gaps

* The own certificate check (Dart and Kotlin) needs a second review.
* App tokens do not expire. Lost phone: revoke under Settings, Security.
* The widget token can switch playback from the home screen of an unlocked phone
  without further authentication.
* A stored proxy login is as sensitive as that account.
* A bridge with a custom certificate behind a proxy that also protects `/ca.crt`
  gets a certificate pin, so each renewal warns.
* Reverse proxies with a path prefix are not supported.
* Local debug builds use a development certificate. Only install production APKs from a verified release.

## Build and test

Everything runs in disposable containers.

```sh
app/tool/test.sh   # format, analyze, Flutter tests, test against the real bridge code
```

It needs `ghcr.io/cirruslabs/flutter:stable`, the repository's `btbridge-lab:dev`
and internet access for packages; `test_widgets.sh` needs only the Flutter image. CI
runs both (jobs `app` and `app-android`) without any secret. APK and review images, inside a
Flutter container with `app/` mounted at `/work`:

```sh
flutter build apk --debug
app/tool/test_widgets.sh   # Kotlin tests in a disposable container, as CI runs them
(cd android && ./gradlew :app:testDebugUnitTest)   # the same in a set-up checkout; writes screenshots/widgets/
SCREENSHOTS=1 flutter test test/screenshots_test.dart   # screenshots/app/
```

## Variants

| Build | Application ID | Label |
|---|---|---|
| debug | `net.cativa.apps.hifi_bridge.debug` | Hi-Fi Bridge Dev |
| release (production) | `net.cativa.apps.hifi_bridge` | Hi-Fi Bridge |

The two install side by side and share nothing: added bridges, secure storage,
Keystore keys, widgets and app tokens are separate. The app has no deep links.
The 0.1.0 and 0.2.0 debug APKs used the production ID; the dev app does not
update them, so add bridges again and remove the old app when done.

## Google Play

Run **Actions → Google Play → Run workflow** on `main`. All modes read the version and
integer version code from `app/pubspec.yaml`. Review the commit before approving access
to the protected `google-play` environment. No mode creates a GitHub Release.

| Mode | Result |
|---|---|
| `bundle` (default) | Build and sign an AAB. No Google API call. Download the **play-bundle** workflow artifact within seven days, extract it, verify the AAB against SHA256SUMS and check upload-cert.sha256 against the SHA-256 digest of your DER upload certificate. For the first release upload just the signed .aab manually in Play Console. |
| `internal` | After the first manual release, increment the version code and wait for green push CI. This mode signs a new AAB and commits a release to **all internal testers**. Avoid concurrent Play Console edits. Signing and Play access may require separate approvals. |
| `download` | Fetch the current version code's universal APK after Play processing. Verify the Play certificate, package and version before offering a workflow artifact with checksums. Missing or ambiguous APKs fail the job. |

Restrict the environment to main and require owner review. Set secrets `PLAY_UPLOAD_KEYSTORE_BASE64`
(PKCS12) and `PLAY_UPLOAD_PASSWORD` (same password for key and store), plus variables
`PLAY_UPLOAD_ALIAS` (`hifi-bridge`), `GCP_WORKLOAD_IDENTITY_PROVIDER` (full resource name) and
`GCP_SERVICE_ACCOUNT` (email). Limit the OIDC provider to this repository, owner, workflow,
branch and environment. Grant the service account read and testing release access to this app only.
The upload certificate identifies uploads to Google. Play signs the APK installed by users.
On Play signing key rotation review the public certificate pin in `tool/play.sh` before downloading again.

## Android APK releases

**For Play-compatible updates use Google Play → download above. Never configure the Play
upload key as the direct distribution key in the separate Android APK workflow.**


Run **Actions → Android APK → Run workflow** on `main`. Leave **publish** off to test a
universal release APK using a disposable key. This test never uploads an APK, uses the
production key or creates a tag. Gradle release outputs are unsigned until the offline
signing step. Do not distribute those intermediate files.

For a GitHub pre-release, wait for the push CI on the current main commit to succeed.
Increase the integer after `+` in `pubspec.yaml` for each new release. Enable **publish**
and review the exact commit before approving **android-signing**. The workflow verifies
the production app ID, version, non-debuggable flag, alignment, signature and certificate
fingerprint. It publishes the APK and `SHA256SUMS` under a separate tag such as
`android-v0.4.1-12`. It never uploads to an app store. Compare the downloaded APK with
the corresponding checksum before installing. Users of the Dev app need to pair again.
An old debug install using the production ID cannot be updated with a new certificate.

### One-time owner setup

In repository Settings → Environments create **android-signing**, restrict deployments
to the **main branch** and require owner review. Keep the release key and password in
encrypted offline storage. Losing the key breaks direct upgrades. Reuse an existing
production key if one exists. Never use the development keystore here.

For a first release without a production key, run the following outside the repository
on a trusted computer with a JDK. Enter a strong password at the prompt. PKCS12 uses
the same password for the key and store. Keep the alias `hifi-bridge`.

```sh
umask 077
keytool -genkeypair -storetype PKCS12 -keystore hifi-bridge.p12 -alias hifi-bridge \
  -keyalg RSA -keysize 4096 -validity 12000
keytool -exportcert -keystore hifi-bridge.p12 -alias hifi-bridge -file hifi-bridge.der
openssl dgst -sha256 hifi-bridge.der
```

Set these values in that environment only. Never paste passwords or private keys in issues or logs.

| Kind | Name | Value |
|---|---|---|
| Secret | `APK_P12_BASE64` | Base64 of the PKCS12 file. On macOS use `openssl base64 -A -in hifi-bridge.p12 \| pbcopy` and clear the clipboard after pasting. |
| Secret | `APK_PASSWORD` | PKCS12 password |
| Variable | `APK_CERT_SHA256` | The certificate digest above, 64 hex digits only, without separators |

## Signing

Every debug APK is signed with `app/.signing/debug.keystore` (git-ignored, mode 0600,
kept on the build machine `bart`). Its certificate fingerprint is in
`android/debug-signing-cert.sha256` (public, to be committed). The build **fails**
if the key is missing or does not match; it never makes a new one.
`tool/test_signing.sh <flutter container>` checks that.

The store and key passwords are Android's public debug defaults, so the file
itself is the secret: anyone who has it can sign an update of this app. It is not
a release key.

**Back it up** to encrypted storage off this machine, for example:

```sh
gpg --symmetric --cipher-algo AES256 -o hifi-debug-key.gpg app/.signing/debug.keystore
```

Restore with `gpg -o app/.signing/debug.keystore -d hifi-debug-key.gpg`, then
`chmod 600`. Without a backup, a lost key means a new one: update the fingerprint
file and uninstall the app before installing again.

## If an APK does not install

`adb install <apk>` prints the reason (`INSTALL_FAILED_...`); the phone's dialog
does not. Possible causes: the app is still installed for another user or work
profile with a different key, too little free storage (the debug APK is about
160 MB), or Play Protect or an install-source setting blocking it.

| Test | Kind |
|---|---|
| `test/trust_test.dart`, `system_trust_test.dart` | real TLS in-process, throw-away certificates, stub answers |
| `test/gateway_test.dart` | stub bridge over real TLS |
| `test/model_store_test.dart`, `controller_test.dart` | unit, memory storage, mock bridge |
| `test/ui_test.dart` | widget tests, **mock** bridge; DE/EN, 320 and 1280 px, large text |
| `test/real_bridge_test.dart` | this repository's bridge code with a simulated phone; no Bluetooth, LMS, mDNS |
| `android/app/src/test/.../WidgetTest.kt` | Robolectric (simulated Android), stub bridge over real TLS, stand-in for the Keystore |
| `test/screenshots_test.dart` | review images, mock bridge, headless |

## Manual test on the phone

Needs a bridge with firmware 0.3.9-dev or newer.

1. Install the APK (label "Hi-Fi Bridge Dev"); add the bridge by discovery and once by IP; compare the fingerprint.
2. Sign in with a wrong, then the right password. Check Settings, Security on the
   bridge: two entries (app and widgets).
3. Play music; check title, phone and health. Toggle playback and listen.
4. Pair a second phone and confirm it in the app; rename, disable, forget it.
5. Turn off Wi-Fi: offline banner, controls disabled. Turn it on again.
6. Add each widget size; choose a bridge; toggle and refresh; check launcher
   resizing, dark mode, German, large font, TalkBack.
7. Reboot the phone; after 30 minutes idle check the widgets' time; block
   background data and battery saver.
8. Revoke the access on the bridge: app and widgets ask to sign in.
9. With a reverse proxy: wrong and right proxy login; public certificate.

## Not verified

* The automated tests of the Bluetooth button use a scripted fake. On hardware only
  the owner's check above exists; failure cases, reconnect behaviour and other
  phones are untried.
* Not specifically checked on a device: the app-to-widget channel, the real
  Keystore, mDNS, battery behaviour.
* The [iOS workflow](../.github/workflows/ios.yml) checks an unsigned arm64
  release build. Physical device behavior, TestFlight and App Review require
  separate verification. There are no iOS widgets.
* No test against a physical bridge or a real reverse proxy.
* The test tone is not available in the app (the bridge offers it to the web session only; no token scope may play it): the app
  says so and names the classic web interface. The shared pages in the web build were run in Chromium only (desktop and mobile
  emulation); Firefox, WebKit/Safari and real mobile browsers are untested.

## Identifiers

Android `net.cativa.apps.hifi_bridge` (debug builds add `.debug`), iOS `net.cativa.apps.hifiBridge` (Apple
allows no `_`). `nsd_android` still applies the Kotlin Gradle Plugin; a future
Flutter version will reject that.

## Icon and themes

`brand/mark.svg` and `brand/themes.json` (repository root) are the sources of
the mark and the colours; run `python3 scripts/render_brand.py` after a change.
The launcher icon is always the Spectrum mark; debug builds add a red dot.

App settings: theme Spectrum (default), Classic or imported; light, dark or like
the phone. Stored on this phone only. **Import** takes pasted JSON, **Export**
shows and copies the current theme (a good template), **Reset** returns to
Spectrum. An imported theme needs exactly the keys of an export, `#rrggbb`
colours, at most 8192 characters and readable contrast. Widgets follow the theme
on Android 12 and later; older versions keep Spectrum.
