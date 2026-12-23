# Shared Flutter configuration for Android and Web: analysis and migration plan

Status: plan agreed with the owner on 2026-12-20. The first vertical slice ("Playback target") is a prototype; nothing else is
migrated yet. The existing web UI stays the product until a slice is explicitly switched over.

## Where we are (0.3.17-dev)

| Part | Technology | Size (approx.) | Talks to the bridge through |
|---|---|---|---|
| Bridge web UI | server-rendered Python (`webui/views*.py`), plain JS/CSS, own i18n JSON | ~2,700 lines Python views, ~600 lines JS, 49 routes | session cookie + CSRF form token + Origin check |
| Companion app (Android) | Flutter (`app/lib`), Kotlin widget | ~4,800 lines Dart | `/api/v1` with an app token (`X-Bridge-Token`), pinned TLS |
| Setup / recovery | part of the web UI: `/setup` wizard, network recovery (`views_setup_network.py`), `/trust`, `/healthz` | small | works without the app, also before a password or network exists |

Observations:
- Every setting is implemented twice in spirit: as HTML in the web UI and (for status, audio, pairing, phones) in the app. The
  app covers status and day-to-day control only; the whole configuration (Lyrion/DLNA, network, MQTT, updates, appearance) is
  web-only.
- `/api/v1` is token-only by design: it never reads session cookies, so a foreign page cannot ride on a browser session (no
  CSRF surface). POSTs additionally need a same-origin `Origin`, everything except `info` needs HTTPS. Scopes: `status`,
  `control`, `manage`.
- Design: the web themes are the source; the app already uses generated tokens (`theme_tokens.g.dart`), so a Flutter screen can
  look like the web page without hand-copying colours.
- Older firmware answers unknown `/api/v1` routes with `{"error": "not_found"}` (0.3.9-dev and later) or an unnamed 404 (before):
  both must mean "this bridge is too old for this screen", never a crash or a wrong statement.

## Target

One Flutter code base (widgets + logic) for the configuration, used by the Android app and by a web build served by the bridge.
The bridge keeps a slim, independent, server-rendered setup/recovery site (first setup, network recovery, trust/CA download,
health, emergency login) that does not depend on Flutter, JavaScript bundles or the app: if the Flutter web build is missing or
broken, the bridge must still be set up and repaired from any browser.

## Building blocks

- **API**: each migrated screen gets the smallest JSON endpoints in `/api/v1`, built on the existing service functions (the same
  validation and the same "saving never switches" rules as the web form). No second implementation of business rules in Dart.
  The web build reaches the same handlers through a separate, strictly limited same-origin prefix (`/api/target/` for the
  playback target: exactly its seven functions plus `GET session`).
- **Auth**: the app is unchanged and uses its token on `/api/v1`, which stays token-only and never reads a cookie. The web build
  creates no app token: it uses the bridge's existing WebUI session from the normal login (`/login?next=/app/` returns to the web
  build; `next` accepts only that fixed path). Every web route needs the session (401), every POST the session's CSRF token in
  `X-CSRF-Token` and a same-origin `Origin` (403). The page gets the CSRF token from `GET /api/target/session` and keeps it in
  memory only; the session cookie stays HttpOnly/SameSite=Strict, nothing goes into local or session storage. A reload keeps the
  session; a closed tab leaves nothing behind but the normal session, which expires (8 h idle) or ends with "Log out" on the
  bridge page. No app-token slots are used.
- **Transport**: `JsonChannel` interface; Android/desktop use the pinned `Transport`, the web build uses same-origin `fetch`
  (`credentials: same-origin`).
- **Start** (web): `web/index.html` shows mark and name (`splash.css`, light/dark; the bridge's own setting is written into the
  page as `data-theme`) until Flutter draws the same picture, which stays until session and first status are in. A clear 401 at
  start replaces the page with `/login?next=/app/`; any other failure stays with "try again". No `Navigator` exists before the
  normal pages, so the browser gets no extra history entry ("back" from the login does not return). "Log out" posts the classic
  `/logout` with the session's CSRF token.
  Without Flutter (script blocked or missing, loader or renderer hanging) the static screen shows "retry" and "classic pages"
  after 30 s, by CSS alone. Only status 401 counts as "no session". The GETs the start waits for (`session`, `status`,
  `system`, `pairing/request`) and the logout are aborted after 10 s; no POST is repeated.
- **Serving**: the web build is opt-in under `/app/` (prototype: only when the bridge is started with `BTBRIDGE_FLUTTER_WEB` pointing at
  a build directory). It gets its own CSP (`'wasm-unsafe-eval'` for CanvasKit, everything else `'self'`) and bundles its fonts:
  the bridge has no internet access, so nothing may be fetched from a CDN.
