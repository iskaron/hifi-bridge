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
