"""app/tool/asc_complete.py against an IN-MEMORY fake of the App Store Connect API (simulated: no network, no Apple account)."""
import importlib.util
import io
import json
import pathlib
import re
import urllib.error

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("asc_complete", ROOT / "app/tool/asc_complete.py")
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)

HOST = "https://api.appstoreconnect.apple.com"
NOTES = (ROOT / "store/ios/review/notes_en.txt").read_text().strip()
MAIL, PHONE, SECRET = "person@example.invalid", "+49 000 1234567", "SENTINEL-remote-text"
ENV = {"IOS_REVIEW_EMAIL": MAIL, "IOS_REVIEW_PHONE": PHONE}
POINTS = "/v1/apps/app/appPricePoints?filter[territory]=DEU&include=territory&limit=200"
MANUAL = "/v1/appPriceSchedules/app/manualPrices?include=appPricePoint,territory&limit=200"
AUTO = "/v1/appPriceSchedules/app/automaticPrices?include=appPricePoint,territory&limit=200"
BASE = "/v1/appPriceSchedules/app/baseTerritory"
USA_POINTS = POINTS.replace("=DEU", "=USA")


def price(point, start=None):
    return {"id": "x" + point, "attributes": {"startDate": start},
            "relationships": {"appPricePoint": {"data": {"id": point}}}}


def res(i, **attrs):
    return {"id": i, "attributes": attrs}


class Fake:
    """A tiny stateful store: writes change what later GETs return, unless `lose_writes` is set."""

    def __init__(self, detail=None, category=None, schedule=False, status=None, lose_writes=False, copyright=None):
        self.copyright = copyright
        self.manual, self.automatic, self.base = [], [], {"id": "DEU"} if schedule else None
        self.detail, self.category, self.schedule = detail, category, schedule
        self.status, self.lose, self.calls, self.writes = status or {}, lose_writes, [], []
        self.versions = [res("ver", versionString="0.4.1", appStoreState="PREPARE_FOR_SUBMISSION")]
        self.build = {"id": "b14"}
        self.points = {POINTS: {"data": [res("p1", customerPrice="0.99")], "links": {"next": "https://evil.invalid/x?cursor=AB"}},
                       POINTS + "&cursor=AB": {"data": [res("p0", customerPrice="0.0")],
                                               "included": [{"type": "territories", "id": "DEU",
                                                             "attributes": {"currency": "EUR"}}]},
                       USA_POINTS: {"data": [res("u0", customerPrice="0.0")],
                                    "included": [{"type": "territories", "id": "USA", "attributes": {"currency": "USD"}}]}}

    def __call__(self, method, url, headers, body):
        assert url.startswith(HOST)
        path = url[len(HOST):]
        self.calls.append((method, path))
        if (method, path) in self.status:
            return self.status[(method, path)], {"errors": [{"detail": SECRET}]}
        if method != "GET":
            data = json.loads(body)
            self.writes.append((method, path, data))
            if not self.lose:
                if path == "/v1/appStoreVersions/ver":
                    self.copyright = data["data"]["attributes"]["copyright"]
                elif path.startswith("/v1/appInfos/"):
                    self.category = data["data"]["relationships"]["primaryCategory"]["data"]["id"]
                elif path.startswith("/v1/appStoreReviewDetails"):
                    self.detail = {**(self.detail or {}), **data["data"]["attributes"]}
                else:
                    point = data["included"][0]["relationships"]["appPricePoint"]["data"]["id"]
                    self.schedule, self.manual = True, [price(point)]
                    self.base = data["data"]["relationships"]["baseTerritory"]["data"]
            return (201 if method == "POST" else 200), {"data": {}}
        if path in self.points:
            return 200, self.points[path]
        routes = {
            f"/v1/apps?filter[bundleId]={tool.BUNDLE_ID}&limit=2": [res("app", bundleId=tool.BUNDLE_ID)],
            "/v1/apps/app/appStoreVersions?filter[platform]=IOS&limit=50": self.versions,
            "/v1/builds?filter[app]=app&filter[version]=14&filter[preReleaseVersion.version]=0.4.1&limit=5":
                [res("b14", processingState="VALID", expired=False)],
            "/v1/appStoreVersions/ver": res("ver", versionString="0.4.1", appStoreState="PREPARE_FOR_SUBMISSION",
                                            copyright=self.copyright),
            "/v1/appStoreVersions/ver/relationships/build": self.build,
            "/v1/apps/app/appInfos": [res("info", state="PREPARE_FOR_SUBMISSION")],
            "/v1/appInfos/info/primaryCategory": {"id": self.category} if self.category else None,
            "/v1/appStoreVersions/ver/appStoreReviewDetail": res("rd", **self.detail) if self.detail is not None else None,
            "/v1/apps/app/appPriceSchedule": {"id": "app"} if self.schedule else None,
            BASE: self.base,
            MANUAL: self.manual,
            AUTO: self.automatic,
        }
        assert path in routes, path
        return 200, {"data": routes[path], "included": [
            {"type": "appPricePoints", "id": "p0", "attributes": {"customerPrice": "0.0"}},
            {"type": "appPricePoints", "id": "p1", "attributes": {"customerPrice": "0.99"}},
            {"type": "appPricePoints", "id": "u0", "attributes": {"customerPrice": "0.0"}}]}


