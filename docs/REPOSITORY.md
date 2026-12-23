# Repository, CI and release channel (DECISIONS #69, #70)

## 1. Remotes
| Remote | URL | Role |
|---|---|---|
| `origin` | `git@github.com:iskaron/hifi-bridge.git` (https://github.com/iskaron/hifi-bridge) | **final platform**: code, GitHub Actions CI, GitHub Releases. **Public** since an unrecorded date before 2026-12-23 (seen on that date: anonymous requests to the repository and its API succeed, `private: false`); earlier text in this file that calls it private is historical. No releases and no tags exist |
| `gitlab` | `https://git.cativa.net/hifi-bridge/hifi-bridge.git` | former central server (2026-11-17, #69); kept, not pushed to without approval |

Branches: `develop` (development; agents may push it automatically after tests and a secret check) and `main` (pushed only with the
owner's approval; no merge from `develop` without approval). No tags, no releases, no force-push, no history rewrite. Git identity
`Oliver Meyer <olm@cativa.net>` (#22). Licence intent AGPL-3.0-only (#13).

## 2. Migration record (2026-11-17)
1. `origin` (GitLab) renamed to `gitlab`; GitHub added as `origin`.
2. Checks before the push:
   * SSH authentication to GitHub works (`ssh -T git@github.com` → authenticated as `iskaron`).
   * The repository existed and was **empty** (`git ls-remote origin` returned no refs), so there was nothing to reconcile.
   * **Private at that time (2026-11-17, historical; the repository was later made public):** anonymous requests to `https://github.com/iskaron/hifi-bridge`, `https://api.github.com/repos/iskaron/hifi-bridge`
     and anonymous `git ls-remote` over HTTPS all fail (404 / refused) while SSH access works.
   * **Secrets:** Gitleaks v8.24.3 (Docker, no network, read-only mount) over the complete history of all branches: no leaks
     (`scripts/run_secrets.sh`). A pattern search found only test values (a dummy `AAAA` key in a test, lab-only passwords of the Docker
     lab, invented Wi-Fi/hotspot test passwords) and no key files ever committed.
3. `main` and `develop` pushed with their full, unchanged history; upstreams set to `origin/main` and `origin/develop`.

## 3. CI (GitHub Actions, `.github/workflows/ci.yml`)
* Every job calls the same Docker script as a local run (`scripts/run_*.sh`); nothing besides Docker is installed on the runner. All entry
  scripts share `scripts/lib/common.sh` (pre-flight check of Docker/Compose versions, disk and ports; build of missing project images in
  dependency order; progress output; `HB_QUIET=1` for CI). Third-party images are pinned by tag and digest (`docker/image-pins.txt`,
  `docs/IMAGE_PINS.md`); the `static` job also runs `scripts/run_entry_tests.sh` (entry scripts, compose isolation rules, pins).
* Jobs: static (shellcheck, compile, systemd-analyze, actionlint), unit, integration + outages (real LMS/Squeezelite/Mosquitto), PipeWire
  0.3.65/1.4.2, hwkit, mDNS against a real Avahi, OS + flash tool (Buildroot defconfig/licence checks, real RAUC host tool, genimage card
  layout, simulated cards), security (bandit + **full-history Gitleaks**, `fetch-depth: 0`), Python 3.14, syslog over TLS, coverage,
  Home Assistant, browser (Chromium/WebKit).
* Actions on Node 24 (`actions/checkout@v7`, `actions/upload-artifact@v7`); checkout does not persist credentials; `permissions:
  contents: read`.
* **No secrets in CI.** Tests generate their keys per run; release keys never go into GitHub (docs/UPDATE_TRUST.md §4).
* Documentation-only pushes (`*.md`, `docs/`, `reports/`, `measurements/`) do not start a run (private-repository minutes,
  OPEN_QUESTIONS #44).
* What CI can never show: anything in docs/HARDWARE_GATE_CHECKLIST.md. Green CI is software evidence only.

**First runs on GitHub (2026-11-17)**
| Run | Commit | Result | Notes |
|---|---|---|---|
| 44058979267 | `12555d4` | 12/13 jobs green, **pipewire failed** | ~22 min wall time, ~54 job-minutes (integration 19.8 min, coverage 17.6 min, all others ≤ 3 min) |
| 44063882672 | `1ec2098` | **13/13 jobs green** | after the pipewire harness fix; 21.9 min wall time, 54 job-minutes |

The pipewire failure was a test-harness fault, not product code: on PipeWire 1.4.2 `test_automatic_tool_choice_is_bit_exact…` saw
128002 "dropped" frames. The preceding node-vanish test reloaded the simulated phone node without restarting the stand-in's keep-alive
consumer; the reloaded `module-pipe-source` suspended, and its resume gap fell into the next measurement on the slower runner. Fixed in
`tests/pipewire` (reloads always restart the consumer and wait for real frames).

## 4. Releases and the official OTA source
* GitHub Releases of `iskaron/hifi-bridge` is the release platform and the **fixed official OTA source** (`update-trust.json` →
  `official_source`, docs/UPDATE_TRUST.md §4a).
* Releases are created **only by the owner**, by hand, after the offline re-signing. No workflow creates tags or releases, and none has
  access to a signing key.
* While the repository was private (historical; it is public as of 2026-12-23), devices could not fetch releases (no tokens on devices): OPEN_QUESTIONS #45, gate G4 K-3. With no release published, the update check still finds nothing to install.

## 5. API access for agents
A fine-grained token for `iskaron/hifi-bridge` lives in `secrets/github-token` (git-ignored, mode 0600). `scripts/gh_api.sh` uses it for
the GitHub REST API without printing it or putting it on a command line. Rules and the probed permissions: CLAUDE.md, "GitHub access
token". The token never enters commits, images, artifacts, reports or CI configuration, and it does not widen any approval limit.

## 6. Found by replaying the CI jobs in a fresh clone (2026-11-17)
A fresh clone has no `.lab/` and no Buildroot checkout, like a GitHub runner. Replaying the jobs there found:
* `scripts/os_fetch_buildroot.sh`: `mkdir -p .lab/buildroot && cd .lab/buildroot` - when `.lab/` had been created by Docker as root, the
  `mkdir` failed without stopping the script (`set -e` ignores failures inside `&&` lists), and the Buildroot fetch then ran in the
  **project** repository (it became shallow; a checkout of Buildroot over the project tree was only prevented by local changes).
  Fixed: separate statements plus a guard that refuses to run unless the directory is the top level of its own repository.
* `scripts/lab_up.sh` now creates `.lab/` as the calling user before Docker can create it as root.

## 7. Publication check (2026-11-17, before the owner makes the repository public)

*Historical record. The repository has since become public (checked 2026-12-23); no entry in this table was re-run for that change.*
| Item | Result |
|---|---|
| Licence | `LICENSE` = official AGPL-3.0 text (SHA-256 `0d96a4ff…abcb0`); `bridge/LICENSE` identical (static check); README: copyright and licence notice |
| AGPL section 13 | every WebUI page footer links `https://github.com/iskaron/hifi-bridge` with the version (unit-tested) |
| Third-party licences | `docs/THIRD_PARTY.md` (device, lab/test, demo); Buildroot packages: `os/tools/license_report.py` policy, 0 to review |
| Secrets in the history | Gitleaks v8.24.3 over all commits: no leaks (also a CI job) |
| Secrets in docs, screenshots, CI logs, artifacts | tracked files: only lab/test values; committed screenshots: empty forms and a disposable lab CA fingerprint; all CI logs of the 3 runs (78 files) and the latest artifacts: Gitleaks clean, no token patterns (stream tokens appear as `***`) |
| Private information | **owner decision OPEN_QUESTIONS #46**: owner name/e-mail, private GitLab domain, one local path, 46 Claude session links in commit messages - in the immutable history |
| Untrusted pull requests | only `pull_request` triggers (no `pull_request_target`), `permissions: contents: read`, checkout without persisted credentials, no secrets in any job, SHA-pinned actions + Dependabot, GitHub-hosted runners only |
| Repository settings | owner, OPEN_QUESTIONS #47 (private vulnerability reporting, fork-PR approval, branch protection, secret scanning) |
| Honest status | README starts with the development-status note: no hardware validation, no image built, no releases |
| Not done (by rule) | visibility change, releases, tags, image or OTA publication |
