<div align="center">

<img src="brand/mark.svg" alt="Hi-Fi Bridge logo, five equalizer bars over a bridge arch" width="96" height="96">

# Hi-Fi Bridge

**Guests play their phone's music over Bluetooth on your Lyrion or UPnP/DLNA speakers. No app, no account, no Wi-Fi password.**

English · [Deutsch](README.de.md)

**CI**&nbsp;
**main** [![CI on main](https://github.com/iskaron/hifi-bridge/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/iskaron/hifi-bridge/actions/workflows/ci.yml?query=branch%3Amain)&nbsp;
**develop** [![CI on develop](https://github.com/iskaron/hifi-bridge/actions/workflows/ci.yml/badge.svg?branch=develop)](https://github.com/iskaron/hifi-bridge/actions/workflows/ci.yml?query=branch%3Adevelop)

[![License AGPL-3.0-only](https://img.shields.io/badge/license-AGPL--3.0--only-blue)](LICENSE)
[![Platform Raspberry Pi 3 B+ and Android](https://img.shields.io/badge/platform-Raspberry%20Pi%203%20B%2B%20%C2%B7%20Android-lightgrey)](#hardware)
[![Status pre-beta](https://img.shields.io/badge/status-pre--beta-orange)](#status)

</div>

> [!WARNING]
> **Pre-beta.** There are no releases, no downloads and no official images. The source code is public, but the software is unfinished and
> has so far run on a single Raspberry Pi 3 B+. Do not rely on it. [What is tested](#compatibility) · [Status](#status)

## What it does

A guest turns on Bluetooth on their phone, picks your bridge, connects and presses Play. To the guest the bridge is an ordinary Bluetooth
speaker. Behind it, the bridge turns the audio into a live stream and plays it on **one** target, either a player or a sync group on your
[Lyrion Music Server](https://lyrion.org/) or a UPnP/DLNA renderer. A web interface and an Android app let you decide who may play, which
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

[Features](#features) · [Compatibility](#compatibility) · [Quickstart](#quickstart) · [Android app](#android-app-and-widgets) ·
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
| Phone as audio source | One Android Pixel, minutes of music | Other Android phones, iPhone has no result |
| Lyrion server and players | Server 9.1.2 and Squeezelite in Docker, a real server with two Squeezelite-ESP32 players in a sync group | WAV did not play on the ESP32 players, cause unknown. Other players untested |
| Multi-room, strict sync | | Not passed in the earlier test on Raspberry Pi OS, sync groups could fall silent for seconds |
| UPnP/DLNA renderer | Simulated renderer in Docker | No real renderer tried |
| Home Assistant and MQTT | Home Assistant in Docker | A real installation |
| Android app 0.4.1 | Flutter tests with a simulated bridge, widgets of app 0.3.x on a real Pixel (reported by the project owner) | 0.4.1 on a real phone, iOS never compiled |
| Web interface | Chromium and WebKit headless | Firefox, Safari, real mobile browsers |
| Flash tool | Linux build, simulated disks | Real cards |

More in [docs/PUBLIC_BETA.md](docs/PUBLIC_BETA.md) and [docs/HARDWARE_GATE_CHECKLIST.md](docs/HARDWARE_GATE_CHECKLIST.md) (tests on real hardware).

## Hardware

The reference board is the **Raspberry Pi 3 B+** with a power supply, a microSD card (16 GB recommended) and Ethernet for the first start.
You also need a Lyrion Media Server with at least one player or a UPnP/DLNA renderer on the same network, a phone with Bluetooth as the
audio source (only Android so far) and an Android phone for the app.

## Quickstart

There is no download, neither a prebuilt image nor an APK.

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

### On a Raspberry Pi 3 B+ (for developers, at your own risk)

1. **Build the image yourself**, in Docker and taking several hours ([docs/IMAGE_BUILD.md](docs/IMAGE_BUILD.md)).
2. **Write the card** with Raspberry Pi Imager or the [flash tool](docs/FLASH_TOOL.md) and put your own setup code into
   `hifi-provision.json` ([docs/PROVISIONING.md](docs/PROVISIONING.md)).
3. **First start** over Ethernet. Do not enter the setup code yet.
4. **Check the certificate before you enter code and password.** Compare the CA fingerprint with `hifi-status.txt` on the card, or verify
   it with the flash tool while no owner password is set yet. Then install the CA ([docs/TRUST_BOOTSTRAP.md](docs/TRUST_BOOTSTRAP.md),
   [docs/LOCAL_ACCESS_TLS.md](docs/LOCAL_ACCESS_TLS.md)).
5. **Set up** at `https://hifi-bridge.local/` with the setup code, an owner password and the assistant.
6. **Pair a phone** in the web interface or the app, connect and play.

The German walkthrough [docs/FIRST_FLASH_AND_OTA.de.md](docs/FIRST_FLASH_AND_OTA.de.md) checks the certificate only after setup. The order
above follows the trust documents and has not been run again on real hardware.

## Flash tool downloads

The [flash tool](docs/FLASH_TOOL.md) writes the image to an SD card and sets the device up. It is released **separately from the firmware**
(tags `flashtool-v…`, version `0.1.0-beta.1`). **Beta:** it has only been tested with simulated cards so far, not with real disks on
Windows or macOS.

| Platform | Download | Status |
|---|---|---|
| Linux x86_64 (glibc 2.39+, e.g. Ubuntu 24.04, Debian 13) | `hifi-bridge-flash-<version>-linux-x86_64.tar.gz`, then `sh install.sh` | built on GitHub Actions |
| Windows 10/11 x64 | `hifi-bridge-flash-<version>-windows-x64-setup.exe` | **unsigned**: Windows SmartScreen will warn ("More info" → "Run anyway") |
| macOS 14.4+, Apple Silicon | `hifi-bridge-flash-<version>-macos-arm64.dmg` | signed and notarised once the owner's Apple setup is done |
| macOS 14.4+, Intel | `hifi-bridge-flash-<version>-macos-x86_64.dmg` | same |

Check the download against `SHA256SUMS` of the release (`sha256sum -c SHA256SUMS`, on Windows `Get-FileHash`). The checksum proves the
file is the one that was published, not who published it. The tool trusts an image only if its manifest is signed by the official key that
is built into the tool. macOS setup for maintainers: [docs/MACOS_SIGNING.md](docs/MACOS_SIGNING.md).

## Android app and widgets

The app is for the **owner**, guests do not need it. It talks to each bridge directly over HTTPS, without a cloud and without Home Assistant.

* Four tabs (Overview, Phones, Settings, System), several bridges, German and English, light and dark.
* **Widgets** for the playback permission, the status, the current title and a Bluetooth button for this phone. They refresh on tap and at
  most every 30 minutes. The Bluetooth button needs Android 17 or newer.
* Only locally built debug APKs exist, see [app/README.md](app/README.md).

## Security and privacy

These points describe the design according to the documentation and our own tests. **Nobody outside the project has reviewed it.**

* There is no cloud service and no account. The bridge connects to services you set up (Lyrion, MQTT) and uses the internet for time
  synchronisation and for the update check you start yourself.
* There is one owner account and no preset password. First setup needs a one-time code from the console or the SD card. Password reset and
  factory reset work only locally.
* HTTPS with a per-device CA limited to local names and private addresses. Until you enforce HTTPS, HTTP stays reachable.
* App tokens are revocable but do not expire.
* The APKs are signed with a debug key, and the app's certificate check still needs a second review.

Model and evidence in [docs/SECURITY.md](docs/SECURITY.md). To report a vulnerability, please do not open a public issue. The route named in
[SECURITY.md](SECURITY.md) is GitHub's private vulnerability reporting ("Security" tab, "Report a vulnerability").

## Updates and rollback

Updates are signed RAUC bundles for the inactive one of two system slots. A failed start is meant to fall back to the previous version
([docs/OTA.md](docs/OTA.md)).

* Updates from A to B and back are proven on a real Pi 3 B+. The automatic rollback and the behaviour after a power cut are not, they were only
  tested in Docker.
* The update check reads GitHub Releases. Since there are none, bundles are uploaded by hand today.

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

Pre-beta, development versions only (bridge 0.3.x-dev, Android app 0.4.1). The audio path works end to end in tests and has been heard on
one real Pi. Tests on real hardware are still open, strict multi-room behaviour is not passed, and no signing key for official releases
exists. What is missing before a public beta is in [docs/PUBLIC_BETA.md](docs/PUBLIC_BETA.md).

"Hi-Fi Bridge" is a provisional name. The official Bluetooth logo is not used.

## License

Copyright (C) 2026 Oliver Meyer and contributors. Hi-Fi Bridge is under the **GNU Affero General Public License, version 3 only**
(AGPL-3.0-only) and comes without any warranty, see [LICENSE](LICENSE). Third-party components are listed in
[docs/THIRD_PARTY.md](docs/THIRD_PARTY.md). The demo's music and sounds are generated in code and dedicated to the public domain (CC0-1.0).