def run(fake, apply=False, env=ENV):
    return tool.run(tool.Client("token", fake, apply=apply), NOTES, env, sleep=lambda s: None)


def lines(out, kind):
    return [t for k, t in out.lines if k == kind]


def test_dry_run_is_the_default_and_only_reads():
    fake = Fake()
    out = run(fake)
    assert {m for m, _ in fake.calls} == {"GET"} and len(lines(out, "GEPLANT")) == 4
    assert not lines(out, "FEHLER") and MAIL not in tool.summary(out, False) and PHONE not in tool.summary(out, False)


def test_apply_writes_only_the_four_items_and_reads_them_back():
    fake = Fake()
    out = run(fake, apply=True)
    assert [(m, p) for m, p, _ in fake.writes] == [
        ("PATCH", "/v1/appInfos/info"), ("PATCH", "/v1/appStoreVersions/ver"), ("POST", "/v1/appStoreReviewDetails"),
        ("POST", "/v1/appPriceSchedules")]
    assert fake.writes[1][2] == {"data": {"type": "appStoreVersions", "id": "ver",
                                          "attributes": {"copyright": "2026 Oliver Meyer"}}}
    assert len(lines(out, "GESETZT")) == 4 and not lines(out, "FEHLER") and not lines(out, "KONFLIKT")
    assert fake.writes[2][2]["data"]["attributes"] == {
        "contactFirstName": "Oliver", "contactLastName": "Meyer", "contactEmail": MAIL, "contactPhone": PHONE,
        "notes": NOTES, "demoAccountRequired": False}
    price = fake.writes[3][2]
    assert price["data"]["relationships"]["baseTerritory"]["data"]["id"] == "DEU"
    assert price["included"][0]["relationships"]["appPricePoint"]["data"]["id"] == "p0"
    text = tool.summary(out, True)
    assert MAIL not in text and PHONE not in text and NOTES[:40] not in text


def test_a_second_apply_changes_nothing_new():
    fake = Fake()
    run(fake, apply=True)
    fake.writes.clear()
    out = run(fake, apply=True)
    assert fake.writes == [] and not lines(out, "FEHLER") and not lines(out, "KONFLIKT")


def test_existing_values_are_never_overwritten():
    fake = Fake(detail={"contactEmail": SECRET, "notes": SECRET, "demoAccountRequired": True}, category="GAMES", schedule=True,
                copyright=SECRET)
    fake.manual = [price("p1")]
    out = run(fake, apply=True)
    assert [(m, p) for m, p, _ in fake.writes] == [("PATCH", "/v1/appStoreReviewDetails/rd")]
    assert set(fake.writes[0][2]["data"]["attributes"]) == {"contactFirstName", "contactLastName", "contactPhone"}
    assert len(lines(out, "KONFLIKT")) == 5 and any("bereits Preise" in t for t in lines(out, "ÜBERSPRUNGEN"))
    assert SECRET not in tool.summary(out, True)


@pytest.mark.parametrize("env", [{}, {"IOS_REVIEW_PHONE": PHONE}, {"IOS_REVIEW_EMAIL": MAIL},
                                 {"IOS_REVIEW_EMAIL": "  ", "IOS_REVIEW_PHONE": ""},
                                 {"IOS_REVIEW_EMAIL": MAIL, "IOS_REVIEW_PHONE": "000"}])
