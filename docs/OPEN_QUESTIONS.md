# Open questions and empirical findings

Add numbered items as implementation discovers genuine specification conflicts or test-dependent decisions. Do not ask the owner for every technical implementation detail. Prefer reversible choices and mark them. First known research questions:

1. Which LMS live-stream transport and codec strategy works reliably with synchronized Squeezelite and older physical Squeezeboxes, without a custom plugin?
2. Can AVRCP reliably discriminate media playback vs notifications on the target phones? How must false positives be handled?
3. Can Pause stop audible LMS output promptly despite buffering? Which tested strategy yields the best UX?
4. Can group volume reflect phone volume while maintaining relative speaker levels and preventing loudness jumps?
5. Which Pi boot A/B method actually supports verified rollback for each target board?
6. What is the measured A/B+data+OTA storage requirement — not guessed 32 GB?
7. Which bootstrap authentication method is robust for Ethernet, Wi-Fi setup and headless recovery without universal passwords?

These questions are research tasks, not permission to change accepted requirements without owner approval.

---
## Findings and new questions from Phase 1 (2026-11-15; evidence labels in docs/FINDINGS.md)

1. **LMS live-stream transport (answers Q1 for software players):** WAV/PCM endless HTTP URL via standard JSON-RPC works bit-exact with Squeezelite,
   in sync groups, and for a PCM+MP3-capability emulation; FLAC also works (LMS transcodes for PCM-only players). No LMS plugin needed. Real Squeezebox hardware: UNVERIFIED.
2. **Q2 (AVRCP vs notifications):** only simulated. Core handles AVRCP-present and AVRCP-absent phones; needs real Android/iPhone traces (docs/BLUEZ_ADAPTER_DESIGN.md checklist).
3. **Q3 (Pause latency):** answered for LMS+Squeezelite in software: `drop_restart` silences in 0.06-0.08 s; keepalive 1.6 s. **Owner decision:** keep `drop_restart` as default?
4. **Startup latency ~1.6 s is an LMS/Squeezelite buffering floor** (255 KB threshold). Reducing it would need an LMS plugin protocol handler or accepting a custom setup -
   conflicts with "no custom LMS plugin unless shown insufficient". **Owner decision:** accept ~1.6 s (spec says seconds are acceptable) or authorize a plugin investigation later.
5. **Q4 (volume):** relative `mixer volume +/-N` preserves per-member balance on a sync group (lab). Absolute-volume behaviour of real phones is open. Ceiling (85) and max step (10) are provisional.
6. **Power state:** the bridge wakes a standby target (`power 1`) on takeover but does not power it off afterwards. Is leaving it on acceptable? (reversible choice made: leave on.)
7. **Ownership race window:** LMS has no compare-and-swap; the residual window is observe -> `play` during an intentional takeover. All releases are URL-addressed (`playlist deleteitem <url>`), verified safe against a foreign source.
8. **User pressing Stop in LMS** while the bridge streams is treated as a manual source change (ownership lost, not resurrected) unless an outage was observed since session start.
9. **ICY metadata on WAV** works with Squeezelite; legacy hardware may mishandle in-band metadata on PCM streams -> default **off** (`icy_metadata=False`) until verified.
10. **Slow-clock phones** cause rare ~40 ms silence gaps; resampling-based drift compensation is a possible phase-2 improvement.
11. **Token in URL:** by design it passes through LMS/player logs (LMS playlist holds the URL). Rotation affects only new sessions; a running session continues.
12. Docs inconsistency noted: ACCEPTANCE.md phase-1 item "Android phone and iPhone pair" cannot be done in phase 1 per the owner clarification -> recorded as deferred hardware validation, not a failure.

---
## Resolutions from the phase-1 review (owner + ChatGPT, 2026-11-15) - see docs/DECISIONS.md #15-#21

| Item | Resolution |
|---|---|
| Q3 / finding 3 - pause strategy default | **Decided: `drop_restart`.** `keepalive_silence` remains an option. Still to confirm on hardware (E2 in docs/HARDWARE_VALIDATION_PLAN.md). |
| Finding 4 - ~1.6 s start/resume | **Accepted for now; no Lyrion plugin.** Revisit only if hardware measurements/guest walk-through show a problem. |
| Finding 6 - power state | **Decided: bridge-woken players stay on; the bridge never sends power-off.** Pinned by unit tests. |
| Finding 9 - ICY metadata | **Decided: default off** until real older Squeezebox hardware has been tested (F2). |
| Doc inconsistency (finding 12) | Acceptance wording for phone pairing in phase 1 is superseded by the hardware validation gate (docs/ACCEPTANCE.md). |

Still open (need hardware, none executed): Q2 (AVRCP vs notifications), Q4 (volume), Q1 for real Squeezeboxes, Q5-Q7 (phase 2 topics).

## New questions from the BlueZ/PipeWire preparation (2026-11-15)
13. **PipeWire capture of a phone's A2DP audio:** node name/properties for a phone acting as A2DP *source*, and whether `pw-cat --record ... -` writes headerless PCM
    (0.3.65 has no `--raw`). Alternative prepared: `parec` via pipewire-pulse. -> A3/A4. Fallback if neither is suitable: BlueZ `MediaEndpoint1` + in-process SBC decode.
14. **D-Bus library for the appliance image:** jeepney (pure Python, MIT) was used for the lab-verified backend; its availability/size in a Buildroot image is unchecked.
    The `BlueZBus` interface isolates this choice. Decide in phase 2 once the image toolchain is known.
15. **Is `--experimental` required** for `MediaPlayer1` on the shipped BlueZ version? (A1) Without it AVRCP status/metadata may be missing and fusion must rely on transport + PCM only.
16. **Pairing agent policy** (Just-Works, authorise only inside the 5-minute window or for paired devices): does this work with iOS and Android in practice, including service
    authorisation on reconnect? (B1-B3)
17. **Unknown UUIDs at connect time:** the translator treats a device without a UUID list as a phone. Real behaviour of `Connected` vs `ServicesResolved` ordering needs a real trace (A6/C).
18. **Reconnect semantics after bluetoothd restart** are specified (release, re-register agent, re-sync) but only exercised against the fake (A7).

