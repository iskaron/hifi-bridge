# Playback backend boundary (phase one of a UPnP/DLNA option)

The bridge core (`bridge/btbridge/core/controller.py`) decides *when* to take over, hold and release a target. *How* a target is told
to play lives behind `core/backend.py`. Lyrion is the only production backend (`lms/client.py`, unchanged behaviour); an optional
UPnP/DLNA renderer backend is implemented on top of this boundary (docs/DLNA_BACKEND.md): opt-in, one renderer, no fan-out, no own sync.

## Rules
* **One active backend per bridge, one target.** The target is an opaque string the backend understands; it may be a group the
  backend manages (for Lyrion: a sync group addressed through one member). The core never creates, syncs or fans out audio to members.
* **Verbs** (`PlaybackBackend`): `observe`, `play(target, url)`, `release(target, url)` and, only if announced, `power_on`,
  `volume_delta`. `release` is URL-addressed and must be a no-op when anything else is current; there is no generic stop/pause/clear.
  A backend that cannot honour that must do nothing rather than stop a foreign source.
* **Errors:** `BackendUnreachable` for "cannot be asked" (`LmsUnreachable` is the same class). The core treats it as an outage:
  deferred release, `lyrion_unreachable`, restart of a session after the backend returns. Status/MQTT/API names are unchanged.
* **Capabilities** (`Capabilities`, default = Lyrion): `power`, `volume`. Without them the core never calls `power_on`/`volume_delta`
  and only tracks the phone's volume reference.
* **Observation:** `mode`, `player_connected`/`player_known` (the target), optional `volume`, `power`, diagnostics. A backend that
  cannot report the current URI sets `url_known=False`; then, while we hold a session and the target plays or pauses, it is assumed
  to be ours for *tracking* (a foreign replacement is undetectable), and a stopped target is never ours: a normal stop is treated
  as the user's choice and not resurrected. A playing target with unknown URI is always "busy" when the bridge decides to start
  or replace playback (phone takeover), even if a diagnostic/session exists: inferred ownership is never clearance to replace
  it, so with `override_lms` off it is never interrupted.
  **Reconnect recovery is separate:** after an outage (`saw_outage`) the existing rules may restart a stopped target for a
  still-wanted phone (`restart_after_outage`), because the bridge cannot know what happened during the outage (a restarted server
  and a user's stop look the same). This is unchanged Lyrion behaviour and applies to a backend without a reported URI too; it is
  not a policy extension.
* **Target discovery** (`TargetDiscovery.targets()`) and Lyrion extras (`group_status` for the stream trace, `server_version`) are
  optional and stay outside the core's control path.

## Decisions
* Existing names are kept (`Controller.lms` as an alias of `backend`, `Observation.player_*`, status keys, settings, MQTT, events):
  no config migration, no public API change.
* Ownership guarantees are the controller's, not the backend's: stale/late responses are revalidated and only the item just started
  is removed; a lost session never sends another command.
* Not decided yet (needs a DLNA design): how a renderer reports "current URI" reliably, group semantics beyond one opaque target,
  and per-backend settings pages.

Tests: `tests/unit/test_backend_contract.py` runs the same ownership scenarios against the Lyrion double and an independent
renderer-style fake (no power, no volume, optionally no URI). They are simulated; real Lyrion behaviour stays in `tests/integration`.
