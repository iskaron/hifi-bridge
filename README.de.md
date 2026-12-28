<div align="center">

<img src="brand/mark.svg" alt="Hi-Fi-Bridge-Logo, fünf Equalizer-Balken über einem Brückenbogen" width="96" height="96">

# Hi-Fi Bridge

**Gäste spielen die Musik ihres Handys per Bluetooth auf Ihren Lyrion- oder UPnP/DLNA-Lautsprechern ab. Ohne App, Konto und WLAN-Passwort.**

[English](README.md) · Deutsch

**CI**&nbsp;
**main** [![CI auf main](https://github.com/iskaron/hifi-bridge/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/iskaron/hifi-bridge/actions/workflows/ci.yml?query=branch%3Amain)&nbsp;
**develop** [![CI auf develop](https://github.com/iskaron/hifi-bridge/actions/workflows/ci.yml/badge.svg?branch=develop)](https://github.com/iskaron/hifi-bridge/actions/workflows/ci.yml?query=branch%3Adevelop)

[![Lizenz AGPL-3.0-only](https://img.shields.io/badge/lizenz-AGPL--3.0--only-blue)](LICENSE)
[![Plattform Raspberry Pi 3 B+](https://img.shields.io/badge/plattform-Raspberry%20Pi%203%20B%2B-lightgrey)](#hardware)
[![Status Beta](https://img.shields.io/badge/status-beta-orange)](#stand)

</div>

> [!WARNING]
> **[Installation und Downloads](#installation)** · [Firmware 1.0.0-beta.1](https://github.com/iskaron/hifi-bridge/releases/tag/v1.0.0-beta.1)
> Nur für den Raspberry Pi 3 B+. Die signierte Firmware-Beta wurde noch nicht auf echter Hardware getestet.
> Sichern Sie Ihre Einstellungen vor dem Wechsel von einer Entwicklungsversion. Der Wechsel erfordert eine neue Installation.

## Was es tut

Ein Gast schaltet Bluetooth am Handy ein, wählt Ihre Bridge, verbindet sich und drückt Play. Für den Gast ist die Bridge ein gewöhnlicher
Bluetooth-Lautsprecher. Dahinter macht sie aus dem Ton einen Live-Stream und spielt ihn auf **einem** Ziel ab, einem Player oder einer
Sync-Gruppe auf Ihrem [Lyrion Music Server](https://lyrion.org/) oder einem UPnP/DLNA-Renderer. Über die Weboberfläche oder die optionale Begleit-App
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

[Installation](#installation) · [Funktionen](#funktionen) · [Kompatibilität](#kompatibilität) · [Schnellstart](#schnellstart) · [Android-App](#android-app-und-widgets) ·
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
| Handy als Tonquelle | Ein Android-Pixel, mehrere Minuten Musik | Andere Android-Geräte und iPhones noch nicht verifiziert |
| Lyrion-Server und Player | Server 9.1.2 und Squeezelite in Docker, echter Server mit zwei Squeezelite-ESP32-Playern in einer Sync-Gruppe | WAV spielte auf den ESP32-Playern nicht, Ursache unbekannt. Andere Player ungetestet |
| Multiroom, strenger Gleichlauf | | Im früheren Test auf Raspberry Pi OS nicht bestanden, Sync-Gruppen konnten sekundenlang verstummen |
| UPnP/DLNA-Renderer | Simulierter Renderer in Docker | Kein echter Renderer ausprobiert |
| Home Assistant und MQTT | Home Assistant in Docker | Eine echte Installation |
| Android-App 0.4.1 | Flutter-Tests mit simulierter Bridge, Widgets der App 0.3.x auf einem echten Pixel (vom Projektinhaber gemeldet) | 0.4.1 auf einem echten Handy |
| iOS-App 0.4.1 | Build 14 in App Store Connect hochgeladen | Praxistest mit iPhone und echter Bridge |
| Weboberfläche | Chromium und WebKit ohne Fenster | Firefox, Safari, echte mobile Browser |
| Flash-Tool | Linux, Windows und beide Mac-Architekturen mit simulierten Karten | Schreibtest der Beta auf echten Karten |

Mehr in [docs/PUBLIC_BETA.md](docs/PUBLIC_BETA.md) und [docs/HARDWARE_GATE_CHECKLIST.md](docs/HARDWARE_GATE_CHECKLIST.md) (Tests auf echter Hardware, Englisch).

## Hardware

* **Bridge** – Raspberry Pi 3 B+ mit Netzteil, microSD-Karte (empfohlen 16 GB) und Ethernet für den ersten Start.
* **Wiedergabe** – Im selben Netzwerk wie die Bridge brauchen Sie entweder einen Lyrion Media Server mit mindestens einem Player oder einen UPnP/DLNA-Renderer.
* **Tonquelle** – Ein Smartphone, das Musik über Bluetooth (A2DP) sendet. Gäste koppeln es wie mit einem Bluetooth-Lautsprecher und spielen Musik in ihrer gewohnten App ab.

Für die Einrichtung und Verwaltung genügt die Weboberfläche. Ein Android-Handy ist dafür nicht erforderlich.

## Schnellstart

[Installation auf dem Raspberry Pi 3 B+](#installation) · [Optionale Android-App bei Google Play](https://play.google.com/store/apps/details?id=net.cativa.apps.hifi_bridge)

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

## Installation

### Flash-Tool herunterladen und installieren

Öffnen Sie die [Flash-Tool-Releases auf GitHub](https://github.com/iskaron/hifi-bridge/releases/tag/flashtool-v0.1.0-beta.1).
Wählen Sie unter **Assets** die Datei für Ihren Rechner.
Die [Firmware für den Pi](https://github.com/iskaron/hifi-bridge/releases/tag/v1.0.0-beta.1) lädt das Tool später selbst herunter.

| Rechner | Download | Installation |
|---|---|---|
| Windows 10/11 x64 | [`windows-x64-setup.exe`](https://github.com/iskaron/hifi-bridge/releases/download/flashtool-v0.1.0-beta.1/hifi-bridge-flash-0.1.0-beta.1-windows-x64-setup.exe) | Installer öffnen und dem Assistenten folgen. Die Windows-Beta ist unsigniert. SmartScreen kann warnen oder den Start blockieren. |
| macOS 14.4+ mit Apple-Chip | [`macos-arm64.dmg`](https://github.com/iskaron/hifi-bridge/releases/download/flashtool-v0.1.0-beta.1/hifi-bridge-flash-0.1.0-beta.1-macos-arm64.dmg) | DMG öffnen und die App in „Programme“ ziehen. |
| macOS 14.4+ mit Intel-Prozessor | [`macos-x86_64.dmg`](https://github.com/iskaron/hifi-bridge/releases/download/flashtool-v0.1.0-beta.1/hifi-bridge-flash-0.1.0-beta.1-macos-x86_64.dmg) | DMG öffnen und die App in „Programme“ ziehen. |
| Linux x86_64 mit glibc ab 2.39 und `pkexec` | [`linux-x86_64.tar.gz`](https://github.com/iskaron/hifi-bridge/releases/download/flashtool-v0.1.0-beta.1/hifi-bridge-flash-0.1.0-beta.1-linux-x86_64.tar.gz) | Archiv entpacken, im entpackten Ordner `sudo sh install.sh` ausführen und anschließend `hifi-bridge-flash` ohne sudo starten. |

**Vor der Installation** den SHA-256-Wert mit der Prüfsumme im selben Release vergleichen. Ersetzen Sie `DATEI` durch den Paketnamen.
Unter Windows nutzen Sie in PowerShell `Get-FileHash "DATEI" -Algorithm SHA256`, unter macOS `shasum -a 256 "DATEI"` und unter Linux `sha256sum "DATEI"`.
Bei einer Abweichung brechen Sie ab.

### microSD-Karte schreiben

1. Starten Sie das Flash-Tool und wählen Sie **Raspberry Pi 3 B+**. Wählen Sie bei den offiziellen Images **1.0.0-beta.1** und starten Sie den Download. Fahren Sie erst fort, wenn das Tool die Signatur und das Image erfolgreich geprüft hat.
2. Legen Sie die microSD-Karte ein. **Alle Daten auf dem gewählten Laufwerk werden gelöscht.** Sichern Sie wichtige Daten vorab und prüfen Sie Modell und Kapazität. Ziehen Sie im Zweifel andere externe Laufwerke ab.
3. Legen Sie den Gerätenamen fest. Für den ersten Start empfehlen wir Ethernet. Alternativ können Sie die WLAN-Daten im Assistenten hinterlegen.
4. Prüfen Sie die Zusammenfassung, tippen Sie die angezeigte Bestätigung ein und erlauben Sie den Schreibzugriff. Warten Sie, bis auch die anschließende Prüfung abgeschlossen ist.
5. Speichern Sie das Besitzerblatt mit dem einmaligen Einrichtungscode an einem sicheren Ort. **Lassen Sie das Flash-Tool für die Geräteprüfung geöffnet.**

### Erster Start und Musik

1. Werfen Sie die Karte sicher aus und stecken Sie sie in den ausgeschalteten Pi. Schließen Sie das Netzwerkkabel und dann das Netzteil an. Der Rechner und der Pi müssen sich im selben Netzwerk erreichen können.
2. Wählen Sie im Flash-Tool **Gerät prüfen**. Speichern Sie nach erfolgreicher Prüfung das Zertifikat und folgen Sie der [Anleitung zum Einrichten des Vertrauens](docs/TRUST_BOOTSTRAP.md). Bei fehlgeschlagener Prüfung keine Zugangsdaten eingeben.
3. Öffnen Sie die Geräteseite über das Tool. Bei unverändertem Namen lautet die Adresse `https://hifi-bridge.local/`. Geben Sie den Code vom Besitzerblatt ein und vergeben Sie ein Besitzerpasswort.
4. Wählen Sie einen Lyrion-Player oder ein UPnP/DLNA-Gerät als Wiedergabeziel. Öffnen Sie in der Weboberfläche das Kopplungsfenster, verbinden Sie das Handy per Bluetooth mit der Bridge und starten Sie Musik.

[Technische Details zum Flash-Tool](docs/FLASH_TOOL.md) · [Image selbst bauen](docs/IMAGE_BUILD.md) · [Eigene Konfiguration](docs/PROVISIONING.md)

## Android-App und Widgets

[Datenschutz](https://iskaron.github.io/hifi-bridge/privacy/) · [Daten löschen](https://iskaron.github.io/hifi-bridge/delete-data/) · [Support](https://iskaron.github.io/hifi-bridge/support/)

Die App ist für den **Besitzer** gedacht, Gäste brauchen sie nicht. Sie spricht jede Bridge direkt per HTTPS an, ohne Cloud und ohne
Home Assistant.

* Vier Reiter (Übersicht, Telefone, Einstellungen, System), mehrere Bridges, Deutsch und Englisch, hell und dunkel.
* **Widgets** für die Wiedergabe-Freigabe, den Status, den laufenden Titel und eine Bluetooth-Taste für dieses Handy. Sie aktualisieren
  sich beim Antippen und höchstens alle 30 Minuten. Die Bluetooth-Taste braucht Android 17 oder neuer.
* [Android-App bei Google Play herunterladen](https://play.google.com/store/apps/details?id=net.cativa.apps.hifi_bridge). [Build-Anleitung](app/README.md) (Englisch).

## Sicherheit und Datenschutz

Die Punkte beschreiben die Auslegung nach Dokumentation und eigenen Tests. **Niemand außerhalb des Projekts hat sie geprüft.**

* Es gibt keinen Cloud-Dienst und kein Konto. Die Bridge verbindet sich mit Diensten, die Sie einrichten (Lyrion, MQTT), und nutzt das
  Internet für die Zeitsynchronisation und die Update-Suche, die Sie selbst auslösen.
* Es gibt ein Besitzerkonto und kein voreingestelltes Passwort. Die Ersteinrichtung braucht einen einmaligen Code von der Konsole oder
  der SD-Karte. Passwort-Reset und Werksreset gehen nur lokal.
* HTTPS mit einer gerätespezifischen CA, die auf lokale Namen und private Adressen beschränkt ist. Bis Sie HTTPS erzwingen, bleibt HTTP erreichbar.
* App-Tokens sind widerrufbar, laufen aber nicht ab.
* Die Zertifikatsprüfung der App braucht noch ein zweites Review.

Modell und Belege in [docs/SECURITY.md](docs/SECURITY.md) (Englisch). Eröffnen Sie bei Sicherheitslücken bitte kein öffentliches Issue. Der in
[SECURITY.md](SECURITY.md) genannte Weg ist die private Meldefunktion von GitHub (Reiter „Security“, „Report a vulnerability“).

## Updates und Rollback

Updates sind signierte RAUC-Pakete für den inaktiven von zwei Systembereichen. Ein fehlgeschlagener Start soll auf die vorherige Version
zurückfallen ([docs/OTA.md](docs/OTA.md), Englisch).

* Auf echter Hardware belegt sind Updates von A nach B und zurück auf dem Pi 3 B+. Nicht belegt sind der automatische Rollback und das
  Verhalten bei Stromausfall, beides nur in Docker getestet.
* Für Beta-Versionen gibt es keine automatischen OTA-Updates.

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

Die Firmware 1.0.0-beta.1 ist für den Raspberry Pi 3 B+ veröffentlicht. Auf echter Hardware lief bisher eine Entwicklungsversion. Langzeittests und die vollständige Multiroom-Prüfung stehen aus.

„Hi-Fi Bridge“ ist ein vorläufiger Name. Das offizielle Bluetooth-Logo wird nicht verwendet.

## Lizenz

Copyright (C) 2026 Oliver Meyer and contributors. Hi-Fi Bridge steht unter der **GNU Affero General Public License, Version 3 only**
(AGPL-3.0-only) und wird ohne jede Gewährleistung abgegeben. Maßgeblich ist der englische Text in [LICENSE](LICENSE). Komponenten Dritter
stehen in [docs/THIRD_PARTY.md](docs/THIRD_PARTY.md). Die Musik und Töne der Demo werden im Code erzeugt und sind gemeinfrei (CC0-1.0).