@pytest.mark.parametrize("detail", [None, {"contactFirstName": SECRET}])
def test_without_both_contact_secrets_no_contact_field_is_sent_but_notes_are(env, detail):
    fake = Fake(detail=detail)
    out = run(fake, apply=True, env=env)
    sent = next(d for _, p, d in fake.writes if p.startswith("/v1/appStoreReviewDetails"))["data"]["attributes"]
    assert sent == {"notes": NOTES, "demoAccountRequired": False}
    assert any("unvollständig" in t for t in lines(out, "ÜBERSPRUNGEN")) and not lines(out, "FEHLER")


def test_dry_run_without_contact_secrets_plans_only_notes_and_demo_flag():
    out = run(Fake(), env={})
    assert "Review-Informationen ergänzen: demoAccountRequired, notes" in lines(out, "GEPLANT")


@pytest.mark.parametrize("change", [
    lambda f: f.versions.append(res("old", versionString="0.4.0", appStoreState="READY_FOR_SALE")),
    lambda f: f.versions.__setitem__(0, res("ver", versionString="0.4.1", appStoreState="IN_REVIEW")),
    lambda f: f.versions.__setitem__(0, res("ver", versionString="1.0", appStoreState="PREPARE_FOR_SUBMISSION")),
    lambda f: setattr(f, "build", {"id": "other"}),
    lambda f: setattr(f, "build", None),
])
def test_any_other_target_state_stops_before_the_first_write(change):
    fake = Fake()
    change(fake)
    with pytest.raises(tool.CheckError):
        run(fake, apply=True)
    assert fake.writes == []


@pytest.mark.parametrize("points,currency", [(["0.0", "0"], "EUR"), (["0.99"], "EUR"), (["0.0"], "USD")])
def test_no_price_without_exactly_one_zero_eur_point(points, currency):
    fake = Fake()
    fake.points = {POINTS: {"data": [res(f"p{i}", customerPrice=v) for i, v in enumerate(points)],
                            "included": [{"type": "territories", "id": "DEU", "attributes": {"currency": currency}}]}}
    out = run(fake, apply=True)
    assert not any(p == "/v1/appPriceSchedules" for _, p, _ in fake.writes)
    assert any(t.startswith("Preis:") for t in lines(out, "FEHLER"))


@pytest.mark.parametrize("key,status", [
    (("GET", "/v1/apps/app/appPriceSchedule"), 403), (("GET", "/v1/appStoreVersions/ver/appStoreReviewDetail"), 500),
    (("PATCH", "/v1/appInfos/info"), 409), (("PATCH", "/v1/appStoreVersions/ver"), 409),
    (("GET", "/v1/appStoreVersions/ver"), 403), (("POST", "/v1/appStoreReviewDetails"), 422)])
def test_errors_are_reported_by_status_only_and_block_only_their_step(key, status):
    fake = Fake(status={key: status})
    out = run(fake, apply=True)
    assert len(lines(out, "FEHLER")) == 1 and f"HTTP {status}" in lines(out, "FEHLER")[0]
    assert len(lines(out, "GESETZT")) == 3 and SECRET not in tool.summary(out, True)


def test_a_write_that_does_not_read_back_is_an_error():
    # (run() passes a no-op sleep)
    out = run(Fake(lose_writes=True), apply=True)
    assert len(lines(out, "FEHLER")) == 4 and not lines(out, "GESETZT")


@pytest.mark.parametrize("base", [None, {"id": "DEU"}])
def test_a_provably_empty_schedule_is_filled_with_the_free_price(base):
    fake = Fake(schedule=True)
    fake.base = base
    out = run(fake)
    assert any("nachweislich leer" in t for t in lines(out, "GEPLANT")) and fake.writes == []
    out = run(fake, apply=True)
    assert any(p == "/v1/appPriceSchedules" for _, p, _ in fake.writes)
    assert any(t.startswith("Preis") for t in lines(out, "GESETZT"))


