"""app/tool/asc_sync.py against an IN-MEMORY fake of the App Store Connect API (simulated: no network, no Apple account).

The fake implements only the endpoints the tool is allowed to use; anything else answers 404 so a stray request fails the test.
What this cannot show: whether Apple accepts the display types, sizes or attribute names (see docs/IOS_STORE_PREP.md)."""
import base64
import hashlib
import importlib.util
import json
import re
import shutil
import struct
import subprocess
import zlib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("asc_sync", ROOT / "app/tool/asc_sync.py")
asc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(asc)

BUNDLE = "net.cativa.apps.hifiBridge"


def png(path: Path, size):
    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", *size, 8, 2, 0, 0, 0)) + chunk(b"IEND", b""))


class FakeAsc:
    """Just enough of the API. `calls` records (method, host, path, has_auth, body)."""

    def __init__(self, versions=None, infos=None, builds=None, selected=None, locs=None, sets=None):
        self.calls, self.n = [], 100
        self.versions = versions if versions is not None else []
        self.infos = infos if infos is not None else [("i1", "PREPARE_FOR_SUBMISSION")]
        self.builds = builds if builds is not None else [("b13", "VALID")]
        self.selected = selected
        self.locs = locs or {}          # locale -> attributes (version localizations of the draft)
        self.sets = sets or {}          # locale -> {displayType: [screenshots]}
        self.info_locs = {}
        self.uploaded = {}
        self.finished = []

    def new(self, p):
        self.n += 1
        return f"{p}{self.n}"

    def __call__(self, method, url, headers, body):
        m = re.match(r"https://([^/]+)(/[^?]*)(\?.*)?$", url)
        host, path = m.group(1), m.group(2)
        data = json.loads(body) if body and headers.get("Content-Type") == "application/json" else body
        self.calls.append((method, host, path, "Authorization" in headers, data))
        if host != asc.HOST:                                   # the screenshot upload target
            self.uploaded.setdefault(url, b"")
            self.uploaded[url] += body
            return 200, None
        ok = lambda d: (200, {"data": d})
        if (method, path) == ("GET", "/v1/apps"):
            return ok([{"id": "app1"}])
        if (method, path) == ("GET", "/v1/apps/app1/appStoreVersions"):
            return ok([{"id": i, "attributes": {"versionString": v, "appStoreState": s}} for i, v, s in self.versions])
        if (method, path) == ("POST", "/v1/appStoreVersions"):
            vid = self.new("v")
            self.versions.append((vid, data["data"]["attributes"]["versionString"], "PREPARE_FOR_SUBMISSION"))
            return 201, {"data": {"id": vid}}
        if (method, path) == ("GET", "/v1/builds"):
            return ok([{"id": i, "attributes": {"processingState": s, "expired": False}} for i, s in self.builds])
        mm = re.fullmatch(r"/v1/appStoreVersions/(v\d+|v)/relationships/build", path)
        if mm and method == "GET":
            return ok({"id": self.selected} if self.selected else None)
        if mm and method == "PATCH":
            self.selected = data["data"]["id"]
            return 204, None
        if (method, path) == ("GET", "/v1/apps/app1/appInfos"):
            return ok([{"id": i, "attributes": {"appStoreState": s}} for i, s in self.infos])
        if re.fullmatch(r"/v1/appInfos/\w+/appInfoLocalizations", path) and method == "GET":
            return ok([{"id": "il-" + k, "attributes": {"locale": k, **v}} for k, v in self.info_locs.items()])
        if (method, path) == ("POST", "/v1/appInfoLocalizations"):
            a = dict(data["data"]["attributes"]); self.info_locs[a.pop("locale")] = a
            return 201, {"data": {"id": self.new("il")}}
        if re.fullmatch(r"/v1/appStoreVersions/\w+/appStoreVersionLocalizations", path) and method == "GET":
            return ok([{"id": "vl-" + k, "attributes": {"locale": k, **v}} for k, v in self.locs.items()])
        if (method, path) == ("POST", "/v1/appStoreVersionLocalizations"):
            a = dict(data["data"]["attributes"]); loc = a.pop("locale"); self.locs[loc] = a
            return 201, {"data": {"id": "vl-" + loc}}
        mm = re.fullmatch(r"/v1/(appStoreVersionLocalizations|appInfoLocalizations)/(\w+-[\w-]+)", path)
        if mm and method == "PATCH":
            self.patched = (mm.group(1), mm.group(2), data["data"]["attributes"])
            self.locs[mm.group(2)[3:]].update(data["data"]["attributes"]) if mm.group(1).startswith("appStoreV") else None
            return 200, {"data": {}}
        mm = re.fullmatch(r"/v1/appStoreVersionLocalizations/vl-([\w-]+)/appScreenshotSets", path)
        if mm and method == "GET":
            return ok([{"id": f"set-{mm.group(1)}-{t}", "attributes": {"screenshotDisplayType": t}}
                       for t in self.sets.get(mm.group(1), {})])
        if (method, path) == ("POST", "/v1/appScreenshotSets"):
            loc = data["data"]["relationships"]["appStoreVersionLocalization"]["data"]["id"][3:]
            t = data["data"]["attributes"]["screenshotDisplayType"]
            self.sets.setdefault(loc, {})[t] = []
            return 201, {"data": {"id": f"set-{loc}-{t}"}}
        mm = re.fullmatch(r"/v1/appScreenshotSets/set-([\w-]+?)-(APP_\w+)/appScreenshots", path)
        if mm and method == "GET":
            return ok([{"id": s} for s in self.sets.get(mm.group(1), {}).get(mm.group(2), [])])
        if (method, path) == ("POST", "/v1/appScreenshots"):
            size = data["data"]["attributes"]["fileSize"]
            sid = self.new("s")
            half = size // 2
            return 201, {"data": {"id": sid, "attributes": {"uploadOperations": [
                {"method": "PUT", "url": f"https://cdn.example.test/{sid}/1", "offset": 0, "length": half,
                 "requestHeaders": [{"name": "Content-Type", "value": "image/png"}]},
                {"method": "PUT", "url": f"https://cdn.example.test/{sid}/2", "offset": half, "length": size - half,
                 "requestHeaders": []}]}}}
        mm = re.fullmatch(r"/v1/appScreenshots/(s\d+)", path)
        if mm and method == "PATCH":
            self.finished.append((mm.group(1), data["data"]["attributes"]))
            return 200, {"data": {}}
        return 404, {"errors": [{"code": "NOT_FOUND", "title": f"{method} {path}"}]}


