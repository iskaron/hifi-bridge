"""app/tool/asc_ready.py against an IN-MEMORY fake of the App Store Connect API (simulated: no network, no Apple account)."""
import importlib.util
import io
import pathlib
import re
import urllib.error

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("asc_ready", ROOT / "app/tool/asc_ready.py")
ready = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ready)

SECRET = "SENTINEL-personal-or-secret"


def res(i, **attrs):
    return {"id": i, "attributes": attrs}


MANUAL_PRICES = "/v1/appPriceSchedules/ps/manualPrices?include=appPricePoint,territory&limit=200"
AUTO_PRICES = "/v1/appPriceSchedules/ps/automaticPrices?include=appPricePoint,territory&limit=200"
POINTS = [{"type": "appPricePoints", "id": "pp0", "attributes": {"customerPrice": "0.0"}},
          {"type": "appPricePoints", "id": "pp1", "attributes": {"customerPrice": "0.99"}}]


def price(point, start=None, end=None):
    return {"id": f"{point}-{start}", "attributes": {"startDate": start, "endDate": end},
            "relationships": {"appPricePoint": {"data": {"id": point}}}}


def complete_app():
    r = {
        "/v1/apps?filter[bundleId]=x.y&limit=2": [res("app", contentRightsDeclaration="DOES_NOT_USE_THIRD_PARTY_CONTENT")],
        "/v1/apps/app/appStoreVersions?filter[platform]=IOS&limit=50":
            [res("ver", versionString="0.4.1", appStoreState="PREPARE_FOR_SUBMISSION", copyright=SECRET)],
        "/v1/builds?filter[app]=app&filter[version]=14&filter[preReleaseVersion.version]=0.4.1&limit=5":
            [res("b14", processingState="VALID", expired=False, usesNonExemptEncryption=False)],
        "/v1/appStoreVersions/ver/relationships/build": {"id": "b14"},
        "/v1/appStoreVersions/ver/appStoreVersionLocalizations":
            [res(f"v-{l}", locale=l, description=SECRET, keywords=SECRET, supportUrl=SECRET) for l in ("en-US", "de-DE")],
        "/v1/appStoreVersions/ver/appStoreReviewDetail": res(
            "rd", contactFirstName=SECRET, contactLastName=SECRET, contactPhone=SECRET, contactEmail=SECRET,
            notes=f"Tap Try without a bridge. {SECRET}", demoAccountRequired=False),
        "/v1/apps/app/appInfos": [res("info", appStoreState="PREPARE_FOR_SUBMISSION", appStoreAgeRating="FOUR_PLUS")],
        "/v1/appInfos/info/primaryCategory": {"id": "UTILITIES"},
        "/v1/appInfos/info/appInfoLocalizations":
            [res(f"i-{l}", locale=l, name=SECRET, privacyPolicyUrl=SECRET) for l in ("en-US", "de-DE")],
        "/v1/apps/app/appPriceSchedule": {"id": "ps"},
        "/v1/appPriceSchedules/ps/manualPrices?include=appPricePoint,territory&limit=200": [price("pp0")],
        "/v1/appPriceSchedules/ps/automaticPrices?include=appPricePoint,territory&limit=200": [price("pp0")],
        "/v1/appPriceSchedules/ps/baseTerritory": {"id": "DEU"},
        "/v1/apps/app/appAvailabilityV2": {"id": "av"},
        "/v2/appAvailabilities/av/territoryAvailabilities?limit=200": [res("t1", available=True), res("t2", available=False)],
    }
    for l in ("en-US", "de-DE"):
        r[f"/v1/appStoreVersionLocalizations/v-{l}/appScreenshotSets"] = [
            res(f"{l}-phone", screenshotDisplayType="APP_IPHONE_67"),
            res(f"{l}-pad", screenshotDisplayType="APP_IPAD_PRO_3GEN_129")]
        for s in ("phone", "pad"):
            r[f"/v1/appScreenshotSets/{l}-{s}/appScreenshots"] = [res("s", assetDeliveryState={"state": "COMPLETE"})]
    return r


class Fake:
    def __init__(self, routes, status=None):
        self.routes, self.status, self.urls = routes, status or {}, []

    def __call__(self, url, headers):
        self.urls.append(url)
        path = url.removeprefix("https://api.appstoreconnect.apple.com")
        if path in self.status:
            return self.status[path], {"errors": [{"detail": SECRET, "title": SECRET}]}
        if path not in self.routes:
            return 404, {"errors": [{"detail": SECRET}]}
        return 200, {"data": self.routes[path], "included": POINTS}


def run(fake):
    return ready.check_all(ready.Reader("token", fake), "x.y", "0.4.1", "14")


