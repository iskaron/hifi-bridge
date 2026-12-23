# Erster Flash und spätere Updates (interner DEV-Stand, Raspberry Pi 3 B+)

**Dieses Image ist noch nie auf einer Platine gestartet.** Alles hier ist in Docker gebaut und geprüft. Schon der erste Start ist ein Test
(Gate G2 in `HARDWARE_GATE_CHECKLIST.md`). Ton, Kopplung und Gruppenwiedergabe sind auf diesem Image ungeprüft; G1-S bleibt pausiert.

**Annahme:** Zielgerät ist ein interner Raspberry Pi 3 B+ (`rpi3_64`, `hifi-bridge-rpi3`). Für andere Boards passt dieses Image nicht.

## 0. Das HWKit/Debug-System bleibt unberührt
* Eine **zweite, eigene microSD-Karte** verwenden (mind. 2 GB, empfohlen 16 GB). Die HWKit-Karte nicht überschreiben, beschriften und
  getrennt aufbewahren.
* Den HWKit-Pi vor dem Kartenwechsel sauber herunterfahren, erst dann stromlos machen.
* Zurück zum HWKit: stromlos, alte Karte einsetzen, starten. Dabei ändert sich nichts an ihr.
* Nicht beide Systeme gleichzeitig denselben Lyrion-Player steuern lassen. Das Telefon koppelt das neue System als neues Gerät.

## 1. Dateien prüfen (auf dem Entwicklungsrechner)
Pfade, Prüfsummen und Versionen stehen in `.lab/artifacts/<name>/SHA256SUMS` und `ARTIFACTS.md` (nicht in git).

```sh
cd /home/olm/bluetooth-audio-bridge/.lab/artifacts/fw-0.3.1-dev
sha256sum -c SHA256SUMS
openssl dgst -sha256 -verify publisher.pub -signature *.img.manifest.json.sig *.img.manifest.json    # "Verified OK"
```
`publisher.pub` ist der öffentliche Schlüssel zum DEV-Signaturzertifikat. Keine privaten Schlüssel weitergeben oder kopieren.

**Benötigt:** Raspberry Pi 3 B+ mit passendem Netzteil, neue microSD, Ethernetkabel zum Router (mit Internetzugang für die Uhrzeit),
Kartenleser, für Fehlersuche ein HDMI-Monitor.

## 2. Karte schreiben (nur durch Olli, an seinem Rechner)
* **Einfachster Weg:** Raspberry Pi Imager → „Eigenes Image“ → `…-development.img` → die **neue** Karte → **keine** Anpassungen
  („OS customisation“ ablehnen). Unter Linux geht auch `dd`; das Zielgerät dabei dreimal prüfen.
* **Alternativ** das Flash-Tool (`FLASH_TOOL.md`): `publisher.pub` in den Einstellungen als eigenen Herausgeber hinzufügen und den
  angezeigten Fingerprint vergleichen. Das Tool schreibt die Provisionierung selbst (Abschnitt 3 entfällt dann). Schritt-für-Schritt-Anleitung
  und Paket: `.lab/handoff-flash-20261214/ANLEITUNG.de.md`. Mit echten Karten ist es noch nicht erprobt (Gate G3).

## 3. Vor dem ersten Start: Provisionierung
Auf der FAT-Partition der neuen Karte den Inhalt von `hifi-provision.json` ersetzen (Regeln: `PROVISIONING.md`):

```json
{"format": "hifi-bridge-provision/1", "setup_code": "XXXX-XXXX-XXXX", "country": "DE",
 "hotspot": {"ssid": "Hi-Fi Bridge Setup", "psk": "eigenes-passwort-mindestens-12"}}
```
* `setup_code`: 12 selbst gewählte Zeichen aus `ABCDEFGHJKMNPQRSTUVWXYZ23456789`. **Nicht** dieses Beispiel verwenden.
* Die Datei bleibt reines JSON (mit einem Texteditor, nicht mit einer Textverarbeitung bearbeiten).
* WLAN fürs Heimnetz (optional): `"wifi": {"ssid": "…", "psk": "…"}`. Empfohlen für den ersten Start: **Ethernet**.
* Ohne `hotspot` und `country` öffnet das Gerät **nie** einen Setup-Hotspot.
* Die Datei wird beim ersten Start übernommen und überschrieben.

