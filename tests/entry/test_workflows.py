"""STATIC tests of the GitHub Actions workflows (parsed, nothing runs): the public-repository safety rules of ci.yml's header and the
signing rules of the macOS flash-tool workflow (DECISIONS #126, docs/MACOS_SIGNING.md). They prove the configuration, not that a macOS
runner, a certificate or the notary service work - nothing of that has run (G3 F-6)."""
import re
from pathlib import Path

import yaml

from conftest import ROOT

WF_DIR = ROOT / ".github/workflows"
WORKFLOWS = sorted(WF_DIR.glob("*.yml"))
MACOS = WF_DIR / "flashtool-macos.yml"
MACOS_DIR = ROOT / "flashtool/packaging/macos"


def load(path: Path) -> dict:
    doc = yaml.safe_load(path.read_text())
    doc["on"] = doc.pop(True, doc.get("on"))            # YAML 1.1 reads the key `on` as boolean True
    return doc


def steps(job: dict) -> list[dict]:
    return job.get("steps", [])


def test_the_macos_workflow_exists_next_to_ci():
    assert {p.name for p in WORKFLOWS} >= {"ci.yml", "flashtool-macos.yml"}


def test_every_third_party_action_is_pinned_to_a_full_commit_sha():
    for wf in WORKFLOWS:
        for name, job in load(wf)["jobs"].items():
            for st in steps(job):
                if "uses" in st:
                    assert re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", st["uses"]), f"{wf.name}:{name}: {st['uses']} is not SHA-pinned"


def test_no_workflow_runs_fork_code_with_secrets_and_checkouts_drop_the_token():
    for wf in WORKFLOWS:
        doc = load(wf)
        assert "pull_request_target" not in (doc["on"] or {}), wf.name
        assert doc["permissions"] == {"contents": "read"}, wf.name
        for job in doc["jobs"].values():
            for st in steps(job):
                if st.get("uses", "").startswith("actions/checkout@"):
                    assert st["with"]["persist-credentials"] is False


def test_ci_uses_no_secret_at_all():
    assert not re.search(r"\bsecrets\.[A-Za-z_]", (WF_DIR / "ci.yml").read_text().replace("run_secrets.sh", ""))
    assert "${{ secrets" not in (WF_DIR / "ci.yml").read_text()


def test_the_macos_workflow_only_starts_by_hand_and_signing_is_opt_in():
    doc = load(MACOS)
    assert list(doc["on"]) == ["workflow_dispatch"]                     # never on push / pull request: no fork, no automatic macOS minutes
    assert doc["on"]["workflow_dispatch"]["inputs"]["sign"] == {
        "description": "Sign with Developer ID and notarise (needs the macos-signing environment)", "type": "boolean", "default": False}
    sign = doc["jobs"]["sign"]
    assert sign["if"] == "${{ inputs.sign }}" and sign["needs"] == "build" and sign["environment"] == "macos-signing"


def test_secrets_appear_only_in_the_sign_job_and_only_as_step_environment():
    doc = load(MACOS)
    assert "secrets." not in yaml.safe_dump(doc["jobs"]["build"]) and "environment" not in doc["jobs"]["build"]
    used = set()
    for st in steps(doc["jobs"]["sign"]):
        assert "secrets." not in st.get("run", ""), "a secret must never be expanded inside a shell command line"
        for value in (st.get("env") or {}).values():
            used |= set(re.findall(r"secrets\.(\w+)", value))
    assert used == {"MACOS_DEVELOPER_ID_P12_BASE64", "MACOS_DEVELOPER_ID_P12_PASSWORD", "MACOS_SIGN_IDENTITY", "MACOS_NOTARY_KEY_P8_BASE64",
                    "MACOS_NOTARY_KEY_ID", "MACOS_NOTARY_ISSUER_ID"}
    guide = (ROOT / "docs/MACOS_SIGNING.md").read_text()
    assert all(name in guide for name in used)                         # the setup guide names every secret the workflow expects


