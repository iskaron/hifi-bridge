# Optional UPnP/DLNA renderer backend

Opt-in alternative to Lyrion (docs/PLAYBACK_BACKEND.md describes the boundary). **Default is Lyrion and is unchanged**; with the
default nothing of this runs: no search, no socket, no request to any renderer.

## What it is
* **One active backend, one target.** `playback_backend` = `lyrion` (default) | `dlna`; for DLNA the target is **one renderer**,
  stored as its UDN (`dlna_renderer_id`, stable across IP changes) plus its display name (`dlna_renderer_label`) and the description
  URL where it was last seen (`dlna_location`). Lyrion settings stay stored but inactive while DLNA is active (and the other way round).
* **Multiroom / sync are the renderer's own business.** The bridge sends one MP3 URL to one renderer. It never fans out, groups or syncs.
* **Standard only:** UPnP device description + AVTransport SOAP (`GetTransportInfo`, `GetMediaInfo`/`GetPositionInfo`,
  `SetAVTransportURI`, `Play`, `Stop`). No vendor extensions, no standalone Sonos API, no transcoding, no power or volume control
  (capabilities `power=False, volume=False`, reported truthfully in `status["playback"]`).
* **Stream:** while DLNA is active the bridge's stream is the live **MP3 (320 kbit/s CBR, `lame`)**. The stored `stream_format` is kept and
  returns when switching back. A missing encoder is shown (`stream_encoder_unavailable`) and nothing is sent.
  The stream URL is the normal token-protected bridge URL; its host is the local address on the route toward the renderer.