- **i18n**: German and English in `l10n.dart` (as today); the web UI JSON stays for the server-rendered pages.
- **Compatibility**: every new screen asks only for its own endpoints and shows "bridge software too old" on a 404/`not_found`;
  the app keeps working with older bridges for everything else.

## Migration steps

1. **Prototype "Playback target"** (this change): endpoints `playback/targets`, `playback/activate`, `lyrion/targets`,
   `lyrion/server`, `lyrion/target`, `dlna/search`, `dlna/renderer`; shared Flutter page; entry in the app (System → Playback
   target) and an opt-in web entry point `lib/main_web.dart`. The existing web pages stay unchanged and remain the reference.
2. **Evaluate** with the owner on phone and browser: design, speed, size of the web build on the Pi (load time over Wi-Fi), font
   coverage (German umlauts, symbols), accessibility.
3. **Serve the web build from the image** (build in CI, add to the OS image, CSP and cache headers, size budget). DEV firmware
   0.3.18-dev does this for the playback target: `scripts/stage_flutter_web.sh <build/web>` stages the CanvasKit files the loader
   actually uses (about 18 MiB, budget 20 MiB; licence notices `assets/NOTICES` and `fallback-fonts/LICENSE.txt` included) into
   `bridge/flutter-web` (not in Git); the `hifi-bridge` package installs it to `/usr/lib/hifi-bridge/flutter-web` and the unit sets
   `BTBRIDGE_FLUTTER_WEB`. With a build present, Settings -> Playback target links to `/app/` (no switch); without one the image
   behaves as before. The server-rendered `/settings/target`, setup and recovery stay. Building the web release in CI is still open.
4. **Migrate further screens one at a time**, each with its endpoints and tests: MQTT, appearance, Bluetooth, updates (needs
   streaming upload), network (last: risk of locking oneself out).
5. **Switch over**: the web UI links its settings to the Flutter pages; the server-rendered settings pages are removed only after
   the Flutter ones have been in use for a release. Setup/recovery stays server-rendered for good.

## Transition rules

- Both UIs read and write the same settings through the same service functions; whatever is saved in one is shown in the other.
- No screen switches the playback system as a side effect: only an explicit "use" action does.
- A Flutter page never states something live that it only knows from saved data (e.g. a saved Lyrion name that no longer matches
  the server's list is labelled as a saved name).
- Every migrated slice: backend tests (service + API, fakes only), widget tests with a fake channel, `flutter analyze`, web and
  Android build; a real browser check before the slice is offered to users.

## Prototype findings (2026-12-20)

- Web build (`flutter build web -t lib/main_web.dart --base-href /app/ --no-web-resources-cdn --csp --release`): 42 MB
  uncompressed, of which 37 MB are CanvasKit variants and 2.8 MB `main.dart.js`. Too big for the image as it is; step 3 needs
  a size budget (one renderer variant, compression).
- The CanvasKit engine always loads a default font "Roboto" from `fontFallbackBaseUrl` (default fonts.gstatic.com) unless a family
  called Roboto is bundled. `app/web/flutter_bootstrap.js` points it at `fallback-fonts/` in the build (Liberation Sans, OFL);
  bundling "Roboto" as a family would have replaced the Android app's system font.
- Flutter's `Card` merges the semantics of its children by default (a text field got the card's note as its label). The shared
  pages use `semanticContainer: false`; screens migrated later must do the same.
- Real-browser check: `.lab/flutter-target/browser_check.py` (bridge web server + Chromium on an internal Docker network).

## Live pages (2026-12-20, owner-approved design of docs/STATUS_PAGE_PARITY.md)

The status page of the parity preview is now real, and the other pages of the main navigation follow the same frame
(`app/lib/src/status_page/`, shared by the web build under `/app/` and the Android app):

- `live_port.dart` `LiveStatusPort`: the one `StatusPort` that talks to a bridge, through a `JsonChannel` (web: same-origin fetch
  with the WebUI session, CSRF and Origin; app: the pinned token transport). One request round at a time every 2 s, backing off
  to 15 s while the bridge does not answer; stopped in the background (`WidgetsBindingObserver`, so also a hidden browser tab) and
  after sign-out; an answer older than an action is dropped. States: loading, ready, offline (last values stay with the banner),
  signed out (button to the bridge's login), bridge too old, failed (with the bridge's error code).