def test_the_temporary_keychain_and_the_api_key_are_always_removed():
    sign = steps(load(MACOS)["jobs"]["sign"])
    names = [st.get("name", "") for st in sign]
    cleanup = sign[names.index("Remove the temporary keychain and the API key")]
    assert cleanup["if"] == "${{ always() }}" and "delete-keychain" in cleanup["run"] and "notary.p8" in cleanup["run"]
    assert names.index("Remove the temporary keychain and the API key") > names.index("Sign inside-out, notarise, staple, build the .dmg")


def test_the_macos_build_pins_equal_the_flash_tool_image():
    dockerfile = (ROOT / "docker/Dockerfile.flashtool").read_text()
    pins = dict(re.findall(r"^([A-Za-z0-9_-]+)==(\S+)$", (MACOS_DIR / "requirements.txt").read_text(), re.M))
    assert set(pins) == {"PySide6", "cryptography", "pyinstaller"}
    for pkg, ver in pins.items():
        assert f"{pkg}=={ver}" in dockerfile, f"{pkg} {ver} differs from docker/Dockerfile.flashtool"


def test_signing_is_inside_out_with_hardened_runtime_and_timestamp_never_deep():
    script = (MACOS_DIR / "sign_and_notarize.sh").read_text()
    code = "\n".join(line for line in script.splitlines() if not line.lstrip().startswith("#"))
    signing = [line for line in code.splitlines() if "codesign" in line and "--sign" in line]
    assert signing and all("--timestamp" in line for line in signing)
    assert "--options runtime" in code and "--entitlements" in code
    assert not any("--deep" in line for line in signing)               # --deep only in the final --verify
    helper, gui, bundle = (code.index(f'sign "$APP{x}"') for x in ("/Contents/MacOS/hififlash-helper", "/Contents/MacOS/hifi-bridge-flash", ""))
    assert helper < gui < bundle                                       # nested code first, the bundle last
    assert '!= Accepted' in code and "stapler staple" in code           # a rejected notarisation fails the job


def test_the_entitlements_are_empty_on_purpose():
    import plistlib
    assert plistlib.loads((MACOS_DIR / "entitlements.plist").read_bytes()) == {}


BUILD = WF_DIR / "flashtool-build.yml"


def test_the_native_build_workflow_is_unsigned_secret_free_and_never_publishes():
    text = BUILD.read_text()
    doc = load(BUILD)
    assert set(doc["on"]) == {"pull_request", "workflow_dispatch"}
    assert "inputs" not in (doc["on"]["workflow_dispatch"] or {})                          # no sign switch here: signing lives in flashtool-macos.yml
    assert not re.search(r"\bsecrets\.", text) and "environment:" not in text
    assert not re.search(r"gh release|git push|git tag|contents: write", text)
    assert set(doc["jobs"]) == {"linux", "windows", "macos"}
    assert doc["jobs"]["linux"]["runs-on"] == "ubuntu-24.04" and doc["jobs"]["windows"]["runs-on"] == "windows-2025"
    assert {m["runner"] for m in doc["jobs"]["macos"]["strategy"]["matrix"]["include"]} == {"macos-26", "macos-15-intel"}
    signing = load(MACOS)["jobs"]
    for job in ("build", "sign"):                                                           # unsigned check and signed release use the same runners
        assert signing[job]["strategy"]["matrix"] == doc["jobs"]["macos"]["strategy"]["matrix"]
    assert "flashtool/packaging/macos/requirements.txt" in text                              # the same exact pins as the Docker image and the macOS job


