# Release notes (development versions; there are no releases)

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
