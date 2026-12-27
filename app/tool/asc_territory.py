#!/usr/bin/env python3
"""Exclude ONE territory, France, from the availability of one app. Nothing else.

Fixed scope: net.cativa.apps.hifiBridge with exactly one iOS version, the editable draft 0.4.1 with build 14. Dry run by default
(GET only). `--apply` sends at most one request, PATCH `available: false` on the France row of the existing availability, then
reads the whole set back. It never creates or replaces an availability, and cannot touch another territory, a price, review data
or a declaration. It stops before writing on anything unexpected (missing or second France row, partial page, pre-order).

No identifier, remote text, response body or key material is printed, also not on errors.

Usage: asc_territory.py --pubspec app/pubspec.yaml [--apply]
Environment: ASC_KEY_FILE, ASC_KEY_ID, ASC_ISSUER_ID.
Exit: 0 done, already excluded or planned; 1 the write or its readback failed; 2 stopped before any write.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from asc_complete import ALLOWED, BUILD, VERSION, Client, emit, preconditions, transport  # noqa: E402
from asc_ready import ID, CheckError, read_pubspec  # noqa: E402
from asc_sync import make_jwt  # noqa: E402

TERRITORY = "FRA"
ROW_ID = r"[A-Za-z0-9._=-]{1,300}"
READBACK_TRIES, READBACK_WAIT = 5, 6


class TerritoryClient(Client):
    allowed = {
        # only the reads of the preconditions and of the availability
        "GET": tuple(p for p in ALLOWED["GET"] if re.search(r"bundleId|appStoreVersions|builds", p)
                     and "appStoreReviewDetail" not in p) + (
            rf"/v1/apps/{ID}/appAvailabilityV2",
            rf"/v2/appAvailabilities/{ID}/territoryAvailabilities\?include=territory&limit=200",
        ),
        "PATCH": (rf"/v1/territoryAvailabilities/{ROW_ID}",),
    }
    row_id = None  # set only after the full set was verified

    def body(self) -> dict:
        return {"data": {"type": "territoryAvailabilities", "id": self.row_id, "attributes": {"available": False}}}

    def write(self, method: str, path: str, body: dict):
        if (method != "PATCH" or not self.row_id or path != f"/v1/territoryAvailabilities/{self.row_id}"
                or body != self.body()):
            raise CheckError("erlaubt ist nur: die geprüfte Frankreich-Zeile deaktivieren")
        super().write(method, path, body)


def read_availability(c: Client, app_id: str):
    """(available_in_new_territories, {territory: (row id, available, pre-order, release date, statuses)})"""
    avail = c.get(f"/v1/apps/{app_id}/appAvailabilityV2", missing_ok=True)
    if not avail:
        raise CheckError("keine Verfügbarkeit angelegt; es wird keine neu erstellt")
    body = c.get_body(f"/v2/appAvailabilities/{avail['id']}/territoryAvailabilities?include=territory&limit=200")
    data = body["data"]
    total = ((body.get("meta") or {}).get("paging") or {}).get("total")
    if (body.get("links") or {}).get("next") or (total is not None and total != len(data)):
        raise CheckError("Länderliste unvollständig (mehrseitig)")
    rows, ids = {}, set()
    for item in data:
        code = (((item.get("relationships") or {}).get("territory") or {}).get("data") or {}).get("id")
        a = item.get("attributes") or {}
        if (item.get("type") != "territoryAvailabilities" or not isinstance(code, str) or not re.fullmatch(r"[A-Z]{3}", code)
                or not isinstance(a.get("available"), bool) or a.get("preOrderEnabled") not in (None, False, True)
                or not re.fullmatch(ROW_ID, item.get("id") or "") or code in rows or item["id"] in ids):
            raise CheckError("unerwarteter Eintrag in der Länderliste")
        ids.add(item["id"])
        rows[code] = (item["id"], a["available"], bool(a.get("preOrderEnabled")), a.get("releaseDate"),
                      tuple(a.get("contentStatuses") or ()))
    if TERRITORY not in rows:
        raise CheckError("Frankreich (FRA) fehlt in der Länderliste")
    if any(r[2] or any("PREORDER" in s or "PRE_ORDER" in s for s in r[4]) for r in rows.values()):
        raise CheckError("Vorbestellung aktiv; wird nicht automatisch geändert")
    return (avail.get("attributes") or {}).get("availableInNewTerritories"), rows


def counts(rows) -> str:
    return (f"{sum(1 for r in rows.values() if r[1])} von {len(rows)} Ländern/Regionen verfügbar, "
            f"Frankreich: {'verfügbar' if rows[TERRITORY][1] else 'nicht verfügbar'}")


def unchanged_except_france(before, after) -> int:
    """Number of other territories whose row, availability or release date differ. Apple's processing states are ignored."""
    codes = (set(before) | set(after)) - {TERRITORY}
    return sum(1 for k in codes if k not in before or k not in after or before[k][:4] != after[k][:4])


