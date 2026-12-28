#!/usr/bin/env python3
"""App Store Connect submission readiness check. READ ONLY: it can only send GET requests to fixed paths on one host.

Every point is reported as one of
  OK          seen in App Store Connect,
  FEHLT       seen to be missing or wrong,
  UNGEPRÜFT   could not be read (permission, HTTP error, unexpected answer, still processing),
  MANUELL     not covered by this check; the owner has to look.
It never says that the app is ready to submit: the manual points always remain.

Output consists only of fixed texts, the version/build from pubspec.yaml, HTTP status numbers and counts. No remote text, name,
mail address, phone number, identifier, response body or key material is printed, also not on errors.

Usage: asc_ready.py --bundle-id ID --pubspec app/pubspec.yaml
Environment: ASC_KEY_FILE, ASC_KEY_ID, ASC_ISSUER_ID. Exit: 0 nothing missing or unreadable, 1 otherwise, 2 the check could not run.
"""
from __future__ import annotations

import argparse
import datetime
import os
import re
import sys
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from asc_sync import DEVICES, HOST, LOCALES, make_jwt  # noqa: E402  (same signing and same device/locale sets as the sync)

OK, MISSING, UNVERIFIED, MANUAL = "OK", "FEHLT", "UNGEPRÜFT", "MANUELL"
ID = r"[A-Za-z0-9._-]{1,200}"
# AppStoreAgeRating of Apple's specification 4.6.1: the only values ever printed
AGE_RATINGS = frozenset("""L ALL ZERO_ZERO ONE_PLUS TWO_PLUS THREE_PLUS FOUR_PLUS FIVE_PLUS SIX_PLUS SEVEN_PLUS EIGHT_PLUS
NINE_PLUS TEN_PLUS ELEVEN_PLUS TWELVE_PLUS THIRTEEN_PLUS FOURTEEN_PLUS FIFTEEN_PLUS SIXTEEN_PLUS SEVENTEEN_PLUS EIGHTEEN_PLUS
NINETEEN_PLUS TWENTY_PLUS TWENTY_ONE_PLUS UNRATED""".split())
PRICE_QUERY = "include=appPricePoint,territory&limit=200"
# The only requests this tool can make.
ALLOWED = tuple(re.compile(p) for p in (
    rf"/v1/apps\?filter\[bundleId\]={ID}&limit=2",
    rf"/v1/apps/{ID}/appStoreVersions\?filter\[platform\]=IOS&limit=50",
    rf"/v1/apps/{ID}/appInfos",
    rf"/v1/apps/{ID}/appPriceSchedule",
    rf"/v1/apps/{ID}/appAvailabilityV2",
    rf"/v1/builds\?filter\[app\]={ID}&filter\[version\]=[0-9]+&filter\[preReleaseVersion\.version\]=[0-9.]+&limit=5",
    rf"/v1/appStoreVersions/{ID}/relationships/build",
    rf"/v1/appStoreVersions/{ID}/appStoreVersionLocalizations",
    rf"/v1/appStoreVersions/{ID}/appStoreReviewDetail",
    rf"/v1/appStoreVersionLocalizations/{ID}/appScreenshotSets",
    rf"/v1/appScreenshotSets/{ID}/appScreenshots",
    rf"/v1/appInfos/{ID}/appInfoLocalizations",
    rf"/v1/appInfos/{ID}/primaryCategory",
    rf"/v1/appPriceSchedules/{ID}/manualPrices\?include=appPricePoint,territory&limit=200",
    rf"/v1/appPriceSchedules/{ID}/automaticPrices\?include=appPricePoint,territory&limit=200",
    rf"/v1/appPriceSchedules/{ID}/baseTerritory",
    rf"/v2/appAvailabilities/{ID}/territoryAvailabilities\?limit=200",
))


class CheckError(Exception):
    """Message is a fixed text built by this tool; safe to print."""


class Unreadable(CheckError):
    pass


def get_only_transport(url: str, headers: dict):
    """(status, parsed json or None) of one GET. Redirects are not followed."""
    import json

    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **k):
            return None

    if not url.startswith(f"https://{HOST}/"):
        raise CheckError("unerwartete Zieladresse")
    req = urllib.request.Request(url, method="GET", headers=headers)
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