## New questions from phase 2a (2026-11-15)
19. **Product name and trademarks:** may the product/UI use the word "Bluetooth" (Bluetooth SIG trademark rules)? The UI shows "Bluetooth Audio Bridge"
    and the tagline "Bluetooth to Lyrion"; the logo deliberately avoids the Bluetooth mark. **Owner/legal decision.**
20. **HTTPS for the WebUI:** TLS works with a supplied certificate; how the appliance gets one (self-signed + fingerprint shown by the flash tool,
    local CA, or plain HTTP on trusted LANs) is a phase-2b decision.
21. **PBKDF2 cost on a Pi Zero 2 W:** 200k iterations take ~0.1 s on x86; must be measured on the board (login latency vs. brute-force cost).
22. **MQTT command trust:** commands (pairing, bridge audio, test tone) are accepted from anyone allowed by the broker's ACL. Acceptable, or should
    MQTT control be read-only by default? Current choice: commands on (they cannot touch foreign music), documented.
23. **Real Home Assistant import** of the discovery payloads is not tested (only the documented schema keys and a real broker). A Docker HA test is
    possible later if wanted.
24. **WirePlumber without systemd-logind** (likely in a Buildroot image): 0.4 needs `with-logind = false` or it quits; 0.5 needs
    `monitor.bluez.seat-monitoring = disabled`. Which init system/session setup does phase 2b use?
25. **pipewire-pulse in the image:** `parec` (default, verified on 0.3.65 and 1.4.2) needs pipewire-pulse; without it, `pw-cat --raw` (PipeWire >= 1.x) is the alternative.
26. A rare (1 in ~10 runs) disappearance of pipewire-pulse 1.4.2 during module unload was seen once in the lab; not reproduced in 4 further runs.
    The capture supervisor retries, but a process supervisor must restart pipewire-pulse on the device.

## Status after the phase-2a review and follow-up package (2026-11-15)
* #19 trademark: **decided provisionally** - product name "Hi-Fi Bridge", "Bluetooth" only descriptive, no Bluetooth logo (DECISIONS #34);
  trademark/qualification questions remain open **before any public release**.
* #20 HTTPS: **implemented** (docs/LOCAL_ACCESS_TLS.md); fingerprint display by the flash tool remains phase 2b.
* #22 MQTT commands: **decided** - read-only default, separately enabled controls (DECISIONS #36).
* #23 real Home Assistant: **done** - 7/7 tests against HA 2026.11.1.

## New questions (follow-up package)
27. **Development host: Docker's data filesystem is full** (`/dockerfs/daemon-data`, 100 %). Non-root containers (LMS, and very likely the owner's
    other services such as Postgres) fail to write; fresh `apt` inside Debian 12 images fails (truncated downloads look like "invalid signature").
    The lab LMS was moved to the host filesystem. **Owner action needed:** free space; my request to delete my own dangling images was denied.
28. **HSTS** for the WebUI: off for now (a broken local certificate + HSTS could lock the owner out). Enable after field experience?
29. **openssl CLI on the appliance** is needed for certificate management (the stdlib cannot create certificates). Confirm in the Buildroot
    package set, or switch to a small dependency later.
30. **mDNS: own responder vs. avahi** in the image. The own responder is tested against Avahi and has no dependencies; avahi has per-interface
    answers, IPv6 and broader field experience. Decide with the 2b init/network design (`--no-mdns` exists).
31. **Orphaned Home Assistant entities** of earlier instances (other instance id, e.g. after a factory reset) stay retained at the broker; the
    bridge can only clean its own topics. Offer a "remove from Home Assistant" action before reset?