@pytest.mark.parametrize("change,kind", [
    (lambda f: setattr(f, "manual", [price("p1")]), "ÜBERSPRUNGEN"),
    (lambda f: setattr(f, "automatic", [price("p1")]), "ÜBERSPRUNGEN"),
    (lambda f: setattr(f, "manual", [price("p1", start="2999-01-01")]), "ÜBERSPRUNGEN"),
    (lambda f: setattr(f, "automatic", [price("p0")]), "OK"),
    (lambda f: setattr(f, "base", {"id": "FRA"}), "KONFLIKT"),
    (lambda f: setattr(f, "base", {"id": "usa"}), "KONFLIKT"),
    (lambda f: f.status.update({("GET", BASE): 404}), "KONFLIKT"),
    (lambda f: f.status.update({("GET", MANUAL): 404}), "FEHLER"),
    (lambda f: f.status.update({("GET", AUTO): 404}), "FEHLER"),
    (lambda f: f.status.update({("GET", AUTO): 403}), "FEHLER"),
    (lambda f: setattr(f, "manual", [price("nowhere")]), "FEHLER"),
])
def test_any_price_or_doubt_means_no_price_write(change, kind):
    fake = Fake(schedule=True)
    change(fake)
    out = run(fake, apply=True)
    assert not any(p == "/v1/appPriceSchedules" for _, p, _ in fake.writes)
    assert any(t.startswith("Preis") for t in lines(out, kind))


def usa_schedule(**kw):
    fake = Fake(schedule=True, **kw)
    fake.base = {"id": "USA"}
    return fake


def price_writes(fake):
    return [body for _, path, body in fake.writes if path == "/v1/appPriceSchedules"]


def test_an_empty_usa_schedule_keeps_its_base_and_gets_the_0_usd_point():
    fake = usa_schedule()
    out = run(fake)
    assert any("0 USD, Basisland USA" in t for t in lines(out, "GEPLANT")) and fake.writes == []
    out = run(fake, apply=True)
    [body] = price_writes(fake)
    assert body["data"]["relationships"]["baseTerritory"]["data"]["id"] == "USA"
    assert body["included"][0]["relationships"]["appPricePoint"]["data"]["id"] == "u0"
    assert any("0 USD, Basisland USA, gegengelesen" in t for t in lines(out, "GESETZT"))
    assert ("GET", POINTS) not in fake.calls
    out = run(fake, apply=True)
    assert len(price_writes(fake)) == 1 and any("bereits kostenlos" in t for t in lines(out, "OK"))


@pytest.mark.parametrize("values,currency,territory", [
    (["0.0"], "EUR", "USA"), (["0.0"], "USD", "DEU"), (["0.99"], "USD", "USA"), (["0.0", "0"], "USD", "USA")])
def test_usa_needs_exactly_one_zero_point_in_usd_for_usa(values, currency, territory):
    fake = usa_schedule()
    fake.points = {USA_POINTS: {"data": [res(f"u{i}", customerPrice=v) for i, v in enumerate(values)],
                                "included": [{"type": "territories", "id": territory,
                                              "attributes": {"currency": currency}}]}}
    out = run(fake, apply=True)
    assert price_writes(fake) == [] and any(t.startswith("Preis") for t in lines(out, "FEHLER"))


@pytest.mark.parametrize("change,kind", [
    (lambda f: setattr(f, "manual", [price("p1")]), "ÜBERSPRUNGEN"),
    (lambda f: setattr(f, "automatic", [price("p1")]), "ÜBERSPRUNGEN"),
    (lambda f: f.status.update({("GET", MANUAL): 404}), "FEHLER"),
    (lambda f: f.status.update({("GET", AUTO): 403}), "FEHLER"),
    (lambda f: f.status.update({("GET", BASE): 500}), "KONFLIKT"),
    (lambda f: f.status.update({("GET", USA_POINTS): 403}), "FEHLER"),
])
def test_usa_base_with_any_price_or_doubt_means_no_price_write(change, kind):
    fake = usa_schedule()
    change(fake)
    out = run(fake, apply=True)
    assert price_writes(fake) == [] and any(t.startswith("Preis") for t in lines(out, kind))


def test_a_base_territory_changing_before_the_write_stops_it():
    fake, reads = usa_schedule(), []

    def racing(method, url, headers, body):
        if url.endswith(BASE):
            reads.append(1)
            if len(reads) == 2:
                fake.base = {"id": "DEU"}
        return fake(method, url, headers, body)

    out = tool.run(tool.Client("t", racing, apply=True), NOTES, ENV, sleep=lambda s: None)
    assert price_writes(fake) == [] and any("vor dem Schreiben geändert" in t for t in lines(out, "FEHLER"))


def test_a_usa_write_that_reads_back_another_base_is_an_error():
    fake = usa_schedule(lose_writes=True)

    def sleep(seconds):
        fake.manual, fake.base = [price("u0")], {"id": "DEU"}

    out = tool.run(tool.Client("t", fake, apply=True), NOTES, ENV, sleep=sleep)
    assert any("Gegenlesen" in t for t in lines(out, "FEHLER"))
    assert not any(t.startswith("Preis") for t in lines(out, "GESETZT"))


