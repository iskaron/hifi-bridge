"""``/api/v1`` endpoints of the "Playback target" screen of the shared Flutter configuration (docs/FLUTTER_MIGRATION.md, app/docs/API.md).

The same rules as the server-rendered pages (views_target.py, views.py, views_dlna.py), through the same service functions:
- looking at a system, loading the Lyrion list or searching for UPnP/DLNA devices never switches the playback system;
- saving a server, player/group or renderer never switches it either; only ``playback/activate`` does, and only with a saved target;
- ``playback/targets`` never sends a request to any server: whether the saved Lyrion name still matches comes only from the list
  the Lyrion screen (web or app) loaded last (memory only, same server) - otherwise it is "unconfirmed";
- a renderer is chosen by the id of the last search (the client never supplies a URL), a Lyrion target must be in the server's
  current list.
App: auth, HTTPS and the Origin check are done by ``api_v1.handle``. Reading needs scope ``status``, everything else ``manage``.

Web build (``/app/``): the same seven functions under ``/api/target/`` (``handle_web``), with the existing WebUI session of the
normal login instead of an app token - so a browser never takes one of the limited app-token slots and nothing outlives the
session. Every request needs a valid session (401), every POST the same-origin check and the session's CSRF token in
``X-CSRF-Token`` (403). ``GET /api/target/session`` hands the CSRF token to the page (same origin only: no CORS). ``/api/v1``
stays token-only and never reads a cookie.
"""
from __future__ import annotations

from ..config import SettingError
from ..lms.client import LmsUnreachable
from .api_v1 import ApiError, _body, _field, _json, _receive

KINDS = ("player", "group")
BACKENDS = ("lyrion", "dlna")


def saved_state(svc) -> str:
    """none | unconfirmed (no list of this server loaded) | match | changed | ambiguous | missing - without any request."""
    c = svc.store.all()
    if not c["target_player"]:
        return "none"
    seen = getattr(svc, "targets_seen", None)
    if not seen or seen.get("host") != c["lms_host"] or seen.get("port") != c["lms_port"]:
        return "unconfirmed"
    from .views_target import describe_saved
    return describe_saved(seen["targets"], c["target_player"], c["target_label"])["state"]


def targets_view(svc) -> dict:
    c = svc.store.all()
    lyrion_saved = {"label": c["target_label"] or None} if c["target_player"] else None
    dlna_saved = {"label": c["dlna_renderer_label"] or None} if c["dlna_renderer_id"] else None
    return {
        "active": c["playback_backend"],
        "lyrion": {"host": c["lms_host"] or None, "port": c["lms_port"], "saved": lyrion_saved, "saved_state": saved_state(svc),
                   "ready": svc.lyrion_ready()},
        "dlna": {"saved": dlna_saved, "ready": svc.dlna_ready()},
    }


def _lyrion_list(svc) -> list[dict]:
    if not svc.store.get("lms_host"):
        raise ApiError(409, "no_server")
    try:
        return svc.list_targets()
    except (LmsUnreachable, OSError, ValueError):
        raise ApiError(503, "lms_unreachable") from None


# ------------------------------------------------------------------ handlers
def targets(ui, req, token):
    return _json(targets_view(ui.svc))


def activate(ui, req, token):
    svc = ui.svc
    backend = _field(_body(req), "backend", str)
    if backend not in BACKENDS:
        raise ApiError(400, "bad_field", field="backend")
    if backend == "dlna":
        if not svc.use_dlna():
            raise ApiError(409, "not_ready")
    else:
        if not svc.lyrion_ready():
            raise ApiError(409, "not_ready")
        svc.use_lyrion()
    return _json(targets_view(svc))


def lyrion_targets(ui, req, token):
    svc = ui.svc
    found = _lyrion_list(svc)
    from .views_target import describe_saved
    info = describe_saved(found, svc.store.get("target_player"), svc.store.get("target_label"))
    rows = [{"kind": x["kind"], "id": x["id"], "name": x["name"], "model": x.get("model") or None,
             "connected": bool(x.get("connected")), "saved": x is info["chosen"]} for x in found]
    return _json({"targets": rows, "saved_state": info["state"]})