def meta(ready=True):
    v = {"description": "A real description", "keywords": "a,b", "promotionalText": "", "supportUrl": "https://example.test/support",
         "marketingUrl": "", "whatsNew": "First beta"} if ready else {k: "TODO" for k in asc.VERSION_TEXT}
    i = {"name": "Hi-Fi Bridge", "subtitle": "Sub", "privacyPolicyUrl": "https://example.test/p"} if ready else {k: "TODO" for k in asc.INFO_TEXT}
    return {loc: {"locale": loc, "appInfo": dict(i), "version": dict(v)} for loc in ("en-US", "de-DE")}


@pytest.fixture
def shots(tmp_path):
    for dev, size in (("iphone-69", (1320, 2868)), ("ipad-13", (2064, 2752))):
        for lang in ("en", "de"):
            for n in ("01-overview", "02-devices"):
                png(tmp_path / dev / lang / f"{n}.png", size)
    return asc.collect_screenshots(str(tmp_path))


def run(fake, meta_, shots_, apply, quiet=True):
    c = asc.Client("jwt-test-value", transport=fake, apply=apply)
    return c, asc.sync(c, BUNDLE, "0.4.1", "13", meta_, shots_, log=lambda *_: None)


def writes(fake):
    return [x for x in fake.calls if x[0] != "GET" and x[1] == asc.HOST]


def test_dry_run_sends_only_get_requests_and_reports_the_plan(shots):
    fake = FakeAsc()
    c, r = run(fake, meta(), shots, apply=False)
    assert all(x[0] == "GET" for x in fake.calls) and c.writes == []
    assert any("would create draft 0.4.1" in s for s in r["skipped"])