* **Setup (0.3.16-dev):** Settings -> *Playback target* (`/settings/target`, `webui/views_target.py`) is the ONE place for both systems:
  what plays now (system + target), one equal card each for Lyrion and UPnP/DLNA (active/not active, saved target) and an explicit
  **Use Lyrion** / **Use UPnP/DLNA** button (`POST /settings/target/activate`, only for the inactive system and only when its target is
  complete). The detail views keep their URLs: `/settings/dlna` -> **Search now** (the only thing that ever sends SSDP) -> choose ->
  **Save target**; `/settings/lyrion` -> server and player/group -> **Save target**. Viewing, searching, choosing and saving never switch
  the system (a saved target applies at once only to the system that is already active); the page says "Nothing switched". Older
  POST URLs stay: `/settings/dlna/select` now only saves, `/settings/dlna/lyrion` still activates Lyrion. Lyrion choices carry their kind
  (`group:<id>` / `player:<id>`) because a group is addressed through its first player; a bare id is still accepted. The setup wizard
  offers both systems as equals (section "Setup wizard" below; DECISIONS #167). Selection is by id from the last search result held by the bridge; a browser can never supply a URL. A renderer
  is always shown by its name, never by its UUID or address.
* **API:** `GET /api/v1/status` gains an additive `playback` object (`backend`, `target`, `target_label`, `capabilities`, `stream_format`);
  existing fields keep their names and types. While DLNA is active the `lyrion` object stays present with `server`, `target` and `target_label`
  all `null` in `GET /api/v1/status` (it is not itself null). A stored, inactive Lyrion label is not reported and returns unchanged when switching back, and
  `playback` is the single source for the active backend and its one target. There is no API call to switch the backend: it is changed only
  in the WebUI (*Settings -> Playback target*). The companion app (0.3.4) reads `playback` and shows "Playback system" and "Plays on";
  without `playback` (older firmware) it shows Lyrion as before. MQTT/HA state names are unchanged
  (`lyrion_reachability` keeps its historic name and describes the renderer when DLNA is active).

## Ownership rules (the controller's, unchanged; what the backend contributes)
* `observe`: transport state -> `play`/`pause`/`stop`; URI from `GetMediaInfo.CurrentURI` (fallback `GetPositionInfo.TrackURI`).
  Playing/paused with no usable URI, or an unknown transport state -> `url_known=False` = **busy with unknown owner**.
* **A stopped renderer reports no current item** (UPnP keeps the last URI after a stop; reporting it would make a user's stop look like
  "our stream died" and resurrect it). Consequence: a stop at the renderer ends our session and is not restarted; a renderer that goes
  STOPPED on its own (stream dropped) is not restarted either until the phone starts a new playback. A renderer may report STOPPED
  for a few seconds while buffering: no ownership verdict is made for `DLNA_SETTLE_S` = 6 s after our `Play`.
* `release(target, url)` sends **`Stop` only if the renderer reports exactly our URL as current and is playing/paused**. Another URI,
  an unreported URI, idle, or a different target: no command. There is no blind stop.
* **Override off:** a renderer that plays anything (known foreign URI *or* unknown URI) is never interrupted; the same after an outage
  (own ambiguous restart): the bridge sends no write at all and reports `override_disabled`.
* **Deferred release:** a release attempted during an outage is remembered (bounded, per controller) and executed after the renderer is
  back **only if it then still reports exactly that URL**; a foreign source is left alone and the entry is dropped.
* **Reconnect:** after an outage on the same address the existing `restart_after_outage` rule starts a fresh session for a still-wanted
  phone when the renderer is idle. If the renderer's address changed, it is unreachable (`renderer_unreachable`) until the owner searches
  again and picks it; the UDN check means a different device at the old address is never controlled.
* **Backend switch / renderer change:** our session is released at the old backend (exact URL) and the new backend takes over in one step under the controller lock (the format and settle time, which only affect new sessions, are set before it, so no new session can start on the old target in between). A third party's
  playback on the old renderer is not touched. If the old renderer is unreachable at that moment the
  release is lost (the controller defers releases per backend instance only); the item may stay loaded there - documented limitation.
* Crash recovery journal: the journal names target + URL; DLNA ignores a journal entry for another UDN.

## Untrusted input
* Device and control URLs: `http` only, IP literal in `10/8, 172.16/12, 192.168/16, 169.254/16, fc00::/7, fe80::/10` (no names, no
  user info, no public/multicast/loopback; loopback only via the test switch `netpolicy.ALLOW_LOOPBACK`), the control URL must be on the
  description's host; `URLBase` in the document is ignored. Validated again when stored (`dlna_location`).
* No redirects (a 3xx is an error), no environment proxies, timeout 3 s, bodies limited to 256 KiB (description) / 64 KiB (SOAP).
* XML containing `<!DOCTYPE`/`<!ENTITY` is refused before parsing (stdlib `xml.etree`, no new dependency; works on Python 3.11 and 3.14).
  Names/labels are stripped of control characters, length-limited and HTML-escaped in the UI.
* SSDP (explicit search only): one `M-SEARCH` (sent twice) to 239.255.255.250:1900, listen <= 5 s (default 2.5 s), <= 24 answers, <= 16
  description fetches, datagram <= 2 KiB, **an answer counts only if its LOCATION host equals the sender's address**; one search at a
  time, at least 5 s between searches. Read-only: the bridge never announces itself and never subscribes to events.
  The search leaves from the fixed local port **1902** (`SSDP_REPLY_PORT`): renderers answer by unicast from a port of their own (the
  Yamaha RX-V575 from 3911), which no conntrack entry matches, so the device firewall accepts UDP to 1902 from local IPv4 networks only
  (docs/NETWORK.md section 6). Up to 0.3.14-dev this rule was missing and the search on the device found nothing.
* The stream token appears in the URL given to the renderer (as with Lyrion); logs and diagnostics redact it.

## Limits / not done
* Renderers that rewrite the URI they report will look foreign (conservative: never stopped by us, session shows `ownership_lost`).
* No automatic re-discovery after an IP change; no event subscription (polling once per second, two SOAP calls).
* Latency/gapless behaviour, buffering and codec support are the renderer's; `audioBroadcast` DIDL class + `audio/mpeg` protocolInfo is
  used. If a renderer refuses it, try `object.item.audioItem.musicTrack` (one string in `dlna/backend.py:didl`).
* Interface choice for the multicast search is the OS default route (multi-homed hosts may need a different interface).
* No IPv6 multicast search (IPv6 device URLs are accepted if given).

## Tests (SIMULATED unless marked; no real renderer)
`tests/unit/dlna_sim.py` (loopback renderer that fetches the stream URL it is given), `test_dlna_backend.py` (URL scope, hostile XML,
SSDP with a mock socket, observe/play/release), `test_dlna_controller.py` (ownership: override off, unknown URI, stale releases,
reconnect, slow start), `test_dlna_service.py` (defaults/quiet, settings, persistence, switching, WebUI/API, real stream fetch),
`test_playback_target_ui.py` (status hero, live data, API v1 for both systems, the common page, save never switches, group/player).
BROWSER: `tests/browser/test_ui_target.py` with two SIMULATED loopback renderers (`btkit.sim_dlna`, appliance `--sim-dlna`): both
directions, live status without reload, DE/EN, light/dark, phone and desktop. App: `app/test/playback_backend_test.dart`.
Reply port and firewall: `test_dlna_backend.py` (fixed exclusive port, busy port and concurrent search are clean errors, any source
port), `test_netrender.py` (exactly one rule: port 1902, local IPv4 sources, behind the hotspot jump), `tests/os/test_ssdp_firewall_image.py`
(the image check). INTEGRATION (Docker, real nftables, real multicast between containers, fake renderer): `scripts/run_net.sh` part 3.

## Human test plan (real hardware; not done here)
1. Pick a spare renderer (not used by anyone) on a test VLAN/LAN; note its UDN. Keep Lyrion default; confirm no multicast from the
   bridge (`tcpdump -i <if> udp port 1900`) after boot and when opening the settings page.
2. Settings -> Playback target -> UPnP/DLNA -> *Search now*: one burst only; renderer listed with its real name. Choose it, *Save target*
   (nothing switches), then *Use UPnP/DLNA*. Status shows backend `dlna`, no power/volume.
3. Pair a phone, play music: audio within a few seconds; note delay; check the renderer fetches `/s/<token>/<sid>.mp3` (bridge stream stats).
4. Pause on phone (grace 30 s, `drop_restart`): renderer stops our item; resume gives a fresh URL. Repeat with `keepalive_silence`.
5. Start other music on the renderer from its own app while the phone plays: bridge must lose ownership and leave it alone. Repeat with
   *Override Lyrion* off: with the renderer playing first, phone play must not interrupt it (`override_disabled`).
6. Press stop in the renderer's app: not resurrected. Power-cycle the renderer / pull its network for 30 s while playing, then restore:
   bridge recovers (new session) or stays unreachable if its address changed (search again).
7. Disconnect the phone: only our item is stopped. Switch back to Lyrion while playing: renderer stops, Lyrion takes over.
8. Renderers that need the other DIDL class, gapless/ICY quirks and long-run (hours) behaviour: record result per model.

## Setup wizard
Step 4 "Playback system" (`/setup/playback`) offers Lyrion and UPnP/DLNA as equals and changes no setting. Step 5 is the target:
Lyrion goes through `/setup/lyrion` (server) and `/setup/target` (player or existing group); UPnP/DLNA uses `/setup/dlna`, where
**Search now** is again the only thing that sends SSDP, and choosing a device from the result saves it and activates UPnP/DLNA.
The wizard can be finished without any Lyrion server. After an interruption it returns to the page last shown; after a restart it
starts at the network step, and a saved renderer can be used with one explicit button (the search result is not kept). The password
rules are shown before the first password is typed.