- `bridge_app.dart` `BridgeApp`: status, pairing (window, number comparison with allow/deny, paired phones with switch, rename,
  forget), settings (overview), diagnostics (test sound in the web build only, states), system. "Playback target" (`status_page/target_view.dart`, route `/settings/target`) is a settings page like Bluetooth: the same `BridgeWebShell` (brand, device name, "Settings" active), back link `‹ Settings`, headline and cards; Lyrion and UPnP/DLNA with their server, player and renderer choices are sub-views of it (back goes one level: sub-view, overview, settings; no second app bar, no "bridge page" button). The Android app's direct entry (System tab) opens the same views in `TargetShellPage` (shell on a route of its own; the system's back also goes one level). Logic, texts and rules are unchanged (`target/target_api.dart`, `target_text.dart`).
  Settings sections without a Flutter page open the classic page (web) or name its address (app). Setup, recovery, `/trust`,
  `/healthz` and the whole classic UI stay server-rendered and unchanged.
- Second step (same day): the form pages **Playback, Bluetooth, Log (remote syslog) and Appearance** (`settings_pages.dart`,
  `settings_model.dart`), and the rest of **Diagnostics** (log lines, critical events, Lyrion check, diagnostics file as a browser
  download) and **System** (trend lines with the text summary, network, MQTT detail; refreshed every 30 s). The bridge side is
  `api_settings.py` and `api_pages.py`; they are registered for the WebUI session (`/api/target/`) only, **not** in `/api/v1`, so an
  app token gets no new right: in the Android app these sections still open/name the classic page and the diagnostics/system
  pages show what they showed. Same fields, ranges, choices and texts as the classic forms (texts are generated from the web
  UI dictionaries); a refused value names field and reason and saves nothing.
- Round 3 (same day): the remaining six classic areas now have Flutter pages for the **web session** (not for the app token, which
  is unchanged): **MQTT** (two cards: connection and remote-control switches; the password is write-only), **Secure access** (names,
  TLS mode, own certificate, renew, status; HTTPS-only needs an HTTPS session), **Security** (password with the old one asked and the
  rate limit, stream-address renewal, app access: revoke one/all, each asks first), **Network** (status, Wi-Fi search/join/forget,
  addresses, hotspot, the 3-minute trial with keep/undo), **Software update** (check, download, install, restart, cancel, roll back,
  dismiss; each destructive step asks) and **Backup** (export with/without encrypted secrets, snapshot restore). Bridge side:
  `api_settings.py` (+`mqtt`, `access`), `api_admin.py`, `api_network.py`, `api_update.py`, all in `api_target.WEB_ROUTES` only.
  Every action calls the classic code path (`views._save`, `auth.change_password`, `NetworkService.save/confirm/revert`,
  `OtaManager.*`, `ota.backup.export`), so validation, confirmation questions, lock-out protection, re-authentication and secret
  handling stay on the server. No secret is ever sent back (`mqtt_password_set`, `psk_set`, no token, no hash).
- Gaps that stay classic (linked from the Flutter page, same session): update **bundle upload** (streamed multipart up to 1 GiB),
  backup **import** (streamed multipart; may replace the owner password and end the session), the HTTPS trust page (`/trust`), setup
  and recovery. No safe JSON equivalent exists without buffering the file or widening the JSON limit; decision for the owner.
- Owner decision open: should the app token get a `manage`-level settings scope, so the Android app can edit the form pages as
  well? Until then those pages exist in the web build only.
- Test tone (review #1176 M1, corrected): `POST diagnostics/test` was first added to `/api/v1` with scope `control`, which would
  have widened what app and widget tokens may do. It is removed there. It exists only as `POST /api/target/diagnostics/test`
  (`api_pages.WEB_ROUTES`: session, same Origin, CSRF). The Android app shows "not available in this app" with a pointer to the
  classic Diagnostics page, has no button and sends no request (`LiveStatusPort.testSoundAvailable`, false for the token channel,
  true only in the web build). No new scope, no new right; the `manage` scope is unchanged.
- Web download of the diagnostics file (review L1): the Blob URL is released 30 s after the click, as the classic page does
  (`static/app.js`), not at once.
- Browsers: only Chromium (desktop and mobile emulation, from the project's own browser image) was run. Firefox, WebKit/Safari and
  real mobile browsers are **not tested** for the Flutter web build; mobile is device emulation, not a real device.
- Language and theme follow the bridge's own settings (`status.appearance`), "auto" follows the browser.
- Fakes (`FakeStatusPort`, `main_preview.dart`, `test_support/fake_bridge.dart`) are for the preview and the tests only.
- Checks: `app/test/live_status_test.dart` (fake channel), `tests/unit/test_api_target.py` (real HTTPS server, fake LMS),
  `.lab/flutter-live/run.sh` (real bridge web server in Docker with a simulated phone, Chromium: login, live updates, actions,
  offline, session loss, desktop and mobile), `app/tool/test.sh` (analyze, all widget tests, the real-bridge test).

## Open decisions

- Whether the web build ships in the image (size, see the findings) or is served from elsewhere.
- Whether the WASM build is used (smaller and faster, but needs a current browser).