32. **Lab images on Debian 12**: currently cannot be rebuilt (see #27); consider moving lab images to Debian 13 once rebuilding is possible.
33. **Accessibility:** automated (axe-core, keyboard-only journey, accessibility tree) is green; a manual screen-reader pass (VoiceOver/TalkBack)
    on real phones is still needed.

## Stabilisation package (2026-11-16)
34. **Stuck digital silence on capture:** the no-data watchdog restarts a capture child that delivers *nothing*, but not one that delivers
    only silence. Should the bridge restart capture after N s of digital silence while AVRCP reports "playing"? Decide from real traces
    (hardware A3/A4, C1/C2) - a quiet passage must not trigger it (track bab_quiet_passage).

## Status after the stabilisation package (2026-11-16)
* #28 HSTS: **decided** - off by default (DECISIONS #48); regression-tested.
* #29 openssl on the appliance: **checked** - Buildroot 2026.02 libopenssl 3.6.2 (Apache-2.0) + `BR2_PACKAGE_LIBOPENSSL_BIN`; allowed (DECISIONS #50).
* #30 mDNS: **decided** - Avahi preferred (DECISIONS #49); Avahi backend implemented and interop-tested; built-in responder as fallback.
* #24/#25 PipeWire in the image: **researched** - Buildroot 2026.02 ships PipeWire 1.2.8 / WirePlumber 0.5.10 and **no `parec`** without the
  pulseaudio package -> automatic capture tool choice picks `pw-cat --raw`. Init system/logind remain a 2b decision (docs/PHASE2B_PLAN.md).
* #32 lab images: **resolved** - all images rebuilt from scratch on 2026-11-16 (scripts/build_images.sh).
* #27 Docker disk: **resolved by the owner** (102 GB free on 2026-11-16).

## Added by the phase-2b preparation package (2026-11-16)
35. ~~brcmfmac firmware licence~~ **largely resolved by package 6** (docs/IMAGE_LICENSING.md, read from the hash-verified archives): the
    Raspberry Pi boot firmware and the Broadcom/Cypress/Synaptics radio firmware may be redistributed publicly **unmodified, with their
    licence texts, only for Raspberry Pi hardware** (DECISIONS #103). Remaining owner items: #73-#75.
36. **Firmware/DTB updates:** the boot partition (firmware, DTB, overlays, U-Boot) is shared by both slots and not A/B. Freeze it per release
    line, or design a two-phase update? (PHASE2B_PLAN §6)
37. **vfat in-place overwrite:** scrubbing assumes vfat keeps the clusters on a same-length in-place write. Verify on a Pi (G2 P6-3).
38. **Release CA:** who creates it, on which hardware token, and the rehearsal (G4 K-1). Until it exists, "official" trust cannot be built.
39. ~~**Factory reset and Bluetooth pairings**~~ **resolved by DECISIONS #148** (owner, 2026-12-14): a factory reset removes ALL
    Bluetooth bonds of the appliance. Real BlueZ behaviour stays HARDWARE-PENDING (gate P8-2). Open rest: the BlueZ name cache (#91).
40. **Revocation:** no CRL; a compromised key is handled by shipping a new keyring. Is that enough for v1? (UPDATE_TRUST §5)
41. ~~Project LICENSE file~~ **resolved by DECISIONS #72** (official AGPL-3.0 text; `HIFI_BRIDGE_LICENSE_FILES` set).

## Added with the central Git server and the GitHub migration (2026-11-17)
42. ~~CI on the GitLab server~~ **resolved by DECISIONS #70:** GitHub Actions is the CI; the existing workflow runs there.
43. **Source availability for AGPL/GPL:** the WebUI now links the repository in every footer (DECISIONS #72); this is sufficient for the
    bridge's own code once the repository is public. Still open before a public image: source tarballs per GitHub Release (so the offer
    matches the exact running version) and the GPL/LGPL written offer for the image's components (G4 L-1).
44. **Actions minutes of a private repository** (moot once the repository is public: standard GitHub-hosted runners are free): one full CI run uses about **1 runner-hour** (measured on the first GitHub run:
    13 jobs, ~54 job-minutes, ~60 billed minutes, ~22 min wall time; integration and coverage take ~18-20 min each, see
    docs/REPOSITORY.md §3). Documentation-only pushes are skipped. If the plan's monthly minutes are not enough: run the heavy
    suites (Home Assistant, browser, coverage) only on `main`, pull requests and manual dispatch? Owner decision.
45. **Update check while the repository is private:** devices fetch official bundles from GitHub Releases without credentials. A private
    repository's releases are not reachable anonymously, and a device must never carry a GitHub token. The update check therefore works
    only once the releases are public (G4). Alternative: a public release-only repository. Owner decision before G4.

## Added by the demo and public-readiness package (2026-11-17)
46. **Private information in the immutable Git history** (found by the publication check; agents must not rewrite history, #69): the owner's
    name and e-mail (commit identity and docs, by design), the private GitLab domain `git.cativa.net` (8 files and commits since #69), the
    local user name in one old report path, and 46 commit messages with Claude session links. None is a credential (Gitleaks clean). Accept
    as is, or the owner rewrites history before publishing (force-push to a fresh repository). Owner decision before the visibility change.
47. **GitHub settings to switch on when going public** (owner, repository settings): private vulnerability reporting (SECURITY.md relies
    on it), "require approval for workflows from outside collaborators", branch protection for `main` (and `develop`), Dependabot alerts,
    secret scanning with push protection.
48. ~~**Unpinned Lyrion image:**~~ **resolved by DECISIONS #80** (9.1.2 + digest). lab and demo use `lmscommunity/lyrionmusicserver:stable`; pin a version (e.g. the tested 9.1.x tag) for
    reproducible CI once the tag naming is confirmed.
49. ~~**Demo volume:**~~ **resolved by DECISIONS #81** (rooms at 75). Lyrion starts new players at volume 50, which is quiet in the audio monitor; the monitor has its own listening level.
    Should the demo preset the rooms higher? (cosmetic)

## Added by package 1 - review fixes (2026-11-18)
50. ~~**Privacy of MQTT state:**~~ **resolved by DECISIONS #124** (phone name, title and artist stay published by default, no extra switch;
    the bridge clears them on disconnect and on a clean stop, keeps no playback history). Original question: the bridge publishes the connected phone's name and the track title as **retained** MQTT state, readable by
    every broker subscriber and stored in Home Assistant's history. Keep, make it an opt-in setting, or publish without retain? (Logs,
    syslog and the diagnostics bundle now use salted pseudonyms `dev-<8 hex>` for MAC addresses and leave phone names out.)
51. LMS player IDs look like MAC addresses and are now pseudonymised in logs as well. Should player IDs stay in clear for debugging?
52. The new global login-failure budget (50 failures, then up to 60 s delay) can slow the owner during a distributed guessing attack.
    Accept or tune?
53. A player that reads nothing for 60 s is dropped by the stream server; a pause at LMS longer than 60 s therefore starts a fresh bridge
    session on resume. Validate on hardware (E2).
54. Capture restart back-off (4 fast retries, then doubling up to 5 s) - measure against the real PipeWire BlueZ node on the Pi (A3/A4).
55. A device CA regenerated after a torn write (power cut during first boot) has a new fingerprint, so the owner must trust it again.
    Accept, or keep a backup copy of the CA?
56. An unreadable configuration now makes the service fail at start (systemd restarts it; the log names the reason) instead of silently
    resetting the device. Should the reason also go into `hifi-status.txt` on the boot partition?

## Added by package 2 - demo and entry points (2026-11-18)
57. **Image pin updates:** enable Dependabot for the Docker ecosystem (proposes digest bumps as pull requests), or keep manual updates via
    `scripts/image_pins.sh`? Owner decision together with #47.
58. Engine 29 with Compose 2.21-2.23 was not tried; the stated Engine-29 minimum (2.24.5) is the lowest release tested there.

## Added by package 3 - network management (2026-11-18)
59. **Fallback NTP server:** keep `pool.ntp.org` after the DHCP-provided servers, use none, or make it an owner setting?
60. **Devices without internet never sync time:** certificate validity is judged by the device clock, so browsers may see an expired
    certificate after ~13 months. Options: a time hint from the owner's browser or from Lyrion, or manual renewal.
61. Do phones need a "stay connected without internet" hint on the hotspot page? Depends on hardware test N-5.
62. More than one saved client Wi-Fi network in V1 (today one, DECISIONS #88)?
63. Should `hifi-bridge.service` declare `Wants=hifi-netd.service` (today independent; the WebUI shows the agent as unavailable)?

## Added by package 4 - OTA update management (2026-11-19)
64. A health failure on an **established** slot currently leads to a rollback via U-Boot's boot-count after three boots. Keep, or never
    roll back an established slot automatically?
65. Should a factory reset also remove RAUC's slot status (`slots.json`)?
66. Payload integrity of an uploaded bundle is checked only at install time by dm-verity (RAUC's inspection accepts a payload byte changed
    after signing). Acceptable, or additionally hash the payload against a signed checksum before staging?
67. One large upload occupies one of the 64 WebUI connection slots for its duration. Acceptable for V1?

## Added by package 5 - flash tool (2026-11-19)
68. **Reverse-DNS namespace** for the polkit action and app IDs: currently `io.github.iskaron.hifibridge` (action
    `io.github.iskaron.hifibridge.flash.write`). Keep, or a project domain?
69. **Code-signing certificates** - **macOS resolved by DECISIONS #126** (GitHub Actions with the owner's Developer ID; pipeline and guide
    prepared, docs/MACOS_SIGNING.md; certificates and secrets are the owner's step). **Windows (Authenticode) still open.** Original question: for Windows (Authenticode) and macOS (Developer ID + notarisation): who obtains them and at what cost? Without
    them Windows SmartScreen and macOS Gatekeeper warn or block.
70. Should the elevated helper also verify the manifest **signature** itself? Today it checks the image hash against the manifest the GUI
    verified (the image is the user's choice either way).
71. Installing the device CA on the owner's computer: the tool saves the verified certificate and shows the fingerprint; there is no
    automatic installation into OS or browser trust stores. Enough for V1?
72. Is an AppImage wanted for Linux? It conflicts with polkit's exact-executable-path rule (today: tarball + `install.sh`).

## Added by package 6 - Buildroot development images (2026-11-19)
73. **Export control:** the Broadcom licence (§7.1) names embargoed destinations. Does a public download page need a notice or restriction?
    *P2 (2026-11-20):* clause and the unchanged exposure after per-board pruning documented (docs/IMAGE_LICENSING.md 7); still the owner's /
    legal review before any public download (gate L-3). Open.
74. **Synaptics Bluetooth licence (Zero 2 W `SYN43430*.hcd`)** can be terminated by Synaptics by written notice. Accept, or prune the firmware
    per board so the Pi 3 B+/Pi 4 images do not carry it (and document the Zero 2 W risk)?
    *Partly resolved by DECISIONS #125/#134 (P2):* pruned per board - the Pi 3 B+ and Pi 4 images carry no Synaptics Bluetooth file (also not
    the byte-identical `BCM43430B0.hcd`) and not the tool licence; the Zero 2 W risk is documented (docs/IMAGE_LICENSING.md 7). Still open:
    whether the Zero 2 W stays a supported board under a revocable licence (owner).
75. **Release source obligations:** the prebuilt DT overlays come from raspberrypi/linux `957fc9f9`, not our kernel commit `21b41014`;
    `make legal-info` does not save the Buildroot source itself and lacks the Bootlin toolchain licence files. All three must be added to a
    release's source bundle (G4 L-1).
    *Prepared by DECISIONS #135 (P2):* `scripts/os_source_bundle.sh` assembles all three plus legal-info and the repository with a hashed
    manifest (run once for rpi3_64, docs/IMAGE_BUILD.md 10). Open: hosting / written offer (#96) and mirroring Bootlin's sources.
76. ~~**Partition sizes (cannot change after the first flash)**~~ **resolved by DECISIONS #120** (owner, 2026-11-20): boot 64 MiB, slots
    384 MiB, data 256 MiB before growth (measured minimum, docs/PERSISTENCE.md 2.1), 2 GB target card, 16 GB recommended. Implemented in
    the final polish package P1 (`os/storage.json`, genimage, defconfigs, image check `size.*`, flash tool `MIN_BYTES`).
77. ~~machine-id on a read-only `/etc`~~ **fixed** (networkd drop-in `DUIDType=link-layer`, image check `network.dhcp-duid-link-layer`; in
    images built after 2026-11-19, the package-6 evidence images predate it). Original finding: `/etc/machine-id` is empty, so each boot gets a transient id; networkd derives its DHCP DUID from
    it, so DHCPv6 leases (and DHCPv4 with a DUID-based client id) may change on every boot. Open only: whether other users of the
    machine id (journal directory names, D-Bus) need a persistent id under `/data`.

## Added by package 7 - final QA (2026-11-19)
78. ~~**Wizard network step:** network settings are reachable before setup via a link (DECISIONS #105). Is a dedicated network step in the
    setup wizard wanted instead?~~ **resolved by DECISIONS #122 (owner), implemented in P3 (#137-#140, docs/NETWORK.md 12).**
79. ~~Show a boot with a reset U-Boot environment (`hifi.bootenv=reset`) on the update page?~~ **resolved by DECISIONS #149** (owner,
    2026-12-14): warning on the update page; display only. Gate P8-4.
80. ~~Switch the image to libubootenv with `/etc/u-boot-initial-env` as its default~~ **resolved by DECISIONS #123/#133 (P2):** libubootenv
    0.3.7 + one patch, `/etc/u-boot-initial-env` = U-Boot's default + fail-safe slot state. Evidence (SIMULATED, image check of all three
    boards and tests/os): 13 corruption cases on the image's own copies; both copies bad -> `bootcmd=bootflow scan`, fail-safe boot; the
    previous images' uboot-tools 2025.10 stored `bootcmd=bootp; ... root=/dev/nfs ...` in that case and did not return on a short copy.
    Real U-Boot/FAT behaviour stays HARDWARE-PENDING (gate P3-1, P3-12, P3-13). Original question: switch the image to libubootenv with
    `/etc/u-boot-initial-env` as its default, so a Linux-side write with both env copies bad cannot produce uboot-tools' generic default
    (`bootcmd=bootp`, an unbootable card)?
81. Store the U-Boot environment in raw MMC sectors in the 4 MiB gap instead of FAT files (no FAT writes on every boot)?
    *Kept open (DECISIONS #123, P2):* raw sectors would avoid the FAT driver (directory/FAT sector updates on every boot and the short-file
    case of docs/OTA.md 4.1) and the boot FAT writes, but they need `CONFIG_ENV_IS_IN_MMC` + offsets agreed between U-Boot, `fw_env.config`,
    genimage (the gap must never be overwritten by the flash tool or a repartition) and the SD card's own behaviour on small in-place
    writes - only real cards and real power cuts can show whether that is safer. Decide after G2 P3-5/P3-6/P3-13 on the FAT variant.
82. The saved environment pins `serial#`, `usbethaddr`, `fdtfile` of the first Pi the card booted in. Reset them when a card moves boards?
83. Can removing a real BlueZ node under capture upset PipeWire 1.2.8 the way `unload-module` crashes pipewire-pulse 1.4.2? (hardware A3/A4)
84. If pipewire-pulse is ever shipped on the appliance, should it be supervised/restarted? (today not shipped; OPEN_QUESTIONS #26 moot)
85. Root cause of Docker dropping multicast on internal networks (host firewall not inspected); report upstream?
86. ~~**Lab flake `test_end_to_end_bit_exact[wav]` as the first test after a lab recreate**~~ **resolved (P4, 2026-11-21, harness;
    DECISIONS #141, evidence `reports/evidence/flake86_investigation.md`).** Cause, reproduced and confirmed by experiment: Lyrion
    resumed a stale queue item (an old bridge URL in `.lab/lms-config/prefs/clientplaylist_<mac>.m3u` with `playingAtPowerOff: 1`, left by
    the player-outage scenario) with a 1 s fade-in when the player connected to the recreated Lyrion; the URL could not be streamed, and
    Lyrion keeps a requested fade-in until a stream really starts, so the first test's stream faded in (`strm s ... transition type: 2`)
    and could not be aligned. Cold labs before the fix: stale state 6/6 failed, fresh 5/5 and stale-without-`playingAtPowerOff` 3/3 passed;
    warm lab with an injected unreachable play request: with fade-in 3/3 failed, without 3/3 passed. The same fade-in is in the logs of the
    two package-2/3 full-run failures of 2026-11-18 (gain 65536 there too); the `c76c541` volume cause was real but a second one. Fix:
    `Lab.settle_players()` starts and stops one stream per player before the first test and verifies that the next start has no
    transition (after the fix, cold labs: stale 6/6 and fresh 6/6 passed; three full suites from cold labs 56/56 each). Product impact: see #99. Original observation (final run 2026-11-20): 0 aligned
    blocks, `first_stored_frame` 250, gain 65536, a stale bridge URL resumed on reconnect; 3/3 green warm, green in CI (fresh state).

## Added by the final polish package (2026-11-20)
87. **Staged update bundle across a reboot** (P1, docs/PERSISTENCE.md 5): a verified bundle waiting for the owner's "install" (phase
    `staged`, up to ~192 MiB) and the bundle of an installation cut by a power cut are kept across a reboot, so the owner can install or
    retry without uploading again; every other staging file is removed at boot. Should a staged-but-not-installed bundle rather be dropped
    at boot (stricter reading of DECISIONS #121, the owner uploads again)?
88. **External syslog for the whole system:** the bridge forwards its own log over TLS syslog (bounded in-memory queue, never spooled).
    The journal of BlueZ, PipeWire, RAUC and the kernel is not forwarded. A journald forwarder (`systemd-journal-upload`, or an
    rsyslog/syslog-ng client reading the journal) would do it without writing to the card; not built (no new V1 feature). Wanted?
89. ~~**PRODUCT_SPEC wording:**~~ **resolved:** the owner's rule #121 (logs and diagnostics only in RAM) supersedes the old line; PRODUCT_SPEC
    updated with a reference to #121. Original: PRODUCT_SPEC ("mostly RAM logs with persistent critical fault history") predates DECISIONS #121; the
    fault history is now RAM-only (kept across a service restart in `/run/hifi-bridge`, lost on reboot; DECISIONS #127). Update the
    PRODUCT_SPEC line accordingly?
90. **Write volume per update and per flash:** RAUC writes the whole 384 MiB slot image (it is not known whether RAUC 1.13 skips the
    empty blocks of an ext4 image on a block device - check on hardware, gate P3); the flash tool writes and reads back all 1092 MiB
    of the card image, including the empty slot B (correct and simple; skipping zero areas would need a discard plus a zero read-back).
91. **BlueZ name cache:** `/var/lib/bluetooth/<adapter>/cache/` (persistent, BlueZ-managed) gets an entry for every phone that connected,
    paired or not; small (a few hundred bytes each) but not bounded by the bridge. Prune entries of unpaired devices at boot?
92. **macOS helper signature check** (DECISIONS #126, docs/MACOS_SIGNING.md 5): should the GUI verify the bundled helper's code signature
    (same Team ID, `codesign --verify -R`) before elevating it, and refuse to run from a user-writable location outside App Translocation?
    Today the helper is protected by the bundle seal, Gatekeeper and the admin prompt only.
93. **libubootenv patch upstream:** our patch (a short/unreadable redundant copy is treated as invalid, DECISIONS #133) fixes a real data-loss
    path in stock libubootenv 0.3.7 (upstream master unchanged). Submitting it upstream is a publication - may the patch be sent to the
    libubootenv maintainers (author identity as in the patch)?
94. **Boards outside the target list in the images:** the upstream defconfigs also build DTBs for the Pi 3 B and CM3 (rpi3_64) and the
    Pi 400, CM4 and CM4S (rpi4_64), so their radio firmware stays (DECISIONS #134; for the Pi 4 image this is the only Synaptics-licensed
    file: `brcmfmac43456`). Drop those DTBs and their firmware (only Pi 3 B+, Pi 4 B, Zero 2 W boot), or keep them as unsupported but working?
95. **Prebuilt DT overlays:** keep the 358 `overlays/*.dtbo` of rpi-firmware (their source is raspberrypi/linux `957fc9f9`, ~250 MB extra per
    source bundle), build them from our kernel tree, or drop them (our `config.txt` uses none; a HAT EEPROM could request one)?
96. **Hosting of the source bundles:** a legal-info source bundle is ~1 GB per board and release. Publish it next to each release (GitHub
    Release assets, separate storage) or give a written offer (OPEN_QUESTIONS #43)? Who keeps the Bootlin toolchain sources mirrored?
97. **Finding the device after the hotspot (P3, DECISIONS #137):** the network step tells the owner to open `http://<name>.local/` or the
    address the router lists. Some phone browsers (notably older Android versions) do not resolve `.local` names, and the device's new DHCP
    address is not known before the switch. Is the router's device list acceptable as the fallback, or should the hotspot page later
    show the address the device had on the home network (it learns it only after joining - today shown after an unconfirmed trial)? Real
    phones: hardware items N-2/N-5. A QR code with the address was not added (no existing page has one; no new V1 feature).
98. **The 3-minute confirmation window from the hotspot (P3):** it starts when the agent applies the change and includes the association
    (seconds), the owner switching the phone's Wi-Fi, opening the address and logging in again (cookies are per host). Enough for an owner
    on a phone, or should a trial started from the setup hotspot get a longer window (a reversible constant, `netmanager.TRIAL_S`)?
    Not changed without a real-phone measurement.

## Added by the final polish package P4 - lab flake #86 (2026-11-21)
99. **Lyrion keeps the released bridge item in its persisted queue (real installations too):** the bridge releases with
    `playlist deleteitem <url>` (URL-addressed, DECISIONS/FINDINGS 3); Lyrion 9.1.2 removes the item from the live queue but does not
    rewrite `prefs/clientplaylist_<mac>.m3u` for that command (it is not in Lyrion's list of queue-saving commands; observed in the lab
    after a fresh start and one bridge session). After a Lyrion restart the player's queue therefore shows the old "Bluetooth" item again,
    and if the player had been disconnected or switched off while the bridge played (`playingAtPowerOff`), Lyrion tries to resume it on
    reconnect with a 1 s fade-in. With a running bridge the stream server rejects the old URL (INTEGRATION, warm lab, 3/3: old session
    -> 410, `stale_rejected` +1, no audio served; an old token would get 403), the request fails before streaming, Lyrion keeps the
    fade-in pending, and the bridge's next stream on that player started with `transition type: 2` (3/3): the guest's first second
    fades in (FINDINGS 13; no latency change measured: first output 1.51-1.62 s either way). Harmless for audio (no data lost), cosmetic in Lyrion's UI. Options: (a) accept and document (current state);
    (b) after a release that left the queue empty, also send a queue-saving command - but `playlist clear` is not URL-addressed and could
    remove an item someone added in the same instant (ownership rule), so not done; (c) report upstream (adding `deleteitem` to the
    queue-saving commands is a one-line Lyrion change) - a publication, needs the owner. Real players/Lyrion installations: hardware gate.

## Added by the G1 PCM-ingress repair (2026-11-24)
100. **Transport acquisition in the input role (hardware):** with `bluez5.media-source-role = input` nothing consumes the phone's node
     until the bridge's capture starts on `pending`; PipeWire then acquires the transport on node start (`media-source.c` `do_start`).
     Whether every phone (Android/iPhone) tolerates that delay, and whether BlueZ ever times a `pending` transport out before it is
     acquired, can only be seen on hardware (G1-R). If it fails: keep a capture consumer attached for the whole connection instead.
101. **The image's PipeWire instance for the bridge user:** the image runs PipeWire/WirePlumber system-wide (`pipewire.service`), and
     the bridge (user `hifi-bridge`) must reach its socket for `pw-dump`/`pw-cat`; the role rule and the 44.1 kHz clock are now in the
     image. Access rights and the system-wide vs. per-user choice remain OPEN_QUESTIONS #24/#25 until the image boots (G2).
102. **Authenticated pairing with numeric comparison** (owner idea, G1 day): the WebUI would show the 6-digit code to the owner. Not
     approved and not built; the agent capability parameter now reaches BlueZ, so a later `DisplayYesNo` agent is a contained change.
103. ~~**Lab: integration tests lose audio after days of lab uptime**~~ **fixed (harness, 2026-11-24):** four radio/guest-flow tests failed
     ("audible_fraction 0.78-0.94"), also on the unchanged code of `b648936`. Cause, shown by experiment: `btkit.analyze.load()` parsed
     the player's whole capture history (281 MB PCM + 43 MB index after three days: 3.07 s holding the GIL), so the synthetic radio served
     by a thread of the same test process fell behind real time and the player went silent (threads stalled up to 0.44 s, radio silent
     for 4 s); the tests evaluate `lab.capture()` before `time.time()`, so the window contained that silence. Fix: `load()` reads only the
     requested window (binary search in the time-ordered index, a ranged read of `pcm.raw`); equal to the full parse
     (`tests/unit/test_capture_load.py`), milliseconds for a window of a 3-hour history; the four tests then passed 3 x 3 against the
     same, still growing capture (304 MB). The capture volume itself still grows until `scripts/lab_down.sh`; a size cap was not added.

## Added by the G1 stream-silence investigation (2026-11-25; docs/STREAM_TRACE.md, reports/G1_STREAM_SILENCE.md)
104. **LMS treats the endless WAV stream as a finite 6.8-hour file** (INTEGRATION, LMS 9.1.2: `status` reports `duration` 24347.9 s for
     our URL). Source: the WAV header's 0xFFFFFFFF data size (scan) and our `Content-Range: bytes N-4294967294/4294967295` on every
     Range request, which LMS takes as the content length and marks the song `isLive(0)` (`Slim::Player::Protocols::HTTP::parseDirectHeaders`
     / `parseHeaders`). Consequences seen in LMS's code: `_RetryOrNext` re-streams only live items of unknown duration after an
     unexpected end-of-stream; the UI shows a 6.8 h track. NOT shown to cause the G1 silence (the lab recovery worked with it). Not
     changed: a `/*` complete-length or no Content-Range alters what LMS and the players do with Range (FINDINGS 2 bit-exactness) and
     needs its own lab validation and owner approval.
105. **G1-S: 10-15 s group silence on the real Pi, recovered by a new `GET … 206`** - cause NOT yet identified. The bridge's code
     serves every request correctly (UNIT/INTEGRATION, `tests/unit/test_stream_continuity.py`, `test_14`); the lab reproduces the exact
     signature when one sync-group member stops taking data for ~20 s and reconnects (LMS stops reading for the whole group, then
     restarts the stream). Next evidence: the opt-in trace on the Pi (`HIFI_STREAM_TRACE=1`) during an outage, plus whether the Pi and
     each member are on Wi-Fi. Gate G1-S stays **not passed** until several minutes of uninterrupted music are confirmed by the owner.
     **Update 2026-11-25 (three-room trace, reports/G1S_THREE_ROOM_STALLS.md):** mechanism identified, trigger not. The Pi trace shows
     Lyrion's sync-group rebuffering (any member's output underrun pauses all rooms; after 30 s Lyrion gives up and re-requests the
     stream at the frozen elapsed offset), reproduced in the lab by stalling one member's data connection; the bridge delivered live
     audio throughout. Open: WHICH member underruns and why (three rooms fail at 24-36 s after every start; esparagus-01 + Küche ran 11
     min). Next evidence: docs/HARDWARE_TEST_PROCEDURE.md section 7 (Lyrion `player.source` INFO names the member; A/B groups). No
     bridge change is justified by the evidence so far (no blind reconnects, no larger lead without a measured trigger).
     **Update 2026-11-25 (round 2, four Pi runs, reports/G1S_ROUND2_ANALYSIS.md):** after Arbeitszimmer's Pi was power-cycled the 25-s stalls
     disappeared (three rooms: 605 s, one 6 s group dropout, Küche the first underrun, bridge writing at full rate). Working hypothesis
     H-A for tests 1-3 (Inferred, not measured): Arbeitszimmer accepted audio but did not play it. Still open: why Küche underran in test 4
     (and first in tests 1, 3), whether the target change at t=341 matters, who the sync master was in tests 1-3. The 2^32 range of tests 2/3 is
     explained (Lyrion's time clamped at the duration; not a bridge value). Next: docs/HARDWARE_TEST_PROCEDURE.md section 8.
     **Update 2026-11-26 (runs 6-11, reports/G1S_ROUND3_RUNS_6_11.md):** H-A is **not** a general explanation - runs 6, 9, 10 and 11 had no
     Arbeitszimmer and still show `WAITING`/`STUCK`; it stays unproven for tests 1-3 and is not the root cause of anything. Solo rooms
     (runs 7, 8) are clean; every two-room group so far had at least one event (run 10: underrun + a separate 5-sample `STUCK`; run 11:
     startup `STUCK`/restart/member `DISC`, then a 5 s `WAITING` at t=433, then 25 m 37 s clean). Two-room runs are *not* G1-S. Open: why a
     member underruns/stalls (run 10 underrun: Wohnzimmer, Lyrion-confirmed; run 11: no Lyrion log yet). Gate G1-S stays open.
106. **Lyrion gives up a rebuffer within 0.3 s when members refill at different times** (STATIC, Lyrion 9.1.2 `Player.pm` l.1127-1181; one Pi
     observation; not lab-reproduced): `bufferStarted(0)` after a member's refill makes the next `_buffering` tick take the 30-s give-up
     branch immediately. Consequence for a live source: a group rebuffer ends in a stream restart **when the members refill at different
     times**. Falsifier: a lab group with one member of a clearly different buffer size does *not* restart after a stalled member recovers
     within a few seconds. **Update 2026-11-26:** Run 10's rebuffer (Wohnzimmer underrun 09:04:46.6) had both members ready within 3.4 ms
     (09:04:50.0872 / .0906) and recovered on the *same* GET - consistent with the condition above, not with "every rebuffer restarts".
     Not changed.
     A larger `lead_in_ms` could shorten every rebuffer (the 5-s refill threshold could be met from the ring) at the cost of latency;
     decide after run 5 (HARDWARE_TEST_PROCEDURE section 8).
107. **Owner-defined pairing code** (feature B): a fixed code typed on the phone is not possible with SSP (the displaying side generates the
     passkey); only legacy-PIN pairing with SSP off, which is a global downgrade. See docs/PAIRING_CODE_FEASIBILITY.md; owner-approval
     in the WebUI recommended; prototype with Pixel + iPhone needed first.
108. **WebUI audio-stall alert** (feature A): design in docs/STALL_ALERT_DESIGN.md, not implemented; owner decision on scope and MQTT.
109. **Run 10/11: listening report vs. logged group pause** (2026-11-26): Lyrion `waitingToPlay` is a group state (STATIC: `BUFFERING`/
     `WAITING_TO_SYNC`, entered after an underrun via `_Rebuffer`, which pauses the group). Run 10 logged 3.44 s and run 11 a 5 s pinned-time
     `WAITING` while the operator reported no audible dropout. Unresolved; the Lyrion log for those minutes (run 11: 14:26:12) decides.
     Falsifier of the technical reading: no group state change in that log. Until then neither the listening result nor the trace rule is
     adjusted, and neither run counts as a strict pass.

110. **Pilot service on the real Pi is unverified** (2026-11-27, docs/PILOT.md): the user unit, linger, the PipeWire user-service order, the
     bounded wait helper, the watchdog restart and clean stop have been verified only statically/with stubs in the repository. Open until the
     owner's smoke test (PILOT.md section 5) runs on `hifi-test`: boot auto-start, kitchen solo 10 min, restart, Lyrion source priority.
     Also open: whether the sandboxing options of the appliance unit can be added to the user unit without harming the audio path.
111. **Unit flake, not reproduced** (2026-11-27): `tests/unit/test_stream_faults.py::test_a_reader_that_falls_a_whole_ring_behind_is_skipped_forward_and_counted`
     failed once in one full 1160-test run (`ring_skips == 0` after the 10 s wait) and passed in six isolated runs, in the previous full run and in CI.
     The trace was off in that test (`s.trace is None`), so the trace fix `48e59f9` cannot be involved. Cause unknown; investigate if it recurs
     (a held writer that already consumed the data before the 6 s write is the first thing to check), do not retry-mask it.
112. **Demo `test_08` flakes again after the condition wait** (2026-11-27, CI run 45988414937 on `b8f7282`, `demo` job only; the other 16 jobs
     green): `room_plays_phone_track("Schlafzimmer")` after the sync join returned `offset_s 10.05, phone_to_dac_s 12.19, score 0.681`
     (normal: about 2.3 s and 1.0). `wait_group_settled` had passed (play, no `waitingToPlay`, sync master set, time advancing 3 s), so the earlier
     inference "the capture was taken while the member was still being aligned" (48f0d0f attempt 1: `phone_to_dac 1.05`, score 0.49) is not
     sufficient: this time the room played audio about 10 s older than usual. Both failures are SIMULATED/INTEGRATION evidence only; the commit
     touched no runtime code (hwkit files, docs, tests), so it is not a regression from the pilot. Open: whether Lyrion restarts the group stream
     at an older ring position after a join (a real behaviour shared with Run 10/11 style re-buffering) or the capture window mis-locates a
     repeating chord loop. Next step: have the test dump the Lyrion `status` (time, sync_master, url) and the bridge ring/GET ranges on failure,
     then decide. Do not loosen the `score > 0.9` assertion. A rerun needs the owner in the GitHub UI (token has no `actions=write`).
113. **Does 320 kbit/s MP3 behave better than WAV in the owner's sync group?** (2026-11-27, DECISIONS #147) Unknown. The lab shows only that the stream is
     genuine MP3 CBR 320 and plays through real Lyrion/Squeezelite; it cannot reproduce the Pi/Wi-Fi/Classic stalls. Decided by the owner's A/B
     (docs/PILOT.md section 9.2): stall count/length, first-audio delay, CPU, throttling. If MP3 does not help, the stalls are not a bandwidth effect.
114. **Which displays show the ICY title?** Lyrion's `status` (`current_title`, item title/artist) does (INTEGRATION, Lyrion 9.1.2). The Squeezebox Classic
     (Küche), the two Squeezelite-ESP32 players and the Nest displays are **unverified**; a Nest may depend entirely on its Lyrion integration (which
     `status` fields it forwards). Owner step: PILOT.md section 9.3; then a scoped follow-up for any device that stays on "Hi-Fi Bridge".
115. **Lyrion 9.1.1 (owner) vs 9.1.2 (lab):** the ICY/MP3 behaviour was observed on 9.1.2 only. Expected the same; unconfirmed until section 9.3 is run.
116. **MP3 starts about 1.8 s later than WAV in the lab** (first audio 3.3 s vs 1.5 s after Play). Hypothesis: Lyrion's start threshold is in bytes, which a
     4.4× smaller stream fills later. Not investigated further; on the Pi it adds to the already long start. Compare in the A/B.
117. **Pi 3 B+ cost of `lame -q 5`:** unmeasured (the lab number is an x86 core). `pilot_service.sh mp3-check` gives the real figure; if too high, `MP3_QUALITY`
     (7–9 are faster, lower quality) is the knob, to be decided with data, not guessed.
118. **Title shown after a clear:** Lyrion falls back to the play title `Bluetooth`, while a stream that never had a title shows `Hi-Fi Bridge` (the
     `icy-name`). Cosmetic inconsistency; unify (e.g. play title `Hi-Fi Bridge`) only if the owner dislikes it.
119. **SBOMs not regenerated for `lame`:** `reports/evidence/os_licenses_*.md` list `lame 3.100 LGPL-2.0+` (from `make show-info`, no build), but the CycloneDX files
     `os_sbom_*.cdx.json` come from the image-build step (`scripts/os_build.sh sbom`, needs the built tree's `VERSION_ID`) and still describe the previous package set.
     Regenerate with the next image build. No image was rebuilt or booted for this change; the Buildroot `lame` frontend (the `lame` binary) is inferred from the pinned
     package (`--enable-dynamic-frontends`, default frontend) and unconfirmed until an image is built.

## Added with the factory-reset bond removal (2026-12-14, DECISIONS #148)
120. ~~**Installations on a shared OS** (hwkit, the Pi OS pilot): should the pilot claim the adapter?~~ **resolved (owner, 2026-12-14):
     no.** The Pi OS pilot and every shared host keep their pairings; only the appliance unit passes `--own-bluetooth`.
121. ~~**Console factory reset while the service runs**~~ **resolved by DECISIONS #150** (owner, 2026-12-14): on the appliance the running
     service restarts by itself after a successful reset. A shared-host service is not restarted; the command says to do it.

## Added with the first-flash preparation (2026-12-14, DECISIONS #151/#152)
122. **The temporary development update CA expires 2027-11-18.** Devices flashed with it then refuse every bundle. Rotation through an
     update (old signature, image trusting a new CA) is untested; decide before that date, or before release keys replace it.
123. **First boot on hardware is unproven** (gate G2): no image of this tree has started on a board.

## Added with 0.3.3-dev (2026-12-14, DECISIONS #153/#154)
124. **Audio fix and strict pairing are unproven on hardware.** Open: audible capture on the Pi with a phone; that the Pixel negotiates
     numeric comparison against `DisplayYesNo`; the time the phone waits for the owner (25 s assumed); behaviour with a device without
     input/output (must end up unpaired); WirePlumber detection in diagnostics on the image (PipeWire 1.2.8; tested with 1.4.2).
125. **Flash tool: first start from a shell with a Python venv showed no window** (hardware, 2026-12-14); after `deactivate` it worked.
     Cause not established. Separately found and fixed: the bundled fontconfig broke the GTK platform theme (undefined symbol
     `FcConfigSetDefaultSubstitute`). If it recurs: run with `QT_DEBUG_PLUGINS=1` and keep the output.
126. **Why WAV does not play on the Squeezelite-ESP32 players is unknown** (hardware, 2026-12-14). Lyrion trace: buffer filled, `STMd`
     0.1-2 s later without output, then `STMu` and stop; no `STMn`. Not examined: whether these players play other PCM/WAV sources, the
     firmware's PCM decoder, WAV on a Squeezebox or Squeezelite target from the appliance.
127. **The phone switch is unproven on hardware:** `Blocked` on the Pi's BlueZ/kernel, the Pixel's reaction, survival of a reboot and of an
     A/B update, re-enable without re-pairing.
128. **Low playback level** (2026-12-14): players at Lyrion volume 39; whether the captured signal is also attenuated by the phone's
     volume is unmeasured.
129. **Level and MQTT features unproven on hardware** (2026-12-15): the node volume on the Pi, whether the Pixel uses absolute volume,
     the meter's CPU cost on a Pi 3 B+, the gain by ear, the entities in the owner's Home Assistant, the Mosquitto ACL example.

## Added with the 1.0.0-beta.1 signing preparation (2026-12-23, DECISIONS #166)
* **Leaf lifetime and clock.** RAUC checks the signing certificate against the device clock at install time. A 2-year leaf (the tool's default)
  makes every bundle uninstallable once it has expired; `use-bundle-signing-time=true` in `system.conf` would check the validity at signing time
  instead (an image change with its own trade-offs). Owner decision. Also: a hardware token (RAUC PKCS#11) instead of encrypted key files.
* **Flash tool key rotation.** The flash tool trusts the public key of the current signing certificate; a new leaf needs a flash tool build that also
  trusts it. Whether to use a separate long-lived manifest key instead is open.
* **Backup custody** of the CA key and the passphrases (who, where, how many copies) and a second person for the fingerprint check.
* **Beta channel.** The device's update check never offers pre-releases, so beta testers upload bundles by hand; an opt-in beta channel is not built.
* **Release notes truth.** `RELEASE_NOTES_1.0.0-beta.1.md` is a draft; the hardware table must be updated to what was tested on the release commit.

