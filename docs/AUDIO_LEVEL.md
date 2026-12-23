# Playback level: what changes it, and how to find out

Observation (2026-12-14, hardware): MP3 from the bridge was much quieter than internet radio on the same players at the same Lyrion
volume. **The cause is not known.** Nothing below was measured on the device.

## The path (read from the code and the image's PipeWire 1.2.8 / WirePlumber 0.5.10 sources)
| Stage | Can it lower the level? |
|---|---|
| Phone, **without** AVRCP absolute volume | Yes: the phone scales its own audio with its media volume. |
| Phone, **with** absolute volume | No: it sends full scale; PipeWire keeps its software volume at 1.0 and only reports the number. |
| PipeWire capture node | Possible: whatever volume WirePlumber restored for it is applied. (`0.064` in the source is only the placeholder before the session manager sets it.) |
| Bridge | No, unless a gain is set (default 0 dB, bit-exact). |
| `lame` 320 kbit/s | No: no scaling option is used. |
| Lyrion / player | The player volume. The bridge never sets it, except: **phone volume changes are mirrored to Lyrion** as bounded relative steps (never above 85). |
| The material itself | Likely part of the gap: radio stations usually broadcast heavily compressed, loud audio; phone apps often normalise lower. |

## What to look at (0.3.5-dev and later)
1. Settings → Playback → **Measure the phone's level**, play, reload the page: peak and average (RMS) in dBFS of what arrives.
2. Diagnostics → Download: `audio_levels` has `avrcp_volume` (0-127; empty without absolute volume), the node's `volume` /
   `channelVolumes` / `softVolumes` (1.0 = unchanged) and the meter.
3. Read it like this:
   * node volumes below 1.0 → PipeWire attenuates (a defect to fix);
   * peak far below −1 dBFS with the phone at full media volume → the phone or app sends it quietly;
   * peaks near 0 dBFS but RMS around −18 dBFS or lower → the material is just less compressed than radio.

## The gain
Settings → Playback → **Bridge gain**, −12 … +12 dB, default 0. It changes only what the bridge sends. A boost rises at 6 dB/s and is
limited per 20 ms so that it adds no clipping (peaks at most −1 dBFS); it never turns a loud source down. So on material that already
reaches full scale a boost does **nothing**, and it cannot make compressed radio and dynamic music equally loud. No loudness gain is
claimed until the owner has compared it by ear and meter. Before switching a player back to radio, check its volume.
