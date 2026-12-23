# Screenshot gallery

Images used by the project README. **All are renders from simulated bridges with made-up data** (bridge "Kitchen"/"Wohnzimmer", phones
"Pixel 8" and "Anna", rooms "Living room"/"Wohnzimmer"/"Arbeitszimmer"; no real names, hosts, addresses, tokens or track history).
None of them was taken on a physical phone or a physical bridge.

| File | Shows | Source render (not part of git; `.evidence/` is local) | How it was made |
|---|---|---|---|
| `android-overview.en.png` / `.de.png` | Android app 0.4.1, Overview tab (light/EN, dark/DE) | `041-tabs-r1/screens/1-overview-phone-{en-light,de-dark-admin}.png` | headless Flutter widget render, mock bridge (`app/test/screenshots_test.dart`); a device-size render, **not** an Android device |
| `android-phones.en.png` / `.de.png` | Android app 0.4.1, Phones tab | `041-tabs-r1/screens/2-devices-phone-…` | same |
| `android-target.en.png` / `.de.png` | Android app 0.4.1, "Playback target" (Lyrion / UPnP/DLNA) | `041-tabs-r1/screens/6-target-phone-…` | same |
| `web-settings.de.png` | Web interface, settings list (German, phone width) | `041-verify-r1/browser/shots/m-10-settings-list.png` | Chromium (Docker) against the lab bridge, mobile viewport emulation; footer still reads 0.3.22-dev |
| `web-target.de.png` | Web interface, "Playback target" (German, phone width) | `041-verify-r1/browser/shots/m-20-target-overview.png` | same; the DLNA renderer name "RX-V575" is a simulated entry |

Files are byte copies of the source renders (no editing, no recompression).
