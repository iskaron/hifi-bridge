"""Software update and backup pages for the shared Flutter UI of the web build (``/app/``).

WebUI session only (``/api/target/``), NOT in ``api_v1.ROUTES``; every action calls the very same ``OtaManager`` method as the classic form
(views_update.py), so the server-side rules (phase checks, signature verification in RAUC, one step at a time, space checks) are untouched.
The confirmations (install, restart, roll back, restore) are asked by the page, as classic does with ``data-confirm``.

NOT here (stays classic, see docs/FLUTTER_MIGRATION.md): the bundle upload and the backup import (both are streamed multipart bodies up to
hundreds of MB / MAX_BACKUP that the JSON channel must not buffer, and an import may replace the password hash and end the session).
The backup export returns the file text in a JSON field; with secrets it is the encrypted document, never the secrets themselves.
"""
from __future__ import annotations

import time

from ..ota import backup as B
from ..ota.manager import UpdateError
from .api_v1 import ApiError, _body, _json


def _ota(ui):
    return getattr(ui.svc, "ota", None)


def _slot(s: dict) -> dict:
    return {k: s.get(k) for k in ("bootname", "version", "boot_status", "booted", "primary")}


def view(ui) -> dict:
    m = _ota(ui)
    if m is None:
        from .. import __version__
        return {"managed": False, "version": __version__}
    i = m.info()
    rv, tr, pr, c = i["rauc"], i["trust"], i.get("progress") or {}, i.get("check") or {}
    lt = c.get("latest") or {}
    st = i.get("staged")
    r, e, o, snap = i.get("result"), i.get("error"), i.get("other_slot"), i.get("snapshot")
    return {
        "managed": True, "version": i["version"], "phase": i["phase"], "reboot_required": i["reboot_required"],
        "progress": {"done": pr.get("done", 0), "total": pr.get("total", 0), "message": pr.get("message", "")},
        "staged": {"version": st["version"], "name": st.get("name"), "size": st.get("size")} if st else None,
        "installing_to": (i.get("install") or {}).get("to_version"),
        "result": ({k: r.get(k) for k in ("kind", "from_version", "to_version", "reason")} if r else None),
        "error": {"code": e["code"], "detail": e.get("detail") or ""} if e else None,
        "restored": {"version": i["restored"]["version"]} if i.get("restored") else None,
        "bootenv_reset": i.get("bootenv_reset") is True,
        "slots": {"available": bool(rv.get("available")), "busy": bool(rv.get("busy")), "list": [_slot(s) for s in rv.get("slots") or []]},
        "trust": {"mode": tr.get("mode"), "source": (tr.get("official_source") or {}).get("repository"),
                  "certificates": [{"role": x.get("role", "own"), "subject": x.get("subject", ""), "sha256": x.get("sha256", "")}
                                   for x in tr.get("certificates") or []]},
        "check_available": bool(i["check_available"]),
        "check": ({"status": c["status"], "checked_at": c.get("checked_at"), "latest": {
            "version": lt.get("version"), "size": (lt.get("asset") or {}).get("size"), "page": lt.get("page")}} if c else None),
        "download_paused": bool(i.get("download_paused")),
        "other_slot": {"bootname": o["bootname"], "version": o["version"]} if o else None, "can_rollback": bool(i["can_rollback"]),
        "snapshot": {"version": snap["version"], "created": snap.get("created")} if snap else None,
        "restore_requested": bool(i.get("restore_requested")),
    }


def status(ui, req, token):
    return _json(view(ui))


def _act(fn):
    def handler(ui, req, token):
        _body(req)
        m = _ota(ui)
        if m is None:
            raise ApiError(409, "unmanaged")
        try:
            fn(m)
        except UpdateError as e:                                   # code + detail exactly as the classic page words them (upd.error.<code>)
            raise ApiError(409 if e.code == "busy" else 400, "update_error", reason=e.code, detail=e.detail[:200]) from None
        return _json({"ok": True})
    return handler


def check(ui, req, token):
    _body(req)
    m = _ota(ui)
    if m is None:
        raise ApiError(409, "unmanaged")
    try:
        res = m.check()
    except UpdateError as e:
        raise ApiError(409 if e.code == "busy" else 400, "update_error", reason=e.code, detail=e.detail[:200]) from None
    return _json({"ok": True, "status": res["status"], "version": (res.get("latest") or {}).get("version")})


def export(ui, req, token):
    data = _body(req)
    include, phrase, confirm = data.get("include_secrets", False), data.get("passphrase", ""), data.get("confirm", "")
    if type(include) is not bool or type(phrase) is not str or type(confirm) is not str:
        raise ApiError(400, "bad_field")
    if include and phrase != confirm:
        raise ApiError(400, "passphrase_mismatch")
    svc = ui.svc
    try:
        raw = B.export(svc.store, include, phrase)
    except B.BackupError as e:
        raise ApiError(400, "backup_error", reason=e.code) from None
    svc.logs("backup exported" + (" (secrets encrypted)" if include else " (without secrets)"))
    name = "hifi-bridge-backup-" + time.strftime("%Y%m%d-%H%M") + ".json"
    return _json({"filename": name, "content": raw.decode("utf-8") if isinstance(raw, (bytes, bytearray)) else raw})


WEB_ROUTES = {
    ("GET", "update/status"): status, ("POST", "update/check"): check,
    ("POST", "update/download"): _act(lambda m: m.start_download()), ("POST", "update/cancel-download"): _act(lambda m: m.cancel_download()),
    ("POST", "update/discard"): _act(lambda m: m.discard()), ("POST", "update/install"): _act(lambda m: m.install()),
    ("POST", "update/reboot"): _act(lambda m: m.request_reboot()), ("POST", "update/cancel"): _act(lambda m: m.cancel_installed()),
    ("POST", "update/rollback"): _act(lambda m: m.rollback()), ("POST", "update/dismiss"): _act(lambda m: m.dismiss()),
    ("POST", "backup/restore-snapshot"): _act(lambda m: m.request_snapshot_restore()), ("POST", "backup/export"): export,
}