def test_android_apk_release_is_manual_and_separates_signing_from_publication():
    doc = load(WF_DIR / "android-apk.yml")
    assert set(doc["on"]) == {"workflow_dispatch"}
    assert doc["on"]["workflow_dispatch"]["inputs"]["publish"]["default"] is False
    jobs = doc["jobs"]
    assert set(jobs) == {"build", "sign", "publish"}
    assert all("github.ref == 'refs/heads/main'" in job["if"] for job in jobs.values())
    assert "secrets." not in str(jobs["build"]) and "environment" not in jobs["build"]
    assert "sign_apk.sh probe" in str(jobs["build"])
    assert jobs["sign"]["needs"] == "build" and jobs["sign"]["environment"] == "android-signing"
    assert jobs["publish"]["needs"] == ["build", "sign"]
    for job in ("sign", "publish"):
        assert "inputs.publish" in jobs[job]["if"]
    for job in ("sign", "build"):
        assert "permissions" not in jobs[job]
    assert "--network none" in str(jobs["sign"]) and "secrets.APK_PASSWORD" in str(jobs["sign"])
    assert "secrets." not in str(jobs["publish"]) and "actions/checkout" not in str(jobs["publish"])
    assert jobs["publish"]["permissions"] == {"contents": "write", "actions": "read"}
    assert "--prerelease --latest=false" in str(jobs["publish"])
    gradle = (ROOT / "app/android/app/build.gradle.kts").read_text()
    assert "signingConfig = null" in gradle and 'signingConfig = signingConfigs.getByName("debug")' not in gradle


def test_google_play_first_bundle_cannot_publish():
    doc = load(WF_DIR / "google-play.yml")
    assert set(doc["on"]) == {"workflow_dispatch"}
    mode = doc["on"]["workflow_dispatch"]["inputs"]["mode"]
    assert mode["default"] == "bundle" and mode["options"] == ["bundle", "internal", "download"]
    jobs = doc["jobs"]
    assert set(jobs) == {"build", "sign", "play"}
    assert all("github.ref == 'refs/heads/main'" in job["if"] for job in jobs.values())
    assert "secrets." not in str(jobs["build"]) and "environment" not in jobs["build"]
    assert "flutter build appbundle --release" in str(jobs["build"])
    sign = jobs["sign"]
    assert sign["needs"] == "build" and sign["environment"] == "google-play"
    assert "inputs.mode == 'bundle'" in sign["if"]
    assert "actions/checkout" not in str(sign) and "--network none" in str(sign)
    assert "jarsigner -verify -strict" in str(sign)
    for job in (jobs["build"], sign):
        assert "permissions" not in job
        assert "google-github-actions" not in str(job) and "play.sh" not in str(job)
    play = jobs["play"]
    assert play["environment"] == "google-play"
    assert play["permissions"] == {"contents": "read", "actions": "read", "id-token": "write"}
    assert "secrets." not in str(play)
    assert "bundle" not in play["if"] and "inputs.mode == 'internal' && needs.sign.result == 'success'" in play["if"]
    assert "inputs.mode == 'download' && needs.sign.result == 'skipped'" in play["if"]
    script = (ROOT / "app/tool/play.sh").read_text()
    assert "/tracks/internal" in script and "production" not in script
    assert "generatedUniversalApk" in script and "apksigner" in script


def test_ios_export_requires_main_and_protected_environment():
    unsigned = load(WF_DIR / "ios.yml")
    assert "secrets." not in str(unsigned)
    assert "--no-codesign" in str(unsigned)
    workflow = load(WF_DIR / "ios-appstore.yml")
    assert list(workflow["on"]) == ["workflow_dispatch"]
    assert list(workflow["jobs"]) == ["sign"]
    job = workflow["jobs"]["sign"]
    assert job["if"] == "github.ref == 'refs/heads/main'"
    assert job["environment"] == "ios-signing"
    assert "permissions" not in job
    scoped = [step for step in steps(job) if "secrets." in str(step)]
    assert workflow["on"]["workflow_dispatch"]["inputs"]["upload"]["default"] is False
    assert len(scoped) == 2
    assert scoped[0]["run"] == "bash tool/ios_sign.sh prepare"
    assert set(scoped[0]["env"]) == {"DIST_P12", "DIST_PASSWORD", "STORE_PROFILE"}
    assert any(step.get("if") == "always()" and step.get("run") == "bash tool/ios_sign.sh cleanup"
               for step in steps(job))
    assert steps(job)[-2]["with"]["path"] == "app/build/ios/verified/"
    assert scoped[1] == steps(job)[-1] and scoped[1]["if"] == "inputs.upload"
    assert set(scoped[1]["env"]) == {"ASC_KEY_BASE64", "ASC_KEY_ID", "ASC_ISSUER"}
    script = scoped[1]["run"]
    assert script.index("shasum") < script.index("--validate-app") < script.index("--upload-app")
    assert "trap " in script and "unset ASC_KEY_BASE64" in script
    assert '"destination": "export"' in (ROOT / "app/tool/ios_profile.py").read_text()


