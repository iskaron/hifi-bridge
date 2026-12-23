# Bridge API used by the app: `/api/v1`

Implemented in `bridge/btbridge/webui/api_v1.py` and `apptokens.py` (firmware
0.3.9-dev, DECISIONS #160), tested in `tests/unit/test_api_v1.py`. JSON over
HTTPS. No HTML is read.

## Authentication

* `X-Bridge-Token: hbt1.<id>.<secret>`. `Authorization` is left to a reverse proxy.
* Session cookies are ignored, so a web page in a browser cannot use this API.
* POST bodies must be `application/json`, at most 8 KiB. A foreign `Origin` is refused.
* Scopes: `status` (read), `control` (playback permission), `manage` (pairing and
  phones). The app asks for all three, its widgets for `status` and `control`.
* At most 30 tokens. The bridge stores a hash only (`api_tokens.json`, 0600, not
  part of backups). No expiry. Revoked by: the token itself, the owner under
  Settings, Security (one or all), a password change, a new setup code, a
  password restore and a factory reset. A token is also bound to the
  password it was made under: a change by software that does not know the token
  file ends it as well.

## Requests

| Request | Scope | Body | Answer |
|---|---|---|---|
| `GET info` | none (also HTTP) | | `{api: 1, bridge_id}` |
| `POST tokens` | owner password | `{password, label, scopes}` | 201 `{id, token, scopes, bridge_id}` |
| `POST tokens/revoke` | any token | `{}` | revokes the calling token |
| `GET status` | `status` | | see below |
| `GET system` | `status` | | version, uptime, CPU, temperature, memory, storage, audio stack, MQTT |
| `POST audio` | `control` | `{allowed: bool}` | status as the bridge reports it afterwards |
| `POST pairing` | `manage` | `{open: bool}` | status |
| `GET pairing/request` | `manage` | | `{request}` |
| `POST pairing/confirm` | `manage` | `{id, allow}` | `{ok}` |
| `GET devices` | `manage` | | `{available, devices: [{address, name, label, connected, enabled, pending, switchable}]}` |
| `POST devices/enabled` | `manage` | `{address, enabled}` | device list |
| `POST devices/label` | `manage` | `{address, label}` (40 printable characters) | device list |
| `POST devices/remove` | `manage` | `{address}` | device list |

### Playback target (prototype after 0.3.17-dev, not released; shared Flutter configuration)

Used by the "Playback target" screen of the app and of the opt-in web build (`docs/FLUTTER_MIGRATION.md`,
`bridge/btbridge/webui/api_target.py`). Viewing, loading the Lyrion list, searching and saving never switch the playback
system; only `playback/activate` does, and only with a saved target.

| Request | Scope | Body | Answer |
|---|---|---|---|
| `GET playback/targets` | `status` | | `{active, lyrion{host, port, saved{label}\|null, saved_state, ready}, dlna{saved{label}\|null, ready}}` - never asks a server |
| `POST playback/activate` | `manage` | `{backend: "lyrion"\|"dlna"}` | targets view; 409 `not_ready` without a saved target |
| `GET lyrion/targets` | `manage` | | `{targets: [{kind, id, name, model, connected, saved}], saved_state}`; 409 `no_server`, 503 `lms_unreachable` |
| `POST lyrion/server` | `manage` | `{host, port}` | targets view; 400 `bad_field` (`field`: host/port) |
| `POST lyrion/target` | `manage` | `{kind: "player"\|"group", id}` (must be in the server's list) | targets view; 404 `unknown_target`, 503 `lms_unreachable` |
| `POST dlna/search` | `manage` | `{}` | `{renderers: [{id, name, model, saved}]}` (no URLs); 409 `search_busy` `search_too_soon`, 503 `search_network` |
| `POST dlna/renderer` | `manage` | `{id}` (from the last search) | targets view; 404 `unknown_renderer`, 409 `bad_renderer` |

`saved_state` of the saved Lyrion target: `none`, `unconfirmed` (no list of this server loaded since the bridge started),
`match`, `changed` (the id is listed under another name), `ambiguous`, `missing`. Only `match` may be shown as a confirmed
name; anything else is shown as "saved name". `saved` in a list is true only for `match`.
Older firmware answers these routes with 404 `not_found` (0.3.9-dev to 0.3.17-dev) or an unnamed 404 (before): the screen
then says that the bridge software has to be updated.

The web build (`/app/`) does not use these routes or any app token: it calls the same functions as
`/api/target/<name>` (e.g. `/api/target/playback/targets`) with the bridge's WebUI session cookie, plus `GET /api/target/session`
-> `{csrf}`. Errors there: 401 `unauthenticated` (no session), 403 `csrf` (missing/wrong `X-CSRF-Token` on a POST), 403
`origin`, otherwise as above. `/api/v1` keeps ignoring cookies.

Also reachable under `/api/target/` (same handlers, same session/CSRF/Origin rules, nothing else of `/api/v1`): `status`,
`system`, `audio`, `pairing`, `pairing/request`, `pairing/confirm`, `devices`, `devices/enabled`,
`devices/label`, `devices/remove`. In addition, only there and never under `/api/v1`: `POST diagnostics/test` (the test tone, below). Together with the target functions they are everything the shared status, pairing, system,
diagnostics, settings and target pages call.

**Web session only, never an app token** (a token gets no settings, log or diagnostics-file right through these; they are not in
`/api/v1`; a product decision, see docs/FLUTTER_MIGRATION.md). The same people who can already do this in the classic UI, through the same
validation and store (all-or-nothing); 401 / 403 `csrf` / 403 `origin` as above:

| Request | Body | Answer |
|---|---|---|
| `GET settings/<section>` | | `{section, values{...}}`; `playback` adds `mp3_only`, `mp3_encoder`, `meter` (null: off; `{seconds, peak_dbfs, rms_dbfs, clipped_samples, output_peak_dbfs, applied_gain_db}`), `logging` adds `syslog{sent, queued, dropped, last_error}` |
| `POST settings/<section>` | any subset of the section's fields, with their JSON type | the section as above; 400 `bad_field` with `field` and `reason` (`invalid_int`, `too_small`, `too_large`, `invalid_choice`, ...), nothing saved; 409 `encoder_missing` (MP3 without encoder) |
| `GET diagnostics/details` | | `{logs: [{t, text}] (80), faults: [{t, kind, detail}] (20), server}` |
| `POST diagnostics/check` | `{}` | `{reachable, version, server}` - asks the SAVED Lyrion server only; 409 `not_configured`; the server's error text is not passed on |
| `GET diagnostics/bundle` | | the redacted diagnostics file of the classic page (`/api/diagnostics`) |
| `GET system/details` | | `{trend{cpu[], temperature[], memory[]} (30 s samples, null = none), network[{name, rx_mb, tx_mb, wifi_signal_dbm}], mqtt{enabled, connected, broker, last_error}}` |

Sections: `playback` (override_lms, pause_strategy, stream_format, icy_metadata, icy_mp3, bridge_gain_db, audio_meter; the appliance
has no stream_format / icy_metadata), `bluetooth` (device_name, pairing_seconds, pairing_mode), `logging` (syslog_enabled,
syslog_host, syslog_port, syslog_ca_pem - a public certificate), `appearance` (language, theme), and since round 3 `mqtt`
(connection fields and the remote-control switches; `mqtt_password` is accepted **write-only**: empty = unchanged, never returned,
the view only says `mqtt_password_set`) and `access` (local_hostname, mdns_enabled, mdns_backend, extra_hostnames, tls_mode,
trusted_proxies, https_only; the view adds `status{main_name, mdns_backend, https_port, cert_until, ca_sha256, error, tls_mode,
can_renew}`; switching `https_only` on needs an HTTPS session: 409 `https_only_needs_https`, the protection against locking oneself
out, as in the classic page). `settings/security`, `settings/network`, `settings/update`, `settings/backup` are not sections (404);
they have the functions below.

Round 3 functions (web session only, same server-side rules as the classic forms; secrets only travel TO the bridge):

| Request | Body | Answer |
|---|---|---|
| `POST settings/access/custom` | `{cert, key}` (PEM) | `{ok}`; 400 `cert_error` with `reason` (`pem_format`, `key_mismatch`, `expired`, `name_not_covered`, `invalid`); the key is never echoed or stored on failure |
| `POST settings/access/renew` | `{}` | `{ok}` (only in the local-CA mode) |
| `GET security/apps` | | `{apps: [{id, label, scopes, created, last_used}]}` - never a token |
| `POST security/apps/revoke` | `{id}` or `{id: "*"}` | `{apps}`; 404 `app_not_found` |
| `POST security/token` | `{}` | `{ok}` - rotates the stream address token (the value is not returned) |
| `POST security/password` | `{old, new, confirm}` | `{ok, new_csrf}` (a new session cookie is set; all other sessions and app tokens end); 400 `password_mismatch` / `bad_password` / `weak_password` with `reasons`; 429 `rate_limited` with `retry_after` |
| `GET network/status` | | state, trial (`{state: pending\|rolled_back, confirm_in_s, reason, addresses}`), scan results, addresses, `config` with `psk_set` booleans - **never a Wi-Fi or hotspot password** |
| `POST network/scan` | `{}` | `{ok}`; 503 `scan_failed` |
| `POST network/wifi` | `{ssid, password, hidden, country?}` | `{result: pending\|confirmed\|unchanged}`; an empty password keeps the stored one of the same network; 400 `invalid` with `problems` (`wifi.psk:invalid`, ...) |
| `POST network/forget`, `network/hotspot/remove` | `{}` | as above |
| `POST network/ip` | `{iface: ethernet\|wifi, ipv4{method, address, gateway, dns}, ipv6{...}}` | as above |
| `POST network/hotspot` | `{country, ssid, password}` | as above (empty password = keep) |
| `POST network/confirm`, `network/revert` | `{}` | `{result: kept\|undone\|too_late\|busy}` - the server-side trial (3 minutes, then rolled back) is untouched |
| `GET update/status` | | whitelisted view of `UpdateManager.info()` (no paths) |
| `POST update/check\|download\|cancel-download\|discard\|install\|reboot\|cancel\|rollback\|dismiss` | `{}` | `{ok}` (`check` adds `status`, `version`); 400/409 `update_error` with `reason` (`busy`, `no_update`, ...) and `detail`; 409 `unmanaged` |
| `POST backup/restore-snapshot` | `{}` | as above |
| `POST backup/export` | `{include_secrets, passphrase, confirm}` | `{filename, content}` - the same file as the classic download; with secrets only the encrypted document; 400 `passphrase_mismatch` / `backup_error` with `reason` |

Deliberately NOT available through these routes (they stay classic pages): the update bundle upload and the backup import (streamed
multipart bodies far above the JSON limit; an import may replace the password hash), the HTTPS trust page `/trust`, the setup wizard and
recovery.

### Shared status page (after 0.3.17-dev, not released)

No new route and no new right for app or widget tokens. The test tone is **not** an `/api/v1` route: `POST /api/v1/diagnostics/test`
does not exist (404/405 for a token of any scope combination, and without a token). The same function is offered to the web
build only, as `POST /api/target/diagnostics/test` (WebUI session, same Origin, `X-CSRF-Token`, JSON body `{}`): `{ok: true}`, or
409 `refused` with `reason` (`target_busy`, `bridge_session_active`, `lyrion_unreachable`, `not_configured`, `start_failed`) -
the classic "Play test sound". The Android app therefore shows "not available in this app" with a pointer to the classic web
interface (Diagnostics page) and sends nothing; the test tone stays a function of the web session.

Additive fields (older apps ignore them): `status.pairing_seconds` (the pairing window setting), `status.saved_name_unconfirmed`
(Lyrion only: the last loaded list shows the saved name no longer matches; never a request, `false` while no list was loaded),
`status.appearance{language: auto|de|en, theme: auto|light|dark}`, and in `system`: `load[]`, `memory_free_mb`,
`storage_free_mb`.

`status`: `bridge_id, name, version, headline, degraded[], setup_complete,
configured, audio_allowed, now_playing, connected_device{name},
pairing{open, remaining_s, mode, request_id, refusal},
lyrion{server, target, target_label}, states, uptime_s`.

Errors are `{"error": code}`: 400 `bad_body` `bad_json` `bad_field`, 401
`unauthorized`, 403 `https_required` `origin` `scope` `bad_password`, 404
`not_found` `unknown_device`, 405 `method`, 409 `setup_incomplete`
`too_many_tokens` `adapter_refused` `request_gone` `not_switchable`
`not_removed`, 415 `json_required`, 429 `rate_limited` (with `retry_after_s`; the
limiter is the WebUI login's).

## Management right (owner app 0.4.0)

`POST /api/v1/tokens/admin` `{"password", "label", "confirm": true}` -> `201 {"id", "token", "scopes": ["admin"], "bridge_id"}`; errors
`403 bad_password`, `429 rate_limited`, `409 too_many_tokens | setup_incomplete`, `400 confirm_required | bad_field`. The token holds the scope
`admin` only; `POST /api/v1/tokens` refuses it. It opens `/api/v1/admin/<name>` (the web build's `/api/target/<name>` functions except the
ones above: settings, security, network, update, backup, diagnostics, system details) plus `POST admin/update/upload` (octet-stream) and
`POST admin/backup/import` (JSON). It does not open `status`, `audio`, `pairing*`, `devices*`, `playback/*`, `lyrion/*`, `dlna/*`. Full
matrix: docs/APP_MANAGE_ACCESS.md. The app keeps this token in its own secret, never gives it to the widgets, and forgets it on a 401.

## Which 401 stops the app (a heuristic, not proof)

A 401 with status 401, **no** `WWW-Authenticate` header, `Content-Type:
application/json` and exactly `{"error": "unauthorized"}` is *treated as* the
bridge's refusal; every other 401 (a reverse proxy asking for Basic, Bearer or
Digest, or answering with its own page) is shown as a proxy problem and changes
nothing. A reverse proxy can send the very same bytes as the bridge, and the
protocol has no signature on error answers, so the shape is **not** authenticated
proof that the token is revoked. Under the existing trust model the pinned
certificate (or platform trust) is the boundary: whatever answers behind it is
taken as the bridge. Consequences, by design:

* The app, on that shape, stops using the access and asks to sign in again or
  out. It **deletes no token and revokes nothing**; sign-in replaces and revokes
  the old tokens (after the bridge identity check below), sign-out asks the same.
* The widgets show "sign in in the app", stop switching, and never delete
  anything either (they have no way to).
* A 401 answer to a revocation request is never reported as "revoked": sign-out
  says the revocation could not be confirmed and the owner revokes under
  Settings, Security.
* A firmware change to this answer must be matched in `transport.dart` and
  `BridgeClient.kt`.

## Revocation when trust or address changes

Accepting a new certificate, and moving a publicly trusted bridge to another
address, drop the sign-in. Before that the app revokes both tokens over the
**old** pin or address, but only after `GET info` there returned a non-empty
`bridge_id` that equals the one saved at sign-in. If the saved identity is
missing or empty, or `info` is not a 200 with an identical, non-empty string
identity, **nothing is sent** (no token; for a missing saved identity not even
the info request) and the tokens are only forgotten. Revocation is "confirmed"
only when every revoke request answered 200; any other answer, including a 401,
is "unconfirmed" and the owner is told to revoke under Settings, Security. A
sign-in over existing tokens revokes the old ones only when the saved identity
equals the one now answered. The `info` request carries only the proxy login (if
any), which the proxy needs to let it through. Nothing is ever sent to the new
certificate or address.

## Older firmware (0.3.8-dev and before)

Not supported. `GET info` answers 404 and the app says that the bridge software
has to be updated; the owner password is not sent. A WebUI session that an
earlier app build stored for such a bridge is deleted unused.

## Also used

`GET /ca.crt` (public): the CA certificate to pin.