## 4. Erster Start und Einrichtung
1. Karte einsetzen, Ethernet anschließen, Strom an. Mehrere Minuten warten (die Zeit ist auf Hardware ungemessen).
2. `http://hifi-bridge.local/` öffnen, sonst die IP aus dem Router.
3. Setup-Code eingeben, Besitzerpasswort setzen, Assistent durchgehen (Netzwerk, Name, Lyrion-Server, Player).
4. HTTPS-Vertrauen: `/trust` öffnen. Den CA-Fingerprint mit dem in `hifi-status.txt` auf der Karte vergleichen (Gerät stromlos, Karte am
   Rechner lesen) oder mit dem Flash-Tool prüfen (`TRUST_BOOTSTRAP.md`).

### Gesundheitsprüfung (abhaken)
* [ ] Weboberfläche erreichbar, Diagnose ohne „failed“.
* [ ] Keine Meldung „Bluetooth nicht verfügbar“. Erscheint sie, Diagnosepaket herunterladen; das ist ein Image-/Firmware-Befund.
* [ ] Einstellungen → Software-Update (`https://hifi-bridge.local/settings/update`) zeigt Version **0.3.1-dev**, Slot A läuft, eigene Update-CA mit dem Fingerprint aus `ARTIFACTS.md`.
* [ ] Uhrzeit synchron (Netzwerkseite). Ohne richtige Uhr werden Update-Signaturen abgelehnt.
* [ ] Nach einem Neustart: Anmeldung, Einstellungen und Netzwerk sind noch da.
* [ ] Erst danach: Telefon koppeln (Hörtest ist ein eigener, noch offener Schritt).

## 5. Wenn etwas nicht geht
| Bild | Was tun (nur lokal) |
|---|---|
| Nichts im Netz | HDMI-Monitor ansehen: kommt „Hi-Fi Bridge: slot A, n attempts left“, lädt U-Boot. `hifi-status.txt` auf der Karte lesen. |
| `hifi-status.txt` fehlt oder ist alt | Sie wird nur beim Start geschrieben. Fehlt sie ganz, ist das System nicht bis zum Boot-Schritt gekommen. |
| Kein Ethernet, WLAN falsch oder keines | Nach etwa einer Minute (ohne WLAN-Eintrag früher) öffnet der Hotspot aus der Provisionierung; `http://10.42.0.1/`. |
| Passwort vergessen | Datei `hifi-recovery` mit `reset-owner-password` auf die FAT-Partition; neuer Code steht danach in `hifi-status.txt`. |
| Netzwerk verstellt | `hifi-recovery` mit `network-reset`. |
| Neu anfangen | `hifi-recovery` mit `factory-reset` (entfernt auch alle Bluetooth-Kopplungen der Appliance). |
| Gar nichts hilft | Karte neu schreiben. Der Pi selbst hat keinen veränderten Zustand, der das verhindert. |