def by_status(results, status):
    return [t for s, t in results if s == status]


def test_complete_app_has_no_gap_but_still_lists_manual_points_and_promises_nothing():
    results = run(Fake(complete_app()))
    assert by_status(results, ready.MISSING) == [] and by_status(results, ready.UNVERIFIED) == []
    assert any("Datenschutz-Fragebogen" in t for t in by_status(results, ready.MANUAL))
    text = ready.summary(results, "0.4.1", "14")
    assert "keine Zusage der Einreichbarkeit" in text and SECRET not in text


@pytest.mark.parametrize("path,value,expected", [
    ("/v1/appStoreVersions/ver/relationships/build", {"id": "other"}, "Build 0.4.1 (14) ist in der Version ausgewählt"),
    ("/v1/appStoreVersions/ver/appStoreReviewDetail", None, "Review-Kontakt"),
    ("/v1/appScreenshotSets/de-DE-pad/appScreenshots", [], "de-DE: Screenshots ipad-13"),
    ("/v1/appInfos/info/primaryCategory", None, "Primäre Kategorie"),
    ("/v1/apps/app/appPriceSchedule", None, "Preis: kein Preisplan"),
    ("/v2/appAvailabilities/av/territoryAvailabilities?limit=200", [], "mindestens ein Land"),
    ("/v1/apps/app/appInfos", [res("info", state="PREPARE_FOR_SUBMISSION")], "Altersfreigabe"),
])
def test_missing_items_are_reported_as_missing(path, value, expected):
    routes = complete_app()
    routes[path] = value
    assert any(expected in t for t in by_status(run(Fake(routes)), ready.MISSING))


@pytest.mark.parametrize("status", [401, 403, 500, 302])
def test_an_unreadable_point_is_unverified_not_missing_and_the_rest_is_still_checked(status):
    results = run(Fake(complete_app(), {"/v1/apps/app/appPriceSchedule": status}))
    assert [t for t in by_status(results, ready.UNVERIFIED) if t.startswith("Preis")]
    assert by_status(results, ready.MISSING) == []
    assert any("Länder" in t for t in by_status(results, ready.OK))
    text = ready.summary(results, "0.4.1", "14")
    assert "Nicht einreichungsbereit bzw. nicht vollständig prüfbar" in text and SECRET not in text


def test_unfinished_processing_pagination_and_odd_answers_are_not_ok():
    routes = complete_app()
    routes["/v1/appScreenshotSets/en-US-pad/appScreenshots"] = [res("s", assetDeliveryState={"state": "UPLOAD_COMPLETE"})]
    routes["/v1/apps/app/appInfos"] = [{"unexpected": SECRET}]
    results = run(Fake(routes))
    open_points = by_status(results, ready.UNVERIFIED)
    assert any("en-US: Screenshots ipad-13" in t for t in open_points) and any("unerwartete Antwort" in t for t in open_points)
    paged = ready.Reader("t", lambda u, h: (200, {"data": [], "links": {"next": "https://evil.example/"}}))
    with pytest.raises(ready.Unreadable):
        paged.get("/v1/apps/app/appInfos")


def test_only_fixed_get_paths_on_the_apple_host_are_possible():
    fake = Fake(complete_app())
    run(fake)
    assert all(u.startswith("https://api.appstoreconnect.apple.com/v") for u in fake.urls)
    reader = ready.Reader("t", fake)
    for path in ("/v1/reviewSubmissions", "/v1/apps/app/appInfos/../users", "/v1/users"):
        with pytest.raises(ready.CheckError):
            reader.get(path)
    with pytest.raises(ready.CheckError):
        ready.get_only_transport("https://evil.example/v1/apps", {})
    src = (ROOT / "app/tool/asc_ready.py").read_text()
    assert re.findall(r'method="(\w+)"', src) == ["GET"]
    assert not re.search(r"\bdata=|\"(POST|PATCH|PUT|DELETE)\"", src)


def test_transport_follows_no_redirect_and_drops_error_bodies(monkeypatch):
    seen = {}

    class Opener:
        def __init__(self, handler):
            seen["redirect"] = handler().redirect_request()

        def open(self, req, timeout):
            seen["method"] = req.get_method()
            raise urllib.error.HTTPError(req.full_url, 302, SECRET, {}, io.BytesIO(SECRET.encode()))

    monkeypatch.setattr(ready.urllib.request, "build_opener", Opener)
    assert ready.get_only_transport("https://api.appstoreconnect.apple.com/v1/apps", {}) == (302, None)
    assert seen == {"redirect": None, "method": "GET"}


