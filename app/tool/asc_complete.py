#!/usr/bin/env python3
"""Fill a few MISSING items of one App Store Connect draft: primary category, copyright, review information, free price.

Fixed scope: net.cativa.apps.hifiBridge, iOS, the editable draft 0.4.1 with build 14. Dry run by default (GET only);
`--apply` writes, reads every write back and never overwrites or deletes existing data. Nothing about privacy, content rights,
export compliance, age rating, availability or submission is touched: the client cannot send those requests. On the version
itself the only possible write is the approved copyright text of the draft that passed the preconditions.

No remote text, contact value, identifier, response body or key material is printed, also not on errors.

Usage: asc_complete.py --pubspec app/pubspec.yaml --notes store/ios/review/notes_en.txt [--apply]
Environment: ASC_KEY_FILE, ASC_KEY_ID, ASC_ISSUER_ID; optional IOS_REVIEW_EMAIL, IOS_REVIEW_PHONE.
Exit: 0 nothing open, 1 a conflict, a failed or unreadable step, 2 a precondition failed or the tool could not run.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from asc_ready import (ID, PRICE_QUERY, CheckError, Unreadable, classify_price, filled, read_price,  # noqa: E402
                       read_pubspec)
from asc_sync import HOST, make_jwt  # noqa: E402

BUNDLE_ID, VERSION, BUILD = "net.cativa.apps.hifiBridge", "0.4.1", "14"
EDITABLE, CATEGORY = "PREPARE_FOR_SUBMISSION", "MUSIC"
# the only base territories the price step may write, with the currency each must have
CURRENCIES = {"DEU": "EUR", "USA": "USD"}
DEFAULT_TERRITORY = "DEU"  # no price schedule, or one without a base territory
CONTACT_NAME = {"contactFirstName": "Oliver", "contactLastName": "Meyer"}
COPYRIGHT = "2026 Oliver Meyer"  # approved by the owner, without the (c) sign
MAX_PRICE_PAGES = 10
READBACK_TRIES, READBACK_WAIT = 5, 6

POINTS = rf"/v1/apps/{ID}/appPricePoints\?filter\[territory\]=(?:{'|'.join(CURRENCIES)})&include=territory&limit=200"
ALLOWED = {
    "GET": (
        rf"/v1/apps\?filter\[bundleId\]={re.escape(BUNDLE_ID)}&limit=2",
        rf"/v1/apps/{ID}/appStoreVersions\?filter\[platform\]=IOS&limit=50",
        rf"/v1/apps/{ID}/appInfos",
        rf"/v1/apps/{ID}/appPriceSchedule",
        rf"/v1/builds\?filter\[app\]={ID}&filter\[version\]={BUILD}&filter\[preReleaseVersion\.version\]=0\.4\.1&limit=5",
        rf"/v1/appStoreVersions/{ID}",
        rf"/v1/appStoreVersions/{ID}/relationships/build",
        rf"/v1/appStoreVersions/{ID}/appStoreReviewDetail",
        rf"/v1/appInfos/{ID}/primaryCategory",
        rf"/v1/appPriceSchedules/{ID}/baseTerritory",
        rf"/v1/appPriceSchedules/{ID}/manualPrices\?include=appPricePoint,territory&limit=200",
        rf"/v1/appPriceSchedules/{ID}/automaticPrices\?include=appPricePoint,territory&limit=200",
        POINTS + r"(&cursor=[A-Za-z0-9._~%-]+)?",
    ),
    "POST": (r"/v1/appStoreReviewDetails", r"/v1/appPriceSchedules"),
    "PATCH": (rf"/v1/appStoreReviewDetails/{ID}", rf"/v1/appInfos/{ID}", rf"/v1/appStoreVersions/{ID}"),
}


def transport(method: str, url: str, headers: dict, body: bytes | None):
    """(status, parsed json or None). No redirects; error bodies are never read."""
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None

    if not url.startswith(f"https://{HOST}/"):
        raise CheckError("unerwartete Zieladresse")
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.build_opener(NoRedirect).open(req, timeout=60) as r:
            raw, status = r.read(), r.status
    except urllib.error.HTTPError as e:
        raw, status = b"", e.code
    except OSError:
        raise Unreadable("Netzwerkfehler") from None
    try:
        return status, json.loads(raw) if raw else None
    except ValueError:
        return status, None


class Client:
    allowed = ALLOWED  # a tool with another scope subclasses this with its own list

    def __init__(self, token: str, send=transport, apply: bool = False):
        self._token, self._send, self.apply = token, send, apply
        self.draft_id = None  # set by preconditions(): the only version that may be written

    def _request(self, method: str, path: str, body=None):
        if not any(re.fullmatch(p, path) for p in self.allowed.get(method, ())):
            raise CheckError("nicht erlaubte Anfrage")
        if method != "GET" and not self.apply:
            raise CheckError("Schreibzugriff im Probelauf")
        headers = {"Authorization": f"Bearer {self._token}", "Accept": "application/json"}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        return self._send(method, f"https://{HOST}{path}", headers, data)

    def get_body(self, path: str, missing_ok: bool = False):
        status, body = self._request("GET", path)
        if status == 404 and missing_ok:
            return None
        if status in (401, 403):
            raise Unreadable(f"keine Berechtigung (HTTP {status})")
        if status != 200 or not isinstance(body, dict) or "data" not in body:
            raise Unreadable(f"nicht lesbar (HTTP {status})")
        return body

    def get(self, path: str, missing_ok: bool = False):
        body = self.get_body(path, missing_ok)
        if body is None:
            return None
        if (body.get("links") or {}).get("next"):
            raise Unreadable("Antwort mehrseitig, nicht vollständig geprüft")
        return body["data"]

    def copyright_body(self) -> dict:
        return {"data": {"type": "appStoreVersions", "id": self.draft_id, "attributes": {"copyright": COPYRIGHT}}}

    def write(self, method: str, path: str, body: dict):
        if path.startswith("/v1/appStoreVersions") and (
                not self.draft_id or path != f"/v1/appStoreVersions/{self.draft_id}" or body != self.copyright_body()):
            raise CheckError("an der Version darf nur das Copyright des geprüften Entwurfs geschrieben werden")
        status, _ = self._request(method, path, body)
        if status not in (200, 201, 204):
            raise CheckError(f"Schreiben fehlgeschlagen (HTTP {status})")


class Report:
    def __init__(self):
        self.lines: list[tuple[str, str]] = []

    def add(self, kind: str, text: str):
        self.lines.append((kind, text))

    def kinds(self):
        return {k for k, _ in self.lines}


def preconditions(c: Client):
    """(app_id, version_id). Raises unless the target is exactly the one editable 0.4.1 draft with build 14 selected."""
    apps = c.get(f"/v1/apps?filter[bundleId]={BUNDLE_ID}&limit=2")
    if len(apps) != 1 or apps[0]["attributes"].get("bundleId") != BUNDLE_ID:
        raise CheckError("App zur Bundle-ID nicht eindeutig")
    app_id = apps[0]["id"]
    versions = c.get(f"/v1/apps/{app_id}/appStoreVersions?filter[platform]=IOS&limit=50")
    # exactly one iOS version: category and price are app wide, so a live or second version would be affected
    if len(versions) != 1 or versions[0]["attributes"].get("versionString") != VERSION \
            or versions[0]["attributes"].get("appStoreState") != EDITABLE:
        raise CheckError(f"erwartet genau eine iOS-Version: der bearbeitbare Entwurf {VERSION}")
    vid = versions[0]["id"]
    builds = c.get(f"/v1/builds?filter[app]={app_id}&filter[version]={BUILD}&filter[preReleaseVersion.version]={VERSION}&limit=5")
    valid = [b for b in builds if b["attributes"].get("processingState") == "VALID" and not b["attributes"].get("expired")]
    selected = c.get(f"/v1/appStoreVersions/{vid}/relationships/build", missing_ok=True)
    if len(valid) != 1 or not selected or selected["id"] != valid[0]["id"]:
        raise CheckError(f"Build {BUILD} ist nicht gültig und in der Version ausgewählt")
    c.draft_id = vid
    return app_id, vid


def step_category(c: Client, out: Report, app_id: str):
    infos = [i for i in c.get(f"/v1/apps/{app_id}/appInfos")
             if EDITABLE in (i["attributes"].get("appStoreState"), i["attributes"].get("state"))]
    if len(infos) != 1:
        raise CheckError("kein eindeutiger bearbeitbarer App-Info-Datensatz")
    iid = infos[0]["id"]

    def current():
        data = c.get(f"/v1/appInfos/{iid}/primaryCategory", missing_ok=True)
        return data["id"] if data else None

    have = current()
    if have == CATEGORY:
        out.add("OK", "Kategorie: Musik ist bereits gesetzt")
    elif have:
        out.add("KONFLIKT", "Kategorie: eine andere Kategorie ist gesetzt, nicht überschrieben")
    elif not c.apply:
        out.add("GEPLANT", "Kategorie: Musik setzen")
    else:
        c.write("PATCH", f"/v1/appInfos/{iid}", {"data": {"type": "appInfos", "id": iid, "relationships": {
            "primaryCategory": {"data": {"type": "appCategories", "id": CATEGORY}}}}})
        if current() != CATEGORY:
            raise CheckError("Gegenlesen stimmt nicht")
        out.add("GESETZT", "Kategorie: Musik (gegengelesen)")


def step_copyright(c: Client, out: Report, vid: str):
    path = f"/v1/appStoreVersions/{vid}"

    def current():
        a = c.get(path)["attributes"]
        if a.get("versionString") != VERSION or a.get("appStoreState") != EDITABLE:
            raise CheckError("Version ist nicht mehr der bearbeitbare Entwurf")
        return (a.get("copyright") or "").strip()

    have = current()
    if have == COPYRIGHT:
        out.add("OK", "Copyright: ist bereits gesetzt")
    elif have:
        out.add("KONFLIKT", "Copyright: ein anderer Text ist gesetzt, nicht überschrieben")
    elif not c.apply:
        out.add("GEPLANT", f"Copyright: „{COPYRIGHT}“ setzen")
    else:
        c.write("PATCH", path, c.copyright_body())
        if current() != COPYRIGHT:
            raise CheckError("Gegenlesen stimmt nicht")
        out.add("GESETZT", "Copyright (gegengelesen)")


def contact_values(out: Report, env) -> dict:
    """The whole contact (name, e-mail, phone) or nothing: a partial contact is never sent."""
    values, complete = dict(CONTACT_NAME), True
    for var, field, label, pattern in (
            ("IOS_REVIEW_EMAIL", "contactEmail", "E-Mail", r"[^@\s]+@[^@\s]+\.[^@\s]+"),
            ("IOS_REVIEW_PHONE", "contactPhone", "Telefon", r"\+[0-9][0-9 ()-]{5,30}")):
        value = env.get(var, "").strip()
        if not value:
            out.add("ÜBERSPRUNGEN", f"Review-Kontakt {label}: {var} nicht hinterlegt")
            complete = False
        elif not re.fullmatch(pattern, value):
            out.add("KONFLIKT", f"Review-Kontakt {label}: {var} hat eine ungültige Form")
            complete = False
        else:
            values[field] = value
    if not complete:
        out.add("ÜBERSPRUNGEN", "Review-Kontakt: unvollständig, Name, E-Mail und Telefon bleiben unverändert")
        return {}
    return values


def step_review(c: Client, out: Report, vid: str, notes: str, env):
    path = f"/v1/appStoreVersions/{vid}/appStoreReviewDetail"
    detail = c.get(path, missing_ok=True)
    have = (detail or {}).get("attributes") or {}
    want = {**contact_values(out, env), "notes": notes}
    send = {}
    for key, value in want.items():
        if not filled(have.get(key)):
            send[key] = value
        elif have[key].strip() != value.strip():
            out.add("KONFLIKT", f"Review-Information {key}: vorhandener Wert weicht ab, nicht überschrieben")
    required = have.get("demoAccountRequired")
    if required is None:
        send["demoAccountRequired"] = False
    elif required is not False:
        out.add("KONFLIKT", "Review-Information demoAccountRequired: ist aktiviert, nicht geändert")
    if not send:
        out.add("OK", "Review-Informationen: nichts zu ergänzen")
        return
    names = ", ".join(sorted(send))
    if not c.apply:
        out.add("GEPLANT", f"Review-Informationen ergänzen: {names}")
        return
    if detail:
        c.write("PATCH", f"/v1/appStoreReviewDetails/{detail['id']}",
                {"data": {"type": "appStoreReviewDetails", "id": detail["id"], "attributes": send}})
    else:
        c.write("POST", "/v1/appStoreReviewDetails", {"data": {
            "type": "appStoreReviewDetails", "attributes": send,
            "relationships": {"appStoreVersion": {"data": {"type": "appStoreVersions", "id": vid}}}}})
    after = (c.get(path, missing_ok=True) or {}).get("attributes") or {}

    def same(a, b):
        return a.strip().replace("\r\n", "\n") == b.strip() if isinstance(b, str) and isinstance(a, str) else a is b

    wrong = sorted(k for k, v in send.items() if not same(after.get(k), v))
    if wrong:
        raise CheckError(f"Gegenlesen stimmt nicht: {', '.join(wrong)}")
    out.add("GESETZT", f"Review-Informationen (gegengelesen): {names}")


def free_point(c: Client, app_id: str, territory: str) -> str:
    base = f"/v1/apps/{app_id}/appPricePoints?filter[territory]={territory}&include=territory&limit=200"
    path, free, currency = base, [], set()
    for _ in range(MAX_PRICE_PAGES):
        body = c.get_body(path)
        for p in body["data"]:
            if float(p["attributes"]["customerPrice"]) == 0:
                free.append(p["id"])
        currency |= {t["attributes"].get("currency") for t in body.get("included", [])
                     if t.get("type") == "territories" and t.get("id") == territory}
        nxt = (body.get("links") or {}).get("next")
        if not nxt:
            break
        # only the cursor is taken from Apple's link; the request is built from the fixed path
        cursor = urllib.parse.parse_qs(urllib.parse.urlparse(nxt).query).get("cursor", [""])[0]
        if not cursor:
            raise CheckError("Preisstufen: Folgeseite ohne Cursor")
        path = f"{base}&cursor={urllib.parse.quote(cursor, safe='')}"
    else:
        raise CheckError("Preisstufen: zu viele Seiten")
    if len(free) != 1 or currency != {CURRENCIES[territory]}:
        raise CheckError(f"Preisstufen: keine eindeutige Stufe 0 {CURRENCIES[territory]} für {territory}")
    return free[0]


def step_price(c: Client, out: Report, app_id: str, sleep=time.sleep):
    """Set the price to free only when there is provably no price at all. POST replaces a schedule, hence the strictness.
    An existing base territory is kept (DEU or USA), never changed."""
    before = read_price(c.get_body, app_id)
    if before is not None:
        if before["manual"] or before["automatic"]:
            if classify_price(before) == "free":
                out.add("OK", "Preis: ist bereits kostenlos")
            else:
                out.add("ÜBERSPRUNGEN", "Preis: es gibt bereits Preise (nicht eindeutig kostenlos), nicht verändert")
            return
        if before["base"] is not None and before["base"] not in CURRENCIES:
            out.add("KONFLIKT", "Preis: Basisland des leeren Preisplans wird nicht unterstützt oder ist nicht lesbar, "
                                "nicht verändert")
            return
    what = "kein Preisplan" if before is None else "Preisplan nachweislich leer"
    territory = (before or {}).get("base") or DEFAULT_TERRITORY
    price = f"kostenlos (0 {CURRENCIES[territory]}, Basisland {territory}"
    point = free_point(c, app_id, territory)
    if not c.apply:
        out.add("GEPLANT", f"Preis: {price}); Stand: {what}")
        return
    # look again right before the write: the same draft, and still not a single price
    if preconditions(c)[0] != app_id or read_price(c.get_body, app_id) != before:
        raise CheckError("Stand hat sich vor dem Schreiben geändert, nichts geschrieben")
    c.write("POST", "/v1/appPriceSchedules", {
        "data": {"type": "appPriceSchedules", "relationships": {
            "app": {"data": {"type": "apps", "id": app_id}},
            "baseTerritory": {"data": {"type": "territories", "id": territory}},
            "manualPrices": {"data": [{"type": "appPrices", "id": "${free}"}]}}},
        "included": [{"type": "appPrices", "id": "${free}",
                      "relationships": {"appPricePoint": {"data": {"type": "appPricePoints", "id": point}}}}]})
    for attempt in range(READBACK_TRIES):  # Apple can lag behind its own write
        try:
            after = read_price(c.get_body, app_id)
        except Unreadable:
            after = None
        if (after and [p[3] for p in after["manual"]] == [point] and after["base"] == territory
                and classify_price(after) == "free"):
            out.add("GESETZT", f"Preis: {price}, gegengelesen)")
            return
        if attempt < READBACK_TRIES - 1:
            sleep(READBACK_WAIT)
    raise CheckError("Gegenlesen stimmt nicht; Stand in App Store Connect prüfen")


def run(c: Client, notes: str, env, sleep=time.sleep) -> Report:
    out = Report()
    app_id, vid = preconditions(c)
    for label, step, args in (("Kategorie", step_category, (app_id,)),
                              ("Copyright", step_copyright, (vid,)),
                              ("Review-Informationen", step_review, (vid, notes, env)),
                              ("Preis", step_price, (app_id, sleep))):
        try:
            step(c, out, *args)
        except CheckError as e:
            out.add("FEHLER", f"{label}: {e}")
        except (KeyError, TypeError, ValueError, AttributeError, IndexError):
            out.add("FEHLER", f"{label}: unerwartete Antwort")
    return out


def summary(out: Report, apply: bool) -> str:
    lines = [f"## App-Store-Entwurf {VERSION} ({BUILD}) ergänzen: "
             + ("SCHREIBEN" if apply else "Probelauf, nichts geändert"), ""]
    lines += [f"- {kind}: {text}" for kind, text in out.lines]
    lines += ["", "Nicht angefasst: Datenschutz, Inhaltsrechte, Verschlüsselung, Altersfreigabe, Verfügbarkeit, "
                  "Einreichung."]
    return "\n".join(lines) + "\n"


def emit(text: str):
    print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(text)


def main(argv=None, send=transport, signer=make_jwt) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--pubspec", required=True)
    p.add_argument("--notes", required=True)
    p.add_argument("--apply", action="store_true")
    a = p.parse_args(argv)
    try:
        env = {k: os.environ.get(k, "") for k in ("ASC_KEY_FILE", "ASC_KEY_ID", "ASC_ISSUER_ID")}
        if not all(env.values()):
            raise CheckError("ASC_KEY_FILE, ASC_KEY_ID und ASC_ISSUER_ID sind erforderlich")
        if not re.fullmatch(r"[A-Z0-9]{10}", env["ASC_KEY_ID"]) or not re.fullmatch(r"[0-9A-Fa-f-]{36}", env["ASC_ISSUER_ID"]):
            raise CheckError("Key-ID oder Issuer-ID hat eine unerwartete Form")
        if read_pubspec(a.pubspec) != (VERSION, BUILD):
            raise CheckError(f"pubspec.yaml ist nicht {VERSION}+{BUILD}")
        with open(a.notes, encoding="utf-8") as f:
            notes = f.read().strip()
        if not 1 <= len(notes) <= 4000 or "try without a bridge" not in notes.lower():
            raise CheckError("Review-Hinweise fehlen, sind zu lang oder ohne Demo-Anleitung")
        client = Client(signer(env["ASC_KEY_FILE"], env["ASC_KEY_ID"], env["ASC_ISSUER_ID"]), send, apply=a.apply)
        out = run(client, notes, os.environ)
        emit(summary(out, a.apply))
        return 1 if out.kinds() & {"KONFLIKT", "FEHLER"} else 0
    except CheckError as e:
        emit(f"Abbruch ohne weitere Schritte: {e}\n")
        return 2
    except Exception as e:  # never a traceback: it could carry response, contact or key content
        emit(f"Abbruch: interner Fehler ({type(e).__name__})\n")
        return 2


if __name__ == "__main__":
    sys.exit(main())
