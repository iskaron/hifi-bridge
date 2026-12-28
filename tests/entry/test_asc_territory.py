"""app/tool/asc_territory.py against an IN-MEMORY fake of the App Store Connect API (simulated: no network, no Apple account)."""
import importlib.util
import json
import pathlib
import re

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("asc_territory", ROOT / "app/tool/asc_territory.py")
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)

HOST = "https://api.appstoreconnect.apple.com"
BUNDLE = "net.cativa.apps.hifiBridge"
SECRET = "SENTINEL-remote"
LIST = "/v2/appAvailabilities/av/territoryAvailabilities?include=territory&limit=200"


def res(i, **attrs):
    return {"id": i, "attributes": attrs}


def row(code, available=True, **extra):
    return {"type": "territoryAvailabilities", "id": f"row{code}==", "relationships": {"territory": {"data": {"id": code}}},
            "attributes": {"available": available, **extra}}


class Fake:
    def __init__(self, rows=None, status=None, effect="apply"):
        self.rows = rows if rows is not None else [row("DEU"), row("FRA"), row("USA"), row("CHN", False)]
        self.status, self.effect, self.calls, self.writes = status or {}, effect, [], []
        self.versions = [res("ver", versionString="0.4.1", appStoreState="PREPARE_FOR_SUBMISSION")]
        self.links, self.meta, self.avail = {}, {}, {"id": "av", "attributes": {"availableInNewTerritories": True}}

    def __call__(self, method, url, headers, body):
        assert url.startswith(HOST)
        path = url[len(HOST):]
        self.calls.append((method, path))
        if (method, path) in self.status:
            return self.status[(method, path)], {"errors": [{"detail": SECRET}]}
        if method != "GET":
            self.writes.append((method, path, json.loads(body)))
            by = {r["relationships"]["territory"]["data"]["id"]: r for r in self.rows}
            if self.effect in ("apply", "collateral"):
                by["FRA"]["attributes"]["available"] = False
            if self.effect == "collateral":
                by["USA"]["attributes"]["available"] = False
            return 200, {"data": {}}
        if path == LIST:
            return 200, {"data": json.loads(json.dumps(self.rows)), "links": self.links, "meta": self.meta}
        routes = {
            f"/v1/apps?filter[bundleId]={BUNDLE}&limit=2": [res("app", bundleId=BUNDLE)],
            "/v1/apps/app/appStoreVersions?filter[platform]=IOS&limit=50": self.versions,
            "/v1/builds?filter[app]=app&filter[version]=14&filter[preReleaseVersion.version]=0.4.1&limit=5":
                [res("b14", processingState="VALID", expired=False)],
            "/v1/appStoreVersions/ver/relationships/build": {"id": "b14"},
            "/v1/apps/app/appAvailabilityV2": self.avail,
        }
        assert path in routes, path
        return 200, {"data": routes[path]}


def run(fake, apply=False):
    lines = []
    code = tool.run(tool.TerritoryClient("t", fake, apply=apply), lines, sleep=lambda s: None)
    return code, "\n".join(lines)


def test_dry_run_only_reads_and_plans_france():
    fake = Fake()
    code, text = run(fake)
    assert code == 0 and {m for m, _ in fake.calls} == {"GET"}
    assert "Vorher: 3 von 4" in text and "GEPLANT: nur Frankreich" in text and "3 weitere" in text


def test_apply_sends_exactly_one_patch_for_france_and_verifies_the_rest():
    fake = Fake()
    code, text = run(fake, apply=True)
    assert code == 0 and fake.writes == [("PATCH", "/v1/territoryAvailabilities/rowFRA==", {"data": {
        "type": "territoryAvailabilities", "id": "rowFRA==", "attributes": {"available": False}}})]
    assert "Nachher: 2 von 4" in text and "3 weitere Einträge unverändert" in text and "rowFRA" not in text
    fake.writes.clear()
    code, text = run(fake, apply=True)
    assert code == 0 and fake.writes == [] and "bereits ausgeschlossen" in text


@pytest.mark.parametrize("change", [
    lambda f: f.rows.pop(1),
    lambda f: f.rows.append(row("FRA")),
    lambda f: f.rows.append({**row("ITA"), "relationships": {}}),
    lambda f: f.rows.append({**row("ITA"), "attributes": {"available": "true"}}),
    lambda f: f.rows.append(row("ITA", preOrderEnabled=True)),
    lambda f: f.rows.append(row("ITA", contentStatuses=["AVAILABLE_FOR_PREORDER"])),
    lambda f: setattr(f, "links", {"next": HOST + "/x"}),
    lambda f: setattr(f, "meta", {"paging": {"total": 175}}),
    lambda f: setattr(f, "avail", None),
    lambda f: f.versions.append(res("live", versionString="0.4.0", appStoreState="READY_FOR_SALE")),
    lambda f: f.status.update({("GET", LIST): 403}),
])
def test_anything_unexpected_stops_before_the_write(change):
    fake = Fake()
    change(fake)
    with pytest.raises(tool.CheckError):
        run(fake, apply=True)
    assert fake.writes == []


