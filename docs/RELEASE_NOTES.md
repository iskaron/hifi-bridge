# Release notes (development versions; there are no releases; the draft for the first beta is RELEASE_NOTES_1.0.0-beta.1.md)

## 0.3.11-dev (not built, not installed; app 0.3.3)
Version marker for the companion sign-in safety follow-up (DECISIONS 163). The bridge's behaviour is unchanged; the app (0.3.3) no longer keeps a WebUI owner session, revokes old tokens only after the old endpoint's identity is confirmed, treats a bridge-shaped 401 as unproven, and the widgets release a Bluetooth profile proxy exactly once. `api_tokens.json` is kept on persistent storage.

## 0.3.10-dev (on the owner's Pi 3 B+ since 2026-12-17, slot B by OTA; slot A keeps 0.3.9-dev as the rollback target)
The device reported 0.3.10-dev, a passed health check, unchanged settings and a passed on-device API check; Spectrum and Classic were rendered from the files it served. Phone reconnect and audio playback were not tried on this version by the build agent.
New mark (five equalizer bars over a bridge arch) and the default theme Spectrum. Classic (the former cream and brass look) and imported JSON themes can be chosen per browser under Settings, Appearance; the bridge's light/dark setting stays the default. Every browser starts with Spectrum after the update. No change to audio, pairing, the API or stored settings (DECISIONS 162).

## 0.3.9-dev (on the owner's Pi 3 B+ since 2026-12-17, slot A by OTA; slot B keeps 0.3.8-dev as the rollback target)
Installed while idle with no phone connected. The device reported 0.3.9-dev, a passed health check, unchanged settings, MQTT and bond; token creation, scopes and revocation were checked on the device with temporary tokens. Playback, the app and the widgets are not yet tried against it.
New `/api/v1` for the companion app with scoped, revocable app tokens, and a list of those tokens with revocation under Settings, Security (DECISIONS 160). No change to audio, pairing behaviour or existing pages otherwise. 

## 0.3.8-dev (on the owner's Pi 3 B+ since 2026-12-16, slot B by OTA; slot A keeps 0.3.7-dev as the rollback target)
Installed by OTA with a reboot while the bridge was idle and no phone was connected. The device reported 0.3.8-dev, a passed health check, unchanged settings, secrets, MQTT and bond; the compact rows were read from the real device (one row, switch, two icon buttons, address not in the headline, CSRF on all three forms, no external resources). Slot B (0.3.6-dev) was overwritten by this install. Real phone/screen use of the new rows is still untried.
* Changed (WebUI only): paired phones are genuinely compact rows: state colour, name and state text, an inline **permission switch**
  (`role="switch"`, same `/devices/enabled` form and the same confirmation when switching off), and two small icon buttons: **rename**
  (opens an inline name field; address inside; Escape closes) and **forget** (always asks first). Without script the rename field is simply
  shown. The header is smaller on phones: one navigation row, not sticky, tighter paddings below 380 px.
* Unchanged: audio, gain and level stage, Bluetooth, MQTT, device policy, pairing window, number comparison, CSRF, login, OS units.
* Tested with a headless Chromium at 320, 360 and 390 px (keyboard flow, axe, no horizontal overflow, touch targets >= 38 px) and in German; real
  phones and screens are untried.
* Deferred, not part of this version: the audible crackles/dropouts seen on 2026-12-15 (see "Field observations" below). No audio
  instrumentation was added and the audio engine is untouched.

