"""Full bridge management for the owner's companion app: the ``admin`` right (DECISIONS: owner app 0.4.0, docs/APP_MANAGE_ACCESS.md).

What the web UI does with a login session, the app does with ONE separate token that holds the scope ``admin`` and nothing else:

* It exists only after an explicit owner decision on the phone: ``POST /api/v1/tokens/admin`` with the OWNER PASSWORD and
  ``"confirm": true`` (over HTTPS, the same login back-off as every password check). ``POST /api/v1/tokens`` refuses the scope, no
  token is ever changed into an admin token (the owner signs in again), a bridge holds at most ``MAX_ADMIN`` of them, and the owner
  revokes one in the web UI ("Security") or the app does from its own screen. Password change, reset, factory reset and a restored
  password end it like every other app token.
* ``/api/v1/admin/<name>``: the very same handlers as the web build's ``/api/target/<name>`` (settings, security, network, update, backup,
  diagnostics, system details) - same validation, same service functions, same protections. Only the credential differs: scope
  ``admin`` instead of the web session. Routes the app already has with ``status/control/manage`` (status, pairing, devices, playback
  target) are NOT repeated here and an admin token does not reach them: the two rights stay separate.
* Two bodies are too big or not JSON for that channel and have their own routes: the update bundle (raw bytes, streamed to the data
  partition exactly like the classic upload) and the backup import (JSON with the file text, size-bounded). Both authenticate and
  validate Content-Length BEFORE reading a byte; any refusal closes the connection.
* Home screen widgets never get this token: the app hands them their own reduced token only.
"""
from __future__ import annotations

import time

from ..ota import backup as B
from ..ota.manager import MAX_BUNDLE, UpdateError
from ..ota.transfer import TransferError
from .api_v1 import HEADER, ROUTES, ApiError, _body, _field, _json, _receive
from .apptokens import ADMIN, TokenLimit
from .auth import AuthError

MIN_RATE = 64 * 1024                       # bytes/s an upload has to sustain on average (plus a fixed allowance), as the classic one
IMPORT_OVERHEAD = 16 * 1024                # JSON framing and the passphrase around the backup text
NOT_ADMIN = ("session",)                   # the web session's own helper


def _now() -> float:
    return time.monotonic()


def token_admin(ui, req, token):
    """Grant the management right to this phone: owner password again, explicit confirmation, existing rate limit."""
    svc = ui.svc
    data = _body(req)
    password, label = _field(data, "password", str), _field(data, "label", str)
    replaces = data.get("replaces")                        # optional: the admin token this phone holds now (proof of possession)
    if replaces is not None and type(replaces) is not str:
        raise ApiError(400, "bad_field", field="replaces")
    if _field(data, "confirm", bool) is not True:
        raise ApiError(400, "confirm_required")
    try:
        svc.auth.check_password(req.client, password)
    except AuthError as e:
        if e.code == "rate_limited":
            raise ApiError(429, "rate_limited", retry_after_s=int(e.retry_after) + 1) from None
        raise ApiError(403, "bad_password") from None
    if not svc.store.get("setup_complete"):
        raise ApiError(409, "setup_incomplete")
    try:
        value, record = svc.auth.app_tokens.create_admin(label, replaces)
    except TokenLimit:
        raise ApiError(409, "too_many_tokens") from None
    svc.logs("app management access " + ("replaced" if record["replaced"] else "created"))
    return _json({"id": record["id"], "token": value, "scopes": record["scopes"], "replaced": record["replaced"],
                  "bridge_id": svc.instance_id()}, 201)


def admin_info(ui, req, token):
    return _json({"admin": True, "id": token["id"], "bridge_id": ui.svc.instance_id()})


def password(ui, req, token):
    from .api_admin import change_password
    change_password(ui, req)                               # no web session is created for an app; every app access ends
    return _json({"ok": True, "signed_out": True})


# ------------------------------------------------------------------ bodies with their own limits
def upload(ui, req, token):
    """The update bundle as raw bytes (``application/octet-stream``, Content-Length = file size). Streamed to the manager's temporary
    file; the classic page's checks apply (idle phase, size limit, free space, one step at a time, RAUC verifies the signature at
    install). The name is only shown; nothing is taken from it as a path."""
    m = getattr(ui.svc, "ota", None)
    if m is None:
        raise ApiError(409, "unmanaged")
    n = req.body_length
    if n <= 0:
        raise ApiError(400, "update_error", reason="no_file", detail="")
    if not req.h.headers.get("Content-Type", "").lower().startswith("application/octet-stream"):
        raise ApiError(415, "octet_stream_required")
    name = "".join(c for c in req.h.headers.get("X-File-Name", "") if c.isprintable())[:80] or "bundle.raucb"
    try:
        path = m.begin_upload(n)
    except UpdateError as e:
        raise ApiError(409 if e.code == "busy" else 400, "update_error", reason=e.code, detail=e.detail[:200]) from None
    deadline, left, got = _now() + 60 + n / MIN_RATE, n, 0
    req.body_started = True
    try:
        with open(path, "wb") as fh:
            while left > 0:
                if _now() > deadline:
                    raise TransferError("timeout")
                block = req.h.rfile.read(min(65536, left))
                if not block:
                    raise TransferError("truncated")
                fh.write(block)
                left -= len(block)
                got += len(block)
                m.upload_progress(got)
    except TransferError as e:
        m.abort_upload(e.code, e.detail)
        raise ApiError(400, "update_error", reason=e.code, detail="") from None
    except OSError as e:                                   # socket timeout / reset while receiving, disk error
        m.abort_upload("upload_failed", type(e).__name__)
        raise ApiError(400, "update_error", reason="upload_failed", detail="") from None
    except Exception:                                      # never leave the manager in "uploading"
        m.abort_upload("upload_failed")
        raise
    try:
        st = m.finish_upload(name)
    except UpdateError as e:
        raise ApiError(400, "update_error", reason=e.code, detail=e.detail[:200]) from None
    ui.svc.logs("update bundle uploaded by the app")
    return _json({"ok": True, "version": st.get("version")})


