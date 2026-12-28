# iOS: App Store Connect preparation (up to, not including, submission)

Status of build 0.4.1 (13), commit 33eeb243. Nothing here submits, publishes, assigns testers or declares legal/compliance answers.
Those stay with the owner.

## 1. What exists

| Part | Where | State |
| --- | --- | --- |
| Real screenshots (iPhone 6.9", iPad 13", en/de) | `store/ios/screenshots/`, workflow `ios-store-screenshots.yml` | written, analysed in Docker; **not run** (needs a macOS runner) |
| Draft sync (dry run by default) | `app/tool/asc_sync.py`, workflow `ios-store-sync.yml` | written, 24 tests (23 pass, 1 skipped) against an in-memory fake API; **never run against Apple** |
| Store texts | `store/ios/metadata/{en-US,de-DE}.json` | owner's texts of 2026-12-26 (lengths and HTTPS URLs are checked before any request); `whatsNew` and `marketingUrl` are empty and never sent |

## 2. Screenshots of the real UI

The workflow copies `app/` to a throw-away directory, adds `integration_test` there and builds that copy once
(`flutter build ios --simulator --debug -t integration_test/store_screenshots_test.dart`). Per device (iPhone 17 Pro Max 1320x2868,
iPad Pro 13-inch (M5) 2064x2752) it installs the app with `simctl install` and starts it with a plain `simctl launch`: no
`flutter drive`, no debugger, no VM-service connection (an earlier `flutter drive` run hung after the Xcode build until the timeout).
The test runs inside the app, takes each native frame with `binding.takeScreenshot` (the iOS test plugin returns the PNG in-process),
and writes it with `dart:io` into the app container, `<lang>/NN-name.png` inside ONE directory: the host looks up the data container after the install and before the launch, takes `<container>/tmp/shots` and hands exactly that path to the app as `SIMCTL_CHILD_SHOT_DIR` (`SHOT_DIR` in Dart; without it the test uses `Directory.systemTemp/shots` and logs the path). `HOME` is not the app container on the simulator (that cost a run). Lookups are retried and failures explicit, never silent, both languages in one start, plus `progress.txt`
and one marker `ready` or `failed` (with a `diagnostic.png`). The host polls the markers (at most 8 minutes) and copies the files out
with `simctl get_app_container`. Every external call is bounded; on failure the job uploads a diagnostics artifact (simulator screenshot,
the app's log, the progress file). In the copy only, `FLTEnableVMServicePublication=false` is set in `Info.plist` so the simulator shows no
"local network" prompt. The bridge is the app's own test fixture (neutral names "Living room"/"Study", no network, no private device).
The release project, `pubspec.yaml` and the lock file are not touched; the lock file of the copy only gains `integration_test` and its
Flutter-SDK dependencies (checked in Docker). The iPad uses the navigation rail (tab icons), the iPhone the bottom bar keys.

Screens per language and device: overview, devices, settings, system, playback target (5 each, 10 per device).
Run: Actions -> iOS store screenshots -> main (the branch `fix/ios-screenshots-no-drive` may be dispatched for a test before the merge; the sync only accepts a run on main). No secrets, no environment. Look at the artifact before using it.
Open: the simulator names must exist on the runner image (the job fails loudly if not); the pixel sizes are checked with `sips`.

## 3. Draft sync

`ios-store-sync.yml` (environment `ios-store`, main only, owner approval) runs `asc_sync.py`. Default is a read-only dry run that
prints the plan. With `apply` it writes only into an editable draft (state PREPARE_FOR_SUBMISSION):

* creates the 0.4.1 draft only if no draft exists; another draft or a version in another state stops the run;
* creates missing localizations (en-US, de-DE) and fills only EMPTY remote fields; a differing remote text is a conflict and is kept;
* selects the uploaded build (14 for 0.4.1) only if exactly one VALID build exists and none is selected yet;
* uploads screenshots only into an empty set; sets with screenshots are left alone.

Refused by the client itself (tested): DELETE, review submissions, beta groups/testers, prices, age rating, availability, release
requests, builds. No IPA is uploaded. The screenshots must come from a successful `ios-store-screenshots.yml` run on main (checked via the
API). The key is written to a 0600 temp file, signed with `openssl` (never an argument), removed on exit; only a 10-minute JWT is sent
to `api.appstoreconnect.apple.com`; screenshot bytes go to Apple's upload URLs without the Authorization header.

**Access (separate environment, decided by the owner):** the draft sync runs in its own environment `ios-store` with a
dedicated team API key of role **App Manager**. The existing `ios-signing` environment (Developer key, signing material, IPA
workflow `ios-appstore.yml`) is not changed and not referenced by the sync. The environment holds the secret `IOS_ASC_KEY_P8_BASE64` (the
base64-encoded .p8 file, same format as in `ios-signing`) and the variables `IOS_ASC_KEY_ID`, `IOS_ASC_ISSUER_ID`. The job decodes the secret
with `base64 -d` into a 0600 temp file, unsets the variable right after, and deletes the file on exit. Nothing is echoed; the job
fails closed if any of the three values is empty. No host access (no `xcrun`, `asc`, `fastlane` on this machine).

**Owner steps (GitHub UI, once):**
1. Apple: App Store Connect -> Users and Access -> Integrations -> Team Keys: create a key with role App Manager; download the .p8 once.
2. GitHub: Settings -> Environments -> New environment `ios-store`.
3. Required reviewers: the owner. Deployment branches: selected branches, only `main`. Leave "prevent self-review" off if the owner is the only reviewer.
4. Environment variables: `IOS_ASC_KEY_ID` (key id), `IOS_ASC_ISSUER_ID` (issuer id).
5. Environment secret `IOS_ASC_KEY_P8_BASE64`: the base64 of the .p8 file (same encoding as the existing secret in `ios-signing`).
6. Do not change the secrets in `ios-signing`. Run the sync first as a dry run (`apply` off), then with `apply`.
Pull requests cannot reach the key: the workflow has only a `workflow_dispatch` trigger, the job requires `refs/heads/main`, and the
environment allows only `main` with owner approval. Store writes happen only with `apply` set to true.

**Screenshot types, checked against Apple's published OpenAPI specification 4.6.1** (downloaded read-only, no account): the enum
`ScreenshotDisplayType` has `APP_IPHONE_67` and `APP_IPAD_PRO_3GEN_129` and no separate 6.9" type, so the 6.9" pictures (1320x2868)
go into `APP_IPHONE_67` and the 13" iPad pictures (2064x2752) into `APP_IPAD_PRO_3GEN_129`. The attribute names used for
localizations (`description`, `keywords`, `promotionalText`, `supportUrl`, `marketingUrl`, `whatsNew`; `name`, `subtitle`,
`privacyPolicyUrl`) and the screenshot update (`uploaded`, `sourceFileChecksum`) are in that spec. **Not verified:** that Apple accepts
exactly these pixel sizes in those sets, and the live upload flow; only the in-memory fake was exercised.

**Existing draft with another version string (e.g. 1.0):** a build can only be attached to a version with the same version string as
the build (0.4.1). The tool therefore keeps such a draft as it is (no rename), fills its free fields and empty screenshot sets, does
not select a build and reports a conflict (exit code 1) telling the owner to align the version in App Store Connect. Several open
drafts, or a version in another state with the target string, stop the run.

**URLs:** support and privacy URLs go into `supportUrl` (version localization) and `privacyPolicyUrl` (app info localization); they
must be https. The four URLs of the texts answered HTTP 200 on 2026-12-26.

Owner decision (made): separate environment `ios-store` with its own App Manager key; the signing certificate stays out of reach of this job.

## 3a. Readiness check (read only)

Actions -> **iOS App Store readiness check** -> branch `main` -> Run, then approve `ios-store`. It takes version and build from
`app/pubspec.yaml`, can only send GET requests to fixed paths on `api.appstoreconnect.apple.com` (`app/tool/asc_ready.py`) and
writes a German step summary. Each point is `OK`, `FEHLT`, `UNGEPRÜFT` (no permission, HTTP error, unexpected or multi-page
answer, screenshots still processing) or `MANUELL`. The job fails on `FEHLT` or `UNGEPRÜFT`. A green run is **not** a promise that
the app can be submitted: the privacy questionnaire ("App Privacy"), agreements/tax/banking, DSA trader status and the truth of
texts and screenshots are always manual. Remote texts, personal data and responses are never printed.

Checked: app for the bundle ID, content rights, version as editable draft, copyright, build valid and selected, encryption answer,
DE/EN description, keywords, support URL, name, privacy URL, processed iPhone 6.9" and iPad 13" screenshots, review contact and
demo instructions, age rating (the computed value, only known enum values are shown), primary category, price (none, free,
paid, future or unknown; manual and automatic prices, base territory), territories. **Not verified against Apple:** the endpoint and attribute
names were written from knowledge of the API and tested only against an in-memory fake; a wrong one shows up as `UNGEPRÜFT` or
`FEHLT` in the first real run.

## 3b. Draft completion (dry run by default)

Actions -> **iOS App Store draft completion** -> branch `main`, `apply` off first, then approve `ios-store`
(`app/tool/asc_complete.py`). Fixed scope: `net.cativa.apps.hifiBridge`, iOS draft 0.4.1 with build 14 selected. It stops before
any write if there is any other iOS version, the state is not `PREPARE_FOR_SUBMISSION` or the build differs.

* primary category Music, only if none is set;
* copyright `2026 Oliver Meyer` (approved by the owner, without the sign), only if the field is empty; an equal text is left as it
  is, a different one is reported as a conflict. It is the only field the tool can write on the version, and only on the draft that
  passed the checks above;
* review information: notes from `store/ios/review/notes_en.txt`, `demoAccountRequired` false, and the contact (name, e-mail,
  phone) from the optional `ios-store` environment secrets `IOS_REVIEW_EMAIL` and `IOS_REVIEW_PHONE` (phone as `+<country> ...`).
  The contact is sent only when both secrets are present and well formed; otherwise all contact fields stay untouched and the notes
  are still written. Only empty fields are filled;
* price free (the single 0 price point of the base territory), only if there is **provably no price**: no schedule, or an
  existing one whose manual and automatic price lists both answer successfully, complete (one page) and empty, with base
  territory empty, DEU or USA. An existing base territory is kept: USA gets the 0 USD point, DEU the 0 EUR point; without a
  schedule or without a base territory DEU / 0 EUR is used. Only these two territory/currency pairs are accepted. Any price (also a future one), a 404 on a list or on the base territory, missing permission or a
  partial answer means nothing is written. Everything is read again right before the write, and the readback is retried for about
  24 s because Apple can lag behind its own write. The request replaces the schedule and cannot be made atomic with the check.

Every write is read back. No remote or contact values are printed. Not touched: privacy answers, content rights, export
compliance, age rating, availability, submission. The request shapes follow Apple's OpenAPI specification 4.6.1; **never run against Apple**
(tests use an in-memory fake).

## 3c. Exclude France (dry run by default)

Owner decision: France is excluded from distribution of the iOS app for now. Actions -> **iOS App Store exclude France** ->
branch `main`, `apply` off first, then approve `ios-store` (`app/tool/asc_territory.py`). Same target checks as 3b. It reads the
existing availability with all territory rows and sends at most one request: `available: false` on the France (`FRA`) row. It
stops before writing on a partial list, a missing or duplicate row, an unexpected value or an active pre-order, and never creates
or replaces an availability. The readback requires France off and every other row unchanged. "New territories automatically" is
reported and not changed. Request shapes follow Apple's OpenAPI specification 4.6.1; **never run against Apple**.

This changes only App Store availability. It is not an export-compliance answer, and does not by itself affect TestFlight. To
undo it, enable France again in App Store Connect.

## 3d. Approved declarations (dry run by default)

Actions -> **iOS App Store declarations** -> branch `main`, `apply` off first, then approve `ios-store`
(`app/tool/asc_declarations.py`). Same target checks as 3b, and France must already be excluded. Owner decisions of 2026-12-28:
content rights `DOES_NOT_USE_THIRD_PARTY_CONTENT`; build 14 `usesNonExemptEncryption` false; age rating "no"/"none" for parental
controls, age assurance, ads, unrestricted web access, user-generated content, messaging, contests, gambling and loot boxes,
medical/wellness, violence and weapons, adult/sexual content, profanity/horror, alcohol/tobacco/drugs, dating and
relationships, shared location, social media. No Made for Kids, no
override; Apple computes the rating.

All values are read first. A different existing answer, a set override or a field missing from Apple's answer means nothing is
written. Only unanswered fields are sent and each write is read back. `socialMediaAgeRestricted` is a
follow-up question of social media: it is **not sent** (no evidence that Apple expects it when social media is "no"; specification
4.6.1 states no rule), and an existing "yes" there is a conflict that stops all writes. If Apple later demands it, that needs a
new decision. Field names and
values follow Apple's OpenAPI specification 4.6.1; **never run against Apple**.

## 4. Export compliance facts

**Owner decision (2026-12-28):** exempt; `ITSAppUsesNonExemptEncryption` is `false` in `app/ios/Runner/Info.plist` (effective from
the next build; build 14 is answered through the workflow of 3d). **Reassess before every release that adds or changes crypto
code or dependencies, or changes the sales territories** (France is currently excluded).

* Transport: HTTPS/TLS to the user's own bridge via Dart `SecureSocket` (BoringSSL inside the Dart/Flutter engine, not Apple's
  Network framework or URLSession). Trust is a pinned bridge CA; a custom check in `cert_signature.dart` verifies an ECDSA P-256 /
  SHA-256 certificate signature with `pointycastle`. SHA-256 fingerprints via `package:crypto`.
