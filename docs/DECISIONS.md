# Decision register

## Locked product decisions

1. Guest experience: **discover/pair, connect, Play**, with normal phone apps; guests never interact with LMS or HA.
2. Owner starts time-limited pairing in a quickly reachable authenticated WebUI; paired-device management and persistent devices.
3. One active BT source, configurable Bluetooth name; pairing and playback permission are separate controls.
4. Lyrion selected server and chosen player/existing group persist. No automatic alternative target, no sync regrouping.
5. Bridge must never stop unrelated LMS playback, including after late timers/disconnects. Bluetooth may override LMS by a genuinely new media session (default enabled); no automatic restoration of old track.
6. No arbitrary numeric response-time requirement before actual prototype measurements. Play may take seconds; Pause should feel quick.
7. Conditional ~2 s notification filter when interruption of existing LMS source is at stake; no default delay for idle target.
8. Pause logical timeout 30 s; disconnect immediate bridge stop; stale audio not replayed after LMS downtime.
9. Stream local + tokenized; mobile-first WebUI with Hi-Fi & elegant consistent CI; no shared passwords.
10. Buildroot appliance, target Pi Zero 2 W / 3 B+ / 4; full signed A/B OTA and rollback, optional update check, never auto-install updates.
11. MQTT optional, HA autodiscovery, system metrics 5 min, critical thermal warning immediate.
12. Quality first, integration/hardware evidence required. Phase 1 audio proof, review gate, then phase 2 autonomous full build.
13. Licensing intent AGPL-3.0-only; planned GitHub repository private first, not assumed present. *(Repository location superseded by #69, then #70.)*
14. Future Docker support by architecture, not initial implementation.

## Phase-1 review decisions (owner + ChatGPT, 2026-11-15)

Phase 1 is accepted as a **software-feasibility result** (simulated Bluetooth, real Docker LMS + Squeezelite). Real Bluetooth and
Raspberry Pi integration is explicitly **not yet verified**. Evidence: `docs/FINDINGS.md`, `reports/HANDOFF_FOR_CHATGPT.md`.

15. **Pause default = `drop_restart`** (our LMS item is removed at once -> silence in ~0.07 s; logical 30 s grace kept; resume starts a fresh
    session from live audio). `keepalive_silence` stays available as a non-default option.
16. **Start/Resume latency of ~1.6 s is accepted for now** (LMS 255 KB start threshold). **No Lyrion plugin for latency optimisation.**
    Revisit only if hardware measurements show it is a problem for guests.
17. **Players powered on by the bridge stay on.** The bridge never sends `power 0` / any power-off, also not after grace expiry, disconnect,
    audio toggle or target change. (Only `power 1` on takeover of a standby target.)
18. **ICY metadata stays off by default** until real older Squeezebox hardware has been tested for compatibility.
19. **Top product goal unchanged:** the Bluetooth-speaker experience - guest pairs, opens any audio app, hears music through Lyrion without
    operating Lyrion or Home Assistant.
20. **Development host has no Bluetooth/Pi hardware** (re-confirmed): no hardware discovery, no host installs, no hardware tests there;
    build and tests run in Docker only.
21. **Phase-1.5 scope (this work package):** git repository + conventional commits on a `develop` branch (nothing published, no releases),
    hardware-free preparation of the real BlueZ/PipeWire adapter, and a documented hardware validation plan (`docs/HARDWARE_VALIDATION_PLAN.md`).
    No Buildroot, OTA or full product build yet.

## Phase-1.5 review decisions (owner + ChatGPT, 2026-11-15)

22. **Repository-local git identity: `Oliver Meyer <olm@cativa.net>`.** Checked on 2026-11-15: all 10 existing commits already carry exactly this
    author and committer (they used the same global identity), so no history rewrite was necessary. Re-check before any publication.
23. **`jeepney` is provisionally approved** as the D-Bus library. Buildroot compatibility, dependencies and resource use are still to be checked;
    the `BlueZBus` abstraction stays.
24. **Audio and playback rules unchanged** (#1-#21). Top goal re-confirmed: for a guest the device behaves like a Bluetooth speaker - connect,
    press Play, hear music; no Lyrion or Home Assistant knowledge needed.
25. **Phase 2a scope (this work package):** hardware validation kit, renewed PipeWire capture investigation in Docker, persistent configuration,
    pairing management, authenticated WebUI with setup wizard (DE/EN, responsive, light/dark, "Hi-Fi & elegant"), diagnostics, system monitoring,
    MQTT with Home Assistant discovery. **Not** in scope: productive Buildroot/A/B OTA implementation, the complete flash tool.

## Phase-2a implementation decisions (reversible engineering choices, not product changes; 2026-11-15)

26. **Runtime stays stdlib-only** (own small HTTP server for the WebUI, own MQTT 3.1.1 client); `jeepney` is the only optional runtime
    package. Reason: smallest Buildroot footprint, no dependency drift. The MQTT client is verified against real Mosquitto.
27. **WebUI = server-rendered pages + progressive JavaScript.** Every action works without JS; JS adds live status and the pairing countdown.
    Strict CSP without inline script. German/English dictionaries with completeness tests.
28. **Owner auth:** single owner account; random per-device setup code -> owner password (PBKDF2); in-memory sessions; CSRF token +
    origin checks. No default or shared credentials (PRODUCT_SPEC). Details: docs/SECURITY.md.
29. **Settings apply in place** (LMS server, target, format, token) - the runtime is never rebuilt, so a connected phone stays connected.
    Before a server AND a target are configured the bridge cannot send any LMS command.
30. **Default PCM capture = `parec --raw` with `node.dont-fallback`/`node.dont-reconnect`** (privacy: never capture another source),
    PipeWire graph must allow 44.1 kHz (docs/PIPEWIRE_CAPTURE.md).
31. **MQTT/HA:** topics `<base>/<id>/{availability,state,system,cmd/...}`, retained discovery for 14 entities; commands limited to pairing,
    bridge audio and the test tone. Telemetry every 5 min + at once on thermal state changes.
32. **Target selection** offers every player and each *existing* sync group (addressed via its first member); the bridge never changes groups.
33. **Hardware validation** is executed with `hwkit/`; results must be labelled REAL-HARDWARE and are rejected otherwise.

## Phase-2a review decisions (owner + ChatGPT, 2026-11-15) - follow-up package

34. **Provisional product name: "Hi-Fi Bridge".** "Bluetooth" may be used descriptively in the UI (e.g. "Bluetooth pairing"); never the
    official Bluetooth logo. Trademark and qualification questions must be settled before any public release. The owner-chosen *device name*
    (Bluetooth name, e.g. "Living room") is shown separately from the product name.
35. **Local access & HTTPS (hardware-independent foundations):** stable mDNS name (e.g. `hifi-bridge.local`), local certificate management,
    own certificates and optional reverse proxies, certificate renewal, documented trust setup, DNS-rebinding protection via Host validation.
    No public domain or cloud. mDNS alone creates no trust - a traceable security/setup concept is required; **no silent TLS exceptions**.
36. **MQTT default is read-only.** Discovery for status, diagnostic and system entities. Control functions (pairing window, test tone, bridge
    playback) are **separately and explicitly** enabled and **off by default**. Broker auth/TLS/ACL respected. System telemetry ~every 5 min.
    A critical CPU temperature is published at once as a warning, **independent of the telemetry cycle**; local over-temperature checks run
    often enough.
37. **A reproducible Docker test with a real Home Assistant + Mosquitto** is required (discovery and entity types, device mapping, units,
    availability, reconnect, restart, removal of stale entities, default-disabled commands, separately enabled commands, telemetry, immediate
    over-temperature warning). No integration may be claimed before it actually ran.
38. **WebUI:** design approved; improve long mobile settings pages, balanced desktop card layouts, clear product-vs-device naming, keyboard and
    screen-reader accessibility as far as software-testable. DE/EN, responsive, light/dark stay.
39. **Prepare:** robust service supervision and restart strategy, CI for all tests, hardware kit completed as far as possible without hardware,
    documented hardware test procedure, consistent result labels (UNIT, INTEGRATION, SIMULATED, REAL-HARDWARE).
40. **Boundaries unchanged:** no productive Buildroot, OTA or flash tool (concepts only); no push, tag, publication or history rewrite;
    local commits on `develop` as `Oliver Meyer <olm@cativa.net>`; never present simulated results as hardware validation.

## Implementation decisions of the follow-up package (reversible engineering choices; 2026-11-15)

41. **Local CA per device with critical name constraints** (local names + private IPs), server certificates 397 days, renewal 30 days before
    expiry or on name/address change; own certificate and reverse-proxy modes; certificates via the openssl CLI.
42. **HTTP stays available for bootstrap** (/trust, CA download); **HTTPS-only can only be enabled from an HTTPS session**; no HSTS yet.
43. **Own stdlib mDNS responder** by default (interop-tested with Avahi), `--no-mdns` for an OS-level publisher.
44. **MQTT read-only variants** of disabled controls are binary sensors; the inactive variant is removed with an empty retained config.
    Thermal state has its own retained topic, checked every 10 s.
45. **Supervision:** systemd `Type=notify` + watchdog driven by internal heartbeats; crash-recovery journal; respawn wrapper for other inits.
46. **Settings UI** = overview + one page per section; errors are `role=alert` and receive focus.
47. **Lab LMS state on the host filesystem** (`.lab/`), independent of Docker's data filesystem.

## Review decisions for the stabilisation package (owner + ChatGPT, 2026-11-16)

48. **HSTS: off by default for the local WebUI.** No automatic HSTS for `hifi-bridge.local`, a captive portal or local certificates. Possibly
    later as an option for deliberately configured HTTPS installations. No silent TLS exceptions and no weakening of certificate checks.
    (Regression tests: no `Strict-Transport-Security` header in any mode.)
49. **mDNS: Avahi is the preferred production solution.** Check its Buildroot suitability and resource use. The own responder is used only where
    it has a demonstrated technical advantage (today: runtimes without an Avahi daemon, e.g. the Docker lab or a future Docker runtime).
    Existing functionality, discovery tests and clean goodbye stay.
50. **OpenSSL is allowed** for cryptography, TLS and certificate management. Check Buildroot availability, licence compatibility and dependencies;
    keep the package set small without weakening security; never replace it with own cryptography.

## Review decisions on the phase-2b proposals (owner + ChatGPT, 2026-11-16)

51. **P1 approved as the starting point:** Buildroot 2026.02 LTS with one shared `br2-external` tree for Pi Zero 2 W, 3 B+ and 4.
52. **P2 approved:** Avahi publishes the name and services in the image.
53. **P3: RAUC preferred.** U-Boot boot-count and rollback are **provisional only**. Feasibility must be shown per board; alternative boot
    mechanisms (e.g. the firmware's `tryboot`/`autoboot.txt`) stay open.
54. **P4 approved as the basic structure:** boot + rootfs-A + rootfs-B + data. File systems and sizes are chosen after measurement and
    according to RAUC compatibility.
55. **P5 revised:** development and release signing keys stay separate, **but** official signed updates must be installable on
    correspondingly configured self-built images. The trust configuration must be explicit, secure and documented. Release keys must never
    be present in ordinary build or PR jobs. (Implemented: docs/UPDATE_TRUST.md.)
56. **P6 revised:** no setup hotspot without an individual password the owner knows. Provisioning via the flash tool or a documented manual
    bootstrap file. Secrets on the FAT boot partition must be evaluated for residual data, takeover, failure cases and deletion.
    (Implemented: docs/PROVISIONING.md.)
57. **P7: the device CA stays exclusively on the device.** The timing contradiction (CA created at first boot vs. fingerprint shown by the
    flash tool) must be removed and a usable, secure out-of-band trust flow defined. (Implemented: docs/TRUST_BOOTSTRAP.md.)
58. **P8 approved:** physical SD recovery; check that a request runs exactly once and survives power loss.
59. **P9: PySide6 provisionally approved** for the flash tool; observe LGPL duties, packaging, disk detection and safe write/verify flows.
60. **Test coverage goal unchanged:** as complete as possible for own testable code; 90 % was an intermediate measurement, not a ceiling.

## Implementation decisions of the phase-2b preparation package (reversible; 2026-11-16)

61. **Update trust is a mandatory build choice** (`official` / `own` / `official+own`; no default). `post-build.sh` builds
    `/etc/rauc/keyring.pem` from public CA certificates only and records the choice in `/etc/hifi-bridge/update-trust.json`. Release bundles
    are produced by **re-signing** a development/CI-signed bundle offline (`rauc resign`), so building never needs the release key.
    Signing certificates must carry the codeSigning purpose (`check-purpose=codesign`).
62. **Provisioning slot:** the image ships `hifi-provision.json` as a fixed 4096-byte placeholder file on the FAT; the manifest records its
    byte offset, so the flash tool writes it on the raw card without mounting a filesystem. The device scrubs it in place after use.
63. **P7 flow = trust key + HMAC proof:** the flash tool puts a random 32-byte trust key on the card; after first boot it fetches the CA from
    `/trust/proof` with a fresh nonce and checks `HMAC-SHA256(trust key, nonce, SHA-256(CA))`; then it verifies HTTPS against only that CA.
    The device deletes the trust key when the owner password is set. Fallback: the fingerprint in `hifi-status.txt`.
64. **A separate `hifi-bridge-boot.service`** is the only unit that may write `/boot` (no network, exposure 0.6). It processes recovery,
    provisioning, creates the CA and writes the status file before the bridge starts.
65. **MBR partition table** (the Pi 3 / Zero 2 W boot ROM cannot read GPT); the data partition is grown on first boot with `sfdisk`, the
    file system with `x-systemd.growfs` (systemd-repart is GPT-only).
66. **No `dtoverlay=miniuart-bt`** in the product's firmware configuration (Buildroot's example sets it): Bluetooth keeps the PL011 UART.
    To be confirmed by the hardware gate.
67. **One OS tooling image** (`btbridge-os`) for Buildroot configuration checks, licence reports, RAUC/genimage tests and the flash tool
    tests. No board image is built in this package.
68. **Signal handlers never take locks** (`supervision.StopSignal`): they set a flag that the main thread polls (≤ 0.2 s). Reason: a real
    deadlock with back-to-back SIGTERMs (see docs/SERVICE_SUPERVISION.md).

## Central Git server (owner, 2026-11-17)
69. **Central repository `https://git.cativa.net/hifi-bridge/hifi-bridge.git`** (remote `origin`; a GitLab server). `main` and `develop` were pushed with their full, unchanged
    history. From now on, development commits on `develop` may be pushed to `origin/develop` automatically after the relevant tests
    pass and the commits have been checked for secrets. Pushing `main`, merging into `main`, force-push, tags, releases and history
    rewrites still need the owner's explicit approval. Supersedes the repository location in #13 and the "no push" boundaries of #21/#40.
    *(Location superseded by #70; the push rules stay.)*

## Migration to GitHub (owner, 2026-11-17)
70. **GitHub is the final platform: `git@github.com:iskaron/hifi-bridge.git`** (remote `origin`; the GitLab server stays as remote `gitlab`).
    * The repository stays **private** until the owner explicitly releases it. No automatic publication, no visibility change by agents.
    * **GitHub Actions** is the CI (`.github/workflows/ci.yml`, all suites in Docker + a full-history Gitleaks scan); **GitHub Releases** is
      the release platform. Releases and tags are created only by the owner.
    * **Official OTA source:** GitHub Releases of `iskaron/hifi-bridge`, fixed in images that accept official bundles
      (`update-trust.json` → `official_source`). The source is transport only; trust comes from the RAUC signature (docs/UPDATE_TRUST.md).
      Release signing keys never go into GitHub (no Actions secret); bundles are re-signed offline and uploaded by the owner.
    * Push rules of #69 apply unchanged to the new `origin`. History, identity (#22) and AGPL-3.0-only (#13) are unchanged; the hardware
      gate stays.

## Interactive demo and public-repository preparation (2026-11-17)
71. **Interactive Docker demo (`make demo`, docs/DEMO.md)** - a tool to try the product, never shipped on a device:
    * the bridge runs **unchanged** with `--source bluez` against a SIMULATED bluetoothd (`demo/hifidemo/vbluez.py`, built on the fake BlueZ)
      on a private D-Bus, with real PipeWire; virtual phones act only "over the air" (pairing agent, Device1/MediaTransport1/MediaPlayer1,
      A2DP audio into a `bluez_input.<MAC>` node). The product logic is never bypassed;
    * real Lyrion + three Squeezelite rooms; the audio monitor taps each player's PCM output (virtual DAC) behind Lyrion and Squeezelite;
      its added latency is measured live and documented;
    * the flash-tool core provisions setup code and trust key; the demo pre-sets `extra_hostnames=127.0.0.1` (an owner setting) so the
      notebook's browser can use HTTPS with the device CA;
    * isolation: own compose project, one image (`hifi-demo:dev`), every service on an `internal` network **without a host address**
      (`inhibit_ipv4`), only a gateway publishing to 127.0.0.1, ports 18080/18443/18100/19000/18123 by default, nothing privileged.
      Reason for `inhibit_ipv4`: on the development host the wizard's UDP discovery got answers from a real Lyrion server on the host
      through the host's address on an internal Docker network (read-only listing, nothing changed); the test lab got the same fix;
    * demo audio is generated in code (CC0-1.0 output); user files are decoded locally; Home Assistant is an optional profile.
72. **Public-repository readiness:** `LICENSE` (official AGPL-3.0 text; `bridge/LICENSE` identical copy for Buildroot, checked statically),
    copyright line in the README, AGPL section 13 source offer as a link in every WebUI footer (`btbridge.SOURCE_URL`), `SECURITY.md`,
    CI hardened for public pull requests (only `pull_request`, read-only token, no secrets, SHA-pinned actions + Dependabot). Changing the
    visibility, repository settings and releases remain the owner's (#69/#70).

## Measurement-driven / not yet verified

- Startup latency (**software: ~1.6 s, accepted #16**), Pause/drain latency (**software: 0.07 s with #15**), reconnection and sample integrity (still to be measured on actual devices).
- End-to-end transport, stream format(s), LMS buffering, and legacy Squeezebox behavior.
- AVRCP playback status and absolute volume cross-device reliability.
- Pi Zero 2 W RF coexistence and resource margin.
- Safe Pi-specific boot/rollback route, true minimum media capacity.
- Whether all desired Lyrion behaviors are achievable with standard LMS APIs **without a custom server plugin**.

Do not turn measurements into artificial requirements. Ask for an explicit decision if a product constraint would need to change.

## Owner clarification, 2026-11-15: development host has no physical audio hardware

Phase 1 is **Docker-only**; do not probe or demand Bluetooth dongles, Pi hardware, sound cards, physical players or live LMS hosts. Build an actual in-Docker LMS and headless players, inject simulated phone Bluetooth audio through a replaceable adapter, and label the measured and unmeasured parts rigorously. Physical radio and device testing is a separate later-stage validation, not a phase-1 blocker.

## Phase 2b - software completion and hardware readiness (owner, 2026-11-18)
73. **Hardware-gate exception for software only:** the owner allows the software implementation of phase 2b (flash tool GUI, network
    management, OTA/update management, review and coverage work) **and complete internal Buildroot development builds** before gate G1 is
    passed. The exception covers software development, builds and hardware-free tests only. **All hardware gates (G1-G4) stay open**;
    no simulated, emulated or build-only result counts as hardware validation. Images built under this exception are internal,
    non-hardware-validated development artefacts and are never published (no release, no tag, no upload).
74. **Findings of the owner's personal demo test (2026-11-18)** are in scope: Docker/Compose minimum versions with a pre-flight check, entry
    scripts that build missing project images themselves, visible progress output, demo loudness (without changing the product audio
    engine without reason), clean-environment tests of the entry points, isolation regression tests against production Lyrion servers,
    reproducibly pinned Lyrion images.

## Implementation decisions of package 1 - review fixes (reversible engineering rules; 2026-11-18)
75. **No LMS call under the controller's state lock.** The controller takes a snapshot under the lock, calls LMS without it and
    revalidates under the lock afterwards (server, target, phone and session unchanged); a superseded start removes exactly the item it
    started, by URL. Status reads never wait for LMS I/O; the LMS host name is resolved in a worker with a 2 s timeout and cached 60 s.
    Health treats a loop waiting in an LMS call as busy and only a call over 60 s as hung (review H2, docs/SERVICE_SUPERVISION.md).
76. **Settings survive a downgrade:** the configuration store keeps unknown keys, values and secrets verbatim and never lowers
    `schema_version`; only undecodable content counts as corrupt, an I/O error is reported instead of resetting the device (review M8;
    needed for OTA rollback).
77. **Bare local host names are accepted** by the Host check (e.g. `http://hifi-bridge/` through a router's search domain); single-label
    names cannot be rebound through public DNS. Extends #35 (review M9).

## Implementation decisions of package 2 - demo and entry points (reversible; 2026-11-18)
78. **Docker minimums: Engine 24.0 + Compose 2.20; Engine >= 29 needs Compose >= 2.24.5** (Engine 29 refuses API 1.43 clients). Determined
    by validating the compose files with static Compose binaries 2.20.3-2.36.2 and by running the demo topology in disposable dind
    sandboxes on Engine 24.0.9-29.1.5 (docs/DOCKER_REQUIREMENTS.md, reports/evidence/docker_version_matrix*.log). `gw_priority` (Compose
    >= 2.33, the cause of the owner's failure) is no longer used: Docker puts the gateway's default route on the only non-internal network
    on every tested engine; isolation unchanged (#71). A pre-flight check (`make doctor`, run by every entry point) names the detected and
    required versions and how to upgrade, before anything is started.
79. **Entry scripts share `scripts/lib/common.sh`:** an image registry (Dockerfile, context, build args, dependencies) builds missing project
    images in dependency order and pulls third-party images itself; step counters, elapsed time, filtered build output and a heartbeat after
    15 s of silence; `-q`/`HB_QUIET=1` for CI; full logs under `/tmp/hifi-bridge-logs-<uid>/`.
80. **Reproducible images:** every third-party image is pinned by exact tag **and** manifest-list digest in `docker/image-pins.txt`
    (Lyrion 9.1.2 instead of `stable`); a static test rejects unpinned or moving references; pins are updated deliberately with
    `scripts/image_pins.sh` (docs/IMAGE_PINS.md). Resolves OPEN_QUESTIONS #48.
81. **Demo loudness (demo only, product audio engine unchanged):** rooms start at volume 75 (Lyrion's default 50 = -25 dB), generated audio
    at -13.6 dBFS RMS / -1 dBFS peak with a soft limiter, monitor default gain 4 behind a soft-knee limiter. Measured at the Wohnzimmer DAC:
    -42.1 → -25.7 dBFS RMS. Resolves OPEN_QUESTIONS #49.
82. **Isolation against production Lyrion servers is regression-tested** statically (every network internal + `inhibit_ipv4` except the
    gateway's `edge`; no host networking, `extra_hosts`, Docker socket; Lyrion only as `lms`) and at runtime (`scripts/check_isolation.sh`:
    no host address, TCP 9000/3483, UDP discovery and broadcast to host addresses fail), with a positive and a negative control.

## Implementation decisions of package 3 - network management (reversible; 2026-11-18; details docs/NETWORK.md)
83. **Privilege boundary:** a small root agent `hifi-netd` accepts six JSON requests (`status`, `trial`, `confirm`, `revert`, `scan`,
    `hostname`) on `/run/hifi-net/agent.sock` (0660 root:hifi-bridge, SO_PEERCRED: root or the bridge's uid, ≤ 4 KiB). No request carries
    configuration: the bridge owns `network.json` (0600); the agent reads it strictly (no symlinks, owner, mode, size), checks its SHA-256
    against the request id, validates it again and never writes the bridge's data. An invalid file means Ethernet + DHCP only.
84. **Hotspot policy:** only with owner-known hotspot credentials + a regulatory country + no working Ethernet uplink (P6, #56). Opens 60 s
    after the configured Wi-Fi fails, or 15 s after start without configured Wi-Fi; retries the Wi-Fi after 2 min, 5 min, then every
    10 min, never while a phone is connected to the hotspot and only if a scan sees the network; closes after Ethernet returns and 30 s idle.
    Client Wi-Fi and hotspot are mutually exclusive, also enforced by systemd `Conflicts=` between the units.
85. **Owner network changes are trials:** a change that affects the connection the owner may be using must be confirmed on the page within
    3 min, otherwise it is rolled back automatically; a failed Wi-Fi attempt rolls back at once; after a power cut the last confirmed
    configuration applies. SD-card/console recovery `network-reset` forgets client Wi-Fi and fixed addresses (keeps country and hotspot).
86. **Hotspot network:** 10.42.0.1/24, WPA2-PSK/CCMP, client isolation, ≤ 8 stations, dnsmasq DHCP only (no router, no DNS - no captive-portal
    emulation); WPA3-SAE for the hotspot only after hardware test N-4.
87. **No SSID or password as text in daemon configuration files** (WPA2 PMK hex, SAE password hex, hostapd `wpa_psk` hex, SSIDs hex) -
    found by the real-tool test: wpa_supplicant strips `#` outside quotes, so a passphrase containing `"` or `#` was silently truncated.
88. **V1 scope:** one saved client Wi-Fi network; open, WEP, WPA1 and enterprise networks are not supported.
89. **OS stack:** systemd-networkd + timesyncd + hostnamed + nftables (inet, default deny inbound/forward; LAN: WebUI 80/443, stream 8090,
    mDNS, DHCP/ND replies, Lyrion discovery replies, rate-limited ICMP; hotspot clients: DHCP + WebUI only); base firewall loaded before
    `network-pre.target`; Avahi host name follows `local_hostname` through the agent; wait-online `--any --timeout=15`; the time-sync clock
    file persists on the data partition (no RTC).

## Implementation decisions of package 4 - OTA update management (reversible; 2026-11-19; details docs/OTA.md)
90. **RAUC access:** the bridge talks to RAUC over D-Bus; our policy allows only root and `hifi-bridge` (upstream allows every local user).
    "Restart now" creates an empty file in `/run/hifi-bridge-ota`; a root `hifi-bridge-reboot.path`/`.service` reacts to it and reads no
    input. No other root helper.
91. **Mark-good only from the health check** (`hifi-bridge-health.service`: `/data` mounted, state writable, loopback `/healthz` ok or
    degraded, RAUC reachable); upstream's unconditional `rauc-mark-good.service` is masked. A failed first boot of a new slot: `mark-bad` +
    reboot to the previous slot; a failure on an established slot does not reboot (U-Boot's boot-count falls back after three boots).
    Manual rollback (`mark-active other`) only when the other slot is bootable and its version is known.
92. **Staging requires RAUC's signature check (`InspectBundle`, keyring, codeSigning) and the manager's own compatible check** - real
    RAUC 1.13 does not compare the compatible during inspection; payload integrity is enforced by dm-verity at install time.
93. **Pre-update snapshot** of settings, secrets, network configuration and certificates before every install (no install without it);
    restored **only on the owner's request** (ConfigStore keeps newer settings across a rollback, #76); factory reset removes snapshots.
94. **Configuration backup:** versioned JSON; secrets excluded by default; optionally the owner password hash, stream token and MQTT
    password are encrypted with an owner passphrase - scrypt (salted, per file) → AES-256-CTR via the openssl CLI (key material only through
    an inherited pipe, never argv/environment/files) + encrypt-then-MAC HMAC-SHA256 checked before decryption (#50: no own cryptography; a
    first self-built keystream was rejected in review). The device CA key and sessions are never exported.
95. **Official update source:** release assets are accepted only from `<official repository>/releases/download/`; the update check is
    manual and never installs (#10); it works only once releases are public (OPEN_QUESTIONS #45). `make ota` (`scripts/os_bundle.sh`) builds
    bundles with throw-away development keys and refuses certificates without codeSigning or keys tracked by git.

## Implementation decisions of package 5 - flash tool (reversible; 2026-11-19; details docs/FLASH_TOOL.md)
96. **Privilege separation:** the PySide6 GUI runs as the normal user (refuses root) and has no write logic; one elevated helper run per
    write job (no Qt) validates the request strictly (whole-disk paths only, absolute non-device image path, manifest, slot-sized
    provisioning), enumerates disks again itself, requires the same identity (path + size + serial), applies the full policy, unmounts/locks,
    opens exclusively, checks the opened size, writes, reads back with the OS cache bypassed and invalidates the card on any failure.
    Elevation: Linux `pkexec` with a polkit action for exactly the helper path (administrator password every time); macOS `osascript ... with
    administrator privileges`; Windows UAC (`requireAdministrator` only on the helper). macOS/Windows helpers connect back to 127.0.0.1 and must
    present a 256-bit one-time token from a 0600 file - never on a command line. End of input from the GUI cancels and invalidates.
97. **Disk safety (review M11/M12):** mounts are collected from the whole device tree (LUKS/LVM, swap counts as a system mount); disks held by an
    open volume manager are refused; macOS resolves the boot disk via `diskutil info -plist /` and APFS physical stores; mounted volumes are
    unmounted by the helper and re-checked. Read-back bypasses the cache (Linux `BLKFLSBUF` + `POSIX_FADV_DONTNEED`, macOS `/dev/rdiskN` +
    `F_NOCACHE`, Windows unbuffered write-through I/O); the existing read-back evidence is labelled SIMULATED.
98. **Trust in images:** an official image needs the built-in official key (none exists yet → official images are shown untrusted, OPEN_QUESTIONS
    #38); a custom publisher key is trusted only after explicit addition with fingerprint confirmation and is shown as CUSTOM everywhere; an
    untrusted manifest is refused before the image is downloaded. Provisioning reuses the device's validators (no duplicate rules); the
    owner sheet never contains the trust key or the home Wi-Fi password.
99. **Packaging / LGPL:** PyInstaller one-folder build (Qt libraries as separate, replaceable files; no one-file bundle); the package ships the
    LGPL-3.0/GPL texts itself because the PySide6/shiboken6 6.12 wheels contain none, plus third-party notices with a relinking note, source
    links and a 3-year source offer; the About dialog shows the LGPL notice and "About Qt". Linux package built and smoke-tested in Docker;
    Windows (Inno Setup, UAC manifest) and macOS (.app, notarisation) prepared only. No signing keys in the repository.

## Implementation decisions of package 6 - Buildroot development images (reversible; 2026-11-19; details docs/IMAGE_BUILD.md, docs/IMAGE_LICENSING.md)
100. **Development images only:** internal images for `rpi3_64`, `rpizero2w_64` and `rpi4_64` are built in Docker (`scripts/os_build.sh`) and
    marked as development builds everywhere (os-release `VARIANT_ID=development`, `build-info.json` `hardware_validated: false`, file name
    `*-development.img`). They are never published; they carry only the public development CA. Every runtime statement about them stays
    HARDWARE-PENDING until G1/G2.
101. **Read-only root without a journal:** rootfs ext4 with 4 KiB blocks and no journal, mounted `ro` (fstab and bootargs); `/var` is an
    overlay over tmpfs; persistent state is bind-mounted from `/data`; the kernel lives inside each A/B slot. Stock `wpa_supplicant.service`
    and `avahi-dnsconfd.service` are masked (`hifi-netd` owns the network, DECISIONS #83ff.).
102. **Reproducibility:** fixed ext4 UUIDs and hash seeds, `SOURCE_DATE_EPOCH` stamps on boot inputs, `mkfs.vfat --invariant`, data
    `fs-timestamp`. A clean build with and one without ccache differ only in 4 files (ccache rewrites `__FILE__` include paths), so
    **release builds are made without ccache** (`HIFI_OS_CCACHE=0`). The RAUC verity salt and signature time differ by design.
103. **Firmware licence texts on the card:** every image carries `licenses/` on the boot FAT (Raspberry Pi boot firmware, Broadcom, Cypress,
    Synaptics Wi-Fi and the Synaptics End-User Software Tool License for the Zero 2 W Bluetooth patch, which the upstream package does not
    ship); the build fails if one is missing. Firmware is shipped unmodified and only for Raspberry Pi hardware.
104. **Image gate:** `scripts/os_check_image.sh` (89 checks: layout, alignment, services, RO root, RAUC keyring, firewall, dev marking) and
    `os/tools/secret_scan.py` (rootfs, boot FAT and raw card) must report 0 FAIL / 0 findings before an image leaves the build host;
    `scripts/os_check_ota.sh` proves the image keyring accepts the development bundle and refuses a foreign-signed one.

## Implementation decisions of package 7 - final QA fixes (reversible; 2026-11-19; review reports/REVIEW_PHASE2B_NEW_CODE.md)
105. **Network settings before the wizard (N-1):** `/settings/network*` and `/api/network` are reachable while setup is incomplete (login,
    CSRF and origin checks unchanged; every other page still redirects to the wizard), so hotspot-only onboarding and fixing a mistyped Wi-Fi
    password from the card work; the wizard's Lyrion step links to them and wizard pages show the Keep/Undo banner of a pending change.
106. **Bridge/agent consistency during network trials (N-2/N-3):** a generation counter discards status answers computed before a save
    finished; a request that reached the agent without an answer keeps the pending file and the next status decides by trial id; the agent
    answers status within 0.25 s with its last consistent state (marked `busy`) instead of waiting behind slow system actions.
107. **Snapshot restore in the boot step (N-4):** an owner-requested restore runs in `hifi-bridge-boot.service` before `hifi-netd` reads
    `network.json` and the host name; it is all-or-nothing, never raises, records `restore_failed` on error and never causes a restart loop.
    The boot unit drops `ProcSubset=pid` to read `rauc.slot=` (exposure unchanged at 0.6).
108. **The update manager never stays busy (N-5/N-10):** any monitor failure for 120 s ends as `install_interrupted`; verify/upload errors
    end as `verify_failed`/`upload_failed`; a restart that did not happen within 300 s (provisional) returns to the previous phase with
    guidance and offers the restart again.
109. **Diagnostics privacy (N-12):** the diagnostics bundle contains only the number of scanned Wi-Fi networks, never neighbours' names.
110. **Backup KDF bounds (N-9):** scrypt parameters are accepted only within OpenSSL's memory formula (128·r·(N+p+2) ≤ 64 MiB, N < 2^(16r));
    anything else is "invalid file".
111. **Two U-Boot environment copies (N-6):** `CONFIG_ENV_REDUNDANT` with `uboot.env` + `uboot-redund.env` on the boot FAT and a two-line
    `fw_env.config`; the card ships both copies (default environment + fresh-card slot state `BOOT_ORDER=A B`, `hifi_env=1`); `boot.cmd`
    fails safe when `hifi_env` is missing (A then B, 3 attempts each, `hifi.bootenv=reset` on the kernel command line); `panic=10`.
    Power-cut behaviour is HARDWARE-PENDING (gate P3-5).
112. **Root-owned boot FAT (N-14):** `/boot` is mounted `uid=0,gid=991,fmask=0117,dmask=0007`; the member-less group `hifi-boot` is joined only
    by `hifi-bridge-boot.service` (drop-in). Replaces the sandbox-only protection of #64's design.
113. **Lyrion discovery port (N-8):** discovery binds the fixed local port 3484, accepts answers only from source port 3483, and the firewall
    accepts only `udp sport 3483 udp dport 3484`.
114. **systemd-resolved (extends #89):** stays the DNS client; `LLMNR=no` and `MulticastDNS=no` (Avahi owns mDNS).
115. **growdata (N-13):** no guard file; it runs on every boot and is idempotent.
116. **mDNS test network:** Docker's rules for `internal` networks drop container-to-container multicast (Engine 29.1.3), so the mDNS suite's
    own network is not internal but has `inhibit_ipv4` and no masquerading (no host address, no route out; checked at runtime and by
    `tests/entry/test_compose_isolation.py`, which allows exactly this network and `NET_ADMIN` only for `mdns-nogw`).
117. **PipeWire test harness:** `start_pipewire.sh` pre-creates `$XDG_RUNTIME_DIR/pulse` (start-up race with the readiness poll); on PipeWire
    1.x the tests remove a source node with `pw-cli destroy` instead of `pactl unload-module`, which crashes pipewire-pulse 1.4.2 (SIGSEGV)
    while streams reconnect. Harness only; the product never unloads modules or runs pipewire-pulse.
118. **Demo network/update pages:** the demo runs the real network agent on a simulated Wi-Fi radio and a simulated RAUC; the product pages
    are unchanged, the SIMULATED labelling is on the demo console and in docs/DEMO*.md.
119. **Login back-off bound:** the rate limiter's exponential back-off exponent is capped (an unbounded `2 ** n` overflowed after ~1,030
    failures and let an attacker bypass the back-off).

## Owner decisions of 2026-11-20 - phase 2b final polish (after the ChatGPT review of the phase-2b handoff)
120. **Partition layout (resolves OPEN_QUESTIONS #76):** boot FAT 64 MiB, rootfs A 384 MiB, rootfs B 384 MiB, data partition as small as its
     measured needs allow and grown to the rest of the card on first boot. Technical target: 2 GB cards; practical recommendation: a 16 GB
     microSD; no artificial 16 GB minimum. The 448 MiB data figure of the size plan is not binding.
121. **Persistence rule (binding design rule): persist only what must survive a reboot; everything else belongs in RAM.** Persistent:
     administrator credentials, device certificates and keys, Wi-Fi/network/LMS/MQTT configuration, Bluetooth bonds, the OTA/rollback state
     that is required, boot and recovery metadata. Logs and diagnostics only in bounded RAM buffers (gone after a reboot); an explicitly
     configured external syslog server stays possible. Update installation may keep temporary files on the card while it runs and must clean
     them up reliably; power-loss safety and rollback take precedence over avoiding necessary writes. No audio recording, no playback
     history, no unbounded log files. Checked automatically.
122. **Wizard network step (resolves OPEN_QUESTIONS #78):** the setup wizard gets its own network step so a device can be set up entirely
     over its individual hotspot (choose Wi-Fi, enter credentials, test, explain the network change, handle the lost connection and
     rediscovery, roll back failures with the existing recovery logic). Ethernet users are not led through Wi-Fi steps. The existing network
     state machine is reused.
123. **U-Boot environment (OPEN_QUESTIONS #80/#81):** evaluate libubootenv with a complete image default environment so that two damaged
     copies never produce a generic, unbootable default. Keep the redundant environment; no switch to raw MMC sectors without real-hardware
     validation; never claim U-Boot works on real hardware.
124. **MQTT state (resolves OPEN_QUESTIONS #50):** in the private home network the connected phone's name, the title and the artist are
     visible and published to Home Assistant by default - explicitly wanted, no extra privacy switch for them. On disconnect / end of
     playback the current state is reset correctly; the bridge keeps no playback history (Home Assistant's own history is not the bridge's
     concern).
125. **Firmware licences (OPEN_QUESTIONS #73-#75):** ship only the firmware files each board needs, where that carries no compatibility risk;
     include the licence texts completely; prepare source provision for a later public release; document the export-control and Synaptics
     risks. No publication and no claim of a binding legal clearance.
126. **Code signing (OPEN_QUESTIONS #69, macOS part):** macOS builds, Developer ID signing and notarisation will run on GitHub Actions with the
     owner's existing Apple Developer membership (not Xcode Cloud). Prepare the pipeline and a setup guide; no real certificates, secrets or
     releases yet. The offline RAUC release key is unaffected. Windows code signing stays open.

## Implementation decisions of the final polish package P1 - persistence and card layout (reversible; 2026-11-20; details docs/PERSISTENCE.md)
127. **Fault history in RAM (implements #121, supersedes review L5):** the last 200 faults are kept in memory and mirrored to
     `/run/hifi-bridge/faults.jsonl` (tmpfs, `RuntimeDirectory=hifi-bridge`, `RuntimeDirectoryPreserve=yes`, `--run-dir`): they survive a
     restart of the service, not a reboot. No fsync, no file on `/data`; the file of earlier versions is removed at boot. Long-term fault
     records need the external syslog (OPEN_QUESTIONS #88, #89).
128. **Cleanup of what a power cut leaves behind:** the boot step (`btbridge.storage.boot_cleanup`, before anything reads the data) removes
     interrupted uploads and downloads, a bundle no persistent state references, half-written snapshots and the temporary files of
     interrupted atomic writes (pid-named ones would otherwise accumulate); the bridge start removes only an interrupted upload and an
     unreferenced bundle (a paused download stays resumable until the next reboot; the concurrently running health check's files are not
     touched). A bundle in phase `staged`/`installing` is kept (power-loss safety and retry; OPEN_QUESTIONS #87). Never raises.
129. **RAM-only logs and no core dumps:** journald `Storage=volatile`, `RuntimeMaxUse=16M`, `RuntimeMaxFileSize=2M`, `ForwardToSyslog=no`;
     `DefaultLimitCORE=0` for every service and `kernel.core_pattern=|/bin/false` (systemd-coredump is not installed); every Python unit
     sets `PYTHONDONTWRITEBYTECODE=1`; timesyncd saves the clock every 900 s instead of 60 s (at most 15 minutes behind after a power cut
     without network; every NTP synchronisation also saves it).
130. **No needless boot-FAT write:** `hifi-status.txt` is rewritten only when its lines change (time stamps ignored); before, every boot
     rewrote it because each line carried the current time.
131. **Data partition 256 MiB before growth** (`mke2fs -b 4096 -i 65536`): one bundle of a completely full 384 MiB slot at 2:1
     compression (192 MiB; measured 2.5:1) + the update manager's 16 MiB free-space margin + 8 MiB state = 216 MiB available to the bridge;
     256 MiB gives 225 MiB (measured). A nominal 2 GB card counts as 1.8 × 10^9 usable bytes; the 1092 MiB card image must fit in it and
     the flash tool refuses only smaller media ("smaller than 2 GB" / "kleiner als 2 GB", was 1 GB). The manifest format is unchanged (no
     minimum-size field).
132. **One source of the numbers:** `os/storage.json` holds the layout, the data budget, the allow-list of persistent paths, the units
     allowed to write them and the RAM limits; the image check (`persist.*`, `size.*`), the size report and the tests read it, and
     `tests/os/test_persistence_layout.py` fails when genimage, the defconfigs, the flash tool or docs/PERSISTENCE.md disagree.

## Implementation decisions of the final polish package P2 - U-Boot environment, firmware per board, source provision (reversible; 2026-11-20; details docs/OTA.md 4.1, docs/IMAGE_LICENSING.md 5-7, docs/IMAGE_BUILD.md 10)
133. **libubootenv with a complete image default environment (implements #123, resolves OPEN_QUESTIONS #80):** the target's
     `fw_printenv`/`fw_setenv` (RAUC's U-Boot backend, the only Linux writer of the environment) come from libubootenv 0.3.7
     (`BR2_PACKAGE_LIBUBOOTENV`); the target uboot-tools are no longer installed (host uboot-tools stay for mkimage/mkenvimage).
     `/etc/u-boot-initial-env` = U-Boot's compiled-in default + `BOOT_ORDER=A B`, `BOOT_A_LEFT=3`, `BOOT_B_LEFT=3`, no `hifi_env`
     (`uboot/linux-default-env.txt`, written by post-build.sh), so a Linux-side store with both copies bad writes a bootable environment on
     which boot.cmd fails safe - the same path as U-Boot's own loss. One local patch (`os/br2-external/patches/libubootenv/0001`, via
     `BR2_GLOBAL_PATCH_DIR`): a copy that cannot be read completely counts as invalid instead of failing the whole read (stock 0.3.7 then
     stored the default over the valid copy). The redundant FAT environment stays; raw MMC sectors stay rejected until hardware validation
     (#81). SIMULATED in Docker with the same source + patch compiled natively (`os/tools/build_libubootenv.sh`, 13 cases,
     `os/tools/uboot_env_sim.py`); the real-RAUC suite uses the same tools since P2 (Debian's libubootenv-tool 0.3.5 removed from the
     test image).
134. **Firmware per board (implements #125, OPEN_QUESTIONS #74):** each image ships exactly the radio firmware of
     `board/hifi-bridge/firmware/radio-<compatible>.txt` (path, sha256 or link target, licence tag): the files the kernel requests for the
     boards whose DTBs the image carries (target board + the upstream defconfig's other boards: Pi 3 B/CM3, Pi 400/CM4/CM4S), nothing
     else; post-build.sh prunes and verifies, the image check enforces the list, the boot firmware set and exactly the licence texts the
     kept files need. The Synaptics End-User Software Tool License and `SYN43430*.hcd` (and the byte-identical `BCM43430B0.hcd`) remain only
     in the Zero 2 W image. 90 entries / 2.79 MiB before; 20 / 21 / 26 entries (1.06 / 0.92 / 1.18 MiB) for Pi 3 B+ / Zero 2 W / Pi 4.
135. **Source provision prepared, never published (OPEN_QUESTIONS #75):** `scripts/os_source_bundle.sh <board>` assembles legal-info, the
     pinned Buildroot source, raspberrypi/linux at the overlays' commit `957fc9f9`, the toolchain metadata + runtime licence texts + Bootlin
     source pointers, and the repository at the commit, with `MANIFEST.json`/`SHA256SUMS`, under `.lab/source-bundle/` only.
136. **Incremental rebuild after removing a package (`os_build.sh <board> retarget build ...`):** the target tree, every
     `.stamp_target_installed`, the package file lists and the bridge build directory are deleted so every package is reinstalled into a
     fresh target without recompiling (Buildroot never uninstalls a removed package's files; used for the removed target uboot-tools).
     Release images are still built with `clean` and without ccache (#102).

## Implementation decisions of the final polish package P3 - wizard network step (reversible; 2026-11-20; details docs/NETWORK.md 12)
137. **Place and resume point of the network step (implements #122):** Owner → **Network** → Bluetooth → Lyrion → Player → Done. After the
     account (only the owner may change the network) and before every step that needs the home network (Lyrion discovery, players,
     test sound). The wizard's position is server-side and **RAM only** (`WebUI.wizard_at`, the step shown last; #121: it need not
     survive a reboot, after which the wizard starts at the network step, which shows the network as it is). Every redirect into the
     unfinished wizard (`/`, other pages, `/setup`, after a login - also at another address with a new cookie) goes to the network step
     while a change waits for confirmation, else to the step shown last. Replaces the fixed redirect to `/setup/bluetooth`.
138. **Reuse instead of a second flow:** the step renders the network page's Wi-Fi form (`wifi_join`, without *Forget* and without the
     confirmation dialog, because the change is explained in the page right above *Connect*) and trial card, and its routes
     `POST /setup/network/{wifi,scan,confirm,revert}` call the network page's handlers with the wizard as the return address; *Keep* in
     the wizard continues to the next step. The pending banner on the other wizard pages posts to the wizard routes too (the owner stays
     in the wizard). The network state machine, trials and pending file are unchanged (no bug found).
139. **One automatic scan:** when the agent has no scan result yet and the radio is not a hotspot, opening the step requests one scan
     (as "Search again" would); network.js reloads the page when it is done. Never while the hotspot runs (its start already scans;
     an AP-mode scan may take the hotspot down, hardware item N-3).
140. **Lab device provisioned with a hotspot:** `btkit.appliance_lab --boot-dir` applies the boot partition's provisioning file before
     the SIMULATED network agent starts (the image order: `hifi-bridge-boot.service` before `hifi-netd`); `docker/compose.yml` service
     `appliance-setup` (profile browser, started by `scripts/run_browser.sh`) uses it with `tests/browser/setup-provision.json` (lab-only
     setup code and hotspot password) for the hotspot-only browser test.

## Implementation decisions of the final polish package P4 - lab flake #86 (reversible; 2026-11-21; evidence reports/evidence/flake86_investigation.md)
141. **The integration harness settles the lab players before the first test (resolves OPEN_QUESTIONS #86):** once per process
     `Lab.reset()` unsyncs and powers on the four lab players and calls `Lab.settle_players()`: every player starts the lab's own
     synthetic stream (port 8081 of the runner) until Lyrion reports it playing (`mode play`, elapsed time > 0), then `playlist clear` +
     `stop`. A stream that really starts is the only thing that clears a fade-in Lyrion still holds from a play request that could not
     stream (here: the resume of a stale queue item on reconnect, FINDINGS 13). Squeezelite's log shows the transition of each start; if a
     settle start carried one, a second settle start must have none, otherwise the session stops with a clear error. The settle prints which
     player carried a transition, so the condition stays visible. Not chosen: deleting the persisted queues in the Lyrion entrypoint
     (covers only container creation, not a stop/start or a forgotten player, and would change what the Lyrion-outage scenario exercises),
     `persistPlaylists: 0` or `powerOnResume` without resume in the lab prefs (both differ from a real owner's default Lyrion), sync/unsync
     tricks that replace Lyrion's controller object (internal behaviour), sleeps or reruns. `tests/integration/test_00_lab_settle.py` creates
     a pending fade-in on purpose (unreachable URL on Lyrion's own loopback) and checks that the settle consumes it and the bridge's next
     stream starts without a transition.
142. **The phone's A2DP audio is an Audio/Source, never a local playback stream (G1 real-hardware finding, 2026-11-24):** the appliance
     image (`/etc/wireplumber/wireplumber.conf.d/50-hifi-bridge-a2dp-input.conf`) and the test Pi (`hwkit/pi-setup/`) set WirePlumber's
     documented node property `bluez5.media-source-role = "input"` for `bluez_input.*` (PipeWire 1.2.8/1.4.2 `media-source.c`; WirePlumber
     0.5 `monitor.bluez.rules`). With the default `playback` the node is a Stream/Output/Audio that WirePlumber links to the device's
     own output - nothing to record, and audio on the Pi's headphone jack. Rejected: correcting only the target name (records the stream
     in the lab, but WirePlumber keeps playing it locally), an application-owned null sink + monitor (a second routing policy that
     must out-guess WirePlumber's autoconnect for every new node, and a monitor that would also carry any other audio routed there),
     linking ports by hand with `pw-link` (node/port IDs change per connection, races with WirePlumber). The rule matches by name prefix
     as upstream's example does; only media-source (A2DP/BAP) nodes read the property, so hands-free nodes are unaffected.
143. **Capture target by properties, resolved before every start:** `pcm.find_phone_node()` reads `pw-dump` and takes the node with
     `api.bluez5.address` = the active phone, `api.bluez5.profile = a2dp-source`, `media.class = Audio/Source`, not internal; several →
     the highest `object.serial` (newest connection). No target → no capture child (the reason is shown and logged once); a playback-role
     node is never a target. Replaces the guessed `bluez_input.<MAC_>` (`node_name_for`, wrong: the real name ends in `.2`). `pw-dump`
     is in Pi OS's `pipewire-bin` and in the image (checked by `audio.capture-tools`). `node.dont-fallback`/`dont-reconnect` stay.
144. **One capture worker per streaming phone; the child's stderr is a diagnosis, not noise:** the adapter starts capture once for
     repeated or replayed `pending`/`active`, stops it on `idle`/removal/disconnect/stop, and logs each transport transition once. The
     capture supervisor drains the child's stderr (bounded 2 KiB), logs an exit or stall with its last line, de-duplicates identical
     messages (again every 50th), and reports `status()`; the diagnostics bundle carries it as `audio_capture` (MACs pseudonymised).
     Nothing is written to disk; no audio is recorded.
145. **Test-Pi setup is decided by the boot target, not by `loginctl`:** `setup_test_pi.sh` installs `libspa-0.2-bluetooth`, the role rule
     always, and the WirePlumber seat-monitoring override when the Pi is headless (`systemctl get-default` ≠ `graphical.target`, or
     `--headless`); `--desktop` keeps seat monitoring for a Pi with a local session. `hwkit preflight` checks all of it. The appliance
     image needs no override: its system-wide WirePlumber profile disables seat monitoring (`mixin.systemwide-session`). The Bluetooth
     agent capability passed to `register_agent` is now really sent to BlueZ (was hard-coded; same value `NoInputNoOutput`, no change in
     behaviour). Numeric comparison in the WebUI stays a future, unapproved feature.
146. **Private daily-use pilot on stock Pi OS Lite, provisional and explicitly NOT G1-S (owner decision 2026-11-27; docs/PILOT.md):** the
     bridge may be used privately on the test Pi before G1-S passes, as a **systemd user unit** (`hifi-bridge-pilot.service`, installed by
     `hwkit/pi-setup/pilot_service.sh`, linger so it starts at boot) running the same command as the manual hwkit launch. A user unit, because
     PipeWire/WirePlumber are per-user on this OS; the appliance's system unit stays the image's. Restart always with growing back-off and no
     start limit; watchdog as in DECISIONS #39; tracing, MQTT and ICY stay opt-in/off; no `--boot-dir` (non-fatal permission error, nothing is
     `chmod`-ed); no reboot, unsync or stream restart is ever automated. Install, enable, disable and rollback are idempotent and keep
     `~/bridge-data`, bonds and Lyrion untouched. A passed smoke test means "private pilot ready"; the version stays `0.3.0-dev`; no tag, no
     `main` merge, no claim for the Buildroot image. Reversible: `pilot_service.sh disable` returns to the manual launch.
147. **Experimental live MP3 320 kbit/s CBR stream mode and dynamic now-playing titles (owner request 2026-11-27; docs/MP3_AND_METADATA.md):**
     `stream_format` gains `mp3`, encoded **on the bridge** by the `lame` CLI (LGPL-2.0+; MPEG-1 Layer III, 44.1 kHz stereo, CBR 320, no Xing
     tag), one encoder child per HTTP connection, at most 4, started before the status line (missing binary / full limit = clean `503`),
     bounded queue, killed and reaped on every exit. Served as `.mp3`/`audio/mpeg`, always `200`, no length, no `Content-Range` (a `Range` request gets
     the live stream). **WAV stays the default, FLAC is unchanged, and the mode is labelled experimental until the owner's hardware A/B**; it is a
     bitrate hypothesis for the sync-group stalls, **not** a claimed fix, and G1-S stays open. Without `lame` the mode cannot be selected, and a
     stored `mp3` plays nothing and reports `stream_encoder_unavailable` — never a silent switch to another quality. Titles: AVRCP → `Artist - Title`
     → in-band ICY, with a **second, separate switch `icy_mp3`** (default off) so that a rollback to WAV never changes what legacy players receive;
     `icy_metadata` keeps its WAV meaning and DECISIONS #18 (ICY off by default for untested legacy hardware) stands. ICY blocks count the encoded MP3
     bytes (metaint 8192), carry a title only on change (+ a safety repeat), and clear explicitly (`StreamTitle='';`, because length 0 means
     "unchanged"). No LMS plugin and no additional Lyrion command: Lyrion's own ICY handling updates its now-playing model (INTEGRATION, real
     Lyrion 9.1.2). The Buildroot images carry `lame` (`BR2_PACKAGE_LAME`); the pilot's installer never installs packages itself (`sudo apt install lame`
     is an owner action, `pilot_service.sh mp3-check` measures it). Not verified: Pi 3 B+ CPU/start-up/stall behaviour, Squeezebox Classic, ESP32 and Nest
     displays. Reversible: WebUI → Playback → WAV, both ICY boxes off.

## Owner decisions of 2026-12-14 - factory reset bonds and boot-environment warning
148. **A confirmed factory reset removes ALL Bluetooth bonds of the appliance (owner; resolves OPEN_QUESTIONS #39).** Implementation: every
     reset path (console `factory-reset --yes`, boot request `hifi-recovery`) first stores the request `bond-wipe.json` in the data
     directory; the request is never written by restart, update, password reset, network reset or settings. The bridge service carries it
     out at its next start through BlueZ (`Adapter1.RemoveDevice` for every paired, bonded or trusted device of every adapter), because the
     bond store is root's and neither the reset tool nor the boot step may or can touch it. It then asks BlueZ again and clears the request
     only when no bond is left; until then phones are disconnected, pairing is refused, the UI shows it (DE/EN) and the removal is retried.
     Only an installation started with `--own-bluetooth` (the appliance image's unit) does this; on a shared OS nothing is removed and the
     log says so. Limits: the BlueZ name cache is not touched (#91); bonds of an adapter that is not present cannot be seen; a slot with an
     older version ignores a pending request. Not verified on real BlueZ (gate P8-2).
149. **A reset boot environment is shown on the update page (resolves OPEN_QUESTIONS #79):** only the exact kernel command line token
     `hifi.bootenv=reset` counts; an unreadable command line shows nothing. Display only: no change to boot or slot selection (gate P8-4).
150. **A successful factory reset restarts the running appliance service (owner; resolves OPEN_QUESTIONS #120 and #121).** The service holds
     `service.lock` (says `appliance` or `shared`). A console reset made while it is held writes `reset-finish.json`; on the appliance the
     service sees the finished request and exits with code 75, and the supervisor (`Restart=always`) starts a new one. Before the new process
     reads anything it repeats the deletion, so nothing the old process wrote survives, then removes the bonds (#148) and asks `hifi-netd` to
     apply the default network (`reset`, which is refused while a `network.json` exists). The command waits and prints the new setup code:
     exit 0 confirmed, 1 the reset failed (nothing restarted), 5 the restart was not seen, 6 the pairings are not yet confirmed removed.
     No restart for a cancelled reset, password or network reset, a boot-partition request (handled before the service starts) or a shared
     host (#120: its pairings stay untouched). A completion that fails at start does not loop: the service runs, reports
     `factory_reset_incomplete` and retries at the next start; a failed network reset is reported as `network_reset_pending`. A service
     restart, not a reboot: `hifi-status.txt` and name announcements by other daemons follow at the next boot. Verified only in Docker with
     a stand-in supervisor, fake BlueZ and a simulated network system (gate P8-2).
151. **The WebUI never depends on Bluetooth at start.** A missing `bluetoothd` or adapter no longer ends the service: it runs, reports
     `bluetooth_unavailable` (headline and diagnostics, DE/EN) and retries until the adapter is there. The health check of the FIRST boot of
     an update additionally requires Bluetooth, so an image that lost it still rolls back; an established slot is confirmed without it.
152. **Operator updates use the existing owner WebUI only** (`scripts/ota_push.py`: HTTPS against the device CA, owner password from a
     0600 file or a prompt, one command per step). No new interface on the device. `/api/update` (authenticated) also reports version,
     staged version and last result.
153. **The bridge user is a member of `pipewire`, and a broken audio system is visible** (hardware finding 2026-12-14). The system
     PipeWire socket is `pipewire:pipewire` 0660; `hifi-bridge` was not in that group, so `pw-dump` exited 255 and no audio was ever
     captured while the UI said "Ready". Image user, unit (`SupplementaryGroups`, `PIPEWIRE_RUNTIME_DIR`), an image check and a test with
     the service's uid against a real daemon cover it. A probe (PipeWire reachable, WirePlumber connected; every 60 s, every 10 s while
     failing) reports `audio_unavailable` in headline, diagnostics and `/healthz` (degraded, no restart and no rollback). "ok" does not
     claim that a phone's audio arrives.
154. **Optional numeric comparison, off by default** (owner; #102). `pairing_mode=confirm`: agent `DisplayYesNo`; the owner compares the
     six digits in the WebUI (25 s, one request at a time); PIN, passkey entry and Just Works requests are refused; bonded phones
     reconnect without prompt. BlueZ's agent alone cannot guarantee this: the kernel may finish Just Works without asking any agent
     (`hci_user_confirm_request_evt`, peer without input/output while this side authenticates), so every new bond the owner did not
     allow is removed again and never captured from. Between such a bond and its removal it exists for a moment. The number is held in
     memory only and appears on the owner's page, nowhere else.
155. **The appliance streams MP3 320 kbit/s only** (owner, 2026-12-14; supersedes the appliance default of #18 and #147's "test" status).
     Hardware: WAV did not play on two Squeezelite-ESP32 players (`squeezeesp32 v1.0-500-32`): each reported its decoder finished (`STMd`)
     right after buffering and never `STMs`; exact cause unproved. MP3 was audible on the same group. The image's unit passes
     `--mp3-only`: WAV/FLAC settings (also from backups) move to MP3, titles wanted on WAV stay on (`icy_mp3`), an existing title choice
     is otherwise kept, a new setup starts with titles on and may switch them off (this overrides #18 for new appliance setups; older
     Squeezebox displays with MP3+ICY are untested). A missing `lame` is a visible fault, never a WAV fallback. Lab and self-built
     installations keep WAV/FLAC and the old defaults.
156. **A bonded phone can be switched off without forgetting it** (owner, 2026-12-14). The choice is stored (`device_policy`) and applied
     as BlueZ `Device1.Blocked` (5.79: disconnects, kernel reject list, persisted); the bridge refuses such a phone itself as well
     (connect, agent, capture), so a failed `Blocked` never gives it audio. Switching on lifts the block and connects nothing. BlueZ does
     not lift the block on `RemoveDevice`, so removal and factory reset unblock first. Default on. **Rollback limit:** 0.3.3 and older do
     not know the switch, but BlueZ keeps the block: switch every phone on before going back.
157. **Paired phones and the pairing number over MQTT** (owner, 2026-12-15; extends #36). Two further opt-ins, default off. Phones:
     entity ids from a per-device HMAC, same service path as the web page, deleted only when positively gone. Number: only while a
     request waits, never retained/logged/stored, `expire_after` 30 s; answering stays on the web page. Retained commands are ignored.
     Home Assistant's own history is outside the bridge's reach: documented Recorder exclusion (`docs/MQTT_HOME_ASSISTANT.md`).
159. **Bluetooth link diagnostics through a separate collector** (owner, 2026-12-15). The kernel's BlueZ management events are the only source of a
     disconnect reason, and reading them needs `CAP_NET_ADMIN`; the journal needs the `systemd-journal` group. The bridge process gets neither:
     `hifi-btevents.service` (own user, `AF_BLUETOOTH`/`AF_UNIX` only, no network) listens passively, keeps bounded rings and a file in `/run`,
     and the bridge reads it through the group `hifi-btlog`. Reason is reported as the kernel's class (not the raw HCI code), the initiator only
     with the bridge's own record as evidence, otherwise "unknown". No raw packets (the HCI monitor channel was rejected for that reason).
     Nothing is polled; no default verbose logging. `docs/BT_LINK_DIAGNOSTICS.md`.
158. **Manual bridge gain, default 0 dB** (owner, 2026-12-15). Before encoding, bit-exact at 0, slow boost, limiter at -1 dBFS that
     never attenuates below unity; no automatic gain, no Lyrion volume change. Aggregate level meter opt-in, no audio kept.
159a. **Pairing page: one card per phone, details behind disclosures** (owner roadmap step 2, 2026-12-15). Name, state and the on/off switch are the
     card; rename and forget are separate `<details>`; the Bluetooth address is shown only inside "Rename". No new endpoints, no script,
     no change to the forms' fields. Reversible: markup, CSS and five strings only.
159b. **Pairing page 0.3.8-dev: one row per phone, icons** (owner P1 order, 2026-12-16). The disclosures of 159a were still too tall on a phone,
     so each phone is a single row: state colour, name and state text, the permission switch (`role="switch"` inside the existing
     `/devices/enabled` form) and two 38-40 px icon buttons. Rename uses a small script (`app.js`, no external code) to show the field;
     without it the field is shown, so nothing is lost. Forget is a form with the unchanged confirmation. Header: one scrollable navigation row,
     static on phones. No audio instrumentation or engine change (the crackle observation is deferred, see RELEASE_NOTES "Field observations").
160. **Companion app API: `/api/v1` with scoped, revocable app tokens** (owner task, 2026-12-17; firmware 0.3.9-dev, installed on the owner's Pi
     on 2026-12-17). JSON over HTTPS, `X-Bridge-Token` (leaves `Authorization` to a reverse proxy), scopes `status`, `control`, `manage`. Session cookies
     are ignored there, so a browser cannot be made to act (no CSRF token needed); bodies must be `application/json`. The bridge stores only hashes
     (`api_tokens.json`, 0600, not in backups); a password change, a new setup code, a password restore and factory reset revoke all. The owner lists
     and revokes tokens under Settings, Security. Each token is also bound to the owner password it was made under, so a change by an older firmware
     (other slot) ends it too; tokens made by 0.3.9-dev or 0.3.10-dev are not adopted and the app signs in once again. Tokens do not expire by themselves. The home screen widgets hold their own token without `manage`.
     Contract: `app/docs/API.md`. Reversible: two new modules and one route.

161. **One visual identity for app, web UI and flasher** (owner task, 2026-12-17; reversible). `brand/mark.svg` is the canonical mark: five
     equalizer bars tracing a suspension bridge, crossed by its deck; original artwork, no text, not the Bluetooth mark. It replaces the tweeter
     dome. `scripts/render_brand.py` (standard library only; `--check` pinned by `tests/unit/test_brand.py`) derives the web and flasher
     `logo.svg`, the web PNG icons, the Android adaptive, monochrome and legacy icons (debug: a red dot), and the Windows `.ico` and macOS `.icns`
     of the flasher. The app and its widgets use the colour tokens of `app.css` instead of an indigo seed. iOS icons are unchanged.

162. **Theme architecture and the owner's mark** (owner task, 2026-12-17; replaces the mark and palette choice of 161, reversible). The owner chose
     the supplied mark: five rounded equalizer bars (12/22/32/22/12) over a curved arch with two piers. Bars as specified; arch and piers lowered so that
     nothing overlaps. `brand/themes.json` is the one source of the colour tokens, contrast rules and theme schema for **Spectrum** (default,
     system sans, restrained gradient) and **Classic** (the former cream and brass, serif headings, the same mark in brass); `brand/mark.svg` of the
     geometry. `scripts/render_brand.py` generates the web CSS, script data and header mark, the Dart tokens, the Android resources, the flasher
     tokens and the icons. WebUI and app: Spectrum/Classic/imported theme and light/dark/system, stored per browser or phone, never on the bridge
     (the bridge's light/dark setting is the default for browsers). Imported themes are data: `format` `hifi-bridge-theme` version 1, at most 8192
     characters, exactly the known keys, `#rrggbb` colours, headings `sans` or `serif`, contrast checked; anything else is rejected and Spectrum is
     the fallback. The flasher has Spectrum built in, the launcher icon is always Spectrum (debug: a red dot), widgets follow the app's theme from
     Android 12 on.

163. **Companion sign-in safety** (owner task after an independent review, 2026-12-18; app and allow-list only, no firmware change).
     Tokens are revoked over the old pin or address before a trust or address change drops them, and never sent to the new one. Only the
     bridge's exact 401 ends a sign-in (app and widgets). The WebUI-session fallback for firmware before 0.3.9 is removed: there are no
     public releases that need it, and the app must not keep an owner session; such a bridge is reported as needing an update, and a stored
     session is deleted unused (the bridge ends it by its own timeouts). `api_tokens.json` is on the persistent allow-list (#121).
     Follow-up (2026-12-18): the bridge's 401 shape can be copied by a reverse proxy, so it is not proof. On that shape the app stops using
     the access but deletes and revokes nothing; widgets only stop and ask to sign in. Old tokens are sent only after a saved, non-empty
     `bridge_id` equals the one the old endpoint answers (nothing at all otherwise); a 401 to a revoke is "unconfirmed". The origin
     cannot be authenticated beyond the pin without a new trust design, which is not part of this change (limitation documented in
     app/docs/API.md).

164. **Playback backend boundary** (owner task, 2026-12-19; phase one, no behaviour change). The controller depends on `core/backend.py`
     (`PlaybackBackend`, `Capabilities`, neutral `Observation`, `BackendUnreachable`), not on the Lyrion client; Lyrion's JSON-RPC
     stays in `lms/client.py`. One backend and one (possibly backend-managed group) target per bridge; the backend alone handles
     multiroom/sync. Power, volume and a reported current URI are optional, with conservative ownership rules when absent. No DLNA code,
     UI, settings migration or version bump. See docs/PLAYBACK_BACKEND.md.

165. **Owner app 0.4.0: full management by a separate right** (owner task, 2026-12-22). The app shows the web interface's pages and actions
     natively (no browser redirect). Everything beyond status, pairing and playback target needs scope `admin`: a token of its own that is
     granted only by `POST /api/v1/tokens/admin` with the owner password and an explicit confirmation (same back-off as login, at most 3
     per bridge, stored hashed and bound to the password like every app token), refused by `POST /api/v1/tokens`, never derived from an
     existing token and never given to widgets. `status`/`control`/`manage` are unchanged. The web session's functions are offered under
     `/api/v1/admin/*` with the same handlers; the update bundle (raw stream) and the backup import (bounded JSON) have routes of their own
     that authenticate before reading. Files go through Android's document picker. No migration: the owner signs in again and unlocks
     management once per bridge. See docs/APP_MANAGE_ACCESS.md.
     Follow-up (fix round r1): the 3 places stay and get no expiry. The app asks its own confirmation before granting; a phone that
     already holds the right replaces its own access when granting again, also at the limit, by showing that token (`replaces`; nobody
     else's access is ever displaced); entries are labelled `Hi-Fi Bridge App <random 4-character tag of the installation>`; an unknown
     outcome after the POST is reported as "possibly granted", not as "nothing sent"; the password change keeps the web form's confirmation
     (old password), the document says so.

166. **Release signing infrastructure for 1.0.0-beta.1** (owner task, 2026-12-23; preparation only, no key, signature, tag or release exists).
     `scripts/release_sign.sh` / `os/tools/release_sign.py` are the offline tools (init, resign, sign-manifest, verify, import-public), run in a
     locked-down `btbridge-os` container without network; the guide is `docs/RELEASE_SIGNING.md`. The flash manifest key is the public key of the
     signing certificate (as `UPDATE_TRUST.md` always said); the CA key is not needed for routine signing. The leaf lifetime (default 2 years)
     and `use-bundle-signing-time` are an owner decision, not made. The update check never offers a pre-release version (also without GitHub's
     flag). `os_build.sh <board> --release` (rpi3_64 only, from clean, official trust, fingerprint-checked committed CA) and the release mode of
     the image check are prepared and untested on a real build. A pre-release image says "pre-release, not a stable release". The develop
     version stays `0.3.x-dev` until a separate release commit; the companion app is not versioned or released with the beta. Re-flashing is the
     only way from a development image to an official one (devices trust only their development CA).

167. **Setup wizard without a preferred playback system** (owner task, 2026-12-31). Step 4 is the playback system (Lyrion or UPnP/DLNA,
     equal), step 5 its target; UPnP/DLNA reaches the end without Lyrion. Choosing a system changes nothing; choosing the target saves
     it and activates that system. Search stays explicit (SSDP only on the button). This supersedes "the setup wizard stays Lyrion-first".

