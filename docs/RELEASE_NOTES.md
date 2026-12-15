# Release notes (development versions; there are no releases)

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