* Storage: tokens in the iOS Keychain through `flutter_secure_storage`.
* Discovery: Bonjour `_https._tcp` through the `nsd` plugin; no encryption of its own.
* No own cipher implementation beyond the ECDSA verify; no VPN, no end-to-end messaging, no data of third parties.
* The facts above are the basis of the owner's decision; the tool does not make a legal assessment.

## 5. Reviewer access, demo options, blockers

* The app is useless without a bridge: without a bridge there is nothing to control (discovery or manual entry needs one). The release app has **no demo mode**
  (searched `app/lib`; `main_preview.dart` is a separate dev entry, not in the release build).
* App Review therefore needs a reachable bridge. Options: (a) a bridge or the Docker demo (`make demo`, simulated Bluetooth,
  DECISIONS #71) reachable from the reviewer, with host, port, certificate hint and sign-in code in the review notes - needs a
  public address and a fixed code, an owner and security decision; (b) a demo mode in the app - an app change, new build (14);
  (c) review notes plus a screen recording only - risky for rejection.
* Not prepared and not decided: age rating, privacy answers (nutrition label), contact data for review, review notes, support and
  privacy URLs (the Pages setup is separate), pricing, availability.
* Blocker for the first sync: the store texts (placeholders), the key role, and the owner's choice for reviewer access.

## 6. Tests and what was not run

* `tests/entry/test_asc_sync.py`: 24 tests, 23 pass, 1 skipped in the entry image (no `openssl` there). That JWT test body was run separately
  in the pinned Flutter image: 40 of 40 signatures verified with `openssl dgst -verify`. Fake API, simulated.
* `tests/entry/test_workflows.py`: three new static tests (screenshot workflow, sync workflow, tool limits). Whole `tests/entry`
  run: 173 passed, 21 skipped (20 skipped before: git missing in the image).
* Dart: `flutter analyze` of the screenshot test and driver in a throw-away copy: clean after removing one unused import.
* Not run: the screenshot workflow (no macOS here), any real ASC call, a real simulator run (the new simctl-based flow is untested on macOS until the workflow runs).