def backup_import(ui, req, token):
    svc = ui.svc
    data = _body(req)
    content, phrase = _field(data, "content", str), data.get("passphrase", "")
    if type(phrase) is not str:
        raise ApiError(400, "bad_field", field="passphrase")
    try:
        try:
            raw = content.encode("utf-8")
            phrase.encode("utf-8")
        except UnicodeEncodeError:                         # a lone surrogate from the JSON text (backup or passphrase): not a backup, not a server error
            raise B.BackupError("invalid_file", "not text") from None
        res = B.apply(svc.store, B.plan(B.parse(raw), phrase))
    except B.BackupError as e:
        raise ApiError(400, "backup_error", reason=e.code, detail=(e.detail or "")[:200] if e.code == "invalid_settings" else "") from None
    svc.apply_restored_secrets(res["secrets"])
    svc.logs(f"backup restored: {len(res['changed'])} setting(s) changed, secrets: {', '.join(res['secrets']) or 'none'}")
    return _json({"ok": True, "changed": len(res["changed"]), "skipped": list(res["skipped"]), "secrets": list(res["secrets"]),
                  "signed_out": "admin_password_hash" in res["secrets"]})


# (method, name below PREFIX) -> (handler, body limit, JSON body read first): the body is handled after authentication
STREAM = {("POST", "admin/update/upload"): (upload, MAX_BUNDLE, False),
          ("POST", "admin/backup/import"): (backup_import, B.MAX_BACKUP + IMPORT_OVERHEAD, True)}


def install(web_routes: dict) -> None:
    """Register everything the web session has and the app token routes do not, under ``admin/``, plus the grant and the two bodies."""
    ROUTES[("POST", "tokens/admin")] = (token_admin, None)
    ROUTES[("GET", "admin/info")] = (admin_info, ADMIN)
    for (method, name), handler in web_routes.items():
        if name in NOT_ADMIN or (method, name) in ROUTES:
            continue
        ROUTES[(method, "admin/" + name)] = (handler, ADMIN)
    ROUTES[("POST", "admin/security/password")] = (password, ADMIN)
    for key, (handler, _, _) in STREAM.items():
        ROUTES[key] = (handler, ADMIN)


DRAIN_MAX = 256 * 1024


def _drain(req) -> None:
    """A refusal before the body was read: a small unread body is taken off the socket so that closing it does not reset the
    connection and lose the answer; a big one is not read (the connection is closed, as on the classic upload page)."""
    if getattr(req, "body_started", False):                # the handler already read (part of) it: nothing is left to be safe
        return
    left = getattr(req, "body_length", None)
    if left is None:
        try:
            left = req.content_length(DRAIN_MAX)
        except Exception:                                  # noqa: BLE001 - chunked, malformed or too big: just close
            return
    left = min(left, DRAIN_MAX)
    try:
        while left > 0:
            block = req.h.rfile.read(min(65536, left))
            if not block:
                return
            left -= len(block)
    except OSError:
        return


def handle_stream(ui, req, same_origin, name: str):
    """Authenticate, check the origin and the Content-Length, then let the handler read the body itself. Called before anything of the
    body was read; every answer closes the connection (an unread body is never parsed as the next request)."""
    from .server import BodyError
    handler, limit, as_json = STREAM[("POST", name)]
    try:
        if not req.secure:
            raise ApiError(403, "https_required")
        if not same_origin(req.h.headers, req.host):
            raise ApiError(403, "origin")
        token = ui.svc.auth.app_tokens.check(req.h.headers.get(HEADER))
        if token is None:
            raise ApiError(401, "unauthorized")
        if ADMIN not in token["scopes"]:
            raise ApiError(403, "scope", required=ADMIN)
        try:
            req.body_length = req.content_length(limit)
        except BodyError as e:
            raise ApiError(e.status, "bad_body") from None
        if as_json:
            req.body_started = True
            req.raw_body = _receive(req, limit)
        resp = handler(ui, req, token)
    except ApiError as e:
        _drain(req)
        resp = _json(e.body, e.status)
    resp.close = True
    return resp
