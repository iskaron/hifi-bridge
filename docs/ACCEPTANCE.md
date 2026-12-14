## Phase-1 evidence scope override (owner clarification)

Phase 1 is a **hardware-free Docker software integration spike**, not a physical Bluetooth proof. The gate checks synthetic/simulated A2DP input through the shared bridge pipeline, a real LMS process in a Docker container, and one or more software Squeezelite players. Validate stream/control, play/pause, ownership, reconnect and timing instrumentations in-container. A phase-1 handoff may be successful with explicitly deferred Bluetooth radio, Android/iPhone pairing/AVRCP volume, physical Squeezebox compatibility, Pi image boots and acoustic latency. Never conflate these deferred hardware acceptance tests with failed Docker tests; record them as unverified and required before product release.

# Acceptance and validation plan

## Phase 1 — audio feasibility evidence

- [ ] A documented reproducible synthetic live stream reaches real LMS and at least one available Squeezelite player, **or** report precisely why environment makes this untestable.
- [ ] A normal Android phone and an iPhone can each pair individually and stream audio when test devices are available; no phone app required. Record what remains untested.
- [ ] Play/Pause/Resume/Disconnect exercised; session-state behavior observed; measure Play-to-audible and Pause-to-silence on actual speakers when a capture rig exists.
- [ ] Source ownership race tests: switch from bridge to radio, then BT timeout/disconnect; never stop radio. Include async stale events.
- [ ] Paired one-source policy, conditional notification filter, inactive target behavior and server outage behavior tested where supported.
- [ ] Group and legacy Squeezebox streaming **explicitly verified or explicitly unverified** by model/firmware; don't extrapolate from Squeezelite to every player.
- [ ] Explain selected format, buffering strategy, bitrate, compatibility evidence, needed LMS settings/plugin (if any).
- [ ] Note device platforms, OS versions, versions/commands, test scope, exact observations and reproducible recordings/logs with tokens redacted.
- [ ] Design an executable simulated test harness for missing hardware as far as possible, with clear mock/real demarcation.
- [ ] Handoff report to ChatGPT and stop before phase 2.

## Hardware validation gate (after phase 1, before/within phase 2; owner-run)

Everything marked deferred in phase 1 is specified in `docs/HARDWARE_VALIDATION_PLAN.md` (test sets A-G with IDs and pass criteria): BlueZ/PipeWire bring-up,
pairing, AVRCP/notification traces, volume, capture-rig timing, soak/resource figures per Pi board, real Squeezeboxes by model/firmware, guest walk-through.
None of it has been executed; no compatibility may be claimed before it is.

## Phase 2 — product (after approval)

- [ ] Full reproducible Buildroot images for each **actually verified** target; no false compatibility badges.
- [ ] Secure onboarding/flash and discoverability/one-time credentials; accessible responsive WebUI, German/English, Hi-Fi/elegant UI.
- [ ] One-click manual 5-min pairing, remembered devices, live audio activity/status, test audio refuses occupied source.
- [ ] MQTT/HA optional discovery + controls, 5-min telemetry and immediate state/thermal events.
- [ ] Explicit preemption/ownership and volume behavior across phone devices and group rooms.
- [ ] Signed OTA with A/B rollback and configuration persistence; update interruption/recovery tests on board, manual update approval.
- [ ] Network fallback, IPv4/IPv6 compatibility and country rules; offline audio operation.
- [ ] Power, boot, memory, CPU, storage, RF coexistence, measured resource budgets; actual storage minimum and recommendation.
- [ ] Automated test suite/CI, documentation, security review; license compliance and third-party notices.
- [ ] Platform flash utility (Windows/macOS/Linux), recovery and upgrade directions, tested installers or clearly marked gaps.

## Phase 2a status (2026-11-15; software only - see reports/HANDOFF_FOR_CHATGPT.md)

| Phase-2 item | 2a status |
|---|---|
| Secure onboarding, one-time credentials | **Software done:** per-device setup code, no default passwords (UNIT/HTTP/BROWSER). Flash-tool delivery of the code: 2b. |
| Responsive WebUI DE/EN, Hi-Fi/elegant, light/dark | **Done, software-verified:** real Chromium at 390/1280 px, light/dark, DE/EN, axe-core 0 violations. Real phone browsers: not tested. |
| One-click 5-min pairing, remembered devices, live status, test audio refuses occupied source | **Done in software** (simulated phone + fake BlueZ + real LMS). Real BlueZ pairing: hardware gate. |
| MQTT/HA discovery, 5-min telemetry, immediate state/thermal events | **Done, real Mosquitto + REAL Home Assistant 2026.11.1** (7/7): read-only default, separately enabled controls, availability incl. last will, restarts, stale-entity removal, telemetry, over-temperature at once. |
| Local access: stable name, HTTPS, DNS-rebinding protection | **Done (follow-up):** mDNS `hifi-bridge.local` (interop with real Avahi), local CA with name constraints, renewal, own certificates, reverse proxy, HTTPS-only with lock-out protection, Host validation; real TLS clients + WebKit/Chromium. Real phones' browsers: not tested. |
| Service supervision | **Prepared:** sd_notify watchdog on health heartbeats, crash-recovery journal, systemd unit verified with systemd-analyze, respawn wrapper. Real systemd on the image: phase 2b. |
| Ownership/volume across phones and rooms | Ownership: verified against real LMS. Phone volume: hardware gate. |
| Buildroot images, OTA, flash tool, network fallback, Wi-Fi/hotspot, mDNS | Out of scope in 2a. **Done in software in 2b** (table below). |
| Resource budgets, RF coexistence, boot | Hardware gate (`hwkit/`, plan E/A). |
| Automated tests/CI, docs, security review, licences | Docker suites + `scripts/run_all.sh` (10 suites); `.github/workflows/ci.yml` (runs on GitHub Actions since 2026-11-17); docs/SECURITY.md (self-review, no pentest); docs/THIRD_PARTY.md. |

## Status after phase 2b and the pilot (2026-12-14)

| Area | Status |
|---|---|
| Images, A/B OTA and rollback, network fallback, flash tool | **Built and software-verified in Docker; never booted / never run against real cards.** Gates G2-G4 outstanding. |
| Audio with a real phone and real players | **Partial, operator-reported** on stock Pi OS (not on our image); G1 and G1-S not passed, audio work paused. |
| iPhone, AVRCP vs. notifications, absolute volume, measured timing, soak | **Outstanding** (hardware). |
| Private pilot | docs/PILOT.md; unit behaviour and smoke test S0-S8 have no recorded results. |
| Factory reset removes all Bluetooth pairings; boot-environment warning | **Software done** (DECISIONS #148-#150; simulated BlueZ, RAUC and supervisor); gates P8-2/P8-4 outstanding. |

No checkbox above is ticked by software evidence alone.

## Reporting convention

Each result labeled `REAL-HARDWARE`, `REAL-LMS`, `INTEGRATION`, `SIMULATED`, `UNIT`, `STATIC-ONLY` or `UNTESTED`. A green simulated test does **not** imply physical compatibility. If no access to real devices, do all independent work and flag the hardware gate to owner.
