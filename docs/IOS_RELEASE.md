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
3. Keep signing credentials outside git. Use a separate, protected iOS
   environment and a main-only signing job when implementing distribution.
   Never expose signing credentials to PR jobs.
4. Review the iOS privacy text and app privacy declarations, SDK manifests,
   encryption questions and support information. Current notices describe
   Android. Check the Apple app record for an unused build number.
5. Verify the signed app on iPhone and iPad. Test first launch, local network
   allowance and denial, discovery and manual entry, certificate confirmation,
   sign-in, Keychain persistence across restarts, access revocation, navigation
   and offline privacy access. Use a dedicated test bridge with no personal data.
6. Prepare authentic device screenshots and reproducible reviewer access.
   TestFlight upload, external testing and App Review submission are separate
   release decisions.