class Reader:
    def __init__(self, token: str, transport=get_only_transport):
        self._token, self._transport = token, transport

    def get_body(self, path: str, missing_ok: bool = False):
        """The whole answer. None when `missing_ok` and Apple answers 404 (no such related resource)."""
        if not any(p.fullmatch(path) for p in ALLOWED):
            raise CheckError("nicht erlaubter Anfragepfad")
        status, body = self._transport(f"https://{HOST}{path}",
                                       {"Authorization": f"Bearer {self._token}", "Accept": "application/json"})
        if status == 404 and missing_ok:
            return None
        if status in (401, 403):
            raise Unreadable(f"keine Berechtigung (HTTP {status})")
        if status != 200 or not isinstance(body, dict) or "data" not in body:
            raise Unreadable(f"nicht lesbar (HTTP {status})")
        return body

    def get(self, path: str, missing_ok: bool = False):
        """The `data` member of a complete (single page) answer."""
        body = self.get_body(path, missing_ok)
        if body is None:
            return None
        links = body.get("links")
        if isinstance(links, dict) and links.get("next"):
            raise Unreadable("Antwort mehrseitig, nicht vollständig geprüft")
        return body["data"]


def filled(value) -> bool:
    return isinstance(value, str) and value.strip() != ""


def present(label: str, ok: bool):
    return (OK if ok else MISSING, label)


def read_pubspec(path: str) -> tuple[str, str]:
    with open(path, encoding="utf-8") as f:
        m = re.search(r"(?m)^version:[ \t]*([0-9]+\.[0-9]+\.[0-9]+)\+([1-9][0-9]*)[ \t]*$", f.read())
    if not m:
        raise CheckError("pubspec.yaml: version hat nicht die Form X.Y.Z+N")
    return m.group(1), m.group(2)


# ---------------------------------------------------------------- checks: each returns [(status, text)]

def check_build(r: Reader, app_id: str, vid: str, version: str, build: str):
    builds = r.get(f"/v1/builds?filter[app]={app_id}&filter[version]={build}&filter[preReleaseVersion.version]={version}&limit=5")
    valid = [b for b in builds if b["attributes"].get("processingState") == "VALID" and not b["attributes"].get("expired")]
    if len(valid) != 1:
        return [(MISSING, f"Build {version} ({build}) gültig und nicht abgelaufen")]
    selected = r.get(f"/v1/appStoreVersions/{vid}/relationships/build", missing_ok=True)
    out = [present(f"Build {version} ({build}) ist in der Version ausgewählt", bool(selected) and selected["id"] == valid[0]["id"])]
    enc = valid[0]["attributes"].get("usesNonExemptEncryption")
    if enc is False:
        out.append((OK, "Verschlüsselung: am Build beantwortet (keine nicht ausgenommene)"))
    elif enc is True:
        out.append((MANUAL, "Verschlüsselung: nicht ausgenommene Verschlüsselung angegeben, Nachweise prüfen"))
    else:
        out.append((MISSING, "Verschlüsselung (Export Compliance) am Build beantwortet"))
    return out


def check_version_texts(r: Reader, vid: str):
    locs = {x["attributes"].get("locale"): x for x in r.get(f"/v1/appStoreVersions/{vid}/appStoreVersionLocalizations")}
    out = []
    for locale in LOCALES.values():
        a = locs.get(locale, {}).get("attributes", {})
        for key, name in (("description", "Beschreibung"), ("keywords", "Keywords"), ("supportUrl", "Support-URL")):
            out.append(present(f"{locale}: {name}", filled(a.get(key))))
        lid = locs.get(locale, {}).get("id")
        out.extend(guarded(f"{locale}: Screenshots", check_screenshots, r, lid, locale))
    return out