@pytest.mark.parametrize("effect,needle", [("none", "noch verfügbar: ja"), ("collateral", "andere geänderte Einträge: 1")])
def test_readback_failures_are_errors(effect, needle):
    code, text = run(Fake(effect=effect), apply=True)
    assert code == 1 and needle in text and "GESETZT" not in text


def test_a_rejected_write_is_reported_by_status_only():
    code, text = run(Fake(status={("PATCH", "/v1/territoryAvailabilities/rowFRA=="): 409}), apply=True)
    assert code == 1 and "HTTP 409" in text and SECRET not in text


def test_the_client_can_do_nothing_else():
    client = tool.TerritoryClient("t", Fake(), apply=True)
    with pytest.raises(tool.CheckError):
        client.write("PATCH", "/v1/territoryAvailabilities/rowFRA==", client.body())  # nothing verified yet
    client.row_id = "rowFRA=="
    enable = {"data": {"type": "territoryAvailabilities", "id": "rowFRA==", "attributes": {"available": True}}}
    for method, path, body in (("PATCH", "/v1/territoryAvailabilities/rowUSA==", client.body()),
                               ("PATCH", "/v1/territoryAvailabilities/rowFRA==", enable),
                               ("POST", "/v2/appAvailabilities", {}), ("PATCH", "/v1/appInfos/x", {}),
                               ("DELETE", "/v1/territoryAvailabilities/rowFRA==", client.body()),
                               ("POST", "/v1/appPriceSchedules", {})):
        with pytest.raises(tool.CheckError):
            client.write(method, path, body)
    for path in ("/v1/apps/app/appPriceSchedule", "/v1/appStoreVersions/ver/appStoreReviewDetail", "/v1/users"):
        with pytest.raises(tool.CheckError):
            client.get(path)


def test_main_summary_exit_codes_and_no_leak(tmp_path, monkeypatch, capsys):
    pub = tmp_path / "pubspec.yaml"
    pub.write_text("version: 0.4.1+14\n")
    for k, v in (("ASC_KEY_FILE", "k"), ("ASC_KEY_ID", "ABCDEFGHIJ"), ("ASC_ISSUER_ID", "0" * 36),
                 ("GITHUB_STEP_SUMMARY", str(tmp_path / "s.md"))):
        monkeypatch.setenv(k, v)
    args, token = ["--pubspec", str(pub)], lambda *a: "token"
    fake = Fake()
    assert tool.main(args, fake, token) == 0 and fake.writes == []
    assert "Probelauf" in (tmp_path / "s.md").read_text()

    def boom(*a):
        raise RuntimeError(SECRET)

    assert tool.main(args, boom, token) == 2
    assert tool.main(args, Fake(rows=[]), token) == 2
    seen = capsys.readouterr()
    assert SECRET not in seen.out + seen.err + (tmp_path / "s.md").read_text()


def test_workflow_is_manual_protected_and_dry_by_default():
    def load(name):
        doc = yaml.safe_load((ROOT / ".github/workflows" / name).read_text())
        doc["on"] = doc.pop(True, doc.get("on"))
        return doc

    wf, ready = load("ios-store-availability.yml"), load("ios-store-readiness.yml")
    assert list(wf["on"]) == ["workflow_dispatch"]
    assert wf["on"]["workflow_dispatch"]["inputs"]["apply"]["default"] is False
    assert wf["permissions"] == {"contents": "read"}
    job = wf["jobs"]["france"]
    assert job["permissions"] == {"contents": "read"}
    assert job["if"] == "github.ref == 'refs/heads/main'" and job["environment"] == "ios-store"
    checkout, step = job["steps"]
    assert checkout["with"] == {"persist-credentials": False} and re.fullmatch(r"actions/checkout@[0-9a-f]{40}", checkout["uses"])
    env = dict(step["env"])
    assert env.pop("APPLY") == "${{ inputs.apply }}"
    assert env == ready["jobs"]["check"]["steps"][1]["env"]
    assert step["run"].startswith(ready["jobs"]["check"]["steps"][1]["run"].split("ASC_KEY_FILE=")[0])
    assert 'if [ "$APPLY" = true ]' in step["run"] and "set -x" not in step["run"]
