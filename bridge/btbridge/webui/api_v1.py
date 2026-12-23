"""JSON API for the owner's companion app: ``/api/v1/...`` (docs: app/docs/API.md, DECISIONS #160).

CSRF safety: session cookies are never looked at. Access needs the ``X-Bridge-Token`` header (or, to create a token, the owner
password in an ``application/json`` body); a foreign web page can send neither. ``Authorization`` is left alone so a reverse
proxy can use it (HTTP Basic). Everything except ``info`` needs HTTPS. Errors are ``{"error": code}``.
"""
from __future__ import annotations

import json

from ..config import SettingError
from ..config.schema import _MAC
from .apptokens import TokenLimit
from .auth import AuthError

PREFIX = "/api/v1/"
HEADER = "X-Bridge-Token"
MAX_JSON = 8 * 1024


class ApiError(Exception):
    def __init__(self, status: int, code: str, **extra):
        super().__init__(code)
        self.status, self.body = status, {"error": code, **extra}


def _json(data, status: int = 200):
    from .server import json_response
    return json_response(data, status)


def _receive(req, limit: int = MAX_JSON) -> bytes:
    """The raw body, read before any check: closing a socket with unread data resets it and the error answer gets lost.
    Bounded by MAX_JSON and the connection timeout."""
    from .server import BodyError
    try:
        n = req.content_length(limit)
    except BodyError as e:
        raise ApiError(e.status, "bad_body") from None
    raw = req.h.rfile.read(n) if n else b""
    if len(raw) != n:
        raise ApiError(400, "bad_body")
    return raw


def _body(req) -> dict:
    if not req.h.headers.get("Content-Type", "").lower().startswith("application/json"):
        raise ApiError(415, "json_required")
    try:
        data = json.loads(req.raw_body.decode("utf-8") or "{}")
    except (ValueError, UnicodeDecodeError, RecursionError):
        raise ApiError(400, "bad_json") from None
    if not isinstance(data, dict):
        raise ApiError(400, "bad_json")
    return data


def _field(data: dict, key: str, kind: type):
    value = data.get(key)
    if type(value) is not kind:                       # noqa: E721 - "1" and 1 are not True
        raise ApiError(400, "bad_field", field=key)
    return value


# ------------------------------------------------------------------ views of the bridge
def status_view(svc) -> dict:
    st = svc.status()
    bt, dev = st["bluetooth"], st["bluetooth"]["connected_device"]
    return {
        "bridge_id": svc.instance_id(), "name": bt["name"], "version": st["version"], "headline": st["headline"],
        "degraded": st["degraded"], "setup_complete": st["setup_complete"], "configured": st["configured"],
        "audio_allowed": st["bridge"]["audio_permission"] == "allowed", "now_playing": st["now_playing"],
        "connected_device": {"name": dev["name"]} if dev else None,
        "pairing": {"open": bt["pairing_open"], "remaining_s": bt["pairing_remaining_s"], "mode": bt["pairing_mode"],
                    "request_id": bt["pairing_request"], "refusal": bt["pairing_refusal"]},
        "lyrion": {"server": st["lyrion"]["server"], "target": st["lyrion"]["target"],
                   "target_label": None if st["playback"]["backend"] == "dlna" else svc.store.get("target_label") or None},
        "playback": st["playback"],                       # additive: active backend, its one target and capabilities
        "states": st["bridge"], "uptime_s": st["uptime_s"],
        # additive (status page): the pairing window setting, and whether the last LOADED Lyrion list shows that the saved
        # name no longer matches (never a request; "no list loaded yet" is False, as on the classic page)
        "pairing_seconds": svc.store.get("pairing_seconds"),
        "appearance": {"language": svc.store.get("language"), "theme": svc.store.get("theme")},   # auto|de|en, auto|light|dark
        "saved_name_unconfirmed": st["playback"]["backend"] == "lyrion" and api_target.saved_state(svc) in ("changed", "missing", "ambiguous"),
    }