def test_dry_run_with_existing_draft_still_writes_nothing(shots):
    fake = FakeAsc(versions=[("v1", "0.4.1", "PREPARE_FOR_SUBMISSION")], locs={"en-US": {}, "de-DE": {}})
    c, r = run(fake, meta(), shots, apply=False)
    assert all(x[0] == "GET" for x in fake.calls)
    assert any("would select build 13" in s for s in r["skipped"])
    assert any("would upload 2 screenshots iphone-69 en-US" in s for s in r["skipped"])


def test_apply_builds_the_whole_draft_and_never_touches_review_or_testers(shots):
    fake = FakeAsc()
    c, r = run(fake, meta(), shots, apply=True)
    assert fake.selected == "b13"
    assert set(fake.locs) == {"en-US", "de-DE"} and fake.locs["de-DE"]["whatsNew"] == "First beta"
    assert "promotionalText" not in fake.locs["en-US"] and "marketingUrl" not in fake.locs["en-US"]   # empty stays unsent
    assert {k for k in fake.sets} == {"en-US", "de-DE"}
    assert len(fake.finished) == 8                                       # 2 devices x 2 languages x 2 images
    assert not r["conflicts"]
    paths = " ".join(x[2] for x in fake.calls)
    assert not re.search(r"reviewSubmission|betaGroup|betaTester|appPrice|ageRating|builds/", paths)
    assert all(x[0] != "DELETE" for x in fake.calls)


def test_screenshot_bytes_go_to_the_upload_host_without_credentials_and_with_a_matching_checksum(shots):
    fake = FakeAsc(versions=[("v1", "0.4.1", "PREPARE_FOR_SUBMISSION")])
    run(fake, meta(), shots, apply=True)
    cdn = [x for x in fake.calls if x[1] != asc.HOST]
    assert cdn and not any(x[3] for x in cdn)
    first = shots[sorted(shots)[0]][0]            # the first uploaded file
    sid = fake.finished[0][0]
    body = fake.uploaded[f"https://cdn.example.test/{sid}/1"] + fake.uploaded[f"https://cdn.example.test/{sid}/2"]
    assert body == Path(first).read_bytes()
    assert fake.finished[0][1] == {"uploaded": True, "sourceFileChecksum": hashlib.md5(body).hexdigest()}


def test_placeholders_are_never_sent(shots):
    fake = FakeAsc(versions=[("v1", "0.4.1", "PREPARE_FOR_SUBMISSION")])
    c, r = run(fake, meta(ready=False), shots, apply=True)
    assert fake.locs == {} and fake.info_locs == {}
    assert any("placeholder" in s for s in r["skipped"]) and not fake.finished


def test_a_different_remote_text_is_a_conflict_and_is_kept(shots):
    fake = FakeAsc(versions=[("v1", "0.4.1", "PREPARE_FOR_SUBMISSION")],
                   locs={"en-US": {"description": "Written in the web UI", "keywords": ""}})
    c, r = run(fake, meta(), shots, apply=True)
    assert fake.locs["en-US"]["description"] == "Written in the web UI"
    assert fake.locs["en-US"]["keywords"] == "a,b"                       # an empty remote field is filled
    assert any("description: remote text differs" in s for s in r["conflicts"])


def test_a_released_or_other_version_is_never_edited(shots):
    with pytest.raises(asc.SyncError, match="not an editable draft"):
        run(FakeAsc(versions=[("v1", "0.4.1", "READY_FOR_SALE")]), meta(), shots, apply=True)
    with pytest.raises(asc.SyncError, match="several drafts"):
        run(FakeAsc(versions=[("v1", "0.4.0", "PREPARE_FOR_SUBMISSION"), ("v2", "1.0", "PREPARE_FOR_SUBMISSION")]),
            meta(), shots, apply=True)
    fake = FakeAsc(versions=[("v1", "0.4.0", "READY_FOR_SALE")])
    run(fake, meta(), shots, apply=True)                                 # an older released version does not block a new draft
    assert any(v[1] == "0.4.1" for v in fake.versions)


