#!/usr/bin/env python3
"""App Store Connect DRAFT sync: localizations, build selection, screenshots. Never submits, never publishes.

Default is a dry run: only GET requests, the plan is printed. `--apply` writes, and only into an editable draft:
  * the App Store version must be in PREPARE_FOR_SUBMISSION (created when no draft exists; an existing draft with another
    version string, e.g. 1.0, is used for texts and screenshots but never renamed, and no build is attached to it);
  * existing non-empty remote text is never overwritten (a difference is reported as a conflict);
  * a screenshot set that already holds screenshots is left alone;
  * a different build that is already selected is reported, not replaced.
Not available by construction (the client refuses them): DELETE, review submissions, beta/tester groups, pricing, age rating,
availability, release requests. No IPA is uploaded. The API key never leaves this process: it is read from a file whose path is
given, signed with `openssl` (key from the file, not from an argument), and only the short-lived JWT is sent to
api.appstoreconnect.apple.com. Screenshot bytes go to the upload URLs Apple returns, without the Authorization header.

Usage: asc_sync.py --bundle-id ID --version 0.4.1 --build 13 --metadata DIR --screenshots DIR [--apply]
Environment: ASC_KEY_FILE (path to the .p8), ASC_KEY_ID, ASC_ISSUER_ID. Values are never printed.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import struct
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

HOST = "api.appstoreconnect.apple.com"
EDITABLE = "PREPARE_FOR_SUBMISSION"
LOCALES = {"en": "en-US", "de": "de-DE"}
# Screenshot folder name -> (ASC display type, accepted pixel sizes). The display types are the API names as documented by Apple;
# their acceptance of the 6.9"/13" sizes is checked by the real API on the first apply (see docs/IOS_STORE_PREP.md).
DEVICES = {
    "iphone-69": ("APP_IPHONE_67", {(1320, 2868), (1290, 2796), (1260, 2736)}),
    "ipad-13": ("APP_IPAD_PRO_3GEN_129", {(2064, 2752), (2048, 2732)}),
}
FORBIDDEN_PATHS = ("reviewSubmission", "appStoreVersionSubmission", "betaGroup", "betaTester", "appPrice", "ageRating",
                   "appAvailabilit", "releaseRequest", "buildUpload", "builds/", "inAppPurchase", "subscription")
VERSION_TEXT = ("description", "keywords", "marketingUrl", "promotionalText", "supportUrl", "whatsNew")
INFO_TEXT = ("name", "subtitle", "privacyPolicyUrl")
# Apple's limits (characters) and the fields that must be HTTPS URLs; checked before any request is made.
LIMITS = {"name": 30, "subtitle": 30, "promotionalText": 170, "description": 4000, "keywords": 100, "whatsNew": 4000}
URL_FIELDS = ("privacyPolicyUrl", "supportUrl", "marketingUrl")


class SyncError(Exception):
    pass


# ---------------------------------------------------------------- JWT

def _der_to_raw(der: bytes) -> bytes:
    assert der[0] == 0x30
    i = 2 if der[1] < 0x80 else 2 + (der[1] & 0x7F)
    parts = []
    for _ in range(2):
        assert der[i] == 0x02
        n = der[i + 1]
        parts.append(der[i + 2:i + 2 + n].lstrip(b"\x00").rjust(32, b"\x00"))
        i += 2 + n
    return b"".join(parts)


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def make_jwt(key_file: str, key_id: str, issuer: str, now: float | None = None) -> str:
    now = int(time.time() if now is None else now)
    head = _b64(json.dumps({"alg": "ES256", "kid": key_id, "typ": "JWT"}, separators=(",", ":")).encode())
    body = _b64(json.dumps({"iss": issuer, "iat": now, "exp": now + 600, "aud": "appstoreconnect-v1"},
                           separators=(",", ":")).encode())
    signing_input = f"{head}.{body}".encode()
    r = subprocess.run(["openssl", "dgst", "-sha256", "-sign", key_file], input=signing_input,
                       capture_output=True, check=False)
    if r.returncode != 0:
        raise SyncError("openssl could not sign with the key file")
    return f"{head}.{body}.{_b64(_der_to_raw(r.stdout))}"


# ---------------------------------------------------------------- client

def urllib_transport(method, url, headers, body):
    """(status, parsed json or None). No redirects are followed; an Authorization header only goes to the API host."""
    host = urllib.parse.urlparse(url).hostname
    if "Authorization" in headers and host != HOST:
        raise SyncError("refusing to send credentials to another host")

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None

    opener = urllib.request.build_opener(NoRedirect)
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with opener.open(req, timeout=60) as r:
            raw, status = r.read(), r.status
    except urllib.error.HTTPError as e:
        raw, status = e.read(), e.code
    try:
        return status, json.loads(raw) if raw else None
    except ValueError:
        return status, None


class Client:
    def __init__(self, token: str, transport=urllib_transport, apply: bool = False):
        self.token, self.transport, self.apply = token, transport, apply
        self.writes: list[str] = []

    def call(self, method: str, path: str, body=None, expect=(200, 201, 204)):
        if method == "DELETE" or any(f in path for f in FORBIDDEN_PATHS):
            raise SyncError(f"refused by design: {method} {path.split('?')[0]}")
        if method != "GET" and not self.apply:
            raise SyncError("write attempted in dry-run mode")  # a bug guard: callers must check self.apply
        headers = {"Authorization": f"Bearer {self.token}", "Accept": "application/json"}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        status, j = self.transport(method, f"https://{HOST}{path}", headers, data)
        if method != "GET":
            self.writes.append(f"{method} {path.split('?')[0]} -> {status}")
        if status not in expect:
            errs = "; ".join(f"{e.get('code')}: {e.get('title')}" for e in (j or {}).get("errors", [])[:3])
            raise SyncError(f"{method} {path.split('?')[0]} failed with HTTP {status} {errs}".strip())
        return j or {}

    def get(self, path):
        return self.call("GET", path)


# ---------------------------------------------------------------- helpers

def is_ready(value) -> bool:
    return isinstance(value, str) and value.strip() != "" and not value.strip().startswith("TODO")


def png_size(path: str) -> tuple[int, int]:
    with open(path, "rb") as f:
        head = f.read(24)
    if head[:8] != b"\x89PNG\r\n\x1a\n" or head[12:16] != b"IHDR":
        raise SyncError(f"{os.path.basename(path)} is not a PNG")
    return struct.unpack(">II", head[16:24])


def load_metadata(directory: str) -> dict:
    out = {}
    for locale in LOCALES.values():
        path = os.path.join(directory, f"{locale}.json")
        with open(path, encoding="utf-8") as f:
            m = json.load(f)
        if m.get("locale") != locale:
            raise SyncError(f"{path}: locale mismatch")
        for group in ("appInfo", "version"):
            for key, value in m[group].items():
                if not is_ready(value):
                    continue
                if key in LIMITS and len(value) > LIMITS[key]:
                    raise SyncError(f"{locale} {key}: {len(value)} characters, limit {LIMITS[key]}")
                if key in URL_FIELDS and not re.fullmatch(r"https://[^\s/]+(/\S*)?", value):
                    raise SyncError(f"{locale} {key}: not an https URL")
        out[locale] = m
    return out


def collect_screenshots(root: str) -> dict:
    """{(device, locale): [paths]} after checking sizes, names and count."""
    found: dict = {}
    for device, (_, sizes) in DEVICES.items():
        for lang, locale in LOCALES.items():
            d = os.path.join(root, device, lang)
            if not os.path.isdir(d):
                continue
            files = sorted(f for f in os.listdir(d) if f.endswith(".png"))
            if not 1 <= len(files) <= 10:
                raise SyncError(f"{device}/{lang}: need 1 to 10 screenshots, found {len(files)}")
            for f in files:
                if not re.fullmatch(r"[0-9]{2}-[a-z-]+\.png", f):
                    raise SyncError(f"{device}/{lang}/{f}: unexpected file name")
                size = png_size(os.path.join(d, f))
                if size not in sizes:
                    raise SyncError(f"{device}/{lang}/{f}: size {size} is not accepted for {device}")
            found[(device, locale)] = [os.path.join(d, f) for f in files]
    return found


# ---------------------------------------------------------------- sync

def sync(c: Client, bundle_id: str, version: str, build: str, meta: dict, shots: dict, log=print) -> dict:
    report = {"conflicts": [], "skipped": [], "done": []}

    def note(kind, text):
        report[kind].append(text)
        log(f"[{kind}] {text}")

    apps = c.get(f"/v1/apps?filter[bundleId]={bundle_id}&limit=2")["data"]
    if len(apps) != 1:
        raise SyncError(f"expected exactly one app for the bundle ID, found {len(apps)}")
    app_id = apps[0]["id"]

    versions = c.get(f"/v1/apps/{app_id}/appStoreVersions?filter[platform]=IOS&limit=50")["data"]
    mine = [v for v in versions if v["attributes"]["versionString"] == version]
    drafts = [v for v in versions if v["attributes"]["appStoreState"] == EDITABLE]
    if mine and mine[0]["attributes"]["appStoreState"] != EDITABLE:
        raise SyncError(f"version {version} exists in state {mine[0]['attributes']['appStoreState']}, not an editable draft")
    adopted = False
    if not mine and len(drafts) > 1:
        raise SyncError("several drafts are open; not choosing one")
    if not mine and drafts:
        # An existing draft with another version string (e.g. 1.0) is kept as it is: its texts and screenshots are free to fill,
        # but its version string is not changed and a build of another version cannot be attached to it.
        mine, adopted = drafts, True
    if mine:
        vid = mine[0]["id"]
        note("done", f"draft {mine[0]['attributes']['versionString']} exists" + (" (kept, not renamed)" if adopted else ""))
        if adopted:
            note("conflicts", f"draft is {mine[0]['attributes']['versionString']}, the build is {version} ({build}): "
                              "a build can only be selected for the same version string; set the version in App Store Connect")
    elif c.apply:
        vid = c.call("POST", "/v1/appStoreVersions", {"data": {
            "type": "appStoreVersions", "attributes": {"platform": "IOS", "versionString": version},
            "relationships": {"app": {"data": {"type": "apps", "id": app_id}}}}})["data"]["id"]
        note("done", f"created draft {version}")
    else:
        note("skipped", f"would create draft {version}")
        vid = None

    # build
    builds = c.get(f"/v1/builds?filter[app]={app_id}&filter[version]={build}"
                   f"&filter[preReleaseVersion.version]={version}&limit=5")["data"]
    ok = [b for b in builds if b["attributes"].get("processingState") == "VALID" and not b["attributes"].get("expired")]
    if len(ok) != 1:
        note("skipped", f"build {version} ({build}): {len(ok)} valid builds found (still processing or missing)")
    elif vid and not adopted:
        cur = c.get(f"/v1/appStoreVersions/{vid}/relationships/build")["data"]
        if cur and cur["id"] != ok[0]["id"]:
            note("conflicts", "another build is already selected; not replaced")
        elif cur:
            note("done", f"build {build} already selected")
        elif c.apply:
            c.call("PATCH", f"/v1/appStoreVersions/{vid}/relationships/build",
                   {"data": {"type": "builds", "id": ok[0]["id"]}})
            note("done", f"selected build {build}")
        else:
            note("skipped", f"would select build {build}")

    def fill(kind, parent_path, fields, locale, values, rel, label):
        """Create the localization when missing, otherwise fill only EMPTY remote fields. Returns the localization id."""
        have = {x["attributes"]["locale"]: x for x in c.get(parent_path)["data"]}
        want = {k: v for k, v in values.items() if k in fields and is_ready(v)}
        for k in fields:
            if k in values and values[k] != "" and not is_ready(values[k]):
                note("skipped", f"{label} {locale}.{k}: placeholder, not sent")
        loc = have.get(locale)
        if loc is None:
            if not want:
                note("skipped", f"{label} {locale}: nothing ready to create")
                return None
            if not c.apply:
                note("skipped", f"would create {label} {locale} ({', '.join(sorted(want))})")
                return None
            r = c.call("POST", f"/v1/{kind}", {"data": {"type": kind, "attributes": {"locale": locale, **want},
                                                         "relationships": rel}})
            note("done", f"created {label} {locale}")
            return r["data"]["id"]
        patch = {}
        for k, v in want.items():
            cur = (loc["attributes"].get(k) or "").strip()
            if cur == "":
                patch[k] = v
            elif cur != v:
                note("conflicts", f"{label} {locale}.{k}: remote text differs, kept")
        if patch and c.apply:
            c.call("PATCH", f"/v1/{kind}/{loc['id']}", {"data": {"type": kind, "id": loc["id"], "attributes": patch}})
            note("done", f"filled {label} {locale}: {', '.join(sorted(patch))}")
        elif patch:
            note("skipped", f"would fill {label} {locale}: {', '.join(sorted(patch))}")
        return loc["id"]

    # app info (name, subtitle, privacy URL) of the editable app info
    infos = [i for i in c.get(f"/v1/apps/{app_id}/appInfos")["data"] if i["attributes"].get("appStoreState") == EDITABLE]
    if len(infos) == 1:
        for locale, m in meta.items():
            fill("appInfoLocalizations", f"/v1/appInfos/{infos[0]['id']}/appInfoLocalizations", INFO_TEXT, locale,
                 m["appInfo"], {"appInfo": {"data": {"type": "appInfos", "id": infos[0]["id"]}}}, "app info")
    else:
        note("skipped", f"app info: {len(infos)} editable records, not touched")

    # version localizations and screenshots
    if vid:
        loc_ids = {}
        for locale, m in meta.items():
            loc_ids[locale] = fill("appStoreVersionLocalizations", f"/v1/appStoreVersions/{vid}/appStoreVersionLocalizations",
                                   VERSION_TEXT, locale, m["version"],
                                   {"appStoreVersion": {"data": {"type": "appStoreVersions", "id": vid}}}, "version")
        for (device, locale), files in sorted(shots.items()):
            lid = loc_ids.get(locale)
            display = DEVICES[device][0]
            if lid is None:
                note("skipped", f"screenshots {device} {locale}: no localization yet")
                continue
            sets = c.get(f"/v1/appStoreVersionLocalizations/{lid}/appScreenshotSets")["data"]
            s = next((x for x in sets if x["attributes"]["screenshotDisplayType"] == display), None)
            if s and c.get(f"/v1/appScreenshotSets/{s['id']}/appScreenshots")["data"]:
                note("skipped", f"screenshots {device} {locale}: set already has screenshots, left alone")
                continue
            if not c.apply:
                note("skipped", f"would upload {len(files)} screenshots {device} {locale} ({display})")
                continue
            if s is None:
                s = c.call("POST", "/v1/appScreenshotSets", {"data": {
                    "type": "appScreenshotSets", "attributes": {"screenshotDisplayType": display},
                    "relationships": {"appStoreVersionLocalization": {
                        "data": {"type": "appStoreVersionLocalizations", "id": lid}}}}})["data"]
            for path in files:
                upload_screenshot(c, s["id"], path)
            note("done", f"uploaded {len(files)} screenshots {device} {locale}")
    return report


def upload_screenshot(c: Client, set_id: str, path: str):
    with open(path, "rb") as f:
        data = f.read()
    r = c.call("POST", "/v1/appScreenshots", {"data": {
        "type": "appScreenshots", "attributes": {"fileName": os.path.basename(path), "fileSize": len(data)},
        "relationships": {"appScreenshotSet": {"data": {"type": "appScreenshotSets", "id": set_id}}}}})["data"]
    for op in r["attributes"]["uploadOperations"]:
        part = data[op["offset"]:op["offset"] + op["length"]]
        headers = {h["name"]: h["value"] for h in op["requestHeaders"]}
        status, _ = c.transport(op["method"], op["url"], headers, part)  # never with the Authorization header
        if status not in (200, 201, 204):
            raise SyncError(f"part upload of {os.path.basename(path)} failed with HTTP {status}")
    c.call("PATCH", f"/v1/appScreenshots/{r['id']}", {"data": {
        "type": "appScreenshots", "id": r["id"],
        "attributes": {"uploaded": True, "sourceFileChecksum": hashlib.md5(data).hexdigest()}}})


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--bundle-id", required=True)
    p.add_argument("--version", required=True)
    p.add_argument("--build", required=True)
    p.add_argument("--metadata", required=True)
    p.add_argument("--screenshots", required=True)
    p.add_argument("--apply", action="store_true")
    a = p.parse_args(argv)
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", a.version) or not re.fullmatch(r"[1-9][0-9]*", a.build):
        print("bad version or build", file=sys.stderr)
        return 2
    try:
        env = {k: os.environ.get(k, "") for k in ("ASC_KEY_FILE", "ASC_KEY_ID", "ASC_ISSUER_ID")}
        if not all(env.values()):
            raise SyncError("ASC_KEY_FILE, ASC_KEY_ID and ASC_ISSUER_ID are required")
        if not re.fullmatch(r"[A-Z0-9]{10}", env["ASC_KEY_ID"]) or not re.fullmatch(r"[0-9A-Fa-f-]{36}", env["ASC_ISSUER_ID"]):
            raise SyncError("key ID or issuer ID has an unexpected shape")
        meta, shots = load_metadata(a.metadata), collect_screenshots(a.screenshots)
        c = Client(make_jwt(env["ASC_KEY_FILE"], env["ASC_KEY_ID"], env["ASC_ISSUER_ID"]), apply=a.apply)
        print(f"mode: {'APPLY (draft only)' if a.apply else 'DRY RUN (read only)'}")
        r = sync(c, a.bundle_id, a.version, a.build, meta, shots)
        print(f"summary: {len(r['done'])} done, {len(r['skipped'])} skipped, {len(r['conflicts'])} conflicts, "
              f"{len(c.writes)} write requests")
        return 1 if r["conflicts"] else 0
    except SyncError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