def test_store_screenshots_are_secret_free_manual_and_leave_the_release_project_alone():
    wf = load(WF_DIR / "ios-store-screenshots.yml")
    assert list(wf["on"]) == ["workflow_dispatch"] and wf["permissions"] == {"contents": "read"}
    text = (WF_DIR / "ios-store-screenshots.yml").read_text()
    job = wf["jobs"]["screenshots"]
    assert job["if"] == "github.ref == 'refs/heads/main' || github.ref == 'refs/heads/fix/ios-screenshots-no-drive'"
    assert "environment" not in job
    assert "secrets." not in text and "vars." not in text and "altool" not in text and "codesign" not in text
    assert "persist-credentials: false" in text
    # integration_test is added to a COPY; the release project (pubspec, lock file) is never edited in place
    assert 'cp -R app "$copy"' in text and "pub add" in text
    assert text.index('cp -R app "$copy"') < text.index("pub add") and 'cd "$copy"' in text
    assert "iPhone 17 Pro Max" in text and "iPad Pro 13-inch (M5)" in text
    assert "1320 2868" in text and "2064 2752" in text
    # no flutter drive / VM service (it hung in CI): one simulator build, simctl install + plain launch, files read from the container
    assert "flutter drive" not in text and "--wait-for-debugger" not in text and "test_driver" not in text
    assert "flutter build ios --simulator --debug" in text and "-t integration_test/store_screenshots_test.dart" in text
    assert "simctl install" in text and "simctl launch --terminate-running-process" in text and "get_app_container" in text
    assert "FLTEnableVMServicePublication bool false" in text and "IntegrationTestPlugin" in text
    assert "bounded()" in text and "timeout-minutes" in text and "simctl io" in text and "if: always()" in text
    assert not (ROOT / "store/ios/screenshots/test_driver").exists()
    shots = (ROOT / "store/ios/screenshots/integration_test/store_screenshots_test.dart").read_text()
    assert "binding.takeScreenshot" in shots or ".takeScreenshot(" in shots
    assert "Platform.environment['SHOT_DIR']" in shots and "Directory.systemTemp.path}/shots" in shots and "debugPrint(" in shots
    assert "Platform.environment['HOME']" not in shots and "/ready" in shots
    assert "semanticsEnabledTestValue = false" in shots and shots.index("pumpWidget(const SizedBox())") < shots.index("/ready")
    # one path: looked up after install and BEFORE the launch, handed to the app, read by the host
    assert 'shots="$data/tmp/shots"' in text and "SIMCTL_CHILD_SHOT_DIR=\"$shots\"" in text
    assert text.index("get_app_container") < text.index('shots="$data/tmp/shots"') < text.index("SIMCTL_CHILD_SHOT_DIR") < text.index('-e "$shots/ready"')
    assert "Documents/shots" not in text
    assert "bounded 600 xcrun simctl bootstatus" in text and "bounded 180 env SIMCTL_CHILD_SHOT_DIR" in text
    assert '|| rc=1' not in text and 'echo "iphone-69 FAILED"' in text and "no app container" in text and "re-verify" in text
    assert "/failed" in shots and "NavigationRail" in shots and "'tab-${t.name}'" in shots
    assert 'test "$unique" -eq 5' in text
    for line in re.findall(r"uses: (\S+)", text):
        assert re.fullmatch(r"[\w./-]+@[0-9a-f]{40}", line), line


