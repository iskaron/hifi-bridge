<div align="center">

<img src="brand/mark.svg" alt="Hi-Fi Bridge logo, five equalizer bars over a bridge arch" width="96" height="96">

# Hi-Fi Bridge

**Guests play their phone's music over Bluetooth on your Lyrion or UPnP/DLNA speakers. No app, no account, no Wi-Fi password.**

English · [Deutsch](README.de.md)

**CI**&nbsp;
**main** [![CI on main](https://github.com/iskaron/hifi-bridge/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/iskaron/hifi-bridge/actions/workflows/ci.yml?query=branch%3Amain)&nbsp;
**develop** [![CI on develop](https://github.com/iskaron/hifi-bridge/actions/workflows/ci.yml/badge.svg?branch=develop)](https://github.com/iskaron/hifi-bridge/actions/workflows/ci.yml?query=branch%3Adevelop)

[![License AGPL-3.0-only](https://img.shields.io/badge/license-AGPL--3.0--only-blue)](LICENSE)
[![Platform Raspberry Pi 3 B+](https://img.shields.io/badge/platform-Raspberry%20Pi%203%20B%2B-lightgrey)](#hardware)
[![Status Beta](https://img.shields.io/badge/status-beta-orange)](#status)

</div>

> [!WARNING]
> **[Installation and downloads](#installation)** · [Firmware 1.0.0-beta.1](https://github.com/iskaron/hifi-bridge/releases/tag/v1.0.0-beta.1)
> Raspberry Pi 3 B+ only. This signed firmware beta has not been tested on hardware.
> Back up your settings before switching from a development build. The switch requires a fresh installation.

## What it does

A guest turns on Bluetooth on their phone, picks your bridge, connects and presses Play. To the guest the bridge is an ordinary Bluetooth
speaker. Behind it, the bridge turns the audio into a live stream and plays it on **one** target, either a player or a sync group on your
[Lyrion Music Server](https://lyrion.org/) or a UPnP/DLNA renderer. The web interface and optional companion app let you decide who may play, which
phones are paired and which target is used.

## Gallery

The images show the real interface, rendered from **simulated bridges with made-up data**, not captured on a real phone or device
([details](docs/gallery/README.md)). The web screenshots are in German.

**Android app 0.4.1** (English, light)

<p>
<a href="docs/gallery/android-overview.en.png"><img src="docs/gallery/android-overview.en.png" alt="Android app, Overview tab, Miles Davis playing from the phone Pixel 8 on Living room via Lyrion" width="200"></a>
<a href="docs/gallery/android-phones.en.png"><img src="docs/gallery/android-phones.en.png" alt="Android app, Phones tab, two paired phones with an enable switch each" width="200"></a>
<a href="docs/gallery/android-target.en.png"><img src="docs/gallery/android-target.en.png" alt="Android app, Playback target page, Lyrion is active and no UPnP/DLNA target is saved yet" width="200"></a>
</p>

**Web interface** (German, phone width)

<p>
<a href="docs/gallery/web-settings.de.png"><img src="docs/gallery/web-settings.de.png" alt="Web interface in German, settings list with playback target, Bluetooth, network and software update" width="200"></a>
<a href="docs/gallery/web-target.de.png"><img src="docs/gallery/web-target.de.png" alt="Web interface in German, playback target page with Lyrion active and one UPnP/DLNA renderer" width="200"></a>
</p>

## Contents

[Installation](#installation) · [Features](#features) · [Compatibility](#compatibility) · [Quickstart](#quickstart) · [Android app](#android-app-and-widgets) ·
[Security](#security-and-privacy) · [Updates](#updates-and-rollback) · [Architecture](#architecture) · [Contributing](#contributing) · [Status](#status) · [License](#license)

## Features

* **Plain Bluetooth for guests.** Pairing works only while you have opened the pairing window.
* **One active target.** A Lyrion player, an existing sync group or a UPnP/DLNA renderer. Multi-room stays Lyrion's or the renderer's job.
* **You decide who plays.** One switch for playback overall and one per paired phone.
* **Stream.** Live MP3 at 320 kbit/s with track titles shown in Lyrion. Self-built installations can also use WAV or FLAC.
* **Web interface** in German and English at `hifi-bridge.local`, over HTTPS with a per-device local CA.
* **Network.** Ethernet or Wi-Fi, setup assistant, optional hotspot.
* **MQTT and Home Assistant** by discovery, read-only by default ([details](docs/MQTT_HOME_ASSISTANT.md)).

## Compatibility

"Tested" says how. Treat anything not listed as tested as unverified.

| Component | Tested | Open or not tested |
|---|---|---|
| Raspberry Pi 3 B+ image | Real device, one unit. Flashed, set up, updated several times, MP3 heard for minutes | Rollback, power cut, Wi-Fi and hotspot, factory reset, long runs |
| Pi Zero 2 W and Pi 4 | Images built | Never booted |
| Phone as audio source | One Android Pixel, minutes of music | Other Android phones and iPhones remain unverified |
| Lyrion server and players | Server 9.1.2 and Squeezelite in Docker, a real server with two Squeezelite-ESP32 players in a sync group | WAV did not play on the ESP32 players, cause unknown. Other players untested |
| Multi-room, strict sync | | Not passed in the earlier test on Raspberry Pi OS, sync groups could fall silent for seconds |
| UPnP/DLNA renderer | Simulated renderer in Docker | No real renderer tried |
| Home Assistant and MQTT | Home Assistant in Docker | A real installation |
| Android app 0.4.1 | Flutter tests with a simulated bridge, widgets of app 0.3.x on a real Pixel (reported by the project owner) | 0.4.1 on a real phone |
| iOS app 0.4.1 | Build 14 uploaded to App Store Connect | End-to-end test with an iPhone and a physical bridge |
| Web interface | Chromium and WebKit headless | Firefox, Safari, real mobile browsers |
| Flash tool | Linux, Windows and both Mac architectures with simulated cards | Writing real cards with this beta |

More in [docs/PUBLIC_BETA.md](docs/PUBLIC_BETA.md) and [docs/HARDWARE_GATE_CHECKLIST.md](docs/HARDWARE_GATE_CHECKLIST.md) (tests on real hardware).

## Hardware

* **Bridge** – Raspberry Pi 3 B+ with a power supply, a microSD card (16 GB recommended) and Ethernet for the first boot.
* **Playback** – On the same network as the bridge, you need either a Lyrion Media Server with at least one player or a UPnP/DLNA renderer.
* **Audio source** – A phone that streams music over Bluetooth (A2DP). Guests pair it just as they would with a Bluetooth speaker and use their usual music app.

You can set up and manage the bridge through the web interface. No Android phone is required.

## Quickstart

[Install on a Raspberry Pi 3 B+](#installation) · [Optional Android app on Google Play](https://play.google.com/store/apps/details?id=net.cativa.apps.hifi_bridge)

### Try it on your computer

You need Docker 24.0 or newer, Compose v2 2.20 or newer and `make` ([background](docs/DOCKER_REQUIREMENTS.md)). The demo runs the real
bridge software with a real Lyrion server and three Squeezelite rooms. Phones, the Bluetooth radio and the speakers are simulated.

```bash
git clone -b develop https://github.com/iskaron/hifi-bridge.git
cd hifi-bridge
make doctor   # checks Docker, Compose, disk space and ports, changes nothing
make demo     # builds and starts everything, the first run takes several minutes
```

`make demo` prints the addresses and the one-time setup code at the end. When you are done, run `make demo-stop` separately. Your data is
kept. More in [docs/DEMO.md](docs/DEMO.md).

## Installation

### Download and install the flash tool

Open [Flash tool releases on GitHub](https://github.com/iskaron/hifi-bridge/releases/tag/flashtool-v0.1.0-beta.1).
Under **Assets**, choose the file for your computer.
The tool downloads the [Pi firmware](https://github.com/iskaron/hifi-bridge/releases/tag/v1.0.0-beta.1) for you.

| Computer | Download | Installation |
|---|---|---|
| Windows 10/11 x64 | [`windows-x64-setup.exe`](https://github.com/iskaron/hifi-bridge/releases/download/flashtool-v0.1.0-beta.1/hifi-bridge-flash-0.1.0-beta.1-windows-x64-setup.exe) | Run the installer and follow the prompts. The Windows beta is unsigned. SmartScreen may warn or block installation. |
| macOS 14.4+ on Apple silicon | [`macos-arm64.dmg`](https://github.com/iskaron/hifi-bridge/releases/download/flashtool-v0.1.0-beta.1/hifi-bridge-flash-0.1.0-beta.1-macos-arm64.dmg) | Open the DMG and drag the app to Applications. |
| macOS 14.4+ on Intel | [`macos-x86_64.dmg`](https://github.com/iskaron/hifi-bridge/releases/download/flashtool-v0.1.0-beta.1/hifi-bridge-flash-0.1.0-beta.1-macos-x86_64.dmg) | Open the DMG and drag the app to Applications. |
| Linux x86_64 with glibc 2.39+ and `pkexec` | [`linux-x86_64.tar.gz`](https://github.com/iskaron/hifi-bridge/releases/download/flashtool-v0.1.0-beta.1/hifi-bridge-flash-0.1.0-beta.1-linux-x86_64.tar.gz) | Extract the archive, run `sudo sh install.sh` in the extracted folder, then start `hifi-bridge-flash` without sudo. |

**Before installing**, compare the SHA-256 hash with the checksum in the same release. Replace `FILE` with the downloaded filename.
Use `Get-FileHash "FILE" -Algorithm SHA256` in Windows PowerShell, `shasum -a 256 "FILE"` on macOS or `sha256sum "FILE"` on Linux.
Stop if the hashes differ.

### Write the microSD card

1. Start the flash tool and select **Raspberry Pi 3 B+**. Choose **1.0.0-beta.1** from the official images and start the download. Continue only after the tool verifies the signature and image.
2. Insert the microSD card. **Writing erases the entire selected drive.** Back up important files first and check the drive model and capacity. Disconnect other external drives if in doubt.
3. Choose a device name. We recommend Ethernet for the first boot. Alternatively, enter Wi-Fi details in the wizard.
4. Review the summary, type the confirmation shown and approve write access. Wait for both writing and verification to finish.
5. Save the owner sheet with its one-time setup code somewhere safe. **Keep the flash tool open to verify the device.**

### First boot and playback

1. Safely eject the card and insert it into the powered-off Pi. Connect Ethernet, then power. Make sure your computer can reach the Pi on the same network.
2. Choose **Verify device** in the flash tool. Once verification succeeds, save the certificate and follow the [trust setup instructions](docs/TRUST_BOOTSTRAP.md). If verification fails, stop before entering any credentials.
3. Open the device page from the tool. The default address is `https://hifi-bridge.local/`. Enter the setup code from the owner sheet and set an owner password.
4. Choose a Lyrion player or UPnP/DLNA renderer as the playback target. Open the pairing window in the web interface, connect your phone to the bridge over Bluetooth and play music.

[Flash tool details](docs/FLASH_TOOL.md) · [Build your own image](docs/IMAGE_BUILD.md) · [Custom provisioning](docs/PROVISIONING.md)

## Android app and widgets

[Privacy](https://iskaron.github.io/hifi-bridge/en/privacy/) · [Delete data](https://iskaron.github.io/hifi-bridge/en/delete-data/) · [Support](https://iskaron.github.io/hifi-bridge/en/support/)

The app is for the **owner**, guests do not need it. It talks to each bridge directly over HTTPS, without a cloud and without Home Assistant.

* Four tabs (Overview, Phones, Settings, System), several bridges, German and English, light and dark.
* **Widgets** for the playback permission, the status, the current title and a Bluetooth button for this phone. They refresh on tap and at
  most every 30 minutes. The Bluetooth button needs Android 17 or newer.
* [Get the Android app on Google Play](https://play.google.com/store/apps/details?id=net.cativa.apps.hifi_bridge). [Build instructions](app/README.md).

## Security and privacy

These points describe the design according to the documentation and our own tests. **Nobody outside the project has reviewed it.**

* There is no cloud service and no account. The bridge connects to services you set up (Lyrion, MQTT) and uses the internet for time
  synchronisation and for the update check you start yourself.
* There is one owner account and no preset password. First setup needs a one-time code from the console or the SD card. Password reset and
  factory reset work only locally.
* HTTPS with a per-device CA limited to local names and private addresses. Until you enforce HTTPS, HTTP stays reachable.
* App tokens are revocable but do not expire.
* The app's certificate check still needs a second review.

Model and evidence in [docs/SECURITY.md](docs/SECURITY.md). To report a vulnerability, please do not open a public issue. The route named in
[SECURITY.md](SECURITY.md) is GitHub's private vulnerability reporting ("Security" tab, "Report a vulnerability").

## Updates and rollback

Updates are signed RAUC bundles for the inactive one of two system slots. A failed start is meant to fall back to the previous version
([docs/OTA.md](docs/OTA.md)).

* Updates from A to B and back are proven on a real Pi 3 B+. The automatic rollback and the behaviour after a power cut are not, they were only
  tested in Docker.
* Beta releases do not receive automatic OTA updates.

## Architecture

```mermaid
flowchart LR
  Phone["Guest phone<br/>(Bluetooth A2DP)"] -->|audio| BT["Bridge, BlueZ and PipeWire"]
  BT --> Ring["Live MP3 stream"]
  Ring -->|"play URL"| Lyrion["Lyrion server<br/>player or sync group"]
  Ring -.->|"play URL (optional)"| DLNA["UPnP/DLNA renderer"]
  Lyrion --> Speakers["Speakers"]
  DLNA --> Speakers
  Owner["Owner, web interface, app or MQTT"] --> Service["Bridge service"]
  Service --- BT
```

The product code uses only the Python standard library. More in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and
[docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).

Everything runs in Docker.

```bash
scripts/run_static.sh        # static checks
scripts/run_unit.sh          # unit tests
scripts/run_integration.sh   # real Lyrion, Squeezelite, Mosquitto, simulated BlueZ
app/tool/test.sh             # Android app
```

All suites and image builds are in [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md), coverage in [docs/TEST_COVERAGE.md](docs/TEST_COVERAGE.md).
Changes are listed in the [changelog](CHANGELOG.md).

## Contributing

Working practice and the decisions log are described in [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) and [docs/DECISIONS.md](docs/DECISIONS.md).

## Status

Firmware 1.0.0-beta.1 is available for Raspberry Pi 3 B+. Hardware testing used a development build. Long-term testing and full multi-room validation are still pending.

"Hi-Fi Bridge" is a provisional name. The official Bluetooth logo is not used.

## License

Copyright (C) 2026 Oliver Meyer and contributors. Hi-Fi Bridge is under the **GNU Affero General Public License, version 3 only**
(AGPL-3.0-only) and comes without any warranty, see [LICENSE](LICENSE). Third-party components are listed in
[docs/THIRD_PARTY.md](docs/THIRD_PARTY.md). The demo's music and sounds are generated in code and dedicated to the public domain (CC0-1.0).