## Field observations, 2026-12-15 evening (owner's Pi 3 B+, 0.3.7-dev, Pixel as the only phone, Lyrion sync group Arbeitszimmer + Wohnzimmer)
Verified (bridge's own log and counters, read through the verified HTTPS access):
* **Global playback permission from Home Assistant works with a real phone.** The permission was switched off and on at 19:27:38-19:27:52
  and 19:29:19-19:29:21: each time the bridge released the session (`session_release ...:audio_disabled`), the Bluetooth connection stayed up
  (single connect at 19:04:33 until the reboot), and a new session started within about 2 s after "on". Which Home Assistant entity sent the command
  is the owner's statement, not seen in the bridge log.
* Bluetooth stayed connected for hours; the stream ran at 320 kbit/s on average (counter deltas 39 970-40 068 B/s over minutes-to-hours); no
  encoder, ring or token error; no link end, kernel disconnect or fault was recorded; the diagnostics collector worked.
Observed by the owner, **not explained**: short audible crackles (about 5 s at 20:04, again about 20:06), dropouts at about 20:24, and
"severe dropouts" after moving the bridge to the living room and a reboot at 20:59. In every case the bridge recorded no event at that time. The bridge
has no counter for PipeWire underruns, Bluetooth radio loss or the players' buffers, so **absent events do not mean clean audio**. The owner
suspects radio distance through two walls (bridge in the office, phone in the living room), later a long stable listening was reported;
neither is proven. Open: a controlled near-field test and the instrumentation gaps listed in `docs/GUEST_AND_LEVEL_TEST.md`.

## 0.3.7-dev (on the owner's Pi 3 B+ since 2026-12-15, slot A by OTA; slot B keeps 0.3.6-dev)
Installed by OTA with a reboot; the device reported 0.3.7-dev, a passed health check, unchanged settings, MQTT and bond, and the compact page was read from the real device. Real phone and screen use is described under "Field observations".
* Changed: the pairing page is one compact card per bonded phone: name, connection state and the on/off switch in the headline;
  **Rename** and **Forget this phone** are two separate disclosures (native `<details>`, keyboard and screen-reader friendly, no script
  needed). The Bluetooth address is a detail inside "Rename", no longer the headline. Forgetting keeps its confirmation question and now
  also needs the disclosure to be opened first. Pairing window, number comparison, CSRF, login, device policy: unchanged.
* Reviewed, no change needed: bridge gain, peak/RMS/clipping meter, guest switch, reconnect and strict pairing (see `docs/GUEST_AND_LEVEL_TEST.md`).
* Tested in Docker with simulated Bluetooth and a headless browser only; real phones, screens and ears are untried.

## 0.3.6-dev (built and signed, NOT installed; Bluetooth link diagnostics only)
* New: why and by whom a Bluetooth link ended (`bt_link` in the diagnostics download): the kernel's disconnect reason from the BlueZ management
  interface, bounded journal excerpts, and the bridge's own timeline (connection, A2DP transport, AVRCP, bridge-requested disconnects) with
  monotonic and wall-clock times. A separate minimal service (`hifi-btevents`) holds the only extra privilege. See `docs/BT_LINK_DIAGNOSTICS.md`.
* No change to audio, gain, device policy, MQTT or pairing. Tested only with hand-built frames and a scripted BlueZ bus; the real kernel path
  and `journalctl` under the unit's sandbox are hardware-pending.

## 0.3.5-dev (on the owner's Pi 3 B+ since 2026-12-15; phone, audio, gain and Home Assistant not yet tried there)
Installed by OTA into slot A (slot B keeps 0.3.4-dev). The device reported the new version, a passed health check, unchanged settings and
bond, and the new options at their defaults (gain 0 dB, meter off, both MQTT opt-ins off). Everything below was tested only in Docker with
simulated Bluetooth, a real Mosquitto and a real Home Assistant; nothing of it has been tried with a real phone. Not a public beta.
* Home Assistant: paired phones with on/off switches, and optionally the pairing number (both off by default). See
  `docs/MQTT_HOME_ASSISTANT.md`.
* Fixed: a stored (retained) MQTT command was executed again after every reconnect.
* Level meter and a manual bridge gain (-12 to +12 dB, default 0 = unchanged); diagnostics show where level can be lost
  (`docs/AUDIO_LEVEL.md`). The cause of quiet playback is still unknown.

## 0.3.4-dev (on the owner's Pi 3 B+ since 2026-12-14; playback and the phone switch not yet tried there)
* Appliance: MP3 320 kbit/s is the only stream format. WAV/FLAC settings move to MP3 on update; titles (ICY) stay as configured, new
  setups start with them on. A missing encoder is shown as a fault.
* Pairing page: switch a paired phone off and on again without forgetting it. Removing or factory reset lifts the block first.
* Fixed: the phone name field on the pairing page was invisible.
* **Rollback:** switch all phones on before going back to 0.3.3 or older (BlueZ keeps a block those versions cannot lift).

## 0.3.3-dev (on the owner's Pi 3 B+ since 2026-12-14)
* Fixed: no audio at all (service user not in the `pipewire` group). Optional numeric-comparison pairing (not tested on hardware).
* Seen on hardware: MP3 320 audible on a Squeezelite-ESP32 sync group; MP3+ICY title on a Nest Hub (owner); WAV does not play there.
* Not tested: rollback, power cut, WLAN/hotspot, strict pairing, other player types, soak.