def check_screenshots(r: Reader, lid: str | None, locale: str):
    sets = r.get(f"/v1/appStoreVersionLocalizations/{lid}/appScreenshotSets") if lid else []
    out = []
    for device, (display, _) in DEVICES.items():
        label = f"{locale}: Screenshots {device}"
        match = [s for s in sets if s["attributes"].get("screenshotDisplayType") == display]
        shots = r.get(f"/v1/appScreenshotSets/{match[0]['id']}/appScreenshots") if match else []
        states = [(s["attributes"].get("assetDeliveryState") or {}).get("state") for s in shots]
        if not shots:
            out.append((MISSING, label))
        elif "FAILED" in states:
            out.append((MISSING, f"{label}: Verarbeitung fehlgeschlagen"))
        elif any(s != "COMPLETE" for s in states):
            out.append((UNVERIFIED, f"{label}: Verarbeitung nicht abgeschlossen"))
        else:
            out.append((OK, f"{label} ({len(states)} verarbeitet)"))
    return out


def check_review(r: Reader, vid: str):
    d = r.get(f"/v1/appStoreVersions/{vid}/appStoreReviewDetail", missing_ok=True)
    a = (d or {}).get("attributes") or {}
    out = [present("Review-Kontakt (Vorname, Nachname, Telefon, E-Mail)",
                   all(filled(a.get(k)) for k in ("contactFirstName", "contactLastName", "contactPhone", "contactEmail")))]
    notes = a.get("notes") if isinstance(a.get("notes"), str) else ""
    out.append(present("Review-Hinweise mit Demo-Anleitung („Try without a bridge“ / „Ohne Bridge ausprobieren“)",
                       "try without a bridge" in notes.lower() or "ohne bridge ausprobieren" in notes.lower()))
    if a.get("demoAccountRequired"):
        out.append(present("Demo-Zugang verlangt: Name und Passwort hinterlegt",
                           filled(a.get("demoAccountName")) and filled(a.get("demoAccountPassword"))))
    return out


def check_app_info(r: Reader, app_id: str):
    infos = [i for i in r.get(f"/v1/apps/{app_id}/appInfos")
             if "PREPARE_FOR_SUBMISSION" in (i["attributes"].get("appStoreState"), i["attributes"].get("state"))]
    if len(infos) != 1:
        return [(UNVERIFIED, "App-Informationen: kein eindeutiger bearbeitbarer Datensatz")]
    iid = infos[0]["id"]
    rating = infos[0]["attributes"].get("appStoreAgeRating")
    if rating is None or rating == "":
        out = [(MISSING, "Altersfreigabe")]
    elif isinstance(rating, str) and rating in AGE_RATINGS:
        out = [(OK, f"Altersfreigabe (von Apple berechnet): {rating}")]
    else:
        out = [(UNVERIFIED, "Altersfreigabe: unbekannter Wert")]

    def category():
        return [present("Primäre Kategorie", bool(r.get(f"/v1/appInfos/{iid}/primaryCategory", missing_ok=True)))]

    def texts():
        locs = {x["attributes"].get("locale"): x["attributes"] for x in r.get(f"/v1/appInfos/{iid}/appInfoLocalizations")}
        return [present(f"{locale}: {name}", filled(locs.get(locale, {}).get(key)))
                for locale in LOCALES.values() for key, name in (("name", "App-Name"), ("privacyPolicyUrl", "Datenschutz-URL"))]

    return out + guarded("Primäre Kategorie", category) + guarded("App-Name und Datenschutz-URL", texts)


# ---------------------------------------------------------------- price (also used by asc_complete.py)

def price_list(get_body, path: str) -> list:
    """[(amount, start, end, price point id)] of one complete price list. A 404 is NOT an empty list."""
    body = get_body(path)
    data = body["data"]
    total = ((body.get("meta") or {}).get("paging") or {}).get("total")
    if not isinstance(data, list) or (body.get("links") or {}).get("next") or (total is not None and total != len(data)):
        raise Unreadable("Preisliste unvollständig")
    amounts = {x["id"]: float(x["attributes"]["customerPrice"])
               for x in body.get("included") or [] if x.get("type") == "appPricePoints"}
    out = []
    for item in data:
        a = item.get("attributes") or {}
        start, end = a.get("startDate"), a.get("endDate")
        point = (((item.get("relationships") or {}).get("appPricePoint") or {}).get("data") or {}).get("id")
        if point not in amounts or any(d is not None and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(d)) for d in (start, end)):
            raise Unreadable("Preiseintrag nicht auswertbar")
        out.append((amounts[point], start, end, point))
    return out


