# Owner app 0.4.0: full bridge management and its separate right

Status: implemented on `develop` (uncommitted work of task `hifi-040-20261222-impl-r1`); verified in Docker with simulated hardware only.
Code: `bridge/btbridge/webui/api_manage.py`, `apptokens.py`, `api_admin.py`; app: `app/lib/src/target/manage_*.dart`, `gateway.dart`,
`controller.dart`, `status_page/manage_gate.dart`, `status_page/files*.dart`, `FileActions.kt`.

## What changed for the owner

The Android app now shows the same pages as the web interface (status, pairing, playback target, playback, Bluetooth, appearance,
MQTT / Home Assistant, secure access / TLS, logging, security, network, software update, backup, diagnostics, system) in the same
design and with the same actions, over the real API. Where the web uses a browser file form, the app uses the system's document picker.
What still opens the classic web interface: setting up trust on other devices (`/trust`, the CA download for browsers), and the way out
where a native page cannot work - a bridge whose software is too old for the app API, or an app without the management right (the
"Open classic interface" button of the error box, only for `upgrade` and `scope`; the diagnostics page shows its classic-page card only
while the app has no right, with the right the log, diagnostic file and Lyrion check work in the app). The web build keeps its classic
upload and import forms.

## The right: scope `admin`

* `status`, `control`, `manage` keep exactly their meaning (read; playback permission; pairing and paired phones, playback target).
  `manage` is **not** widened, and no existing token is ever changed.
* A new scope `admin` ("management") exists only as a token of its own that holds `admin` and nothing else.
* It is granted by `POST /api/v1/tokens/admin` with the **owner password** and `"confirm": true`, over HTTPS, with the bridge's
  password back-off (the same limiter as login and token creation), and only when the setup is finished. The app sends the password once
  over the pinned connection, to a bridge whose saved identity (`bridge_id`) it has just re-read, never stores it and clears the field.
* `POST /api/v1/tokens` refuses `admin` (`400 bad_field scopes`), also mixed with other scopes. No token can mint another one.
* At most 3 management tokens per bridge (`409 too_many_tokens`), counted within the 30-token limit. There is no expiry for
  unused ones (no new expiry policy); a lost or orphaned entry is revoked by the owner in the web interface under "Security".
* **Granting again on a phone that already holds the right replaces its own access, also at the limit.** The app sends its current
  management token as `replaces` (proof of possession, only after the bridge's identity was confirmed). If, and only if, it is a valid
  management token of this bridge (id and secret match), the bridge swaps it for the new one in one write (`replaced: true`); the count
  never rises. Anything else - unknown, revoked, wrong secret, a token of another scope - is ignored and frees nothing; no other
  phone's access is ever displaced. A bridge that does not know `replaces` (older software) ignores it; the app then revokes the old
  token itself after the new one exists, as before. The password is still required.
* **Entries are told apart**: the label is `Hi-Fi Bridge App <tag>`, the tag being 4 random characters made once per installation (no
  device model, no account, no name; the same tag for every bridge on that phone). The web list shows it next to the creation date and
  last use. Reinstalling the app makes a new tag; the old entry stays until the owner revokes it.
* Stored like every app token: only the SHA-256 of the secret, `api_tokens.json` mode 0600, not part of backups or update snapshots, bound
  to the owner password in force (password change/reset, restored password hash, factory reset end it).
* On the phone: separate Keystore-backed secret `adminToken:<bridge id>`. The widgets get `widgetToken` only (`widgetConfig` never reads
  the other secrets); the management token is never passed to Kotlin.
* Revocation: the owner in the web interface (Security → app access, which now lists "Full management (app)"), the app itself ("End
  management on this phone": the bridge revokes, the phone forgets; if the bridge does not confirm, the usual "revoke by hand" warning
  stays), a new sign-in (the old management token is revoked and dropped, never carried over), sign-out (all tokens), password change.
  A 401 for the management token (the bridge's own refusal; a proxy's 401 is sorted out earlier) makes the app, after re-checking
  the bridge's identity, ask the bridge to end it (a bridge that does not know it counts as ended; anything it does not confirm keeps
  the "revoke by hand" warning), forget it and ask again.

## When the outcome of the grant is unknown

The app tells apart what happened **before** and **after** the password request left the phone:

