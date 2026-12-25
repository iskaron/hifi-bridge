# Release signing: offline CA, re-signing, flash manifest, verification (prepared for 1.0.0-beta.1)

**Status: prepared and rehearsed with a throw-away CA; the official public trust anchors are imported (2026-12-24), nothing is built or signed.**
The owner created the offline CA and keys and handed over the public files only; they were imported with `import-public` against the pinned
fingerprints (section 6) and the bridge version string is `1.0.0-beta.1`. No signed release bundle, no release image, no tag and no release has
been created. Every command below was run only against throw-away keys in a locked-down Docker container
(`scripts/test_release_rehearsal.sh`, `tests/os/test_release_sign.py`). The owner steps (section 10) are still open. Scope of the first beta:
**Raspberry Pi 3 B+ only** (`hifi-bridge-rpi3`); the release build refuses other boards.

Background and the trust model: `UPDATE_TRUST.md` (key hierarchy, rotation), `PUBLIC_BETA.md` (checklist), `OTA.md`, `FLASH_TOOL.md`.

## 1. Rules (what the tools enforce, not only what this text asks for)
* **Development and release are separate.** A development bundle carries a development signature; the release signature replaces it
  offline (`rauc resign`, the payload stays bit-identical). A release image trusts only the release CA; a development image never does.
* **No private release material outside the offline machine.** The tools never read the repository's `secrets/` or `.keys/`; the key
  directory must be outside any git work tree and mode `0700`; a key file is never printed, never passed on a command line and never
  mounted into a build container. Passphrases are asked on the terminal (never an argument).
* **Nothing is overwritten, nothing is half-written, every refusal says why** (exit code 2, message `release_sign: REFUSED: ...`).
* **Offline:** the container runs with `--network none`, a read-only root file system, no capabilities and only the directories it needs.
  The wrapper never builds or pulls an image.
* The official CA enters the repository only as a **public certificate** through a checked import (section 6); the build refuses any
  other state.

## 2. Tools
| Command | Purpose | Mounts |
|---|---|---|
| `scripts/release_sign.sh init --keys DIR` | create the CA and the signing certificate, self-test with the real RAUC | key dir (rw) |
| `fingerprint --keys DIR` / `--io DIR --cert F` | subject, validity, SHA-256 fingerprints, status | key dir / io (ro) |
| `export-public --keys DIR --io DIR` | write the PUBLIC files (`public/`) | key dir, io (rw) |
| `resign --keys DIR --io DIR --in B --dev-ca C --out O --expect-sha256 H --expect-version V` | development signature → release signature | key dir, io (rw) |
| `sign-manifest --keys DIR --io DIR --manifest M (--image I \| --no-image-check) --expect-version V` | flash manifest signature `M.sig` | key dir, io (rw) |
| `verify --io DIR --ca C [--expect-ca-sha256 H] [--bundle B] [--manifest M --sig S (--signing-cert X \| --manifest-key K)] [--image I]` | independent check, **public files only** (a key directory is refused) | io (ro) |
| `check-ca`, `import-public` | validate / import the public CA and manifest key | io (ro), the two trust directories of the repository |

The logic is `os/tools/release_sign.py` (runs in the `btbridge-os` image: real RAUC 1.13, OpenSSL 3.5, python3-cryptography).

