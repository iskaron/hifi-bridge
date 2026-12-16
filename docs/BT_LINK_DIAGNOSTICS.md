# Bluetooth link diagnostics (0.3.6-dev)

Purpose: when a phone's Bluetooth link ends, say **why** and **who ended it** as far as the system knows it, with both clocks, next to what
the bridge itself did. Observation only: it changes no audio, volume, gain, policy, MQTT or pairing behaviour, and it starts nothing.

## What is recorded and where it comes from
| Source | What | How it is limited |
|---|---|---|
| Kernel BlueZ management events (new, `hifi-btevents.service`) | Device Connected / **Disconnected + reason** / Connect Failed + HCI status / Authentication Failed | passive listener, nothing is ever sent on the socket; every other event (PIN, passkey, confirmation, link keys) is dropped unread; ring of 64 events |
| Journal excerpts (new, same service) | after a link end or failed connection: lines around the event from `bluetooth.service`, the kernel (Bluetooth lines only) and warnings of PipeWire/WirePlumber | three fixed `journalctl` commands; window −45 s…+8 s; ≤ 40 lines per source, ≤ 180 characters; lines mentioning keys, passkeys, PINs, tokens, passwords, confirmations or six-digit numbers are dropped; IPv4 addresses are masked; at most one excerpt per 10 s and 12 per hour; ring of 4 |
| The bridge's own timeline (new, in memory) | device `Connected`/`ServicesResolved`/`Paired`/`Blocked`, A2DP transport state/codec/volume, AVRCP player status, **whether** a track's title/artist/album arrived (booleans, never the text), pairing window changes, agent decisions (method and verdict only), every disconnect **the bridge itself asked for** (refusal of a second source, switching a phone off, service request), bluetoothd vanishing | ring of 300 entries; the volume slider is limited to one entry per second |

Nothing is polled. The collector writes `/run/hifi-btevents/state.json` (RAM, never the card) at most once per second and only after
something happened. No audio, no packets, no pairing numbers, no titles.

## How to read it
Download the diagnostics (Settings → Diagnostics → Download). The new section is `bt_link`:
* `link_ends[]`: each kernel link end with `reason_name` (the kernel's class), `initiator`, `meaning` and `evidence` (which bridge entries it was matched with).
* `kernel_events[]`, `journal_excerpts[]`, `bridge_timeline[]`, `collector` (`available`, `mgmt`: `ok` or why not).
* Times: `mono` is CLOCK_MONOTONIC seconds (the clock of the collector, the bridge and the journal's `short-monotonic` lines) and `wall` is Unix
  time; `clock.mono_now`/`wall_now` convert between them. `controller_events` use their own base: `controller_clock_now` is that clock now.

Reasons (the kernel's classification, **not the raw HCI code**; the raw code is only available for a failed connection attempt):
| `reason_name` | Meaning | `initiator` |
|---|---|---|
| `timeout` | nothing arrived from the other side until the supervision timeout: the link was lost (range, interference, the phone's radio off, a stalled controller) | nobody (link lost) |
| `remote_host` | the other device ended it | the remote device |
| `local_host` | ended by this host. If the bridge asked for it within 5 s before: the bridge. Otherwise: BlueZ, the kernel or another local program, **not** the bridge | see evidence |
| `auth_failure` | authentication failed | either side |
| `local_suspend` | this host suspended | this host |
| `unspecified` / `unknown(n)` | no reason | unknown |

"Unknown" is a valid answer: if the collector is not running, the permission is missing or the kernel gives no reason, the export says so
(`collector.available`, `collector.mgmt`, per-source `error`) and does not guess.

## Privilege design
* `hifi-btevents.service` is a separate unit: user `hifi-btevents` (uid 992, no login), group `hifi-btlog` (993), `CapabilityBoundingSet=CAP_NET_ADMIN`
  (the kernel sends management events to trusted sockets only, and that is what the capability grants), `RestrictAddressFamilies=AF_BLUETOOTH AF_UNIX`,
  `IPAddressDeny=any`, no new privileges, strict file system protection, 48 MB memory limit. Supplementary group `systemd-journal` for the three fixed commands.
* The bridge unit has **neither**: no `AF_BLUETOOTH`, no capability, no journal group. It joins only `hifi-btlog` to read the collector's small file.
* A management socket with `CAP_NET_ADMIN` *could* send commands; the code never sends (a unit test fails if any send call appears in the parser or collector).
  The image check (`btevents.*`) verifies the unit's capability set, sockets, user, groups and that only the collector reads the journal.
* Nothing depends on the collector: if it fails, audio, pairing and the bridge are unchanged.

## Privacy
The export is owner-authenticated. Bluetooth addresses (also inside journal lines) are replaced by the device's salted pseudonym, as in the rest of
the bundle; phone names and labels follow the bundle's existing rule. No titles, no pairing numbers, no credentials, no audio.

## Limits (honest)
* **Evidence label:** parsing and the correlation are UNIT-tested with hand-built frames and a scripted BlueZ bus. The unit's behaviour in a real kernel, the
  permission to open the management socket, `journalctl` under this unit's sandbox and the journal's content for these events are **hardware-pending**.
* The management interface gives the kernel's reason class, not the raw HCI disconnect reason (0x08/0x13/0x16). Distinguishing a phone that ends the link
  (0x13) from a timeout (0x08) is what the class does give.
* Default bluetoothd logs little (warnings and errors); the excerpt shows what it logged, not what it did not.
* A link that ends while the collector is stopped, or an event beyond the 64-event ring, is not recorded (`dropped_events` counts the latter).
* It does not explain *why* a phone or a radio acted; it narrows the question to link, phone, host stack or bridge.

## Test procedure with a phone (about 10 minutes)
Nothing here changes settings. Leave Gain 0 dB, MQTT as it is.
1. Settings → Diagnostics → Download once **before** (note the time and that `bt_link.collector.available` is `true` and `mgmt` is `ok`; if not,
   write down what it says: that already answers part of the question).
2. Connect the phone and play for as long as it takes to drop (your earlier drops came after 39–46 s). Note the clock time of every drop and
   whether the phone shows "disconnected" at the same moment.
3. Download the diagnostics again **within a few minutes** (the log keeps 300 lines and the rings are bounded).
4. Read `bt_link.link_ends`: `reason_name` and `initiator` per drop; compare `wall` with your notes. `journal_excerpts` holds the lines around it.
5. Optional second pass for separation: the same with MQTT switched off, or with a second phone. A different `reason_name` between the phones
   points at the phone; the same `timeout` for both points at the radio/controller.
Send the downloaded file or the `bt_link` section; it contains pseudonyms instead of addresses, no titles and no pairing numbers.