def test_only_deu_and_usa_price_points_may_be_requested():
    client = tool.Client("t", Fake())
    with pytest.raises(tool.CheckError, match="nicht erlaubte"):
        client.get_body(POINTS.replace("=DEU", "=FRA"))


def test_a_price_appearing_right_before_the_write_stops_it():
    fake = Fake(schedule=True)
    real, reads = fake.__call__, []

    def racing(method, url, headers, body):
        if url.endswith(MANUAL):
            reads.append(1)
            if len(reads) == 2:
                fake.manual = [price("p1")]
        return real(method, url, headers, body)

    out = tool.run(tool.Client("t", racing, apply=True), NOTES, ENV, sleep=lambda s: None)
    assert not any(p == "/v1/appPriceSchedules" for _, p, _ in fake.writes)
    assert any("vor dem Schreiben geändert" in t for t in lines(out, "FEHLER"))


def test_readback_waits_for_apple_to_catch_up():
    fake = Fake(schedule=True, lose_writes=True)
    waited = []

    def sleep(seconds):
        waited.append(seconds)
        fake.manual, fake.base = [price("p0")], {"id": "DEU"}

    out = tool.run(tool.Client("t", fake, apply=True), NOTES, ENV, sleep=sleep)
    assert waited == [6] and any(t.startswith("Preis") for t in lines(out, "GESETZT"))


def test_client_cannot_touch_declarations_submission_availability_or_write_in_a_dry_run():
    client = tool.Client("t", Fake(), apply=True)
    for method, path in (("POST", "/v1/reviewSubmissions"), ("PATCH", "/v1/ageRatingDeclarations/x"),
                         ("PATCH", "/v1/apps/app"), ("PATCH", "/v1/appStoreVersions/ver"), ("POST", "/v1/appStoreVersions"), ("PATCH", "/v1/builds/b14"),
                         ("POST", "/v2/appAvailabilities"), ("DELETE", "/v1/appInfos/info"),
                         ("PATCH", "/v1/appStoreReviewDetails/../users")):
        with pytest.raises(tool.CheckError):
            client.write(method, path, {})
    dry = tool.Client("t", Fake())
    with pytest.raises(tool.CheckError):
        dry.write("PATCH", "/v1/appInfos/info", {})


@pytest.mark.parametrize("have,kind", [(None, "GESETZT"), ("", "GESETZT"), ("  ", "GESETZT"), ("2026 Oliver Meyer", "OK"),
                                       ("© 2026 Oliver Meyer", "KONFLIKT"), (SECRET, "KONFLIKT")])
def test_copyright_is_written_only_into_an_empty_field(have, kind):
    fake = Fake(copyright=have)
    out = run(fake, apply=True)
    written = [p for _, p, _ in fake.writes if p == "/v1/appStoreVersions/ver"]
    assert len(written) == (1 if kind == "GESETZT" else 0)
    assert any(t.startswith("Copyright") for t in lines(out, kind)) and SECRET not in tool.summary(out, True)
    assert fake.copyright == ("2026 Oliver Meyer" if kind == "GESETZT" else have)


def test_the_only_possible_version_write_is_the_copyright_of_the_checked_draft():
    fake = Fake()
    client = tool.Client("t", fake, apply=True)
    good = {"data": {"type": "appStoreVersions", "id": "ver", "attributes": {"copyright": "2026 Oliver Meyer"}}}
    with pytest.raises(tool.CheckError):
        client.write("PATCH", "/v1/appStoreVersions/ver", good)  # not yet verified
    tool.preconditions(client)
    extra = json.loads(json.dumps(good))
    extra["data"]["attributes"]["versionString"] = "9.9.9"
    related = json.loads(json.dumps(good))
    related["data"]["relationships"] = {"build": {"data": None}}
    for path, body in (("/v1/appStoreVersions/ver", extra), ("/v1/appStoreVersions/ver", related),
                       ("/v1/appStoreVersions/other", good)):
        with pytest.raises(tool.CheckError):
            client.write("PATCH", path, body)
    assert fake.writes == []
    client.write("PATCH", "/v1/appStoreVersions/ver", good)
    assert len(fake.writes) == 1


