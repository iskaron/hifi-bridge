#!/usr/bin/env python3
"""Enter the owner's APPROVED declarations for the 0.4.1 (14) draft: content rights, export compliance flag, age rating answers.

Fixed scope: net.cativa.apps.hifiBridge with exactly one iOS version, the editable draft 0.4.1 with build 14 selected, and France
excluded from availability. Dry run by default (GET only). Everything is read first; if anything already answered contradicts an
approved answer, or a needed field is absent from Apple's answer, NOTHING is written. `--apply` fills only unanswered (null) fields,
reads every write back, and can send no other request body than the ones below. Apple computes the age rating.

No identifier, remote text, response body or key material is printed, also not on errors.

Usage: asc_declarations.py --pubspec app/pubspec.yaml [--apply]
Environment: ASC_KEY_FILE, ASC_KEY_ID, ASC_ISSUER_ID.
Exit: 0 done, nothing to do or planned; 1 a conflict or a failed write; 2 stopped before any write for another reason.
"""
from __future__ import annotations

import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from asc_complete import ALLOWED, BUILD, EDITABLE, VERSION, BUNDLE_ID, Client, emit, preconditions, transport  # noqa: E402
from asc_ready import ID, CheckError, read_pubspec  # noqa: E402
from asc_sync import make_jwt  # noqa: E402
from asc_territory import TERRITORY, TerritoryClient, read_availability  # noqa: E402

# ---- approved by the owner (2026-12-28). Change only with a new decision. ----
CONTENT_RIGHTS = "DOES_NOT_USE_THIRD_PARTY_CONTENT"
NON_EXEMPT_ENCRYPTION = False  # the app uses TLS to the owner's bridge; declared exempt
AGE_FALSE = ("parentalControls", "ageAssurance", "advertising", "unrestrictedWebAccess", "userGeneratedContent",
             "messagingAndChat", "gambling", "lootBox", "healthOrWellnessTopics", "datingAndRelationships", "sharedLocation",
             "socialMedia")
AGE_NONE = ("contests", "gamblingSimulated", "medicalOrTreatmentInformation", "violenceCartoonOrFantasy", "violenceRealistic",
            "violenceRealisticProlongedGraphicOrSadistic", "gunsOrOtherWeapons", "sexualContentGraphicAndNudity",
            "sexualContentOrNudity", "matureOrSuggestiveThemes", "profanityOrCrudeHumor", "horrorOrFearThemes",
            "alcoholTobaccoOrDrugUseOrReferences")
AGE_ANSWERS = {**{k: False for k in AGE_FALSE}, **{k: "NONE" for k in AGE_NONE}}
# never sent; a value other than "none" already there contradicts "no Made for Kids, no override"
MUST_BE_UNSET = ("kidsAgeBand", "ageRatingOverride", "ageRatingOverrideV2", "koreaAgeRatingOverride")
# Follow-up question of socialMedia. Never sent: nothing shows that Apple expects it when socialMedia is false (specification 4.6.1
# has no such rule). May be absent or unanswered; an existing affirmative answer contradicts socialMedia=false.
CONDITIONAL = "socialMediaAgeRestricted"


