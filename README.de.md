<div align="center">

<img src="brand/mark.svg" alt="Hi-Fi-Bridge-Logo, fünf Equalizer-Balken über einem Brückenbogen" width="96" height="96">

# Hi-Fi Bridge

**Gäste spielen die Musik ihres Handys per Bluetooth auf Ihren Lyrion- oder UPnP/DLNA-Lautsprechern ab. Ohne App, Konto und WLAN-Passwort.**

[English](README.md) · Deutsch

**CI**&nbsp;
**main** [![CI auf main](https://github.com/iskaron/hifi-bridge/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/iskaron/hifi-bridge/actions/workflows/ci.yml?query=branch%3Amain)&nbsp;
**develop** [![CI auf develop](https://github.com/iskaron/hifi-bridge/actions/workflows/ci.yml/badge.svg?branch=develop)](https://github.com/iskaron/hifi-bridge/actions/workflows/ci.yml?query=branch%3Adevelop)

[![Lizenz AGPL-3.0-only](https://img.shields.io/badge/lizenz-AGPL--3.0--only-blue)](LICENSE)
[![Plattform Raspberry Pi 3 B+ und Android](https://img.shields.io/badge/plattform-Raspberry%20Pi%203%20B%2B%20%C2%B7%20Android-lightgrey)](#hardware)
[![Status Pre-Beta](https://img.shields.io/badge/status-pre--beta-orange)](#stand)

</div>

> [!WARNING]
> **Pre-Beta.** Es gibt keine Releases, keine Downloads und keine offiziellen Images. Der Quellcode ist öffentlich, die Software aber
> unfertig und bisher nur auf einem einzigen Raspberry Pi 3 B+ gelaufen. Verlassen Sie sich nicht darauf.
> [Was getestet ist](#kompatibilität) · [Stand](#stand)

## Was es tut

Ein Gast schaltet Bluetooth am Handy ein, wählt Ihre Bridge, verbindet sich und drückt Play. Für den Gast ist die Bridge ein gewöhnlicher
Bluetooth-Lautsprecher. Dahinter macht sie aus dem Ton einen Live-Stream und spielt ihn auf **einem** Ziel ab, einem Player oder einer
Sync-Gruppe auf Ihrem [Lyrion Music Server](https://lyrion.org/) oder einem UPnP/DLNA-Renderer. Über Weboberfläche und Android-App
bestimmen Sie, wer abspielen darf, welche Handys gekoppelt sind und welches Ziel gilt.

## Galerie

Die Bilder zeigen die echte Oberfläche, erzeugt aus **simulierten Bridges mit ausgedachten Daten**, nicht auf einem echten Handy oder Gerät
aufgenommen ([Einzelheiten](docs/gallery/README.md)). Die Web-Screenshots sind deutsch.

**Android-App 0.4.1** (Deutsch, dunkel)

<p>
<a href="docs/gallery/android-overview.de.png"><img src="docs/gallery/android-overview.de.png" alt="Android-App, Reiter Übersicht, es läuft Miles Davis vom Telefon Pixel 8 auf Living room über Lyrion" width="200"></a>
<a href="docs/gallery/android-phones.de.png"><img src="docs/gallery/android-phones.de.png" alt="Android-App, Reiter Telefone, zwei gekoppelte Telefone mit je einem Freigabe-Schalter" width="200"></a>
<a href="docs/gallery/android-target.de.png"><img src="docs/gallery/android-target.de.png" alt="Android-App, Seite Wiedergabeziel, Lyrion ist aktiv, für UPnP/DLNA ist noch kein Ziel gespeichert" width="200"></a>
</p>

**Weboberfläche** (Deutsch, Handybreite)

<p>
<a href="docs/gallery/web-settings.de.png"><img src="docs/gallery/web-settings.de.png" alt="Weboberfläche auf Deutsch, Einstellungsliste mit Wiedergabeziel, Bluetooth, Netzwerk und Software-Update" width="200"></a>
<a href="docs/gallery/web-target.de.png"><img src="docs/gallery/web-target.de.png" alt="Weboberfläche auf Deutsch, Seite Wiedergabeziel mit aktivem Lyrion und einem UPnP/DLNA-Renderer" width="200"></a>
</p>

## Inhalt

[Funktionen](#funktionen) · [Kompatibilität](#kompatibilität) · [Schnellstart](#schnellstart) · [Android-App](#android-app-und-widgets) ·
[Sicherheit](#sicherheit-und-datenschutz) · [Updates](#updates-und-rollback) · [Architektur](#architektur) · [Mitarbeit](#mitarbeit) · [Stand](#stand) · [Lizenz](#lizenz)

## Funktionen

* **Schlichtes Bluetooth für Gäste.** Gekoppelt wird nur, solange Sie das Kopplungsfenster geöffnet haben.
* **Ein aktives Ziel.** Ein Lyrion-Player, eine bestehende Sync-Gruppe oder ein UPnP/DLNA-Renderer. Multiroom bleibt Sache von Lyrion
  oder des Renderers.
* **Sie bestimmen, wer spielt.** Ein Schalter für die Freigabe insgesamt und einer pro gekoppeltem Handy.
* **Stream.** Live-MP3 mit 320 kbit/s und Titelanzeige in Lyrion. Selbst gebaute Installationen können auch WAV oder FLAC nutzen.
* **Weboberfläche** auf Deutsch und Englisch unter `hifi-bridge.local`, per HTTPS mit einer gerätespezifischen lokalen CA.
* **Netzwerk.** Ethernet oder WLAN, Einrichtungsassistent, optional ein Hotspot.
* **MQTT und Home Assistant** über Discovery, standardmäßig nur lesend ([Details](docs/MQTT_HOME_ASSISTANT.md), Englisch).

## Kompatibilität

„Getestet“ nennt, wie getestet wurde. Was nicht als getestet aufgeführt ist, sollten Sie als ungeprüft betrachten.

| Komponente | Getestet | Offen oder nicht getestet |
|---|---|---|
| Image für Raspberry Pi 3 B+ | Echtes Gerät, ein Exemplar. Geflasht, eingerichtet, mehrfach aktualisiert, MP3 minutenlang gehört | Rollback, Stromausfall, WLAN und Hotspot, Werksreset, Langzeitbetrieb |
| Pi Zero 2 W und Pi 4 | Images gebaut | Nie gestartet |
| Handy als Tonquelle | Ein Android-Pixel, mehrere Minuten Musik | Andere Android-Handys, iPhone ohne Ergebnis |
| Lyrion-Server und Player | Server 9.1.2 und Squeezelite in Docker, echter Server mit zwei Squeezelite-ESP32-Playern in einer Sync-Gruppe | WAV spielte auf den ESP32-Playern nicht, Ursache unbekannt. Andere Player ungetestet |
| Multiroom, strenger Gleichlauf | | Im früheren Test auf Raspberry Pi OS nicht bestanden, Sync-Gruppen konnten sekundenlang verstummen |
| UPnP/DLNA-Renderer | Simulierter Renderer in Docker | Kein echter Renderer ausprobiert |
| Home Assistant und MQTT | Home Assistant in Docker | Eine echte Installation |
| Android-App 0.4.1 | Flutter-Tests mit simulierter Bridge, Widgets der App 0.3.x auf einem echten Pixel (vom Projektinhaber gemeldet) | 0.4.1 auf einem echten Handy, iOS nie kompiliert |
| Weboberfläche | Chromium und WebKit ohne Fenster | Firefox, Safari, echte mobile Browser |
| Flash-Tool | Linux-Build, simulierte Datenträger | Echte Karten |

Mehr in [docs/PUBLIC_BETA.md](docs/PUBLIC_BETA.md) und [docs/HARDWARE_GATE_CHECKLIST.md](docs/HARDWARE_GATE_CHECKLIST.md) (Tests auf echter Hardware, Englisch).

## Hardware

Referenzplatine ist der **Raspberry Pi 3 B+** mit Netzteil, microSD-Karte (empfohlen 16 GB) und Ethernet für den ersten Start. Dazu kommen
ein Lyrion Media Server mit mindestens einem Player oder ein UPnP/DLNA-Renderer im selben Netzwerk, ein Handy mit Bluetooth als Tonquelle
(bisher nur Android) und für die App ein Android-Handy.

## Schnellstart

Es gibt keinen Download, weder ein fertiges Image noch eine APK.

### Auf dem eigenen Rechner ausprobieren

Sie brauchen Docker ab 24.0, Compose v2 ab 2.20 und `make` ([Hintergrund](docs/DOCKER_REQUIREMENTS.md)). Die Demo startet die
echte Bridge-Software mit einem echten Lyrion-Server und drei Squeezelite-Räumen. Handys, Bluetooth-Funk und Lautsprecher sind simuliert.

```bash
git clone -b develop https://github.com/iskaron/hifi-bridge.git
cd hifi-bridge
make doctor   # prüft Docker, Compose, Speicherplatz und Ports, ändert nichts
make demo     # baut und startet alles, der erste Lauf dauert mehrere Minuten
```

`make demo` zeigt am Ende die Adressen und den einmaligen Einrichtungscode. Wenn Sie fertig sind, führen Sie separat `make demo-stop`
aus, die Daten bleiben erhalten. Mehr in [docs/DEMO.de.md](docs/DEMO.de.md).

### Auf einem Raspberry Pi 3 B+ (für Entwickler, auf eigenes Risiko)

1. **Image selbst bauen**, in Docker und mit mehreren Stunden Dauer ([docs/IMAGE_BUILD.md](docs/IMAGE_BUILD.md)).
2. **Karte schreiben** mit dem Raspberry Pi Imager oder dem [Flash-Tool](docs/FLASH_TOOL.md) und einen eigenen Einrichtungscode in
   `hifi-provision.json` eintragen ([docs/PROVISIONING.md](docs/PROVISIONING.md)).
3. **Erster Start** per Ethernet. Geben Sie noch keinen Einrichtungscode ein.
4. **Zertifikat prüfen, bevor Sie Code und Passwort eingeben.** Vergleichen Sie den Fingerabdruck der CA mit `hifi-status.txt` auf der Karte oder prüfen Sie ihn mit dem Flash-Tool, solange noch kein Besitzerpasswort gesetzt
   ist. Installieren Sie dann die CA ([docs/TRUST_BOOTSTRAP.md](docs/TRUST_BOOTSTRAP.md), [docs/LOCAL_ACCESS_TLS.md](docs/LOCAL_ACCESS_TLS.md)).
5. **Einrichten** über `https://hifi-bridge.local/` mit Einrichtungscode, Besitzerpasswort und Assistent.
6. **Handy koppeln** in der Weboberfläche oder der App, verbinden und abspielen.

Die deutsche Anleitung [docs/FIRST_FLASH_AND_OTA.de.md](docs/FIRST_FLASH_AND_OTA.de.md) prüft das Zertifikat erst nach der Einrichtung. Die
Reihenfolge oben folgt den Dokumenten zum Vertrauensaufbau und wurde auf echter Hardware nicht neu durchlaufen.

## Downloads des Flash-Tools

Das [Flash-Tool](docs/FLASH_TOOL.md) schreibt das Image auf eine SD-Karte und richtet das Gerät ein. Es wird **getrennt von der Firmware**
veröffentlicht (Tags `flashtool-v…`, Version `0.1.0-beta.1`). **Beta:** bisher nur mit simulierten Karten getestet, nicht mit echten
Datenträgern unter Windows oder macOS.

| Plattform | Download | Stand |
|---|---|---|
| Linux x86_64 (glibc 2.39+, z. B. Ubuntu 24.04, Debian 13) | `hifi-bridge-flash-<Version>-linux-x86_64.tar.gz`, danach `sh install.sh` | auf GitHub Actions gebaut |
| Windows 10/11 x64 | `hifi-bridge-flash-<Version>-windows-x64-setup.exe` | **unsigniert**: Windows SmartScreen warnt („Weitere Informationen“ → „Trotzdem ausführen“) |
| macOS 14.4+, Apple Silicon | `hifi-bridge-flash-<Version>-macos-arm64.dmg` | signiert und notarisiert, sobald das Apple-Setup des Besitzers steht |
| macOS 14.4+, Intel | `hifi-bridge-flash-<Version>-macos-x86_64.dmg` | wie oben |

Prüfen Sie den Download gegen `SHA256SUMS` des Releases (`sha256sum -c SHA256SUMS`, unter Windows `Get-FileHash`). Die Prüfsumme zeigt, dass die
Datei die veröffentlichte ist, nicht wer sie veröffentlicht hat. Das Tool vertraut einem Image nur, wenn das Manifest mit dem offiziellen,
im Tool eingebauten Schlüssel signiert ist. macOS-Einrichtung für Maintainer: [docs/MACOS_SIGNING.md](docs/MACOS_SIGNING.md).

## Android-App und Widgets

Die App ist für den **Besitzer** gedacht, Gäste brauchen sie nicht. Sie spricht jede Bridge direkt per HTTPS an, ohne Cloud und ohne
Home Assistant.

* Vier Reiter (Übersicht, Telefone, Einstellungen, System), mehrere Bridges, Deutsch und Englisch, hell und dunkel.
* **Widgets** für die Wiedergabe-Freigabe, den Status, den laufenden Titel und eine Bluetooth-Taste für dieses Handy. Sie aktualisieren
  sich beim Antippen und höchstens alle 30 Minuten. Die Bluetooth-Taste braucht Android 17 oder neuer.
* Es gibt nur lokal gebaute Debug-APKs, siehe [app/README.md](app/README.md) (Englisch).

## Sicherheit und Datenschutz

Die Punkte beschreiben die Auslegung nach Dokumentation und eigenen Tests. **Niemand außerhalb des Projekts hat sie geprüft.**

* Es gibt keinen Cloud-Dienst und kein Konto. Die Bridge verbindet sich mit Diensten, die Sie einrichten (Lyrion, MQTT), und nutzt das
  Internet für die Zeitsynchronisation und die Update-Suche, die Sie selbst auslösen.
* Es gibt ein Besitzerkonto und kein voreingestelltes Passwort. Die Ersteinrichtung braucht einen einmaligen Code von der Konsole oder
  der SD-Karte. Passwort-Reset und Werksreset gehen nur lokal.
* HTTPS mit einer gerätespezifischen CA, die auf lokale Namen und private Adressen beschränkt ist. Bis Sie HTTPS erzwingen, bleibt HTTP erreichbar.
* App-Tokens sind widerrufbar, laufen aber nicht ab.
* Die APKs sind mit einem Debug-Schlüssel signiert, und die Zertifikatsprüfung der App braucht noch ein zweites Review.

Modell und Belege in [docs/SECURITY.md](docs/SECURITY.md) (Englisch). Eröffnen Sie bei Sicherheitslücken bitte kein öffentliches Issue. Der in
[SECURITY.md](SECURITY.md) genannte Weg ist die private Meldefunktion von GitHub (Reiter „Security“, „Report a vulnerability“).

## Updates und Rollback

Updates sind signierte RAUC-Pakete für den inaktiven von zwei Systembereichen. Ein fehlgeschlagener Start soll auf die vorherige Version
zurückfallen ([docs/OTA.md](docs/OTA.md), Englisch).

* Auf echter Hardware belegt sind Updates von A nach B und zurück auf dem Pi 3 B+. Nicht belegt sind der automatische Rollback und das
  Verhalten bei Stromausfall, beides nur in Docker getestet.
* Die Update-Suche liest GitHub Releases. Da es keine Releases gibt, werden Pakete heute von Hand hochgeladen.

## Architektur

```mermaid
flowchart LR
  Phone["Gast-Handy<br/>(Bluetooth A2DP)"] -->|Ton| BT["Bridge, BlueZ und PipeWire"]
  BT --> Ring["Live-MP3-Stream"]
  Ring -->|"URL abspielen"| Lyrion["Lyrion-Server<br/>Player oder Sync-Gruppe"]
  Ring -.->|"URL abspielen (optional)"| DLNA["UPnP/DLNA-Renderer"]
  Lyrion --> Speakers["Lautsprecher"]
  DLNA --> Speakers
  Owner["Besitzer, Weboberfläche, App oder MQTT"] --> Service["Bridge-Dienst"]
  Service --- BT
```

Der Produktcode nutzt nur die Python-Standardbibliothek. Mehr in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) und [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) (Englisch).

Alles läuft in Docker.

```bash
scripts/run_static.sh        # statische Prüfungen
scripts/run_unit.sh          # Unit-Tests
scripts/run_integration.sh   # echter Lyrion, Squeezelite, Mosquitto, simuliertes BlueZ
app/tool/test.sh             # Android-App
```

Alle Testläufe und Image-Builds stehen in [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md), die Abdeckung in [docs/TEST_COVERAGE.md](docs/TEST_COVERAGE.md).
Änderungen finden Sie im [Changelog](CHANGELOG.md) (Englisch).

## Mitarbeit

Arbeitsweise und Entscheidungsprotokoll beschreiben [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) und [docs/DECISIONS.md](docs/DECISIONS.md).

## Stand

Pre-Beta, nur Entwicklungsversionen (Bridge 0.3.x-dev, Android-App 0.4.1). Der Tonweg funktioniert in Tests durchgängig und war auf einem
echten Pi zu hören. Offen sind die Tests auf echter Hardware, das strenge Multiroom-Verhalten ist nicht bestanden, und ein
Signaturschlüssel für offizielle Releases existiert nicht. Was vor einer öffentlichen Beta fehlt, steht in [docs/PUBLIC_BETA.md](docs/PUBLIC_BETA.md).

„Hi-Fi Bridge“ ist ein vorläufiger Name. Das offizielle Bluetooth-Logo wird nicht verwendet.

## Lizenz

Copyright (C) 2026 Oliver Meyer and contributors. Hi-Fi Bridge steht unter der **GNU Affero General Public License, Version 3 only**
(AGPL-3.0-only) und wird ohne jede Gewährleistung abgegeben. Maßgeblich ist der englische Text in [LICENSE](LICENSE). Komponenten Dritter
stehen in [docs/THIRD_PARTY.md](docs/THIRD_PARTY.md). Die Musik und Töne der Demo werden im Code erzeugt und sind gemeinfrei (CC0-1.0).