def test_transport_follows_no_redirect_and_drops_error_bodies(monkeypatch):
    class Opener:
        def __init__(self, handler):
            assert handler().redirect_request() is None

        def open(self, req, timeout):
            raise urllib.error.HTTPError(req.full_url, 307, SECRET, {}, io.BytesIO(SECRET.encode()))

    monkeypatch.setattr(tool.urllib.request, "build_opener", Opener)
    assert tool.transport("GET", HOST + "/v1/apps", {}, None) == (307, None)
    with pytest.raises(tool.CheckError):
        tool.transport("GET", "https://evil.invalid/", {}, None)


def test_main_exit_codes_and_no_leak(tmp_path, monkeypatch, capsys):
    pub = tmp_path / "pubspec.yaml"
    pub.write_text("version: 0.4.1+14\n")
    for k, v in (("ASC_KEY_FILE", "k"), ("ASC_KEY_ID", "ABCDEFGHIJ"), ("ASC_ISSUER_ID", "0" * 36), *ENV.items(),
                 ("GITHUB_STEP_SUMMARY", str(tmp_path / "s.md"))):
        monkeypatch.setenv(k, v)
    args = ["--pubspec", str(pub), "--notes", str(ROOT / "store/ios/review/notes_en.txt")]
    fake = Fake()
    assert tool.main(args, fake, lambda *a: "token") == 0 and fake.writes == []  # dry run: no waiting either
    assert tool.main(args + ["--apply"], Fake(category="GAMES"), lambda *a: "token") == 1

    def boom(*a):
        raise RuntimeError(SECRET + MAIL)

    assert tool.main(args, boom, lambda *a: "token") == 2
    pub.write_text("version: 0.4.2+15\n")
    assert tool.main(args, fake, lambda *a: "token") == 2
    seen = capsys.readouterr()
    everything = seen.out + seen.err + (tmp_path / "s.md").read_text()
    assert SECRET not in everything and MAIL not in everything and PHONE not in everything


def test_review_notes_state_login_and_demo_limits_correctly():
    for sentence in ('Tap "Try without a bridge" to explore the app offline with simulated devices.', "The demo needs no login.",
                     "In normal use, owners authenticate directly to their own hardware.",
                     "There is no developer-hosted user account service.",
                     "no real Bluetooth pairing, no real audio playback and no real firmware installation"):
        assert sentence in NOTES, sentence
    assert "No sign-in" not in NOTES and "complete offline demo" not in NOTES


def test_review_notes_describe_the_demo_and_hold_no_personal_data():
    assert len(NOTES) <= 4000 and "Try without a bridge" in NOTES and "Exit demo" in NOTES
    assert "@" not in NOTES and not re.search(r"\+\d", NOTES)
    guide = (ROOT / "docs/APP_REVIEW_DEMO.md").read_text()
    for phrase in ("Try without a bridge", "Ohne Bridge ausprobieren", "Exit demo"):
        assert phrase in guide and phrase in NOTES


def test_workflow_is_manual_protected_and_dry_by_default():
    def load(name):
        doc = yaml.safe_load((ROOT / ".github/workflows" / name).read_text())
        doc["on"] = doc.pop(True, doc.get("on"))
        return doc

    wf, ready = load("ios-store-complete.yml"), load("ios-store-readiness.yml")
    assert list(wf["on"]) == ["workflow_dispatch"]
    assert wf["on"]["workflow_dispatch"]["inputs"]["apply"]["default"] is False
    assert wf["permissions"] == {"contents": "read"}
    job = wf["jobs"]["complete"]
    assert job["permissions"] == {"contents": "read"}
    assert job["if"] == "github.ref == 'refs/heads/main'" and job["environment"] == "ios-store"
    checkout, step = job["steps"]
    assert checkout["with"] == {"persist-credentials": False} and re.fullmatch(r"actions/checkout@[0-9a-f]{40}", checkout["uses"])
    env = dict(step["env"])
    assert env.pop("IOS_REVIEW_EMAIL") == "${{ secrets.IOS_REVIEW_EMAIL }}"
    assert env.pop("IOS_REVIEW_PHONE") == "${{ secrets.IOS_REVIEW_PHONE }}"
    assert env.pop("APPLY") == "${{ inputs.apply }}"
    assert env == ready["jobs"]["check"]["steps"][1]["env"]
    script = step["run"]
    assert script.startswith(ready["jobs"]["check"]["steps"][1]["run"].split("ASC_KEY_FILE=")[0])
    assert 'if [ "$APPLY" = true ]' in script and "set -x" not in script and "IOS_REVIEW" not in script