class DeclarationClient(Client):
    allowed = {
        "GET": tuple(p for p in ALLOWED["GET"] if re.search(r"bundleId|appStoreVersions|builds|appInfos", p)
                     and "appStoreReviewDetail" not in p and "primaryCategory" not in p)
        + tuple(p for p in TerritoryClient.allowed["GET"] if "vailabilit" in p)
        + (rf"/v1/appInfos/{ID}/ageRatingDeclaration",),
        "PATCH": (rf"/v1/apps/{ID}", rf"/v1/builds/{ID}", rf"/v1/ageRatingDeclarations/{ID}"),
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.expected: dict[str, dict] = {}  # path -> the only body that may be sent, filled after all checks

    def write(self, method: str, path: str, body: dict):
        if method != "PATCH" or self.expected.get(path) != body:
            raise CheckError("diese Anfrage ist nicht freigegeben")
        super().write(method, path, body)


def patch_body(kind: str, ident: str, attributes: dict) -> dict:
    return {"data": {"type": kind, "id": ident, "attributes": attributes}}


def read_state(c: DeclarationClient, app_id: str, vid: str):
    """Current values of exactly the three items; raises when a needed field is not in the answer."""
    apps = c.get(f"/v1/apps?filter[bundleId]={BUNDLE_ID}&limit=2")
    builds = c.get(f"/v1/builds?filter[app]={app_id}&filter[version]={BUILD}&filter[preReleaseVersion.version]={VERSION}&limit=5")
    selected = c.get(f"/v1/appStoreVersions/{vid}/relationships/build")
    build = [b for b in builds if b["id"] == selected["id"]]
    infos = [i for i in c.get(f"/v1/apps/{app_id}/appInfos")
             if EDITABLE in (i["attributes"].get("appStoreState"), i["attributes"].get("state"))]
    if len(apps) != 1 or len(build) != 1 or len(infos) != 1:
        raise CheckError("App, Build oder App-Info nicht eindeutig")
    declaration = c.get(f"/v1/appInfos/{infos[0]['id']}/ageRatingDeclaration")
    app_a, build_a, age = apps[0]["attributes"], build[0]["attributes"], declaration["attributes"]
    missing = [name for name, there in (("contentRightsDeclaration", "contentRightsDeclaration" in app_a),
                                        ("usesNonExemptEncryption", "usesNonExemptEncryption" in build_a)) if not there]
    missing += sorted(k for k in (*AGE_ANSWERS, *MUST_BE_UNSET) if k not in age)
    if missing:
        raise CheckError(f"Antwort unvollständig, Felder fehlen: {', '.join(missing)}")
    return {"rights": app_a["contentRightsDeclaration"], "encryption": build_a["usesNonExemptEncryption"], "age": age,
            "build_id": build[0]["id"], "age_id": declaration["id"]}


def matches(have, want) -> bool:
    return have == want and type(have) is type(want)


def evaluate(state: dict, lines: list):
    """Adds the German plan to `lines`; returns (conflicts, missing age fields)."""
    conflicts = []
    for label, have, want in (("Inhaltsrechte: keine Inhalte Dritter", state["rights"], CONTENT_RIGHTS),
                              ("Verschlüsselung (Build 14): keine nicht ausgenommene, TLS vorhanden", state["encryption"],
                               NON_EXEMPT_ENCRYPTION)):
        if have is None:
            lines.append(f"GEPLANT: {label}")
        elif matches(have, want):
            lines.append(f"OK: {label} (bereits so)")
        else:
            conflicts.append(label.split(":")[0])
    age = state["age"]
    open_fields = []
    for key, want in AGE_ANSWERS.items():
        if age[key] is None:
            open_fields.append(key)
        elif not matches(age[key], want):
            conflicts.append(f"Altersfreigabe {key}")
    if not (age.get(CONDITIONAL) is None or age.get(CONDITIONAL) is False):
        conflicts.append(f"Altersfreigabe {CONDITIONAL}")
    conflicts += [f"Altersfreigabe {k} (muss leer sein)" for k in MUST_BE_UNSET if age[k] not in (None, "NONE")]
    for value, word in ((False, "Nein"), ("NONE", "Keine")):
        keys = [k for k in open_fields if AGE_ANSWERS[k] == value and type(AGE_ANSWERS[k]) is type(value)]
        if keys:
            lines.append(f"GEPLANT: Altersfreigabe „{word}“: {', '.join(keys)}")
    done = len(AGE_ANSWERS) - len(open_fields)
    if done:
        lines.append(f"Altersfreigabe: {done} von {len(AGE_ANSWERS)} Antworten sind bereits eingetragen")
    if age.get(CONDITIONAL) is False and type(age[CONDITIONAL]) is bool:
        lines.append(f"OK: {CONDITIONAL} ist bereits „Nein“")
    elif age.get(CONDITIONAL) is None:
        lines.append(f"NICHT GESENDET: {CONDITIONAL} (Folgefrage zu socialMedia=Nein; kein Beleg, dass Apple sie verlangt)")
    lines.append("Nicht gesendet: Made for Kids, Alters-Override. Die Einstufung berechnet Apple.")
    return conflicts, open_fields


def run(c: DeclarationClient, lines: list) -> int:
    app_id, vid = preconditions(c)
    _, rows = read_availability(c, app_id)
    if rows[TERRITORY][1]:
        raise CheckError("Frankreich ist noch verfügbar; zuerst ausschließen")
    lines.append("Geprüft: Entwurf 0.4.1, Build 14 ausgewählt, Frankreich ausgeschlossen")
    state = read_state(c, app_id, vid)
    conflicts, open_fields = evaluate(state, lines)
    if conflicts:
        lines.extend(f"KONFLIKT: {x}: vorhandene Antwort weicht ab" for x in conflicts)
        lines.append("Wegen der Konflikte wird NICHTS geschrieben.")
        return 1

    writes = []  # (name, path, body, check of the read back state)
    if state["rights"] is None:
        writes.append(("Inhaltsrechte", f"/v1/apps/{app_id}",
                       patch_body("apps", app_id, {"contentRightsDeclaration": CONTENT_RIGHTS}),
                       lambda s: s["rights"] == CONTENT_RIGHTS))
    if state["encryption"] is None:
        writes.append(("Verschlüsselung", f"/v1/builds/{state['build_id']}",
                       patch_body("builds", state["build_id"], {"usesNonExemptEncryption": NON_EXEMPT_ENCRYPTION}),
                       lambda s: s["encryption"] is False))
    if open_fields:
        writes.append(("Altersfreigabe", f"/v1/ageRatingDeclarations/{state['age_id']}",
                       patch_body("ageRatingDeclarations", state["age_id"], {k: AGE_ANSWERS[k] for k in open_fields}),
                       lambda s: all(matches(s["age"][k], AGE_ANSWERS[k]) for k in AGE_ANSWERS)))
    if not writes:
        lines.append("OK: nichts zu schreiben")
        return 0
    if not c.apply:
        return 0
    c.expected = {path: body for _, path, body, _ in writes}
    for name, path, body, check in writes:  # stop at the first failure
        try:
            c.write("PATCH", path, body)
            if not check(read_state(c, app_id, vid)):
                raise CheckError("Gegenlesen stimmt nicht")
        except (CheckError, KeyError, TypeError, AttributeError, ValueError) as e:
            reason = str(e) if isinstance(e, CheckError) else "unerwartete Antwort"
            lines.append(f"FEHLER bei {name}: {reason}. Weitere Schritte abgebrochen; Stand in App Store Connect prüfen.")
            return 1
        lines.append(f"GESETZT: {name} (gegengelesen)")
    return 0


def main(argv=None, send=transport, signer=make_jwt) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--pubspec", required=True)
    p.add_argument("--apply", action="store_true")
    a = p.parse_args(argv)
    lines: list[str] = []

    def finish(code: int) -> int:
        mode = "SCHREIBEN" if a.apply else "Probelauf, nichts geändert"
        emit("\n".join([f"## Freigegebene Erklärungen {VERSION} ({BUILD}) ({mode})", ""] + [f"- {x}" for x in lines]
                       + ["", "Nicht angefasst: Preis, Verfügbarkeit, Datenschutz, Review, Einreichung."]) + "\n")
        return code

    try:
        env = {k: os.environ.get(k, "") for k in ("ASC_KEY_FILE", "ASC_KEY_ID", "ASC_ISSUER_ID")}
        if not all(env.values()):
            raise CheckError("ASC_KEY_FILE, ASC_KEY_ID und ASC_ISSUER_ID sind erforderlich")
        if not re.fullmatch(r"[A-Z0-9]{10}", env["ASC_KEY_ID"]) or not re.fullmatch(r"[0-9A-Fa-f-]{36}", env["ASC_ISSUER_ID"]):
            raise CheckError("Key-ID oder Issuer-ID hat eine unerwartete Form")
        if read_pubspec(a.pubspec) != (VERSION, BUILD):
            raise CheckError(f"pubspec.yaml ist nicht {VERSION}+{BUILD}")
        client = DeclarationClient(signer(env["ASC_KEY_FILE"], env["ASC_KEY_ID"], env["ASC_ISSUER_ID"]), send, apply=a.apply)
        return finish(run(client, lines))
    except CheckError as e:
        lines.append(f"Abbruch ohne Schreibzugriff: {e}")
        return finish(2)
    except Exception as e:  # never a traceback: it could carry response or key content
        lines.append(f"Abbruch: interner Fehler ({type(e).__name__}). Stand in App Store Connect prüfen.")
        return finish(2)


if __name__ == "__main__":
    sys.exit(main())