def test_main_exit_codes_summary_file_and_no_leak_on_errors(tmp_path, monkeypatch, capsys):
    pub = tmp_path / "pubspec.yaml"
    pub.write_text("name: a\nversion: 0.4.1+14\n")
    out = tmp_path / "summary.md"
    for k, v in (("ASC_KEY_FILE", "k"), ("ASC_KEY_ID", "ABCDEFGHIJ"), ("ASC_ISSUER_ID", "0" * 36),
                 ("GITHUB_STEP_SUMMARY", str(out))):
        monkeypatch.setenv(k, v)
    args = ["--bundle-id", "x.y", "--pubspec", str(pub)]
    assert ready.main(args, Fake(complete_app()), lambda *a: "token") == 0
    assert "App-Store-Prüfung 0.4.1 (14)" in out.read_text()
    assert ready.main(args, Fake({}), lambda *a: "token") == 1

    def boom(*a):
        raise RuntimeError(SECRET)

    assert ready.main(args, boom, lambda *a: "token") == 2
    assert ready.main(args, Fake({}), boom) == 2
    seen = capsys.readouterr()
    assert SECRET not in seen.out + seen.err


def test_workflow_is_manual_protected_read_only_and_handles_the_key_like_the_sync():
    def load(name):
        doc = yaml.safe_load((ROOT / ".github/workflows" / name).read_text())
        doc["on"] = doc.pop(True, doc.get("on"))
        return doc

    wf, sync = load("ios-store-readiness.yml"), load("ios-store-sync.yml")
    assert list(wf["on"]) == ["workflow_dispatch"] and not wf["on"]["workflow_dispatch"]
    assert wf["permissions"] == {"contents": "read"}
    job = wf["jobs"]["check"]
    assert job["permissions"] == {"contents": "read"}
    assert job["if"] == "github.ref == 'refs/heads/main'" and job["environment"] == "ios-store"
    checkout, step = job["steps"]
    assert checkout["with"] == {"persist-credentials": False}
    assert re.fullmatch(r"actions/checkout@[0-9a-f]{40}", checkout["uses"])
    other = sync["jobs"]["sync"]["steps"][-1]
    assert step["env"] == {k: v for k, v in other["env"].items() if k != "APPLY"}
    head = other["run"].split("[[ ")[0]
    assert step["run"].startswith(head) and "set -x" not in step["run"]
    assert "asc_ready.py" in step["run"] and "asc_sync" not in step["run"]


@pytest.mark.parametrize("manual,automatic,status,needle", [
    ([], [], ready.MISSING, "keiner hinterlegt (manuell 0, automatisch 0, Basisland DEU)"),
    ([price("pp0")], [], ready.OK, "kostenlos, aktiv"),
    ([], [price("pp0")], ready.OK, "kostenlos, aktiv (manuell 0, automatisch 1"),
    ([price("pp0")], [price("pp1")], ready.OK, "kostenpflichtig, aktiv"),
    ([price("pp0"), price("pp1", start="2999-01-01")], [], ready.MANUAL, "künftige Kostenpflicht"),
    ([price("pp0", start="2999-01-01")], [], ready.MANUAL, "nur künftige Preise"),
    ([price("pp1", end="2000-01-01")], [], ready.MISSING, "kein aktiver Preis"),
    ([price("unknown-point")], [], ready.UNVERIFIED, "Preis"),
])
def test_price_states_are_told_apart(manual, automatic, status, needle):
    routes = complete_app()
    routes[MANUAL_PRICES], routes[AUTO_PRICES] = manual, automatic
    assert any(needle in t for t in by_status(run(Fake(routes)), status))


@pytest.mark.parametrize("path,status", [(MANUAL_PRICES, 404), (AUTO_PRICES, 404), (AUTO_PRICES, 403)])
def test_an_unreadable_price_list_is_unknown_and_never_absent(path, status):
    results = run(Fake(complete_app(), {path: status}))
    assert any(t.startswith("Preis") for t in by_status(results, ready.UNVERIFIED))
    assert not any(t.startswith("Preis") for t in by_status(results, ready.MISSING) + by_status(results, ready.OK))


@pytest.mark.parametrize("value,status,needle", [
    ("FOUR_PLUS", ready.OK, "Altersfreigabe (von Apple berechnet): FOUR_PLUS"),
    (None, ready.MISSING, "Altersfreigabe"),
    (SECRET, ready.UNVERIFIED, "Altersfreigabe: unbekannter Wert"),
])
def test_only_allowlisted_age_ratings_are_shown(value, status, needle):
    routes = complete_app()
    routes["/v1/apps/app/appInfos"] = [res("info", appStoreState="PREPARE_FOR_SUBMISSION", appStoreAgeRating=value)]
    results = run(Fake(routes))
    assert needle in by_status(results, status) and SECRET not in ready.summary(results, "0.4.1", "14")
