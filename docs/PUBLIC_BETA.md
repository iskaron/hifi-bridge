# Public beta: checklist and offline signing handoff

Status 2026-12-23: **not ready.** No release, tag, image or official key exists. The signing infrastructure for **1.0.0-beta.1** is prepared and
rehearsed with throw-away keys (`RELEASE_SIGNING.md`, `RELEASE_NOTES_1.0.0-beta.1.md` is a DRAFT); the official **public** CA certificate and flash manifest key were imported on 2026-12-24 (private keys stay offline with the owner), and `bridge/btbridge/__init__.py` now reads `1.0.0-beta.1` (a version string only: no image, bundle, signature, tag or release exists yet). The source repository itself is public (anonymous access checked 2026-12-23); older text in this file that calls it private is historical. This list is for the
owner; every step marked *owner* needs their decision or their offline machine.

## A. Tested and untested
| Area | Real hardware (one Pi 3 B+, owner's network) | Docker only (simulated radio/Bluetooth) |
|---|---|---|
| Flash (Linux GUI), first boot, setup wizard, Ethernet, mDNS, HTTPS | yes (operator) | yes |
| OTA A→B→A, health check | yes (up to 0.3.4-dev) | yes |
| MP3 320 to two Squeezelite-ESP32 players, ICY title | yes, minutes (0.3.3-dev) | yes |
| Audio after the 0.3.4-dev update; phone switch; strict pairing | **no** | yes |
| Rollback, power cut, Wi-Fi, hotspot, factory reset on device, soak | **no** | yes |
| MQTT / Home Assistant features of 0.3.5-dev, gain, meter | **no** | yes |
| Pi Zero 2 W, Pi 4, iPhone, other Android, Classic/Touch players, macOS/Windows flash tool | **no** (never run) | partly |
A beta must say this on the download page. Recommended scope: **Pi 3 B+ only**.

## B. Before anything is public (*owner*)
- [ ] Decide on private data in the history (OPEN_QUESTIONS #46): name and e-mail, the private GitLab domain, a local path, session
  links in commit messages. History rewrite or accept.
- [ ] Repository settings (#47): secret scanning, private vulnerability reporting, branch protection, fork PR approval.
- [ ] Export notice (Broadcom §7.1) and, only if the Zero 2 W is offered, the Synaptics licence (IMAGE_LICENSING §7).
- [ ] Gate G4 of `HARDWARE_GATE_CHECKLIST.md`; merge to `main` is a separate approval.

## C. Licensing: source is not the same as an image
* **Source** (the repository): AGPL-3.0-only, third parties listed in `THIRD_PARTY.md`. Publishing it needs only B.
* **Image / bundle**: also contains Raspberry Pi boot firmware and Broadcom/Cypress radio firmware (redistribution only unmodified, with
  their licence texts) and GPL/LGPL components, so each published artifact needs its **source bundle** next to it:
  `scripts/os_source_bundle.sh rpi3_64` from a **clean** tree at the released commit, after a **from-clean** build
  (`scripts/os_build.sh rpi3_64 clean build legal sbom`). The builds installed so far were incremental: not releasable.

## D. Offline signing handoff (*owner*, on a machine without network; full guide: `RELEASE_SIGNING.md`)
Claude created no official key and signed nothing. The tools exist and were rehearsed with a throw-away CA (gate K-2 rehearsal; the real run is
still open):
1. Create the release CA and the `codeSigning` signing certificate: `scripts/release_sign.sh init --keys <dir outside any repository>`. Back up
   offline, test-restore, write the fingerprints down (`RELEASE_SIGNING.md` sections 4-5).
2. Export the PUBLIC files and import them with fingerprint checks: `scripts/release_sign.sh export-public` / `import-public`; commit exactly two
   public files (`release-ca.pem`, the flash tool's `hifi-bridge-release.pem`).
3. Bump the version to `1.0.0-beta.1` in a separate commit; build from clean: `scripts/os_build.sh rpi3_64 --release` (refuses a dirty tree, a `-dev`
   version, a CA with another fingerprint, other boards), check it (`scripts/os_check_image.sh rpi3_64 --release`), source bundle
   (`scripts/os_source_bundle.sh rpi3_64`), dev-signed transit bundle (`scripts/os_bundle.sh`; note its SHA-256).
4. Offline: `release_sign.sh resign` (bundle) and `sign-manifest` (card image manifest); carry back only the results.
5. Verify on a third machine with public files only: `release_sign.sh verify ...` (and the plain `rauc info` / `openssl dgst -verify` commands).
6. Publish as a **pre-release** only. Never replace a published file.

## E. Updates and "beta"
* The official update check **ignores GitHub pre-releases and drafts, and also any release whose version is a pre-release** (`1.0.0-beta.1`, even if
  the pre-release flag was forgotten; `ota/source.py`, tested). A beta published as a pre-release is therefore
  never offered to a device: beta testers upload the bundle by hand. To offer it through the check, it would have to be a normal release
  (not recommended) or the code would need an opt-in beta channel (not built).
* Devices running today's development images trust **only the development CA**. They cannot install an officially signed bundle by OTA;
  moving to official images means **re-flashing the card** (a transition image is not built). The beta notes say so and explain what a backup keeps
  (`RELEASE_NOTES_1.0.0-beta.1.md`). *Owner decision confirmed in the notes, not yet in the owner's hands.*
* While the repository was private (historical; it is public as of 2026-12-23), devices could not download from its releases at all (they never get a token).

## F. Last checks before publishing
- [ ] CI green on the exact commit, all jobs.
- [ ] `scripts/run_secrets.sh` (all commits) and a scan of the release files and artifacts.
- [ ] Image check (`scripts/os_check_image.sh`), with its secret scan, on the from-clean image.
