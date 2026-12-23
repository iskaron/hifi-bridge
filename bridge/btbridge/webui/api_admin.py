"""Access certificate actions and the "Security" page for the shared Flutter UI of the web build (``/app/``).

WebUI session only (``/api/target/``: session, same-origin and CSRF for every POST), NOT in ``api_v1.ROUTES``; no app token gets any of
this. Same service functions and the same protections as the classic forms (views.py):
- change password: the OLD password is required again and is rate-limited like a login (``auth.change_password``); every other session and
  every app access ends; this browser gets a new session (cookie) and the new CSRF token (``new_csrf``);
- rotate the stream token: the classic page asks first, the Flutter page asks first too; the new value is never sent to the client;
- revoke one / every app access (the list shows labels, rights and dates, never a token);
- custom certificate: the private key is only ever sent TO the bridge and is never part of an answer; renewing only applies to the
  local CA mode.
"""
from __future__ import annotations

from .api_v1 import ApiError, _body, _field, _json
from .auth import AuthError


def _cert_error(e: Exception):
    from .views import CERT_ERRORS
    code = str(e).split(":")[0]
    return ApiError(400, "cert_error", reason=code if code in CERT_ERRORS else "invalid")


def access_custom(ui, req, token):
    from ..net.certs import CertError
    data = _body(req)
    acc = ui.svc.access
    cert, key = _field(data, "cert", str), _field(data, "key", str)
    if acc is None:
        raise ApiError(409, "unavailable")
    try:
        acc.install_custom(cert, key)
    except CertError as e:
        raise _cert_error(e) from None
    return _json({"ok": True})


def access_renew(ui, req, token):
    from ..net.certs import CertError
    _body(req)
    acc = ui.svc.access
    if acc is not None and acc.mode == "local_ca":
        try:
            acc.certs.issue_server(acc.cert_names())
            acc._load_ctx()
        except CertError as e:
            raise _cert_error(e) from None
    return _json({"ok": True})


def _apps(svc) -> dict:
    return {"apps": [{"id": a["id"], "label": a["label"], "scopes": list(a["scopes"]), "created": a["created"], "last_used": a["last_used"]}
                     for a in svc.auth.app_tokens.list()]}


def security_apps(ui, req, token):
    return _json(_apps(ui.svc))


def security_revoke(ui, req, token):
    svc = ui.svc
    ident = _field(_body(req), "id", str)
    tokens = svc.auth.app_tokens
    if ident == "*":
        tokens.revoke_all()
        ok = True
    else:
        ok = tokens.revoke(ident)
    if not ok:
        raise ApiError(404, "app_not_found")
    svc.logs("app access revoked by the owner")
    return _json(_apps(svc))


def security_token(ui, req, token):
    _body(req)
    ui.svc.rotate_stream_token()
    return _json({"ok": True})


def change_password(ui, req) -> None:
    """Checks and changes the owner password exactly as the classic form does (old password again, login back-off, strength rules);
    ends every session and every app access. Shared by the web session route and the owner app's management route."""
    data = _body(req)
    old, new, confirm = _field(data, "old", str), _field(data, "new", str), _field(data, "confirm", str)
    if new != confirm:
        raise ApiError(400, "password_mismatch")
    try:
        ui.svc.auth.change_password(old, new, client=req.client)
    except AuthError as e:
        if e.code == "rate_limited":
            raise ApiError(429, "rate_limited", retry_after=int(e.retry_after) + 1) from None
        if e.code.startswith("weak_password:"):
            raise ApiError(400, "weak_password", reasons=e.code.split(":", 1)[1].split(",")) from None
        raise ApiError(400, e.code) from None


def security_password(ui, req, token):
    from .server import COOKIE
    change_password(ui, req)
    auth = ui.svc.auth
    sid, csrf = auth.sessions.create()                         # all old sessions are gone; keep this browser signed in
    resp = _json({"ok": True, "new_csrf": csrf})
    resp.cookie(COOKIE, sid, req.secure)
    return resp


WEB_ROUTES = {
    ("POST", "settings/access/custom"): access_custom, ("POST", "settings/access/renew"): access_renew,
    ("GET", "security/apps"): security_apps, ("POST", "security/apps/revoke"): security_revoke,
    ("POST", "security/token"): security_token, ("POST", "security/password"): security_password,
}