def system_view(svc) -> dict:
    st = svc.status()
    s = st["system"] or {}
    return {
        "version": st["version"], "uptime_s": s.get("uptime_s"), "cpu_percent": s.get("cpu_percent"),
        "temperature_c": s.get("temperature_c"), "thermal_state": s.get("thermal_state"),
        "memory_percent": (s.get("memory") or {}).get("used_percent"),
        "storage_percent": (s.get("storage") or {}).get("used_percent"),
        "audio_stack": st["audio_stack"].get("state"), "mqtt_enabled": bool(st["mqtt"].get("enabled")),
        "mqtt_connected": bool(st["mqtt"].get("connected")),
        # additive (system page)
        "load": s.get("load"), "memory_free_mb": (s.get("memory") or {}).get("available_mb"),
        "storage_free_mb": (s.get("storage") or {}).get("free_mb"),
    }


def devices_view(svc) -> dict:
    known = svc.known_devices()
    switching = svc.can_disable_devices()
    return {"available": known is not None, "devices": [
        {"address": d["address"], "name": d.get("name") or d["address"], "label": d.get("label", ""),
         "connected": bool(d.get("connected")), "enabled": bool(d.get("enabled", True)) and not d.get("blocked"),
         "pending": d.get("blocked") is not None and bool(d.get("blocked")) == bool(d.get("enabled", True)),
         "switchable": switching and bool(_MAC.match(str(d["address"]).upper()))}
        for d in known or []]}


def _address(svc, data: dict) -> str:
    address = _field(data, "address", str)
    if not any(d["address"].upper() == address.upper() for d in svc.paired_devices()):
        raise ApiError(404, "unknown_device")
    return address


# ------------------------------------------------------------------ handlers
def info(ui, req, token):
    return _json({"api": 1, "bridge_id": ui.svc.instance_id()})


def token_create(ui, req, token):
    svc = ui.svc
    data = _body(req)
    password, label = _field(data, "password", str), _field(data, "label", str)
    scopes = _field(data, "scopes", list)
    try:
        svc.auth.check_password(req.client, password)
    except AuthError as e:
        if e.code == "rate_limited":
            raise ApiError(429, "rate_limited", retry_after_s=int(e.retry_after) + 1) from None
        raise ApiError(403, "bad_password") from None
    if not svc.store.get("setup_complete"):
        raise ApiError(409, "setup_incomplete")
    try:
        value, record = svc.auth.app_tokens.create(label, scopes)
    except ValueError:
        raise ApiError(400, "bad_field", field="scopes") from None
    except TokenLimit:
        raise ApiError(409, "too_many_tokens") from None
    svc.logs(f"app access created ({', '.join(record['scopes'])})")
    return _json({"id": record["id"], "token": value, "scopes": record["scopes"], "bridge_id": svc.instance_id()}, 201)


def token_revoke(ui, req, token):
    _body(req)
    ui.svc.auth.app_tokens.revoke(token["id"])
    ui.svc.logs("app access revoked by the app")
    return _json({"ok": True})


def status(ui, req, token):
    return _json(status_view(ui.svc))


def system(ui, req, token):
    return _json(system_view(ui.svc))


def audio(ui, req, token):
    ui.svc.set_audio_allowed(_field(_body(req), "allowed", bool))
    return _json(status_view(ui.svc))                 # what the bridge reports now, not what was asked for


def pairing(ui, req, token):
    svc = ui.svc
    opening = _field(_body(req), "open", bool)
    if not (svc.open_pairing() if opening else svc.close_pairing()):
        raise ApiError(409, "adapter_refused")
    return _json(status_view(svc))


def pairing_request(ui, req, token):
    return _json({"request": ui.svc.pairing_request()})


def pairing_confirm(ui, req, token):
    data = _body(req)
    ident, allow = _field(data, "id", str), _field(data, "allow", bool)
    if not ui.svc.decide_pairing(ident, allow):
        raise ApiError(409, "request_gone")
    return _json({"ok": True})


def devices(ui, req, token):
    return _json(devices_view(ui.svc))


def device_enabled(ui, req, token):
    data = _body(req)
    enabled = _field(data, "enabled", bool)
    if ui.svc.set_device_enabled(_address(ui.svc, data), enabled) == "unknown":
        raise ApiError(409, "not_switchable")
    return _json(devices_view(ui.svc))


def device_label(ui, req, token):
    data = _body(req)
    label = _field(data, "label", str)
    if len(label) > 40 or not label.isprintable():
        raise ApiError(400, "bad_field", field="label")
    try:
        ui.svc.set_device_label(_address(ui.svc, data), label)
    except SettingError:
        raise ApiError(400, "bad_field", field="label") from None
    return _json(devices_view(ui.svc))


