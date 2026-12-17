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

## Older firmware (0.3.8-dev and before)

`GET info` answers 404. The app then signs in like a browser (`POST /login`,
`GET /api/status`, `POST /logout`) and is **read-only**. Only in this mode it
reads the CSRF token from a page, to sign out.

## Also used

`GET /ca.crt` (public): the CA certificate to pin.