* Before (no connection, timeout while connecting, certificate or identity not matching): "the password was not sent".
* After (no answer or a broken connection once the request was handed over, an answer the app cannot use, a 5xx): the bridge may
  have created the access (and, with `replaces`, swapped the old one). The app says so ("possibly granted - check Security in the web
  interface"), keeps nothing, and does not claim that nothing happened. The unknown token is a lost entry that holds one of the 3 places
  until the owner revokes it; repeating the grant then makes a second entry (they differ by creation date, never by the proof).
* A 401 from something in front of the bridge in answer to that request: the password was sent to it; the bridge probably did not
  get the request.
* Signing in again on the same phone revokes the old management token (when the bridge is the same one); if that revocation fails,
  the entry stays until the owner revokes it.

## Rights matrix

| Credential | Status read | Playback allow/block | Pairing, devices, playback target | Management (`/api/v1/admin/*`) | Widgets |
|---|---|---|---|---|---|
| `status` token | yes | – | – | – | – |
| `control` (widget token: `status`+`control`) | yes | yes | – | – | the only token a widget holds |
| app token (`status`,`control`,`manage`) | yes | yes | yes | – (403 `scope`, `required: admin`) | – |
| `admin` token | – (403) | – (403) | – (403) | **yes** | never |
| web session (cookie, CSRF) | yes | yes | yes | same functions on `/api/target/*` | – |

## Route matrix of the management right

All `POST` bodies are JSON (`application/json`, 8 KB) unless noted; every route needs HTTPS, the `X-Bridge-Token` header and, for `POST`,
a matching `Origin` (a browser cookie is no credential). Handlers are the web build's handlers: same validation, same service
functions, same refusals.

| Area | Routes under `/api/v1/admin/` |
|---|---|
| Probe | `GET info` |
| Playback, Bluetooth, appearance, MQTT/HA, secure access, logging | `GET/POST settings/{playback,bluetooth,appearance,mqtt,access,logging}`; `POST settings/access/custom` (key only ever sent to the bridge), `POST settings/access/renew` |
| Security | `GET security/apps`, `POST security/apps/revoke`, `POST security/token`, `POST security/password` (old password again, back-off, ends every app access; no web session is created) |
| Network | `GET network/status`, `POST network/{scan,wifi,forget,ip,hotspot,hotspot/remove,confirm,revert}` (same trial/confirm/revert path as the classic forms) |
| Software update | `GET update/status`, `POST update/{check,download,cancel-download,discard,install,reboot,cancel,rollback,dismiss}`; **`POST update/upload`** (raw `application/octet-stream`, `Content-Length` = file size, optional `X-File-Name`; streamed to the data partition; RAUC verifies the signature at install) |
| Backup | `POST backup/export` (JSON with the file text), **`POST backup/import`** (JSON `{content, passphrase?}`, at most 256 KB + 16 KB framing), `POST backup/restore-snapshot` |
| Diagnostics | `GET diagnostics/details`, `POST diagnostics/check`, `GET diagnostics/bundle` (the app saves the file), `POST diagnostics/test` (test tone) |
| System | `GET system/details` |
| Grant (no token needed, password) | `POST /api/v1/tokens/admin` |

Not repeated under `admin/` and not reachable with the management token (separate rights): `status`, `system`, `audio`, `pairing*`,
`devices*`, `playback/*`, `lyrion/*`, `dlna/*` (these keep their scopes), and the web session's own `session`.

Body handling of the two non-JSON routes: authentication, origin and `Content-Length` are checked **before** a byte is read; any refusal
closes the connection (a small unread body is drained so the answer is not lost). The upload has the classic page's overall deadline and
minimum rate; failure aborts the manager's "uploading" state and removes the partial file.

## What the app asks the owner before it acts

Unlocking: the owner password **and** an own confirmation dialog ("this phone may then manage this bridge ... Allow?"); the protocol's
`confirm: true` is sent only after that dialog was answered with yes. Upload of a package (name and size; installing still needs its own confirmation as in the web UI); install,
restart, rollback, restore snapshot, backup import ("replace current settings?"), revoke app access, rotate the stream address, network
changes with the web UI's trial and revert, ending the management right. The confirmations are the web pages'. **Changing the password
has no extra dialog**, exactly like the web form: the old password and the new one twice are the confirmation, the bridge's back-off
applies, and every app access ends afterwards (the app shows "password changed"; its next request is refused and it asks to sign in again).

## Files (native, safe)

Android's document picker (Storage Access Framework): no storage permission, only the file the owner chooses or the place the owner
names. A chosen file is copied (streamed, size-capped) into the app's private cache, uploaded from there and deleted afterwards (also
on decline and failure; leftovers are swept at the next start; only files inside that folder can be discarded). Names shown or sent
are stripped of path parts and control characters. Backup text and diagnostics are written through the picker. Nothing logs names,
paths or content.

## Re-login and compatibility

* Nobody migrates: after updating the app and the bridge the owner signs in again (new tokens), then unlocks management once per bridge
  and phone. Old tokens, including old `manage` tokens, are never raised.
* Several bridges: every bridge has its own `adminToken`; the pages always belong to the selected bridge.
* Bridge software without the grant route (older than this change): unlocking says that the software does not know management by app;
  status, pairing and playback target keep working with the old API; the management pages show that message, never an error page.
* Old app with a new bridge: unchanged API for `status/control/manage`; `admin` is simply not used.
* The web interface (`/app/` and the classic pages) is unchanged; its upload and import forms stay.

## Tests

`tests/unit/test_api_manage.py` (grant, rate limit, count, no widening, both directions of the separation, revocation, password change,
upload, import/export incl. lone surrogates, diagnostics, size bounds, replacement with proof, also at the limit), `app/test/manage_gateway_test.dart`
(grant over real TLS, identity, old firmware, token never in the widgets' configuration, routing, streaming upload, unknown outcome after
the POST, two bridges, `replaces` only to its own bridge, stall of the network during an upload), `app/test/manage_pages_test.dart` (gate
and its confirmation dialog on every management page, password handling, files), `FileActionsTest.kt` (names, containment, size cap, sweep). Hardware-dependent behaviour (real device,
real picker on a phone, real Wi-Fi trial) is not covered by them.