def device_remove(ui, req, token):
    if not ui.svc.remove_device(_address(ui.svc, _body(req))):
        raise ApiError(409, "not_removed")
    return _json(devices_view(ui.svc))


# (method, path below PREFIX) -> (handler, scope). None: no token needed; "any": every valid token.
ROUTES = {
    ("GET", "info"): (info, None), ("POST", "tokens"): (token_create, None), ("POST", "tokens/revoke"): (token_revoke, "any"),
    ("GET", "status"): (status, "status"), ("GET", "system"): (system, "status"),
    ("POST", "audio"): (audio, "control"),
    ("POST", "pairing"): (pairing, "manage"), ("GET", "pairing/request"): (pairing_request, "manage"),
    ("POST", "pairing/confirm"): (pairing_confirm, "manage"), ("GET", "devices"): (devices, "manage"),
    ("POST", "devices/enabled"): (device_enabled, "manage"), ("POST", "devices/label"): (device_label, "manage"),
    ("POST", "devices/remove"): (device_remove, "manage"),
}

from . import api_target  # noqa: E402 - the "Playback target" screen (shared Flutter configuration); imports this module
ROUTES.update(api_target.ROUTES)
# The web build (/app/, WebUI session instead of a token) gets exactly the status page's functions, no more: see api_target.handle_web.
for _name in (("GET", "status"), ("GET", "system"), ("POST", "audio"), ("POST", "pairing"), ("GET", "pairing/request"),
              ("POST", "pairing/confirm"), ("GET", "devices"), ("POST", "devices/enabled"),
              ("POST", "devices/label"), ("POST", "devices/remove")):
    api_target.WEB_ROUTES[_name] = ROUTES[_name][0]
from . import api_settings  # noqa: E402 - web session only, never an app token (see its module doc)
api_target.WEB_ROUTES.update(api_settings.WEB_ROUTES)
from . import api_pages  # noqa: E402 - log lines, diagnostics file, Lyrion check, trends: web session only as well
api_target.WEB_ROUTES.update(api_pages.WEB_ROUTES)
from . import api_admin  # noqa: E402 - password, stream token, app access, certificates: web session only (see its module doc)
api_target.WEB_ROUTES.update(api_admin.WEB_ROUTES)
from . import api_network  # noqa: E402 - the Network pages: the same NetworkService.save trial/confirm path as the classic forms
api_target.WEB_ROUTES.update(api_network.WEB_ROUTES)
from . import api_update  # noqa: E402 - update + backup pages; upload/import stay classic
api_target.WEB_ROUTES.update(api_update.WEB_ROUTES)
from . import api_manage  # noqa: E402 - the owner app's separate "admin" right: the web session's functions behind one revocable token
api_manage.install(api_target.WEB_ROUTES)


def handle(ui, req, same_origin):
    """Entry point of ``WebUI._route`` for every path below PREFIX."""
    name = req.path[len(PREFIX):]
    method = "GET" if req.method == "HEAD" else req.method
    try:
        if (method, name) in api_manage.STREAM:               # big or non-JSON bodies: authenticate first, then read
            return api_manage.handle_stream(ui, req, same_origin, name)
        req.raw_body = _receive(req) if method == "POST" else b""
        route = ROUTES.get((method, name))
        if route is None:
            raise ApiError(405, "method") if any(p == name for _, p in ROUTES) else ApiError(404, "not_found")
        handler, scope = route
        if name != "info" and not req.secure:
            raise ApiError(403, "https_required")
        if method == "POST" and not same_origin(req.h.headers, req.host):
            raise ApiError(403, "origin")
        token = None
        if scope is not None:
            token = ui.svc.auth.app_tokens.check(req.h.headers.get(HEADER))
            if token is None:
                raise ApiError(401, "unauthorized")
            if scope != "any" and scope not in token["scopes"]:
                raise ApiError(403, "scope", required=scope)
        resp = handler(ui, req, token)
    except ApiError as e:
        resp = _json(e.body, e.status)
    if method == "POST":
        resp.close = True                              # an unread body is never parsed as the next request
    return resp


__all__ = ["handle", "PREFIX", "HEADER", "ROUTES", "status_view"]
