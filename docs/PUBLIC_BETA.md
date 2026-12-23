# Public beta: checklist and offline signing handoff

Status 2026-12-15: **not ready.** No release, tag, image or official key exists. The source repository itself is public (anonymous access checked 2026-12-23); older text in this file that calls it private is historical. This list is for the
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

## D. Offline signing handoff (*owner*, on a machine without network; see UPDATE_TRUST.md §2-4a)
Claude does none of this and has created no official key.
1. Create the release CA (long-lived) and a short-lived signing certificate with `codeSigning` purpose, preferably on a hardware token.
   Back up offline. Only `release-ca.pem` (public) goes into `os/br2-external/board/hifi-bridge/keys/`.
2. Build the release image with `BR2_PACKAGE_HIFI_BRIDGE_BUILD_VARIANT="release"`, official update trust and a version without `-dev`
   (`bridge/btbridge/__init__.py`); build the bundle with a
   **development** key (`scripts/os_bundle.sh`). Note its SHA-256.
3. Carry the bundle and the hash to the offline machine, compare, then:
   `rauc resign --cert=release-signing.pem --key=<token URI or file> --signing-keyring=release-ca.pem in.raucb out.raucb`
4. Sign the card image's manifest: `openssl dgst -sha256 -sign <key> -out <manifest>.sig <manifest>.json`
5. Carry back only the re-signed bundle, the manifest signature and their hashes. Verify with `release-ca.pem`.
6. Rehearse once with a throwaway CA first (gate K-2).

## E. Updates and "beta"
* The official update check **ignores GitHub pre-releases and drafts** (`ota/source.py`). A beta published as a pre-release is therefore
  never offered to a device: beta testers upload the bundle by hand. To offer it through the check, it would have to be a normal release
  (not recommended) or the code would need an opt-in beta channel (not built).
* Devices running today's development images trust **only the development CA**. They cannot install an officially signed bundle by OTA;
  moving to official images means flashing the card (or a deliberately built transition image). *Owner decision.*
* While the repository was private (historical; it is public as of 2026-12-23), devices could not download from its releases at all (they never get a token).

## F. Last checks before publishing
- [ ] CI green on the exact commit, all jobs.
- [ ] `scripts/run_secrets.sh` (all commits) and a scan of the release files and artifacts.
- [ ] Image check (`scripts/os_check_image.sh`), with its secret scan, on the from-clean image.
