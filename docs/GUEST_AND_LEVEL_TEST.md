# Guest phone and level: what the code does, and a real-device test (0.3.8-dev, installed on the Pi on 2026-12-16)

Status: the behaviour below is read from the code and covered by simulated tests (scripted BlueZ bus, fake Lyrion, real Mosquitto and Home
Assistant in Docker, headless Chromium). **Nothing in the "pending" list was tried with a real second phone or by ear.**

| Area | Verified on the real Pi / phone | Only simulated | Pending (real device) |
|---|---|---|---|
| Global playback permission from Home Assistant | yes, 2026-12-15 19:27-19:29: session released, Bluetooth stayed connected, new session within about 2 s | - | - |
| One phone (Pixel) connects, plays, reconnects after reboot | yes (20:59:55 reconnect by itself) | - | - |
| Compact pairing page on the Pi | page read from the Pi (0.3.8-dev, 2026-12-16) | rows, icons, 320-390 px, keyboard, axe (0.3.8-dev) | look and touch use on the real phone |
| Second phone, strict pairing, number comparison | - | yes | yes |
| Per-phone switch and forget | - | yes | yes |
| Per-phone Home Assistant switches, pairing number | - | yes (real Mosquitto + Home Assistant) | yes |
| Gain and meter (peak, RMS, clipped) | - | yes (unit, integration) | yes |
| Crackles / dropouts on 2026-12-15 | observed by the owner only | - | cause unknown (see below) |

## What the code does (reviewed 2026-12-15 and again 2026-12-16, no defect found in the guest or level paths)
**Gain and meter** (`bridge/btbridge/core/level.py`, setting `bridge_gain_db` -12..+12, default 0; `audio_meter`, default off)
* 0 dB returns the very bytes that came in, with or without the meter (test `test_zero_db_is_the_same_bytes_with_and_without_the_meter`).
* A boost rises at most 6 dB per second and is limited per 20 ms block to -1 dBFS; it never attenuates a source that is already louder.
  A cut is immediate and exact. Neither changes a Lyrion player's volume or a phone's volume.
* The meter reports, for the phone's incoming audio: peak, RMS (blocks quieter than about -60 dBFS are not counted), the number of samples
  at full scale ("clipped"), the peak after the gain, and how many blocks the limiter held back. Window: the last 10 s plus the session.
  It measures the PCM the bridge receives from Bluetooth, **before** the MP3 encoder, the network, the player and the amplifier.
* Limits: "clipped" counts samples exactly at full scale only; it cannot see clipping in the phone's own codec or distortion later in the
  chain. The page shows the numbers as of the page load (reload to refresh). dBFS is not loudness (LUFS) and not sound pressure.

**Guest phones**
* A phone pairs only while the pairing window is open. In "confirm" mode the number on the phone must match the page and the owner presses
  "Numbers match"; a request that cannot show a number is refused. A paired phone reconnects without a window.
* "Switch off" blocks the bond in BlueZ and releases only the bridge's own stream; the bond stays. "Switch on" lifts the block but never
  connects anything: the phone connects itself. "Forget" removes the bond; the phone must pair again.
* Only one phone plays; a second one is refused and never interrupts the first.
* Home Assistant (opt-in, off by default): phone switches only with the "devices" permission; the pairing number is published only with the
  separate "show the pairing number" opt-in.

## Safe volume comparison (owner, evening; the bridge is never asked to play anything for you)
Do not change the bridge's gain or any phone setting for this unless you decide to, and one step at a time.
1. Amplifier/player volume low. Pick one familiar track and play it from the phone yourself, as usual.
2. Settings -> Playback: switch "Measure the phone's level" on (this is the only change; gain stays 0 dB). Play the track for 30 s,
   reload the Playback page, write down peak, RMS, clipped, "peak after gain".
3. Compare with the Lyrion's own playback of the same track at the same player volume by ear (the meter cannot see Lyrion).
   A phone that peaks around -20 dBFS or lower is simply quiet at the source: raise the phone's media volume first (it is the cleanest place).
4. Only if it is still too quiet: gain +3 dB, play the same 30 s, reload, check "clipped" stays 0 and "limited blocks" stays small.
   Never above what sounds clean. Back to 0 dB at the end; switch the meter off again if you do not want it.
5. Different phones differ at the source (their media volume and codec); compare them with the same track, the same phone volume position.

## Real-device test for the owner (about 25 minutes; I do not run, pair or forget anything)
Prepare: note the time of every event (seconds) and the room. After anything odd, tell me the time: a diagnostics download shortly afterwards
keeps the bridge's own timeline (`docs/BT_LINK_DIAGNOSTICS.md`).

A. **Second phone and number comparison** (needs Settings -> Bluetooth -> "Confirm pairing")
1. Pairing page -> "Allow pairing". On phone B pick the bridge's name. The phone shows a number, the page shows a number card.
2. They must be identical. Press "Numbers match" only then; first try "Do not match" on one attempt and check the phone is not paired.
3. B appears as one compact row. Use the pencil icon to name it ("Guest"); the address is inside that panel only.

B. **One source at a time / safe switching**
4. Phone A plays. Connect B (it may connect but must not take over): A keeps playing, B stays refused or silent.
5. Switch A off with its switch (a question appears; confirm). A disconnects, the pairing stays. Now B may play from its own player.
6. Switch A on again: it does not connect by itself; connect it from the phone. Do not forget A.

C. **Forget** (use a spare phone only): trash icon -> question -> "Cancel" first (nothing happens), then once more -> confirm; the phone must pair again.

D. **Per-phone Home Assistant** (needs the opt-in "Show paired phones, with switches")
7. In Home Assistant there is a switch "<name> enabled" and "<name> connected" per phone. Switch B off there: the row on the page shows
   "Switched off" within a few seconds; switch it on: it shows ready again. Leave the pairing-number option off unless you want to test it;
   if you do, exclude `sensor.*_pairing_code` from the recorder first (`docs/MQTT_HOME_ASSISTANT.md`).

E. **Gain and RMS, safe volume** (see "Safe volume comparison" above): the meter is off by default; gain stays 0 dB until step 4 there.

## Dropouts and crackles: known gaps (deferred, nothing implemented)
The bridge cannot see: PipeWire underruns/xruns at the Bluetooth input, Bluetooth radio loss (retransmits, RSSI, link quality, codec/bitrate),
the Lyrion players' buffers or resyncs, Ethernet error counters, or fine-grained delivery timing (only a cumulative byte count). A test that
isolates one variable at a time: phone one metre from the bridge for 15 minutes (same track), then two rooms away; one Lyrion player only; the
same track through Lyrion without Bluetooth. Write down the time of each dropout.