def test_another_selected_build_is_reported_not_replaced(shots):
    fake = FakeAsc(versions=[("v1", "0.4.1", "PREPARE_FOR_SUBMISSION")], selected="b12")
    c, r = run(fake, meta(), shots, apply=True)
    assert fake.selected == "b12" and any("another build" in s for s in r["conflicts"])


def test_a_build_that_is_still_processing_is_not_selected(shots):
    fake = FakeAsc(versions=[("v1", "0.4.1", "PREPARE_FOR_SUBMISSION")], builds=[("b13", "PROCESSING")])
    c, r = run(fake, meta(), shots, apply=True)
    assert fake.selected is None and any("0 valid builds" in s for s in r["skipped"])


def test_a_screenshot_set_with_images_is_left_alone(shots):
    fake = FakeAsc(versions=[("v1", "0.4.1", "PREPARE_FOR_SUBMISSION")],
                   locs={"en-US": {}}, sets={"en-US": {"APP_IPHONE_67": ["existing"]}})
    c, r = run(fake, meta(), shots, apply=True)
    assert fake.sets["en-US"]["APP_IPHONE_67"] == ["existing"]
    assert any("already has screenshots" in s for s in r["skipped"])


@pytest.mark.parametrize("method,path", [("DELETE", "/v1/appScreenshots/x"), ("POST", "/v1/reviewSubmissions"),
                                          ("POST", "/v1/betaGroups"), ("POST", "/v1/appStoreVersionSubmissions"),
                                          ("POST", "/v1/builds/b13/relationships/x"), ("PATCH", "/v1/ageRatingDeclarations/1")])
def test_the_client_refuses_destructive_and_publishing_endpoints(method, path):
    c = asc.Client("t", transport=lambda *a: (200, {}), apply=True)
    with pytest.raises(asc.SyncError, match="refused by design"):
        c.call(method, path, {})


def test_writing_in_dry_run_mode_is_a_bug_guard():
    with pytest.raises(asc.SyncError, match="dry-run"):
        asc.Client("t", transport=lambda *a: (200, {}), apply=False).call("POST", "/v1/appStoreVersions", {})


def test_credentials_are_never_sent_to_another_host():
    with pytest.raises(asc.SyncError, match="another host"):
        asc.urllib_transport("GET", "https://example.test/x", {"Authorization": "Bearer x"}, None)


def test_screenshots_need_the_exact_sizes_and_names(tmp_path):
    png(tmp_path / "iphone-69/en/01-overview.png", (1170, 2532))
    with pytest.raises(asc.SyncError, match="not accepted"):
        asc.collect_screenshots(str(tmp_path))
    png(tmp_path / "iphone-69/en/01-overview.png", (1320, 2868))
    png(tmp_path / "iphone-69/en/Overview.png", (1320, 2868))
    with pytest.raises(asc.SyncError, match="unexpected file name"):
        asc.collect_screenshots(str(tmp_path))


@pytest.mark.skipif(shutil.which("openssl") is None, reason="needs the openssl binary (the CI signing step has it)")
def test_the_jwt_is_a_valid_es256_token_signed_with_the_key_file(tmp_path):
    key, pub = tmp_path / "k.p8", tmp_path / "p.pem"
    subprocess.run(["openssl", "genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256", "-out", key], check=True,
                   capture_output=True)
    subprocess.run(["openssl", "pkey", "-in", key, "-pubout", "-out", pub], check=True, capture_output=True)
    tok = asc.make_jwt(str(key), "ABCDE12345", "12345678-1234-1234-1234-123456789abc", now=1_000_000)
    h, p, s = tok.split(".")
    pad = lambda x: base64.urlsafe_b64decode(x + "=" * (-len(x) % 4))
    assert json.loads(pad(h)) == {"alg": "ES256", "kid": "ABCDE12345", "typ": "JWT"}
    claims = json.loads(pad(p))
    assert claims["aud"] == "appstoreconnect-v1" and claims["exp"] - claims["iat"] == 600
    raw = pad(s)
    assert len(raw) == 64
    r, sv = raw[:32], raw[32:]
    def der_int(b):
        b = b.lstrip(b"\x00") or b"\x00"
        b = b"\x00" + b if b[0] & 0x80 else b
        return b"\x02" + bytes([len(b)]) + b

    body = der_int(r) + der_int(sv)
    (tmp_path / "sig.der").write_bytes(b"\x30" + bytes([len(body)]) + body)
    (tmp_path / "msg").write_bytes(f"{h}.{p}".encode())
    v = subprocess.run(["openssl", "dgst", "-sha256", "-verify", pub, "-signature", tmp_path / "sig.der", tmp_path / "msg"],
                       capture_output=True, text=True)
    assert "Verified OK" in v.stdout, v.stdout + v.stderr


