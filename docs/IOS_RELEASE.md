# Hi-Fi Bridge for iOS

The **iOS device build** workflow runs manually or on same-repository PRs
that change the native iOS project or workflow. Use Actions → iOS device
build → Run workflow on main for Dart-only changes. This owner-approved
macOS exception to the Docker rule is limited to the iOS toolchain.

The workflow checks Flutter 3.44.0 against its commit, uses the committed
package lock, builds for a physical device without credentials, and checks
the compiled app's identity, build number, arm64 slice, Bonjour declarations
and bundled privacy notices. It does not sign, upload, or produce an
installable IPA. Do not distribute the unsigned output.

## Before TestFlight

1. Register the explicit ID `net.cativa.apps.hifiBridge` under the correct
   Apple team. Create the iOS record for Hi-Fi Bridge in App Store Connect.
   Keep the exact case. The Android package name is different.
2. Confirm Apple Distribution and its private key are available. For manual
   signing, create an App Store Connect provisioning profile for that ID and
   certificate. The flash tool's Developer ID Application is for macOS.
3. Use the protected signing environment described below. Keep all private
   material outside git and out of pull requests.
4. Review the iOS privacy text and app privacy declarations, SDK manifests,
   encryption questions and support information. Check the Apple app record for an unused build number.
5. Verify the signed app on iPhone and iPad. Test first launch, local network
   allowance and denial, discovery and manual entry, certificate confirmation,
   sign-in, Keychain persistence across restarts, access revocation, navigation
   and offline privacy access. Use a dedicated test bridge with no personal data.
6. Prepare authentic device screenshots and reproducible reviewer access.
   TestFlight upload, external testing and App Review submission are separate
   release decisions.

## Signed IPA (export by default)

In Settings → Environments create `ios-signing`. Restrict it to the main
branch, require owner review, and disable administrator bypass. For a sole
reviewer who also dispatches builds, allow self-review. Add three environment
secrets, never repository files or workflow inputs.

| Secret | Value |
| --- | --- |
| `IOS_DISTRIBUTION_P12_BASE64` | Base64 of the password-protected Apple Distribution certificate and private key |
| `IOS_DISTRIBUTION_P12_PASSWORD` | Password for the PKCS#12 export |
| `IOS_APPSTORE_PROFILE_BASE64` | Base64 of the matching iOS App Store Connect provisioning profile |

On macOS use `openssl base64 -A -in "$file" | pbcopy` per file, paste it into
the corresponding secret field, and clear the clipboard with `pbcopy </dev/null`.
Renew the certificate and matching profile together before expiry.

In Actions → iOS signed IPA, select main. Check the commit before approving
the environment. The job checks the profile, imports the key temporarily,
archives the app, and exports it locally with Xcode. It checks the signature,
embedded profile, identity, release entitlements, app version and privacy
assets, then removes signing material. The seven-day artifact contains the
App Store IPA and SHA256SUMS. Artifacts of this public repository can be
downloaded by signed-in users with read access. An App Store IPA is not for
direct installation. Leave the upload box unchecked for export only.

## Optional App Store Connect upload

Use a team API key with upload access (Developer role suffices). Save its
base64-encoded .p8 file as IOS_ASC_KEY_P8_BASE64 in ios-signing, and use
environment variables IOS_ASC_KEY_ID and IOS_ASC_ISSUER_ID for the key
and issuer identifiers. Never commit the file or send it in chat.

Check that the version and build number are unused, select upload at manual
dispatch on main, then review the commit and inputs before approval. After
verification, signing cleanup and artifact storage, the job validates the
IPA with Apple and uploads it for processing. The temporary key is removed
on exit. Check processing in App Store Connect before retrying. This job
does not assign tester groups, submit for review or release the app.