def read_price(get_body, app_id: str) -> dict | None:
    """None without a price schedule. `base` is a territory code, None (no base set) or "?" (not readable)."""
    body = get_body(f"/v1/apps/{app_id}/appPriceSchedule", missing_ok=True)
    if body is None or body["data"] is None:
        return None
    sid = body["data"]["id"]
    out = {"id": sid, "manual": price_list(get_body, f"/v1/appPriceSchedules/{sid}/manualPrices?{PRICE_QUERY}"),
           "automatic": price_list(get_body, f"/v1/appPriceSchedules/{sid}/automaticPrices?{PRICE_QUERY}")}
    try:
        base = get_body(f"/v1/appPriceSchedules/{sid}/baseTerritory")["data"]
        code = None if base is None else base["id"]
        out["base"] = code if code is None or re.fullmatch(r"[A-Z]{3}", code) else "?"
    except (CheckError, KeyError, TypeError):
        out["base"] = "?"
    return out


def classify_price(price: dict, today: str | None = None) -> str:
    """absent, free, paid, free_then_paid, future (nothing in force yet) or expired."""
    today = today or datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    entries = price["manual"] + price["automatic"]
    if not entries:
        return "absent"
    live = [a for a, start, end, _ in entries if (start is None or start <= today) and (end is None or end > today)]
    later = [a for a, start, _, _ in entries if start is not None and start > today]
    if not live:
        return "future" if later else "expired"
    if any(live):
        return "paid"
    return "free_then_paid" if any(later) else "free"


def check_price(r: Reader, app_id: str):
    price = read_price(r.get_body, app_id)
    if price is None:
        return [(MISSING, "Preis: kein Preisplan")]
    base = {None: "keins", "?": "unbekannt"}.get(price["base"], price["base"])
    detail = f"(manuell {len(price['manual'])}, automatisch {len(price['automatic'])}, Basisland {base})"
    status, text = {
        "absent": (MISSING, "keiner hinterlegt"),
        "expired": (MISSING, "kein aktiver Preis"),
        "free": (OK, "kostenlos, aktiv"),
        "paid": (OK, "kostenpflichtig, aktiv"),
        "free_then_paid": (MANUAL, "derzeit kostenlos, künftige Kostenpflicht geplant"),
        "future": (MANUAL, "nur künftige Preise, noch keiner aktiv"),
    }[classify_price(price)]
    return [(status, f"Preis: {text} {detail}")]


def check_territories(r: Reader, app_id: str):
    avail = r.get(f"/v1/apps/{app_id}/appAvailabilityV2", missing_ok=True)
    if not avail:
        return [(MISSING, "Verfügbarkeit (Länder/Regionen) festgelegt")]
    items = r.get(f"/v2/appAvailabilities/{avail['id']}/territoryAvailabilities?limit=200")
    n = sum(1 for t in items if t["attributes"].get("available") is True)
    return [(OK, f"Verfügbarkeit: {n} Länder/Regionen") if n else (MISSING, "mindestens ein Land/eine Region verfügbar")]


def guarded(label: str, check, *args):
    """One unreadable point must not hide the others, and must never count as fine."""
    try:
        return check(*args)
    except CheckError as e:
        return [(UNVERIFIED, f"{label}: {e}")]
    except (KeyError, TypeError, AttributeError, IndexError):
        return [(UNVERIFIED, f"{label}: unerwartete Antwort")]


MANUAL_POINTS = (
    "Datenschutz-Fragebogen („App-Datenschutz“) ausgefüllt und veröffentlicht (nicht über diese Prüfung lesbar)",
    "Verträge, Steuer- und Bankangaben sowie DSA-Händlerstatus",
    "Inhalt von Texten, Screenshots und Angaben ist zutreffend",
)