def run(c: TerritoryClient, lines: list, sleep=time.sleep) -> int:
    app_id, _ = preconditions(c)
    new_before, before = read_availability(c, app_id)
    lines.append(f"Vorher: {counts(before)}")
    lines.append("Neue Länder automatisch: " + {True: "ja", False: "nein"}.get(new_before, "unbekannt") + " (nicht geändert)")
    row_id, available = before[TERRITORY][:2]
    if not available:
        lines.append("OK: Frankreich ist bereits ausgeschlossen, nichts zu tun")
        return 0
    if not c.apply:
        lines.append(f"GEPLANT: nur Frankreich deaktivieren; {len(before) - 1} weitere Einträge bleiben unberührt")
        return 0
    c.row_id = row_id
    try:
        c.write("PATCH", f"/v1/territoryAvailabilities/{row_id}", c.body())
        for attempt in range(READBACK_TRIES):
            new_after, after = read_availability(c, app_id)
            if not after[TERRITORY][1] or attempt == READBACK_TRIES - 1:
                break
            sleep(READBACK_WAIT)
    except (CheckError, KeyError, TypeError, AttributeError, ValueError) as e:
        reason = str(e) if isinstance(e, CheckError) else "unerwartete Antwort"
        lines.append(f"FEHLER beim Schreiben oder Gegenlesen: {reason}. Stand in App Store Connect prüfen.")
        return 1
    lines.append(f"Nachher: {counts(after)}")
    others = unchanged_except_france(before, after)
    if after[TERRITORY][1] or others or new_after != new_before:
        lines.append(f"FEHLER: Gegenlesen stimmt nicht (Frankreich noch verfügbar: {'ja' if after[TERRITORY][1] else 'nein'}, "
                     f"andere geänderte Einträge: {others}). Stand in App Store Connect prüfen.")
        return 1
    lines.append(f"GESETZT: Frankreich ausgeschlossen (gegengelesen); {len(before) - 1} weitere Einträge unverändert")
    return 0


def main(argv=None, send=transport, signer=make_jwt, sleep=time.sleep) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--pubspec", required=True)
    p.add_argument("--apply", action="store_true")
    a = p.parse_args(argv)
    lines: list[str] = []

    def finish(code: int) -> int:
        mode = "SCHREIBEN" if a.apply else "Probelauf, nichts geändert"
        emit("\n".join([f"## Verfügbarkeit: Frankreich ausschließen ({mode})", ""] + [f"- {x}" for x in lines]) + "\n")
        return code

    try:
        env = {k: os.environ.get(k, "") for k in ("ASC_KEY_FILE", "ASC_KEY_ID", "ASC_ISSUER_ID")}
        if not all(env.values()):
            raise CheckError("ASC_KEY_FILE, ASC_KEY_ID und ASC_ISSUER_ID sind erforderlich")
        if not re.fullmatch(r"[A-Z0-9]{10}", env["ASC_KEY_ID"]) or not re.fullmatch(r"[0-9A-Fa-f-]{36}", env["ASC_ISSUER_ID"]):
            raise CheckError("Key-ID oder Issuer-ID hat eine unerwartete Form")
        if read_pubspec(a.pubspec) != (VERSION, BUILD):
            raise CheckError(f"pubspec.yaml ist nicht {VERSION}+{BUILD}")
        client = TerritoryClient(signer(env["ASC_KEY_FILE"], env["ASC_KEY_ID"], env["ASC_ISSUER_ID"]), send, apply=a.apply)
        return finish(run(client, lines, sleep))
    except CheckError as e:
        lines.append(f"Abbruch ohne Schreibzugriff: {e}")
        return finish(2)
    except Exception as e:  # never a traceback: it could carry response or key content
        lines.append(f"Abbruch: interner Fehler ({type(e).__name__}). Stand in App Store Connect prüfen.")
        return finish(2)


if __name__ == "__main__":
    sys.exit(main())