def test_main_rejects_missing_or_malformed_credentials_without_network(tmp_path, monkeypatch, capsys):
    (tmp_path / "m").mkdir()
    args = ["--bundle-id", BUNDLE, "--version", "0.4.1", "--build", "13", "--metadata", str(tmp_path / "m"),
            "--screenshots", str(tmp_path)]
    for k in ("ASC_KEY_FILE", "ASC_KEY_ID", "ASC_ISSUER_ID"):
        monkeypatch.delenv(k, raising=False)
    assert asc.main(args) == 1 and "required" in capsys.readouterr().err
    monkeypatch.setenv("ASC_KEY_FILE", "/nonexistent")
    monkeypatch.setenv("ASC_KEY_ID", "bad")
    monkeypatch.setenv("ASC_ISSUER_ID", "bad")
    assert asc.main(args) == 1 and "unexpected shape" in capsys.readouterr().err
    assert asc.main(["--bundle-id", BUNDLE, "--version", "x", "--build", "13", "--metadata", "m", "--screenshots", "s"]) == 2


def test_an_existing_draft_with_another_version_string_is_filled_but_not_renamed_and_gets_no_build(shots):
    fake = FakeAsc(versions=[("v1", "1.0", "PREPARE_FOR_SUBMISSION")])
    c, r = run(fake, meta(), shots, apply=True)
    assert fake.versions == [("v1", "1.0", "PREPARE_FOR_SUBMISSION")]       # no rename, no second draft
    assert fake.selected is None
    assert any("draft is 1.0, the build is 0.4.1 (13)" in s for s in r["conflicts"])
    assert set(fake.locs) == {"en-US", "de-DE"} and len(fake.finished) == 8   # the free fields and screenshots still go in
    assert not any(x[0] == "PATCH" and "appStoreVersions" in x[2] for x in fake.calls)


def test_the_committed_store_texts_are_complete_within_apples_limits_and_https():
    m = asc.load_metadata(str(ROOT / "store/ios/metadata"))             # raises on a limit or URL violation
    for loc, d in m.items():
        for k in ("name", "subtitle", "privacyPolicyUrl"):
            assert asc.is_ready(d["appInfo"][k]), (loc, k)
        for k in ("description", "keywords", "promotionalText", "supportUrl"):
            assert asc.is_ready(d["version"][k]), (loc, k)
        assert d["version"]["whatsNew"] == "" and d["version"]["marketingUrl"] == ""   # not supplied: never sent
    assert m["de-DE"]["version"]["supportUrl"].endswith("/hifi-bridge/support/")
    assert m["en-US"]["version"]["supportUrl"].endswith("/hifi-bridge/en/support/")


def test_too_long_or_non_https_texts_are_rejected_before_any_request(tmp_path):
    import shutil
    d = tmp_path / "m"
    shutil.copytree(ROOT / "store/ios/metadata", d)
    f = d / "en-US.json"
    j = json.loads(f.read_text())
    j["version"]["keywords"] = "x" * 101
    f.write_text(json.dumps(j))
    with pytest.raises(asc.SyncError, match="keywords: 101 characters"):
        asc.load_metadata(str(d))
    j["version"]["keywords"] = "ok"
    j["appInfo"]["privacyPolicyUrl"] = "http://example.test/p"
    f.write_text(json.dumps(j))
    with pytest.raises(asc.SyncError, match="not an https URL"):
        asc.load_metadata(str(d))