def check_all(r: Reader, bundle_id: str, version: str, build: str):
    def everything():
        apps = r.get(f"/v1/apps?filter[bundleId]={bundle_id}&limit=2")
        if len(apps) != 1:
            return [(MISSING, "genau eine App zur Bundle-ID")]
        app_id = apps[0]["id"]
        rights = apps[0]["attributes"].get("contentRightsDeclaration")
        out = [(OK, "App zur Bundle-ID gefunden"), present("Inhaltsrechte (Content Rights) erklärt", filled(rights))]

        def versions():
            mine = [v for v in r.get(f"/v1/apps/{app_id}/appStoreVersions?filter[platform]=IOS&limit=50")
                    if v["attributes"].get("versionString") == version]
            if len(mine) != 1:
                return [(MISSING, f"iOS-Version {version}")]
            vid, a = mine[0]["id"], mine[0]["attributes"]
            res = [present(f"iOS-Version {version} ist ein bearbeitbarer Entwurf",
                           a.get("appStoreState") == "PREPARE_FOR_SUBMISSION"),
                   present("Copyright", filled(a.get("copyright")))]
            res += guarded("Build und Verschlüsselung", check_build, r, app_id, vid, version, build)
            res += guarded("Versionstexte und Screenshots", check_version_texts, r, vid)
            res += guarded("Review-Informationen", check_review, r, vid)
            return res

        out += guarded(f"iOS-Version {version}", versions)
        out += guarded("App-Informationen", check_app_info, r, app_id)
        out += guarded("Preis", check_price, r, app_id)
        out += guarded("Verfügbarkeit", check_territories, r, app_id)
        return out

    return guarded("App", everything) + [(MANUAL, t) for t in MANUAL_POINTS]


def summary(results, version: str, build: str) -> str:
    count = {s: sum(1 for x, _ in results if x == s) for s in (OK, MISSING, UNVERIFIED, MANUAL)}
    if count[MISSING] or count[UNVERIFIED]:
        verdict = "**Nicht einreichungsbereit bzw. nicht vollständig prüfbar.**"
    else:
        verdict = "**Keine Lücke in den geprüften Punkten.** Das ist keine Zusage der Einreichbarkeit: manuelle Punkte sind offen."
    lines = [f"## App-Store-Prüfung {version} ({build}), nur lesend", "", verdict, "",
             " · ".join(f"{k}: {v}" for k, v in count.items())]
    for status, title in ((MISSING, "Fehlt"), (UNVERIFIED, "Ungeprüft"), (MANUAL, "Manuell prüfen"), (OK, "In Ordnung")):
        items = [t for s, t in results if s == status]
        if items:
            lines += ["", f"### {title}"] + [f"- {t}" for t in items]
    return "\n".join(lines) + "\n"


def main(argv=None, transport=get_only_transport, signer=make_jwt) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--bundle-id", required=True)
    p.add_argument("--pubspec", required=True)
    a = p.parse_args(argv)
    try:
        env = {k: os.environ.get(k, "") for k in ("ASC_KEY_FILE", "ASC_KEY_ID", "ASC_ISSUER_ID")}
        if not all(env.values()):
            raise CheckError("ASC_KEY_FILE, ASC_KEY_ID und ASC_ISSUER_ID sind erforderlich")
        if not re.fullmatch(r"[A-Z0-9]{10}", env["ASC_KEY_ID"]) or not re.fullmatch(r"[0-9A-Fa-f-]{36}", env["ASC_ISSUER_ID"]):
            raise CheckError("Key-ID oder Issuer-ID hat eine unerwartete Form")
        if not re.fullmatch(r"[A-Za-z0-9.-]+", a.bundle_id):
            raise CheckError("ungültige Bundle-ID")
        version, build = read_pubspec(a.pubspec)
        reader = Reader(signer(env["ASC_KEY_FILE"], env["ASC_KEY_ID"], env["ASC_ISSUER_ID"]), transport)
        results = check_all(reader, a.bundle_id, version, build)
        text = summary(results, version, build)
        print(text)
        if os.environ.get("GITHUB_STEP_SUMMARY"):
            with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
                f.write(text)
        return 1 if any(s in (MISSING, UNVERIFIED) for s, _ in results) else 0
    except CheckError as e:
        print(f"Prüfung nicht möglich: {e}", file=sys.stderr)
        return 2
    except Exception as e:  # never a traceback: it could carry response or key content
        print(f"Prüfung nicht möglich: interner Fehler ({type(e).__name__})", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