Es gibt **kein SSH und keine Anmeldung** auf dem Gerät. Eine unlesbare Datenpartition (Kartenfehler) kann den Dienst am Start hindern
(OPEN_QUESTIONS #56): dann neue Karte.

## 6. Späteres Update (OTA)
Das DEV-Testpaket `…0.3.2-dev.raucb` ist inhaltlich derselbe Stand mit höherer Version; es prüft den Update-Weg.

### Über die Weboberfläche
Einstellungen → Software-Update (`/settings/update`) → Datei hochladen → „Signatur geprüft“ → Installieren → Neu starten. Danach muss 0.3.2-dev laufen und als erfolgreich
gemeldet sein.

### Durch Claude, ausgelöst von Olli
`scripts/ota_push.py` benutzt dieselbe angemeldete Weboberfläche per HTTPS. Auf dem Gerät gibt es dafür keinen zusätzlichen Zugang.
Voraussetzungen: Der Rechner mit Claude erreicht das Gerät im Netz, und Olli hat einmalig bereitgelegt:

```sh
# 1. CA des Geräts holen und den Fingerprint mit hifi-status.txt vergleichen (beide müssen gleich sein)
curl -o ~/.config/hifi-bridge/device-ca.crt http://hifi-bridge.local/ca.crt
openssl x509 -in ~/.config/hifi-bridge/device-ca.crt -noout -fingerprint -sha256
# 2. Passwortdatei selbst anlegen (nicht in den Chat schreiben, nicht ins Projekt legen)
( umask 077; read -rs P && printf '%s\n' "$P" > ~/.config/hifi-bridge/owner-password )
```

```sh
O="python3 scripts/ota_push.py --url https://hifi-bridge.local --ca $HOME/.config/hifi-bridge/device-ca.crt \
   --password-file $HOME/.config/hifi-bridge/owner-password"
$O status
$O push <bundle.raucb> --sha256 <aus ARTIFACTS.md>     # nur hochladen und prüfen
$O install --expect-version 0.3.2-dev                   # in den anderen Slot schreiben
$O restart --expect-version 0.3.2-dev                   # neu starten und die Gesundheitsprüfung abwarten
```
Heißt das Gerät anders, überall diesen Namen verwenden. Löst `hifi-bridge.local` auf dem Rechner nicht auf: `--url https://<IP> --server-name hifi-bridge.local`.
Exit 0 = bestätigt, 3 = automatisch zurückgerollt, 1 = abgelehnt oder unklar (Fehlercode; Einzelheiten auf der Update-Seite).

**Claude darf** nach Ollis ausdrücklichem Auftrag: Status lesen, hochladen, installieren, neu starten. Jeder Schritt ist ein eigener Befehl.
**Nur Olli (lokal):** Karte schreiben und tauschen, Ersteinrichtung, Passwort, Vertrauen bestätigen, Recovery-Dateien, Strom.

### Zustand und Rückfall
* Vor der Installation sichert das Gerät seine Einstellungen.
* Der erste Start der neuen Version muss Weboberfläche, Datenpartition, RAUC **und Bluetooth** bestehen; sonst wird der Slot als schlecht
  markiert und der alte gestartet. Startet die neue Version gar nicht, fällt U-Boot nach drei Versuchen zurück.
* „Vorige Version beim nächsten Start“ auf der Update-Seite wechselt manuell zurück.
* Während Installation und erstem Start **den Strom nicht trennen**. Das Verhalten bei Stromausfall ist ungeprüft.
* Grenze älterer Stände: Ein älterer Slot kennt neuere Aufträge nicht (z. B. eine noch offene Bluetooth-Löschung aus einem Werksreset).

### 0.3.3-dev (Korrektur „kein Ton“, optionale Kopplungsbestätigung)
Gleicher Weg wie oben mit `.lab/artifacts/fw-0.3.3-dev/ota/hifi-bridge-hifi-bridge-rpi3-0.3.3-dev.raucb` und `--expect-version 0.3.3-dev`; Ausgangsstand ist 0.3.2-dev (Slot B), Ziel ist Slot A.
Danach prüfen:
* [ ] Diagnose → Download: `audio_stack.state` ist `ok`, keine Meldung „Keine Tonausgabe möglich“.
* [ ] Telefon abspielen lassen: Ton auf dem Lyrion-Player **hörbar** (erst das beweist die Korrektur).
* [ ] Optional: Einstellungen → Bluetooth → „Bestätigung beim Koppeln“ einschalten, Kopplung öffnen, neues Telefon koppeln, Zahlen
  vergleichen und erlauben. Bereits gekoppelte Telefone verbinden sich ohne Rückfrage.

### 0.3.4-dev (nur MP3, Telefone deaktivierbar)
Am 2026-12-14 per OTA installiert (Slot B; 0.3.3-dev liegt als Rückfall in Slot A). Beim ersten Start stellt das Gerät WAV/FLAC auf MP3 320 kbit/s um; wer Titel im WAV-Stream hatte,
behält sie (MP3+ICY); eine vorhandene MP3/ICY-Einstellung bleibt. Unter Kopplung lässt sich jedes Telefon deaktivieren.

**Vor einem Zurückwechseln auf 0.3.3 oder älter: alle Telefone wieder aktivieren.** Die ältere Version kennt den Schalter nicht, BlueZ
behält die Sperre aber; das Telefon käme nicht mehr herein. (Notfalls in der alten Version entfernen, Gerät neu starten, neu koppeln.)
Die ältere Version bleibt bei MP3, bietet WAV aber wieder an.

### 0.3.5-dev (Pegel, Home Assistant, Telefone)
Am 2026-12-15 per OTA installiert (Slot A; 0.3.4-dev liegt als Rückfall in Slot B). Einstellungen und Kopplung bleiben; neue Optionen sind
aus oder neutral: Verstärkung 0 dB, Pegelmessung aus, „Gekoppelte Telefone“ und „Kopplungsnummer“ für MQTT aus. Das Gerät hat die neue
Version nach dem Neustart bestätigt. Ton, ein echtes Telefon, die Verstärkung und Home Assistant sind auf dem Gerät noch **nicht**
ausprobiert. Beschreibung: `docs/MQTT_HOME_ASSISTANT.md`, `docs/AUDIO_LEVEL.md`.

Zurück auf 0.3.4 ist möglich; die Einstellungen von 0.3.5 bleiben dabei erhalten (getestet mit dem 0.3.4-Code). Vor einem Wechsel auf
0.3.3 oder älter weiterhin alle Telefone aktivieren (siehe oben).

## 7. DEV-Vertrauen aufbewahren (wichtig)
Das Image akzeptiert **nur** Updates, die mit der DEV-CA dieses Entwicklungsrechners signiert sind:
`.lab/dev-update-ca/` (`ca.key`, `ca.pem`, `signing.key`, `signing.pem`; git-ignoriert, Schlüssel 0600).

* **Ohne `signing.key` gibt es kein OTA mehr** für die damit geflashten Geräte. Dann hilft nur neu flashen. Das Verzeichnis sicher und
  verschlüsselt sichern; nie in git, Chat oder Images kopieren.
* **Niemals `scripts/os_dev_ca.sh --rotate` ausführen** und `.lab` nicht mit `git clean -x` o. Ä. löschen.
* **Ablauf: CA und Signaturzertifikat gelten bis 18.11.2027.** Danach lehnen die Geräte jedes Paket ab. Vorher ein Update ausliefern,
  dessen Image einer neuen CA vertraut (signiert mit der alten), oder neu flashen. Diese Rotation ist noch nicht erprobt.
* Release-Schlüssel sind davon getrennt und existieren noch nicht.

## 8. Was noch offen ist (Hardware-Gates, `HARDWARE_GATE_CHECKLIST.md`)
* G2: erster Start, Ethernet/WLAN/Hotspot, Recovery-Dateien, Installation in den zweiten Slot, Neustart, automatischer Rückfall,
  Stromausfall, Bluetooth-Firmware und -Adapter auf dem Pi 3 B+.
* G3: Flash-Tool mit echter Karte.
* Audio (G1/G1-S) ist pausiert und wird mit diesem Ablauf nicht bewertet.
* In Docker nicht prüfbar war das Schreiben des Slots selbst (keine Loop-Geräte): Der Test endet beim Mounten des Pakets durch RAUC.
