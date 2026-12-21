"""The rest of the classic "Diagnostics" and "System" pages for the shared Flutter UI of the web build (``/app/``): log lines and faults,
the Lyrion connection check, the diagnostics file, trend graphs, network and MQTT state.

Like ``api_settings.py`` these are for the WebUI session of the normal login only (``/api/target/...``: session, same-origin and
CSRF for POSTs) and NOT in ``api_v1.ROUTES``: log lines and the diagnostics file stay out of app tokens (a product decision).
They read what the classic pages read, through the same service functions; the check asks the saved Lyrion server exactly as
``views.diagnostics_check`` does (never a host the client names).
"""
from __future__ import annotations

from .api_v1 import ApiError, _body, _json

LOG_LINES, FAULTS = 80, 20


def diagnostics_details(ui, req, token):
    svc = ui.svc
    return _json({
        "logs": [{"t": ts, "text": m} for ts, m in svc.logs.recent(LOG_LINES)],
        "faults": [{"t": f.get("t"), "kind": f.get("kind"), "detail": f.get("detail")} for f in svc.logs.faults()[-FAULTS:]],
        "server": svc.store.get("lms_host") or None,
    })


def diagnostics_check(ui, req, token):
    svc = ui.svc
    host, port = svc.store.get("lms_host"), svc.store.get("lms_port")
    if not host:
        raise ApiError(409, "not_configured")
    r = svc.check_server(host, port)
    return _json({"reachable": bool(r["reachable"]), "version": r.get("version") if r["reachable"] else None, "server": f"{host}:{port}"})


def diagnostics_test(ui, req, token):
    """The short test tone of the classic "Play test sound" button (same service function, same refusals).

    Web session only (session, same-origin, CSRF): it is deliberately NOT in ``api_v1.ROUTES``, so no app or widget token
    of any scope can reach it and no scope gains a right through it."""
    _body(req)
    result = ui.svc.diagnostic_test()
    if result != "started":
        raise ApiError(409, "refused", reason=result.split(":", 1)[-1])
    return _json({"ok": True})


def diagnostics_bundle(ui, req, token):
    return _json(ui.svc.diagnostics_bundle())


def system_details(ui, req, token):
    svc = ui.svc
    st = svc.status()
    s = st["system"] or {}
    hist = list(svc.history)
    mqtt = st["mqtt"]
    return _json({
        "trend": {"cpu": [h[1] for h in hist], "temperature": [h[2] for h in hist], "memory": [h[3] for h in hist]},
        "network": [{"name": name, "rx_mb": round(v.get("rx_bytes", 0) / 2**20, 1), "tx_mb": round(v.get("tx_bytes", 0) / 2**20, 1),
                     "wifi_signal_dbm": v.get("wifi_signal_dbm")} for name, v in (s.get("network") or {}).items()],
        "mqtt": {"enabled": bool(mqtt.get("enabled")), "connected": bool(mqtt.get("connected")),
                 "broker": mqtt.get("broker") or None, "last_error": mqtt.get("last_error") or None},
    })


WEB_ROUTES = {
    ("GET", "diagnostics/details"): diagnostics_details, ("POST", "diagnostics/check"): diagnostics_check,
    ("GET", "diagnostics/bundle"): diagnostics_bundle, ("POST", "diagnostics/test"): diagnostics_test, ("GET", "system/details"): system_details,
}
