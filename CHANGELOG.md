# Changelog

All notable changes to this project are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

**There are no releases and no tags yet** (checked on GitHub: no releases, no tags). Hi-Fi Bridge is pre-beta and does not claim
[Semantic Versioning](https://semver.org/) before a first release; until then everything is listed under *Unreleased*. The version labels
below (`0.3.x-dev`, app `0.4.1`) are the development version markers found in the commit messages and in `docs/RELEASE_NOTES.md`, not releases.
Entries name the commit that introduced them; the complete log is `git log`. Hardware claims are stated only where `docs/` records them.

## [Unreleased]

### Changed
- Bridge version 1.0.0-beta.2 (test version for an over-the-air update from 1.0.0-beta.1; not published).
- Setup wizard: step 4 is "Playback system" with Lyrion and UPnP/DLNA as equals; UPnP/DLNA can be set up to the end without a Lyrion
  server. The password rules are shown before typing. The network step no longer assumes Lyrion.

### Fixed
- Flash Tool (Linux): the package no longer bundles GLib/GTK; on newer distributions the system's GVFS module failed with
  "undefined symbol g_variant_builder_init_static".
- Flash Tool (Linux, Wayland): the repeating Qt text-input focus warning is printed once.
- Flash Tool: "Verify device" tells an unreachable device (try again) apart from a rejected one.

### Changed
- Flash Tool: the minimum macOS version is 26.0 on Apple silicon and Intel (before: stated as 14.4). The PySide6 bindings in the
  official wheels are built for macOS 26.0; no older Qt is used instead.

### Fixed
- Flash Tool 0.1.0-beta.2: the macOS app is a normal foreground app again (Dock, Cmd-Tab, menu bar with About and Quit). The bundle
  was marked background-only. Quitting with Cmd-Q or from the Dock keeps the protection while a card is written.
- Flash Tool 0.1.0-beta.2: the macOS app verifies release downloads against the Mac's own system CA bundle, instead of failing with a
  missing local issuer certificate. TLS and manifest signature verification stay on.

### Added
- App demo mode "Try without a bridge" (app 0.4.1+14): the real screens on a simulated, memory-only bridge with a permanent notice and an exit; no network, storage, widgets or permissions. Guide for App Review: `docs/APP_REVIEW_DEMO.md`.
- Android companion app for the owner: four tabs (Overview, Phones, Settings, System), several bridges, home screen widgets and a local
  Bluetooth button (Android 17 or later) (`d6c885a`, `58ba8b9`; app 0.4.1+12).
- App API with scoped, revocable tokens (`/api/v1`) and a separate management right for full bridge management from the app, with file
  actions through the system document picker (`d9d4026`, `ec94537`; docs/APP_MANAGE_ACCESS.md).
- Shared Flutter web pages under `/app/` for status, settings, network and update views (`391b1d4`, `5b281f4`).
- Optional UPnP/DLNA renderer as an alternative playback backend; one active backend and one target, chosen on a new "Playback target"
  page (`57a5180`, `2e98d92`, `553e2f7`; docs/DLNA_BACKEND.md). Tested with a simulated renderer only.
- New logo (five equalizer bars over a bridge arch) and the Spectrum theme with Classic and importable themes (`d9d4026`).
- Home Assistant: per-phone switches, optional pairing number, level meter and bridge gain; public-beta checklist (`79b6974`, 0.3.5-dev).
- Bluetooth link diagnostics and compact paired-phone rows with an inline permission switch (`ca40f3b`, 0.3.6-dev to 0.3.8-dev).
- MP3-only appliance stream (live MP3 320 kbit/s) with ICY track titles, a per-phone switch, and removal of all Bluetooth bonds on
  factory reset (`00c6a20`, `cf25412`, `5f70bf8`, `f1adb45`; 0.3.4-dev).
- Opt-in audio-path trace and stream-continuity tests for the sync-group investigation (G1-S) (`0c1c588`, `3f7b9aa`, `06e9ca6`).
- Network step in the setup wizard; network management (Ethernet/Wi-Fi, IPv4/IPv6, setup hotspot, firewall, mDNS, time sync) (`f027297`, `b4603ef`).
- Software updates on RAUC (signed bundles, A/B slots, health check, rollback logic, configuration backup) and the update and backup pages
  (`9c22e8c`, `f902974`, `4387aea`). Rollback on real hardware is not yet proven (docs/OTA.md).
- Graphical flash tool (PySide6; Linux package, Windows/macOS packaging prepared) (`09bd945`). Tested with simulated disks only.
- Internal Buildroot development images for Raspberry Pi 3 B+, Zero 2 W and Pi 4, with a 64/384/384 MiB card layout (`85b25d3`, `5d80902`).
  Only the Pi 3 B+ image has run on a board.
- Interactive demo (`make demo`) with simulated phones and rooms, real Lyrion and the real bridge software; Docker-based test suites and a
  GitHub Actions workflow running them (docs/DEMO.md, `.github/workflows/ci.yml`).
- Pi OS pilot installer and hardware validation kit (`hwkit/`) (`52e8101`).
- Project README in English and German, a screenshot gallery, and this changelog; the former README content moved to `docs/DEVELOPMENT.md`.

### Changed
- The bridge core talks to its player system through a playback backend boundary; Lyrion remains the default (`57a5180`, 0.3.12-dev).
- The app's CI jobs run its Flutter and Kotlin tests without any secret (`8c880d6`).
- The saved Lyrion name is shown honestly in the app and web interface (`2e98d92`).

### Fixed
- Phone audio is captured as the phone's A2DP `Audio/Source` node found by its properties, after the first real-hardware day (`7031b4d`).
- BlueZ capture keeps the child's exit status and last error on an early stdout EOF (`bf29314`, 0.3.20-dev).
- Web start screen, direct login and bounded start requests under `/app/` (`5b281f4`).
- App: proxy password stays with its address, no orphaned tokens, widget tap, ordering and link fixes (`84c1aa4`).
- MQTT: phone name and title are cleared on disconnect and on a clean stop (`8ace337`).
- Many hardening fixes in the network, update, backup and image code during phase 2b (see `git log`, `fix(net)`, `fix(ota)`, `fix(os)`).

### Security
- Bandit gate, secret scan over the full history (Gitleaks) and pinned third-party images and actions in CI; no signing key is stored in
  the repository or in CI (docs/UPDATE_TRUST.md).
- Private vulnerability reporting is the documented channel (`SECURITY.md`).

[Unreleased]: https://github.com/iskaron/hifi-bridge/commits/develop
