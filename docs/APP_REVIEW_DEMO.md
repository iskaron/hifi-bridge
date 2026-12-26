# App Review guide: demo mode ("Try without a bridge")

Hi-Fi Bridge is the companion app of a Bluetooth audio appliance (a Raspberry Pi). A reviewer normally has no such device, so the app
contains a complete **offline demo mode** that runs the real screens against a simulated bridge. No account, no hardware and no network
are needed.

## Steps

1. Install and open the app. The start screen says "No bridge yet" / "Noch keine Bridge".
2. Tap **Try without a bridge** ("Ohne Bridge ausprobieren"). Users who already have a bridge find the same entry in the top-right menu.
3. A banner at the top of every screen says "Demo mode: simulated bridge, nothing real is connected, sent or saved."
4. Explore (two simulated bridges, "Demo bridge - living room" and "Demo bridge - study", switchable in the title):
   - **Overview:** status "Playing", the simulated phone and track. Block playback and allow it again; the status follows.
   - **Devices:** rename, switch off or remove a phone. Open pairing: a simulated guest phone asks to pair; allow or refuse it.
   - **Bridge:** playback target. Switch between the simulated Lyrion players/group and the simulated UPnP/DLNA receiver.
   - **Settings and system:** playback, Bluetooth, network, update, backup and security pages work on simulated values.
   - **Management:** unlocks without typing anything. If a password field appears, any text works and is discarded, never sent or stored.
5. Tap **Exit demo** ("Demo beenden") in the banner at any time. The app returns to the state it had before, unchanged. Closing and reopening
   the app also always starts in normal mode.

Language follows the phone (German or English) and can be changed under *App settings*.

## What the demo is, and its limits

- Everything is **simulated and in memory**. The demo reads or writes no keychain/keystore entry, file, home-screen widget or other
  persistent data, performs no network access and no device discovery (the simulated bridges use the unresolvable host `demo.invalid`), and
  needs no permission. Real bridges and real settings are not read, shown or changed while it runs.
- Effects are invented: a "connected phone", "now playing", target changes, pairing, firmware or backup actions only change the
  simulated state, which is dropped on exit.
- The demo cannot add a real bridge, test real Bluetooth, play real audio or install real updates. Those need the appliance; the
  app is otherwise the same code that talks to it.
- No credentials are requested or accepted for the demo. A real bridge password is never needed for review.

## Build identification

`app/pubspec.yaml` `version: 0.4.1+14` is the single source: marketing version 0.4.1, iOS build 14 (the iOS workflow compares
`CFBundleShortVersionString+CFBundleVersion` with it). The change is app-only; there is no Android release in this change.