def lyrion_server(ui, req, token):
    from ..config.schema import validate
    data = _body(req)
    host, port = _field(data, "host", str).strip(), _field(data, "port", int)
    if not host:
        raise ApiError(400, "bad_field", field="host")
    changes = {"lms_host": host, "lms_port": port}
    try:
        validate(changes)
        ui.svc.store.update(changes)
    except SettingError as e:
        field = {"lms_host": "host", "lms_port": "port"}.get(getattr(e, "key", ""), "host")
        raise ApiError(400, "bad_field", field=field) from None
    return _json(targets_view(ui.svc))


def lyrion_target(ui, req, token):
    svc = ui.svc
    data = _body(req)
    kind, tid = _field(data, "kind", str), _field(data, "id", str)
    if kind not in KINDS:
        raise ApiError(400, "bad_field", field="kind")
    entry = next((x for x in _lyrion_list(svc) if x["id"] == tid and x["kind"] == kind), None)
    if entry is None:
        raise ApiError(404, "unknown_target")
    try:
        svc.store.update({"target_player": entry["id"], "target_label": entry["name"]})
    except SettingError:
        raise ApiError(400, "bad_field", field="id") from None
    return _json(targets_view(svc))


def dlna_search(ui, req, token):
    _body(req)
    svc = ui.svc
    r = svc.dlna_scan()
    if not r["ok"]:
        raise ApiError(503 if r["error"] == "network" else 409, "search_" + r["error"])
    saved = svc.store.get("dlna_renderer_id")
    return _json({"renderers": [{"id": x["id"], "name": x["name"], "model": x.get("model") or None, "saved": x["id"] == saved}
                                for x in r["renderers"]]})


def dlna_renderer(ui, req, token):
    try:
        saved = ui.svc.save_renderer(_field(_body(req), "id", str))
    except SettingError:                                  # a device of the search with an address the bridge does not accept
        raise ApiError(409, "bad_renderer") from None
    if not saved:
        raise ApiError(404, "unknown_renderer")
    return _json(targets_view(ui.svc))


ROUTES = {
    ("GET", "playback/targets"): (targets, "status"), ("POST", "playback/activate"): (activate, "manage"),
    ("GET", "lyrion/targets"): (lyrion_targets, "manage"), ("POST", "lyrion/server"): (lyrion_server, "manage"),
    ("POST", "lyrion/target"): (lyrion_target, "manage"),
    ("POST", "dlna/search"): (dlna_search, "manage"), ("POST", "dlna/renderer"): (dlna_renderer, "manage"),
}


# ------------------------------------------------------------------ web build: existing WebUI session (see module doc)
WEB_PREFIX = "/api/target/"
WEB_ROUTES = {(method, name): handler for (method, name), (handler, _) in ROUTES.items()}


def web_session(ui, req, token):
    return _json({"csrf": req.session["csrf"]})


WEB_ROUTES[("GET", "session")] = web_session


def handle_web(ui, req, same_origin):
    method = "GET" if req.method == "HEAD" else req.method
    name = req.path[len(WEB_PREFIX):]
    try:
        req.raw_body = _receive(req) if method == "POST" else b""   # read first: an unread body would reset the connection
        handler = WEB_ROUTES.get((method, name))
        if handler is None:
            raise ApiError(405, "method") if any(p == name for _, p in WEB_ROUTES) else ApiError(404, "not_found")
        if method == "POST" and not same_origin(req.h.headers, req.host):
            raise ApiError(403, "origin")
        if req.session is None:
            raise ApiError(401, "unauthenticated")
        if method == "POST" and not ui.svc.auth.sessions.check_csrf(req.sid, req.h.headers.get("X-CSRF-Token")):
            raise ApiError(403, "csrf")
        resp = handler(ui, req, None)
    except ApiError as e:
        resp = _json(e.body, e.status)
    if method == "POST":
        resp.close = True                                  # an unread body is never parsed as the next request
    return resp