def test_store_draft_sync_is_protected_dry_by_default_and_never_submits():
    wf = load(WF_DIR / "ios-store-sync.yml")
    assert list(wf["on"]) == ["workflow_dispatch"]
    assert wf["on"]["workflow_dispatch"]["inputs"]["apply"]["default"] is False
    assert wf["permissions"] == {"contents": "read"}
    job = wf["jobs"]["sync"]
    assert job["permissions"] == {"contents": "read", "actions": "read"}      # only to read the screenshot run and artifact
    assert job["if"] == "github.ref == 'refs/heads/main'" and job["environment"] == "ios-store"
    text = (WF_DIR / "ios-store-sync.yml").read_text()
    scoped = [s for s in steps(job) if "secrets." in str(s)]
    assert len(scoped) == 1 and set(scoped[0]["env"]) == {"ASC_KEY_BASE64", "ASC_KEY_ID", "ASC_ISSUER_ID", "APPLY"}
    assert scoped[0]["env"]["ASC_KEY_BASE64"] == "${{ secrets.IOS_ASC_KEY_P8_BASE64 }}"
    assert scoped[0]["env"]["ASC_KEY_ID"] == "${{ vars.IOS_ASC_KEY_ID }}" and scoped[0]["env"]["ASC_ISSUER_ID"] == "${{ vars.IOS_ASC_ISSUER_ID }}"
    script = scoped[0]["run"]
    assert "trap 'rm -f \"$key\"' EXIT" in script and "unset ASC_KEY_BASE64" in script and "umask 077" in script
    # same decode and temp-key safety as the IPA workflow: base64 secret, decoded to a 0600 temp file, unset right after, no tracing
    assert "printf '%s' \"$ASC_KEY_BASE64\" | base64 -d > \"$key\"" in script and "set -x" not in text
    assert script.index("base64 -d") < script.index("unset ASC_KEY_BASE64") < script.index("asc_sync.py")
    # the draft sync names its own environment and not the signing one
    assert "ios-signing" not in text
    assert 'if [ "$APPLY" = true ]' in script
    # the screenshots must come from a successful screenshot run on main, not from an arbitrary artifact
    assert "ios-store-screenshots.yml main success workflow_dispatch" in text
    for forbidden in ("pull_request", "altool", "IOS_DISTRIBUTION", "IOS_APPSTORE_PROFILE", "reviewSubmissions", "upload-app"):
        assert forbidden not in text, forbidden
    for line in re.findall(r"uses: (\S+)", text):
        assert re.fullmatch(r"[\w./-]+@[0-9a-f]{40}", line), line


def test_the_sync_tool_has_no_publish_or_delete_capability():
    src = (ROOT / "app/tool/asc_sync.py").read_text()
    forbidden = re.search(r"FORBIDDEN_PATHS = \((.*?)\)\n", src, re.S).group(1)
    for fragment in ("reviewSubmission", "appStoreVersionSubmission", "betaGroup", "betaTester", "appPrice", "ageRating",
                     "releaseRequest", "buildUpload"):
        assert f'"{fragment}' in forbidden, fragment
    assert 'method == "DELETE"' in src
    # every write the tool can make goes to one of these resources and to no other
    written = set(re.findall(r'c\.call\("(?:POST|PATCH)", f?"/v1/(\w+)', src))
    assert written == {"appStoreVersions", "appScreenshotSets", "appScreenshots"}
    assert set(re.findall(r'f"/v1/(\w+)/\{[^}]+\}(?:/relationships/build)?",\s*$', src, re.M)) <= {"appStoreVersions", "appScreenshots"}


def test_ipa_workflow_keeps_the_signing_environment_and_the_draft_sync_uses_its_own():
    ipa = (WF_DIR / "ios-appstore.yml").read_text()
    assert "environment: ios-signing" in ipa and "IOS_ASC_KEY_P8_BASE64" in ipa and "ios-store" not in ipa
    sync = load(WF_DIR / "ios-store-sync.yml")
    assert sync["jobs"]["sync"]["environment"] == "ios-store"
    assert list(sync["on"]) == ["workflow_dispatch"]  # no pull_request trigger: a PR cannot reach the environment secrets
