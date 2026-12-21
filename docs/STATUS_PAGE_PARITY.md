# Status page parity preview: classic web page rebuilt in Flutter

Part of the shared Flutter UI plan (docs/FLUTTER_MIGRATION.md); kept separate so that document stays as it was.

Attempt confirmed by the owner: rebuild the classic status page (route `/`, `views.dashboard`) in Flutter so closely that the two
cannot be told apart at first sight, as the start of one shared UI for app and web. Started as a preview; since 2026-12-20 the owner has approved the four comparison images and the shared frame and status page are
wired to real data (live polling, session/CSRF, actions, pairing confirmation) and used by the web build under `/app/` and by
the app (System tab), together with pairing, settings, diagnostics and system pages - see docs/FLUTTER_MIGRATION.md, "Live pages".
The fake port and `main_preview.dart` remain for the comparison and the tests.

- Code (shared, no HTML/WebView, no platform code): `app/lib/src/status_page/` - `port.dart` (injectable `StatusPort` on the existing
  `BridgeStatus`/`SystemInfo` model), `fake_port.dart` (fixed data, action log), `look.dart` (tokens from `ThemeSpec`, type scale,
  shadows and CSS filters of `app.css`, `CssText`), `controls.dart`, `shell.dart` (reusable frame: header with the brand mark,
  navigation, gradient rule, flash, main column, footer; breakpoints 900/520/380 px as in `app.css`), `status_page.dart`.
  Texts: `strings.g.dart`, generated from the web UI dictionaries by `scripts/gen_status_strings.py` (a test fails when stale).
- Entry: `app/lib/main_preview.dart` (`?lang=en`, `?theme=light`); navigation and log out are only reported, never followed.
- Tests: `app/test/status_page_test.dart` (texts equal to the web UI, 1920/700/390/320 px without overflow, breakpoints, actions
  only through the port, saved-name rule, semantics).
- Reproduce (Docker only, no internet for the comparison, no devices): `.lab/status-parity/README.md` - `flutter.sh` (analyze, test,
  build web), `run.sh all` (the real bridge web server from this tree with fake Lyrion and constant system values next to the
  preview, same Chromium, 1920x960 and 390x844 at DPR 1, full mobile page), `compare.py` (pixel comparison, JPEGs).

Result and honest deviations:
- Layout: boxes of header, hero, cards, system strip and footer equal within 0-3 px; differing pixels 1.7 % desktop and 5.9 % full
  mobile page, 1.1 % / 2.3 % when blocks may be up to 4 px off (`compare.json`). The rest is glyph rasterisation (CanvasKit vs.
  Chromium's hinted text) and line-height rounding: Flutter rounds every line box to whole pixels; `CssText` makes single lines
  exact, multi-line texts keep up to 1 px per block.
- Font: the comparison browser prefers Liberation Sans for `system-ui` (the container's default is a CJK font). On real devices the
  classic page uses the system font (Roboto, Segoe UI, San Francisco), the Flutter page always the bundled Liberation Sans - there
  the typefaces differ. Open decision below.
- Done since: the pairing confirmation card, the 2 s live poll and the offline banner (`LiveStatusPort`). Not rebuilt yet: the "playing" breathing
  animation and the "Lyrion unreachable" tint of the record, the per-browser theme choice of `theme.js`
  (the preview follows the bridge's setting: dark), the skip link. Canvas text is not selectable or found by the browser's search,
  and links are not real `href`s (no "open in new tab").

## Open decision

- Status page parity: whether the shared frame and status page replace the `/app/` prototype's look and the app's overview, and
  which font the shared UI uses (bundled Liberation Sans everywhere, or the platform font with its different metrics).
