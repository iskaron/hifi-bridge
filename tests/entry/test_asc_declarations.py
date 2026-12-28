"""app/tool/asc_declarations.py against an IN-MEMORY fake of the App Store Connect API (simulated: no network, no Apple account)."""
import importlib.util
import json
import pathlib
import plistlib
import re

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("asc_declarations", ROOT / "app/tool/asc_declarations.py")
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)

HOST = "https://api.appstoreconnect.apple.com"
BUNDLE = "net.cativa.apps.hifiBridge"
SECRET = "SENTINEL-remote"
RIGHTS = "DOES_NOT_USE_THIRD_PARTY_CONTENT"
ALL_AGE = (*tool.AGE_ANSWERS, *tool.MUST_BE_UNSET, tool.CONDITIONAL)


def res(i, **attrs):
    return {"id": i, "attributes": attrs}


class Fake:
    def __init__(self, france=False, status=None, lose=False):
        self.rights, self.encryption, self.age = None, None, {k: None for k in ALL_AGE}
        self.france, self.status, self.lose, self.calls, self.writes = france, status or {}, lose, [], []

    def __call__(self, method, url, headers, body):
        assert url.startswith(HOST)
        path = url[len(HOST):]
        self.calls.append((method, path))
        if (method, path) in self.status:
            return self.status[(method, path)], {"errors": [{"detail": SECRET}]}
        if method != "GET":
            data = json.loads(body)["data"]
            self.writes.append((method, path, data["attributes"]))
            if not self.lose:
                if data["type"] == "apps":
                    self.rights = data["attributes"]["contentRightsDeclaration"]
                elif data["type"] == "builds":
                    self.encryption = data["attributes"]["usesNonExemptEncryption"]
                else:
                    self.age.update(data["attributes"])
            return 200, {"data": {}}
        build = res("b14", processingState="VALID", expired=False, usesNonExemptEncryption=self.encryption)
        rows = [{"type": "territoryAvailabilities", "id": f"r{c}", "attributes": {"available": v},
                 "relationships": {"territory": {"data": {"id": c}}}} for c, v in (("DEU", True), ("FRA", self.france))]
        routes = {
            f"/v1/apps?filter[bundleId]={BUNDLE}&limit=2": [res("app", bundleId=BUNDLE, contentRightsDeclaration=self.rights)],
            "/v1/apps/app/appStoreVersions?filter[platform]=IOS&limit=50":
                [res("ver", versionString="0.4.1", appStoreState="PREPARE_FOR_SUBMISSION")],
            "/v1/builds?filter[app]=app&filter[version]=14&filter[preReleaseVersion.version]=0.4.1&limit=5": [build],
            "/v1/appStoreVersions/ver/relationships/build": {"id": "b14"},
            "/v1/apps/app/appAvailabilityV2": {"id": "av"},
            "/v2/appAvailabilities/av/territoryAvailabilities?include=territory&limit=200": rows,
            "/v1/apps/app/appInfos": [res("info", state="PREPARE_FOR_SUBMISSION")],
            "/v1/appInfos/info/ageRatingDeclaration": {"id": "age", "attributes": dict(self.age)},
        }
        assert path in routes, path
        return 200, {"data": routes[path]}


def run(fake, apply=False):
    lines = []
    code = tool.run(tool.DeclarationClient("t", fake, apply=apply), lines)
    return code, "\n".join(lines)


def test_the_approved_answers_are_exactly_these():
    assert tool.CONTENT_RIGHTS == RIGHTS and tool.NON_EXEMPT_ENCRYPTION is False
    assert len(tool.AGE_FALSE) == 12 and len(tool.AGE_NONE) == 13
    assert all(tool.AGE_ANSWERS[k] is False for k in ("datingAndRelationships", "sharedLocation", "socialMedia"))
    assert not set(tool.AGE_ANSWERS) & ({tool.CONDITIONAL} | set(tool.MUST_BE_UNSET))


def test_dry_run_reads_only_and_names_every_planned_answer():
    fake = Fake()
    code, text = run(fake)
    assert code == 0 and {m for m, _ in fake.calls} == {"GET"}
    assert "Inhaltsrechte" in text and "Verschlüsselung" in text and all(k in text for k in tool.AGE_ANSWERS)
    assert "NICHT GESENDET: socialMediaAgeRestricted" in text and "GESETZT" not in text


def test_apply_writes_three_scoped_patches_reads_back_and_is_idempotent():
    fake = Fake()
    code, text = run(fake, apply=True)
    assert code == 0 and text.count("GESETZT") == 3
    assert fake.writes == [("PATCH", "/v1/apps/app", {"contentRightsDeclaration": RIGHTS}),
                           ("PATCH", "/v1/builds/b14", {"usesNonExemptEncryption": False}),
                           ("PATCH", "/v1/ageRatingDeclarations/age", tool.AGE_ANSWERS)]
    fake.writes.clear()
    code, text = run(fake, apply=True)
    assert code == 0 and fake.writes == [] and "nichts zu schreiben" in text


def test_only_unanswered_age_fields_are_sent():
    fake = Fake()
    fake.age.update(gambling=False, contests="NONE", ageRatingOverride="NONE", socialMediaAgeRestricted=False)
    run(fake, apply=True)
    sent = fake.writes[-1][2]
    assert set(sent) == set(tool.AGE_ANSWERS) - {"gambling", "contests"}


