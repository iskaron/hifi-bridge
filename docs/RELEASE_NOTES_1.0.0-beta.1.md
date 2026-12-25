# Hi-Fi Bridge 1.0.0-beta.1: release notes (DRAFT, not published)

**This is a prepared draft.** No `1.0.0-beta.1` image, bundle, tag or release exists; the version string in `bridge/btbridge/__init__.py` is `1.0.0-beta.1` and the official **public** CA certificate and
flash manifest key are committed, but nothing has been built or signed with them (`RELEASE_SIGNING.md`, section 10 lists the open steps). Everything below that is a statement about a
release must be re-checked against what was **really built, signed and tested** before this text is published; lines marked `<…>` are filled in then.

## What it is
The first public beta of the Hi-Fi Bridge appliance image: a Bluetooth A2DP sink that plays on one Lyrion target (the product description is
`PRODUCT_SPEC.md`). It is published as a GitHub **pre-release**, for the **Raspberry Pi 3 B+ only** (`hifi-bridge-rpi3`). It is **not a stable
release**: the image says "pre-release, not a stable release" in `/usr/lib/os-release` and `build-info.json`, and `hardware_validated` stays `false`.
The companion app is **not part of this release**; its version is unchanged and it is not distributed here.

## Files (to be filled in at publication)
`hifi-bridge-hifi-bridge-rpi3-1.0.0-beta.1.img(.xz)`, `….img.manifest.json`, `….img.manifest.json.sig` (flash manifest, signed with the official
release key), `hifi-bridge-hifi-bridge-rpi3-1.0.0-beta.1.raucb` (update bundle, re-signed offline), `SHA256SUMS`, and the **source bundle**
(GPL/LGPL sources, licence texts, this repository at commit `<release commit>`). Release CA fingerprint (SHA-256): `<fingerprint>` (also in
`FINGERPRINTS.txt`; compare it with the one in the repository's `os/br2-external/board/hifi-bridge/keys/release-ca.pem`).

## Tested, and not tested (be honest with users)
| Area | Real hardware (one Pi 3 B+, one network) | Docker only (simulated radio/Bluetooth) |
|---|---|---|
| Flash (Linux tool), first boot, setup wizard, Ethernet, mDNS, HTTPS | yes (operator) | yes |
| OTA A→B→A, health check | yes (on the development versions up to 0.3.10-dev) | yes |
| MP3 320 kbit/s to two Squeezelite-ESP32 players, ICY titles | yes, minutes (early development version) | yes |
| Audio after later updates, phone switch, strict pairing, MQTT/Home Assistant, gain/meter | **no** | yes |
| Rollback after a failed update, power cut, Wi-Fi, hotspot, factory reset on the device, soak | **no** | yes |
| Other boards, iPhone, other Android phones, other player types, macOS/Windows flash tool | **no** | partly |
The exact list and dates are in `PUBLIC_BETA.md`; update them for the real release commit. The audible crackles/dropouts seen on 2026-12-15
(`RELEASE_NOTES.md`, "Field observations") are **not explained**; expect them to possibly recur.

## Installing the beta
* **Fresh card (the supported way):** flash the image with the flash tool (a flash tool build that contains the committed public release key verifies the manifest signature; an older build shows the image as "not trusted") or with the Raspberry Pi Imager, then follow `FIRST_FLASH_AND_OTA.de.md` (provisioning, first start, trust check).
* **Devices running a development image cannot update to it by OTA.** They trust only their development CA; an officially signed bundle is
  refused. They must be **re-flashed**. Reflashing erases the card: export a configuration backup first (`/settings/backup`, secrets
  optionally with a passphrase). A backup does **not** contain Bluetooth bonds (phones pair again), the device's own CA/TLS key (the phone/browser trusts the
  new CA, `TRUST_BOOTSTRAP.md`) or app tokens (the app signs in again).
* Later betas and the final release: the device's update check **ignores pre-releases and pre-release versions**, so a beta is never offered
  automatically. Install a beta bundle by hand on the update page (upload). A device on the beta is offered the final `1.0.0` when it is
  published as a normal release.

## Limits and promises
* Only the Pi 3 B+; others are not built as releases and say so.
* Hardware gates G2–G4 (`HARDWARE_GATE_CHECKLIST.md`) are **not passed**; this is a beta for people who accept that.
* Bundles are checked against the release CA only; a compromised signing key is handled by shipping a new keyring (`UPDATE_TRUST.md`, section 5): there is no CRL.
* The signing certificate expires (2 years by default); a device clock far from the real time can make an installation refuse.
* Source: AGPL-3.0-only; the image also contains Raspberry Pi and Broadcom/Cypress firmware under their own terms (`IMAGE_LICENSING.md`).
