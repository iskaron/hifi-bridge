"""Settings pages "Playback", "Bluetooth", "Appearance" and "Logging" (remote syslog) for the shared Flutter UI of the web build (``/app/``).

Only for the WebUI session of the normal login (``/api/target/settings/<section>``, same rules as ``api_target.handle_web``: session,
same-origin and CSRF for every POST) - the same people who can already save these forms in the classic UI. They are NOT in
``api_v1.ROUTES``: an app token gets no settings right through this (a product decision, docs/FLUTTER_MIGRATION.md).

The same validation and the same store as the classic forms (``views._save``): all-or-nothing, a refused field changes nothing.
A body holds any subset of the section's fields with their JSON type (bool/int/str). Secrets, certificates, passwords, network,
update and backup are not here. MQTT's password is write-only (never read back, ``mqtt_password_set`` only says whether one is stored).
"""
from __future__ import annotations

from ..config import SettingError
from ..config.schema import validate
from .api_v1 import ApiError, _body, _json

# name -> (key -> JSON type). Order = order of the form.
SECTIONS: dict[str, dict[str, type]] = {
    "playback": {"override_lms": bool, "pause_strategy": str, "stream_format": str, "icy_metadata": bool, "icy_mp3": bool,
                 "bridge_gain_db": int, "audio_meter": bool},
    "bluetooth": {"device_name": str, "pairing_seconds": int, "pairing_mode": str},
    "appearance": {"language": str, "theme": str},
    # MQTT: the connection and the remote-control switches (the classic page saves them as two forms); the password is write-only
    "mqtt": {"mqtt_enabled": bool, "mqtt_host": str, "mqtt_port": int, "mqtt_username": str, "mqtt_tls": bool, "mqtt_ca_pem": str,
             "mqtt_base_topic": str, "mqtt_discovery_prefix": str, "mqtt_telemetry_s": int,
             "mqtt_allow_pairing": bool, "mqtt_allow_audio": bool, "mqtt_allow_test": bool, "mqtt_allow_devices": bool,
             "mqtt_expose_pairing_code": bool},
    "access": {"local_hostname": str, "mdns_enabled": bool, "mdns_backend": str, "extra_hostnames": str,
               "tls_mode": str, "trusted_proxies": str, "https_only": bool},
    "logging": {"syslog_enabled": bool, "syslog_host": str, "syslog_port": int, "syslog_ca_pem": str},   # a CA certificate is public
}
MP3_ONLY_HIDDEN = ("stream_format", "icy_metadata")          # the appliance has one format: these switches are not on its page


def _meter(svc):
    m = svc.runtime.level.stats()
    if m is None:
        return None
    r = m["last_10_s"] or m["session"]
    if not r["seconds"]:
        return {"seconds": 0}
    return {"seconds": r["seconds"], "peak_dbfs": r["peak_dbfs"], "rms_dbfs": r["rms_dbfs"], "clipped_samples": r["clipped_samples"],
            "output_peak_dbfs": r["output_peak_dbfs"], "applied_gain_db": m["applied_gain_db"]}


def view(svc, name: str) -> dict:
    c = svc.store.all()
    keys = [k for k in SECTIONS[name] if not (name == "playback" and svc.mp3_only and k in MP3_ONLY_HIDDEN)]
    out: dict = {"section": name, "values": {k: c[k] for k in keys}}
    if name == "playback":
        from ..stream.encoders import mp3_encoder_path
        out.update(mp3_only=bool(svc.mp3_only), mp3_encoder=mp3_encoder_path() is not None, meter=_meter(svc))
    if name == "mqtt":
        out["mqtt_password_set"] = bool(svc.store.secret("mqtt_password"))            # never the password itself
    if name == "access":
        acc = svc.access
        info = acc.info() if acc else {}
        srv, ca = info.get("server"), info.get("ca")
        out["status"] = {"main_name": info.get("main_name", c["local_hostname"] + ".local"), "mdns_backend": info.get("mdns_backend", "off"),
                         "https_port": info.get("https_port") if info.get("tls_available") else None,
                         "cert_until": ((srv or {}).get("not_after") or "")[:10] or None, "ca_sha256": (ca or {}).get("sha256"),
                         "error": info.get("error") or None, "tls_mode": info.get("mode"), "can_renew": bool(acc and acc.mode == "local_ca")}
    if name == "logging":
        st = svc.syslog.state() if svc.syslog else None
        out["syslog"] = ({"sent": st["sent"], "queued": st["queued"], "dropped": st["dropped"], "last_error": st["last_error"] or None}
                         if st else None)
    return out


def _get(name):
    def handler(ui, req, token):
        return _json(view(ui.svc, name))
    return handler


def _post(name):
    def handler(ui, req, token):
        svc = ui.svc
        data = _body(req)
        allowed = SECTIONS[name]
        changes = {}
        for k, v in data.items():
            kind = allowed.get(k)
            if name == "mqtt" and k == "mqtt_password":
                changes[k] = v
                continue
            if kind is None or (name == "playback" and svc.mp3_only and k in MP3_ONLY_HIDDEN) or type(v) is not kind:  # noqa: E721
                raise ApiError(400, "bad_field", field=k if isinstance(k, str) else "")
            changes[k] = v
        pw = None
        if name == "mqtt" and "mqtt_password" in data:
            pw = data.get("mqtt_password")
            if type(pw) is not str:
                raise ApiError(400, "bad_field", field="mqtt_password")
            changes.pop("mqtt_password", None)
        if not changes and not pw:
            raise ApiError(400, "bad_field", field="")
        if name == "access" and changes.get("https_only") is True and not svc.store.get("https_only") and not req.secure:
            # lock-out protection (as the classic page): HTTPS-only can only be switched on from a working HTTPS session
            raise ApiError(409, "https_only_needs_https")
        if name == "playback" and changes.get("stream_format") == "mp3" and svc.store.get("stream_format") != "mp3":
            from ..stream.encoders import mp3_encoder_path
            if mp3_encoder_path() is None:
                raise ApiError(409, "encoder_missing")   # never select what cannot play
        try:
            validate(changes)
            if pw:                                                   # only once everything validated (classic: ``before``)
                svc.store.set_secret("mqtt_password", pw)
            svc.store.update(changes)
        except SettingError as e:
            raise ApiError(400, "bad_field", field=e.key if e.key in allowed else "", reason=e.code) from None
        if name == "access" and svc.access is not None and {"tls_mode", "trusted_proxies", "https_only"} & set(changes):
            svc.access.ensure_certificates()
            ui.ensure_https()
        resp = _json(view(svc, name))
        lang = changes.get("language")
        if name == "appearance" and lang in ("de", "en"):
            from .server import LANG_COOKIE
            resp.cookie(LANG_COOKIE, lang, req.secure, max_age=365 * 86400)
        return resp
    return handler


WEB_ROUTES = {}
for _n in SECTIONS:
    WEB_ROUTES[("GET", f"settings/{_n}")] = _get(_n)
    WEB_ROUTES[("POST", f"settings/{_n}")] = _post(_n)