@pytest.mark.parametrize("change", [
    lambda f: setattr(f, "rights", "USES_THIRD_PARTY_CONTENT"),
    lambda f: setattr(f, "encryption", True),
    lambda f: f.age.update(advertising=True),
    lambda f: f.age.update(datingAndRelationships=True),
    lambda f: f.age.update(sharedLocation=True),
    lambda f: f.age.update(socialMedia=True),
    lambda f: f.age.update(socialMediaAgeRestricted=True),
    lambda f: f.age.update(socialMediaAgeRestricted=0),
    lambda f: f.age.update(contests="INFREQUENT"),
    lambda f: f.age.update(gambling=0),
    lambda f: f.age.update(kidsAgeBand="FIVE_AND_UNDER"),
    lambda f: f.age.update(ageRatingOverrideV2="SIXTEEN_PLUS"),
])
def test_any_contrary_answer_blocks_every_write(change):
    fake = Fake()
    change(fake)
    code, text = run(fake, apply=True)
    assert code == 1 and fake.writes == [] and "KONFLIKT" in text and "NICHTS geschrieben" in text


@pytest.mark.parametrize("change", [
    lambda f: setattr(f, "france", True),
    lambda f: f.age.pop("lootBox"),
    lambda f: f.status.update({("GET", "/v1/appInfos/info/ageRatingDeclaration"): 403}),
])
def test_france_available_or_incomplete_data_stops_before_any_write(change):
    fake = Fake()
    change(fake)
    with pytest.raises(tool.CheckError):
        run(fake, apply=True)
    assert fake.writes == []


@pytest.mark.parametrize("fake,needle", [(Fake(lose=True), "Gegenlesen"),
                                         (Fake(status={("PATCH", "/v1/apps/app"): 409}), "HTTP 409")])
def test_a_failed_write_stops_the_following_ones(fake, needle):
    code, text = run(fake, apply=True)
    assert code == 1 and needle in text and "GESETZT" not in text and SECRET not in text
    assert all(p == "/v1/apps/app" for _, p, _ in fake.writes)


@pytest.mark.parametrize("prepare", [lambda a: None, lambda a: a.pop("socialMediaAgeRestricted"),
                                     lambda a: a.update(socialMediaAgeRestricted=False)])
def test_the_conditional_follow_up_field_is_never_sent_and_may_be_absent(prepare):
    fake = Fake()
    prepare(fake.age)
    code, _ = run(fake, apply=True)
    assert code == 0 and tool.CONDITIONAL not in fake.writes[-1][2]


def test_the_client_can_send_no_other_write():
    client = tool.DeclarationClient("t", Fake(), apply=True)
    body = tool.patch_body("apps", "app", {"contentRightsDeclaration": RIGHTS})
    with pytest.raises(tool.CheckError):
        client.write("PATCH", "/v1/apps/app", body)  # nothing verified yet
    client.expected = {"/v1/apps/app": body}
    for method, path, other in (("PATCH", "/v1/apps/app", tool.patch_body("apps", "app", {"name": "x"})),
                                ("PATCH", "/v1/apps/other", body), ("DELETE", "/v1/apps/app", body),
                                ("POST", "/v1/reviewSubmissions", {}), ("POST", "/v1/appPriceSchedules", {}),
                                ("PATCH", "/v1/territoryAvailabilities/rFRA", {})):
        with pytest.raises(tool.CheckError):
            client.write(method, path, other)
    for path in ("/v1/apps/app/appPriceSchedule", "/v1/appStoreVersions/ver/appStoreReviewDetail", "/v1/users"):
        with pytest.raises(tool.CheckError):
            client.get(path)


def test_main_summary_and_no_leak(tmp_path, monkeypatch, capsys):
    pub = tmp_path / "pubspec.yaml"
    pub.write_text("version: 0.4.1+14\n")
    for k, v in (("ASC_KEY_FILE", "k"), ("ASC_KEY_ID", "ABCDEFGHIJ"), ("ASC_ISSUER_ID", "0" * 36),
                 ("GITHUB_STEP_SUMMARY", str(tmp_path / "s.md"))):
        monkeypatch.setenv(k, v)
    args, token = ["--pubspec", str(pub)], lambda *a: "token"
    assert tool.main(args, Fake(), token) == 0
    assert "Probelauf" in (tmp_path / "s.md").read_text()

    def boom(*a):
        raise RuntimeError(SECRET)

    assert tool.main(args, boom, token) == 2
    seen = capsys.readouterr()
    assert SECRET not in seen.out + seen.err + (tmp_path / "s.md").read_text()


def test_workflow_is_manual_protected_and_dry_by_default():
    def load(name):
        doc = yaml.safe_load((ROOT / ".github/workflows" / name).read_text())
        doc["on"] = doc.pop(True, doc.get("on"))
        return doc

    wf, other = load("ios-store-declarations.yml"), load("ios-store-availability.yml")
    assert list(wf["on"]) == ["workflow_dispatch"]
    assert wf["on"]["workflow_dispatch"]["inputs"]["apply"]["default"] is False
    job = wf["jobs"]["declare"]
    assert wf["permissions"] == {"contents": "read"} and job["permissions"] == {"contents": "read"}
    assert job["if"] == "github.ref == 'refs/heads/main'" and job["environment"] == "ios-store"
    checkout, step = job["steps"]
    assert checkout == other["jobs"]["france"]["steps"][0] and step["env"] == other["jobs"]["france"]["steps"][1]["env"]
    assert step["run"] == other["jobs"]["france"]["steps"][1]["run"].replace("asc_territory", "asc_declarations")


def test_the_ios_app_declares_exempt_encryption_as_a_real_boolean():
    info = plistlib.loads((ROOT / "app/ios/Runner/Info.plist").read_bytes())
    assert info["ITSAppUsesNonExemptEncryption"] is False