## 3. The offline machine
1. A computer that is never connected to a network while the keys are present (air-gapped, or at least its network off). Docker is
   installed. A hardware token is possible later (RAUC supports PKCS#11 URIs), but **this version of the tools uses encrypted key files**.
2. The `btbridge-os:dev` image: on a connected machine `docker save btbridge-os:dev | gzip > os-image.tgz`, carry it, `docker load < os-image.tgz`.
   Compare `docker image inspect --format '{{.Id}}' btbridge-os:dev` on both machines.
3. The repository at the **release commit**: carry a `git clone` (or `git archive`) of the commit; `git rev-parse HEAD` must equal the commit
   whose CI run is green. Run all commands from this checkout (the tools in it are what you are about to trust).
4. Media: two USB sticks (one for transport, one or two for the offline backup, section 5).

## 4. Create the CA and the signing certificate (once)
```sh
mkdir -m 700 ~/hifi-release-keys                       # outside any repository
scripts/release_sign.sh init --keys ~/hifi-release-keys    # asks for the passphrase twice (>= 12 characters)
```
Creates in the key directory (all files read-only): `release-ca.key` + `release-ca.pem` (root CA, ECDSA P-256, 10 years, `pathlen:0`),
`release-signing.key` + `release-signing.pem` (leaf, `codeSigning`, 2 years), `FINGERPRINTS.txt`. Both private keys are encrypted
(AES-256, PKCS#8/PBKDF2). `init` then lets the real RAUC sign and verify a throw-away bundle with the new pair and checks that a foreign CA
is refused; if that fails nothing is usable and it says so.

*Validity and its consequence.* RAUC checks the signing certificate's validity **at install time against the device clock** (the images do
not set `use-bundle-signing-time`). A bundle signed with a leaf is therefore installable only while that leaf is valid; the tool refuses to sign
with a leaf that expires within 30 days (`--min-days`). Rotation of the leaf (new certificate from the same CA) needs nothing on the devices, but
the **flash tool trusts the public key of the signing certificate** (section 6), so a new leaf means shipping its public key in the next flash
tool (the old key stays trusted for old images). Owner decision, not made here: use a longer-lived leaf, or set `use-bundle-signing-time` in
a later image.

## 5. Back up the keys (do this before anything is signed)
1. **What:** the complete key directory (5 files). The CA key is only needed to issue a new leaf: after the backup, keep it in **cold
   storage** and run routine signing from a directory that holds `release-signing.key`, `release-signing.pem` and `release-ca.pem` only
   (the tools do not need the CA key for signing; tested).
2. **Where:** at least two copies on separate offline media in separate places. The passphrase is **not** stored with the media.
3. **Test the restore** before relying on it: copy the backup to a fresh directory (`mkdir -m 700`), run
   `scripts/release_sign.sh fingerprint --keys <restored dir>` (status must be OK and the fingerprints equal the paper note), then do a
   rehearsal `sign-manifest` of any file that is not a release.
4. **Write down on paper** (and hand to a second person by a second channel): the three SHA-256 fingerprints of `FINGERPRINTS.txt`
   (CA certificate, signing certificate, flash manifest key). Everything public is checked against them.

## 6. Public export and the controlled import into the repository
```sh
scripts/release_sign.sh export-public --keys ~/hifi-release-keys --io ~/transfer     # writes ~/transfer/public/
```
`public/` holds `release-ca.pem`, `release-signing.pem`, `manifest-signing.pub.pem` and `FINGERPRINTS.txt` (the tool checks that no private
material is in it). Carry **only that directory** to the development machine. There (the only step that writes into the repository):
```sh
scripts/release_sign.sh import-public --io ~/transfer/public --ca release-ca.pem --expect-ca-sha256 <CA fingerprint from the paper> \
    --manifest-key manifest-signing.pub.pem --expect-key-sha256 <manifest key fingerprint from the paper>
git diff --stat      # exactly two NEW files: os/br2-external/board/hifi-bridge/keys/release-ca.pem and flashtool/hififlash/keys/hifi-bridge-release.pem
```
The import refuses: a fingerprint that is not the one you typed; a file with a private key, several certificates or none; a CA that is not
self-signed, not critical `CA:TRUE`, not ECDSA P-256 / SHA-256, expired or valid for less than 365 days; a name that looks like a
development/temporary CA; a certificate equal to the development CA of this machine (`.lab/dev-update-ca`, `.keys/dev-update`); a different file
where one is already imported (a changed trust anchor is a reviewed change, never a silent overwrite). Commit the two public files in a
reviewed change; they are the **only** official trust material in the repository.

## 7. Build the release image and the source bundle (after, never before, the public CA is committed)
Nothing here has been run for the release: no long image build was started (the CA does not exist yet).
```sh
git checkout <release commit>; git status                      # clean, no untracked files
HIFI_RELEASE_VERSION=1.0.0-beta.1 HIFI_RELEASE_CA_SHA256=<CA fingerprint from the paper> \
    scripts/os_build.sh rpi3_64 --release --check-only         # quick, no Buildroot: tree, version, CA, flash-tool key
HIFI_RELEASE_VERSION=1.0.0-beta.1 HIFI_RELEASE_CA_SHA256=<...> scripts/os_build.sh rpi3_64 --release      # from clean: clean build legal sbom
HIFI_RELEASE_VERSION=1.0.0-beta.1 scripts/os_check_image.sh rpi3_64 --release                            # image check incl. secret scan
HIFI_OS_OUT=$HIFI_LAB/br-out/rpi3_64-release scripts/os_source_bundle.sh rpi3_64                          # source bundle, same commit
```
`--release` refuses unless: tracked and untracked state clean; `bridge/btbridge/__init__.py` equals `HIFI_RELEASE_VERSION` and is a release
version (no `-dev`); the committed `release-ca.pem` has the fingerprint you give; the flash tool's public key is committed; the board is
`rpi3_64`. It builds with update trust *official only* (`fragments/release-build.fragment`), without ccache, in its own output directory, and
never mounts the development CA. `post-build.sh` independently refuses `release` with a `-dev` version and labels a pre-release version in
`/usr/lib/os-release` and `build-info.json` as **"pre-release, not a stable release"**. The bundle is then built from that image's
`rootfs.ext4` with a **development** transit key (`scripts/os_bundle.sh --rootfs <out>/images/rootfs.ext4 --compatible hifi-bridge-rpi3
--version 1.0.0-beta.1 --out <dir>`; note `sha256sum` of the `.raucb`). The version in `__init__.py` is bumped in a separate, reviewed release
commit; the bump to `1.0.0-beta.1` was made in its own commit after the trust import; the companion app keeps its own version.

## 8. Sign offline
Carry to the offline machine: the dev-signed bundle, the development CA's **public** certificate (`.keys/dev-update/ca.pem` or
`.lab/dev-update-ca/ca.pem`), the card image `*.img` with its unsigned `*.img.manifest.json`, and the build log's SHA-256 of the bundle. Put
them in one directory (`~/io`), compare `sha256sum` with the build machine's note, then:
```sh
scripts/release_sign.sh resign --keys ~/hifi-release-keys --io ~/io \
    --in hifi-bridge-hifi-bridge-rpi3-1.0.0-beta.1.raucb --dev-ca dev-ca.pem --out release-hifi-bridge-hifi-bridge-rpi3-1.0.0-beta.1.raucb \
    --expect-sha256 <SHA-256 of the dev-signed bundle from the build> --expect-version 1.0.0-beta.1
scripts/release_sign.sh sign-manifest --keys ~/hifi-release-keys --io ~/io --manifest hifi-bridge-hifi-bridge-rpi3-1.0.0-beta.1.img.manifest.json \
    --image hifi-bridge-hifi-bridge-rpi3-1.0.0-beta.1.img --expect-version 1.0.0-beta.1
```
Rename the result to the published asset name `hifi-bridge-hifi-bridge-rpi3-1.0.0-beta.1.raucb` (the `release-` prefix only keeps the input
apart; the name must not be the input's). Carry back only: the re-signed bundle (+ `.sha256`), the `.manifest.json.sig` and `public/`.

RAUC verifies the payload of the **input** bundle only with exclusive access to it, which it grants on tmpfs/overlay but not on a bind-mounted disk
file system inside a container (found by CI: `unable to find mounted device for bundle`). `resign` therefore lets RAUC read a copy on the container's
tmpfs (re-checked against the pinned SHA-256); for a bundle larger than about 700 MB raise `HIFI_RELEASE_TMPFS` (default 1536m) and `HIFI_RELEASE_MEMORY` (3g).

`resign` refuses, among others: a SHA-256 or version other than the one you state; an input that RAUC does not verify against the
development CA you name (wrong CA, no `codeSigning` purpose, damaged); an input whose payload does not match its signed dm-verity hash (RAUC's
own `info` accepts that; the tool recomputes the hash tree); an input already signed by the release CA; a `-dev`, malformed or non-official
board string; a wrong passphrase; a key/certificate pair that does not belong together or is not issued by the CA; an expiring leaf; an existing
output. After signing it checks that the result is accepted by the release CA, **refused** by the development CA, and identical to the input in
payload and metadata. `sign-manifest` validates the manifest with the flash tool's own parser, binds it to the real image (size and SHA-256),
checks version and name, signs with `openssl dgst -sha256 -sign`, and verifies the signature with the flash tool's verifier **and** with
`openssl`; it also confirms that a modified manifest does not verify.

## 9. Verify independently (a third machine, public files only)
```sh
scripts/release_sign.sh verify --io ~/received --ca release-ca.pem --expect-ca-sha256 <CA fingerprint from the paper> --expect-version 1.0.0-beta.1 \
    --bundle hifi-bridge-hifi-bridge-rpi3-1.0.0-beta.1.raucb \
    --manifest hifi-bridge-hifi-bridge-rpi3-1.0.0-beta.1.img.manifest.json --sig hifi-bridge-hifi-bridge-rpi3-1.0.0-beta.1.img.manifest.json.sig \
    --signing-cert release-signing.pem --image hifi-bridge-hifi-bridge-rpi3-1.0.0-beta.1.img
```
Prints `VERIFIED` and what was checked, or refuses: bundle signature (RAUC, `check-purpose=codesign`, release CA only), payload against the
signed dm-verity root hash (one flipped byte, truncation or appended data is caught), manifest signature (two implementations), image against
the manifest, bundle and manifest agree on version and board. The same facts with plain tools, as a cross-check that does not use this
script: `rauc info --keyring=release-ca.pem <bundle>` (with a `[keyring] check-purpose=codesign` system.conf), `openssl dgst -sha256 -verify
manifest-signing.pub.pem -signature <m>.sig <m>`, `openssl x509 -noout -fingerprint -sha256 -in release-ca.pem`, `sha256sum`.

## 10. Open owner steps (nothing of this has been done)
1. Decide the open points of `PUBLIC_BETA.md` section B (private data in the history, repository settings, export/licence notices, G4).
2. Sections 3–6 on the offline machine: done by the owner (keys created, public files exported); the backup and its restore test are the owner's own record, not verified here.
3. Import and commit the two public files (section 6): done (2026-12-24). Note: `*.pem` is git-ignored, so the flash tool key is tracked with `git add -f`.
4. Bump the version to `1.0.0-beta.1` in a separate commit: done; wait for green CI on that exact commit.
5. Section 7 (release build, image check, source bundle) and the dev-signed bundle; then section 8 and 9.
6. Publish: a GitHub **pre-release** (never "latest", never a normal release) with the image (or `.xz`), `.manifest.json`, `.manifest.json.sig`,
   the re-signed `.raucb`, SHA-256 sums, the source bundle and the notes (`RELEASE_NOTES_1.0.0-beta.1.md`, adjusted to what was really
   tested). Recompute and compare the SHA-256 of every asset before and after upload. Never replace a published file: a different build gets
   a new version.
7. Decide: leaf lifetime / `use-bundle-signing-time` (section 4), a hardware token, who holds the backup.

## 11. Tested and not tested
| Statement | Evidence |
|---|---|
| init/resign/sign-manifest/verify/import with throw-away CAs, real RAUC 1.13 and OpenSSL; refusals for manipulation (payload, signature, truncation, appended data), wrong CA, development CA, wrong SHA-256/version/passphrase, mixed-up files, expired/short-lived/foreign certificates, existing outputs, unsafe names, private key or several certificates in an import | `tests/os/test_release_sign.py` (37 tests) |
| The same through the real wrapper in the isolated container (`--network none`, read-only, no capabilities), key directory rules (mode, inside the repository, command-line passphrase), the release-build guard | `scripts/test_release_rehearsal.sh` (52 checks; part of `scripts/run_os.sh` and the `os-and-flashtool` CI job) |
| The dm-verity root hash computed here equals RAUC's, also for a three-level hash tree | `tests/os/test_release_sign.py` |
| The flash tool accepts a manifest signed this way; its key fingerprint equals the one the tool prints | `tests/os/test_release_sign.py` |
| The release image check (identity, official-only keyring, no development CA, pre-release wording) on fake trees made by the real `post-build.sh` | `tests/os/test_image_check_release.py` |
| Version `1.0.0-beta.1` is parsed, ordered, named and refused/accepted correctly in the update check, catalogue, bundle and image names, post-build | `tests/unit/test_ota_source.py`, `tests/flashtool/test_beta_naming.py`, `tests/os/test_build_identity.py` |
| **Not tested:** an official key (none exists), a hardware token, a release build (no image was built), installing a re-signed bundle on a device, the flash tool with an official key on a real card, GitHub publication | – |
