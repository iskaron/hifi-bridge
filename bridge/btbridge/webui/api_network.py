"""The "Network" settings pages for the shared Flutter UI of the web build (``/app/``): status, Wi-Fi (scan, join, hidden network, forget),
IP addresses of Ethernet/Wi-Fi, the setup hotspot and the confirm/undo of a pending change.

WebUI session only (``/api/target/``: session, same-origin and CSRF), NOT in ``api_v1.ROUTES``. The same code path as the classic forms
(views_network.py): every change goes through ``NetworkService.save`` (a trial in the root agent, rolled back unless confirmed within three
minutes), so the protection against locking oneself out stays where it was - on the server. Passwords (Wi-Fi, hotspot) only travel TO the
bridge; the answers say whether one is stored (``psk_set``), never what it is. An empty password keeps the stored one, as in the classic form.
"""
from __future__ import annotations

import copy

from ..net import netconfig
from ..net.netclient import AgentUnavailable, NotManaged
from .api_v1 import ApiError, _body, _field, _json

JOINABLE = ("wpa2", "wpa2/wpa3", "wpa3")


def _net(ui):
    return getattr(ui.svc, "network", None)


def _status(net) -> dict:
    if net is None:
        return {"managed": False, "state": "unmanaged", "interfaces": []}
    return net.status()


def _cfg(net) -> dict:
    try:
        return net.config() if net else netconfig.defaults()
    except netconfig.NetConfigError:
        return netconfig.defaults()


def _ip(block) -> dict:
    return {"ipv4": dict(block.get("ipv4") or {}), "ipv6": dict(block.get("ipv6") or {})}


def view(ui) -> dict:
    net = _net(ui)
    st, cfg = _status(net), _cfg(net)
    wifi, hs, tr, scan = st.get("wifi") or {}, st.get("hotspot") or {}, st.get("trial") or {}, st.get("scan") or {}
    cw, ch = cfg.get("wifi"), cfg.get("hotspot")
    return {
        "managed": bool(st.get("managed")), "state": st.get("state"), "hostname": st.get("hostname"),
        "time_synchronized": st.get("time_synchronized"), "firewall": st.get("firewall"), "config_error": bool(st.get("config_error")),
        "fallback_in_s": st.get("fallback_in_s"),
        "wifi": {"ssid": wifi.get("ssid"), "signal_dbm": wifi.get("signal_dbm"), "failure": wifi.get("failure")} if wifi else None,
        "hotspot": ({"active": bool(hs.get("active")), "ssid": hs.get("ssid"), "address": hs.get("address"), "stations": hs.get("stations", 0),
                     "next_probe_in_s": hs.get("next_probe_in_s")} if hs else None),
        "addresses": [{"name": i["name"], "addresses": list(i["addresses"])} for i in st.get("interfaces") or [] if i.get("addresses")],
        "trial": ({"state": tr.get("state"), "confirm_in_s": tr.get("confirm_in_s"), "reason": tr.get("reason"),
                   "addresses": list((tr.get("detail") or {}).get("addresses") or [])} if tr else None),
        "scan": {"pending": bool(scan.get("pending")), "age_s": scan.get("age_s"), "supported": scan.get("supported"),
                 "results": [{"ssid": n["ssid"], "security": n.get("security"), "signal_dbm": n.get("signal_dbm"),
                              "joinable": n.get("security") in JOINABLE} for n in scan.get("results") or []]},
        "config": {"country": cfg.get("country"),
                   "wifi": ({"ssid": cw["ssid"], "hidden": bool(cw.get("hidden")), "psk_set": bool(cw.get("psk")), **_ip(cw)} if cw else None),
                   "ethernet": _ip(cfg["ethernet"]),
                   "hotspot": {"ssid": ch["ssid"], "psk_set": bool(ch.get("psk"))} if ch else None},
    }


def _save(ui, new: dict):
    net = _net(ui)
    if net is None:
        raise ApiError(409, "unmanaged")
    try:
        r = net.save(new)
    except netconfig.NetConfigError as e:
        raise ApiError(400, "invalid", problems=list(e.problems)[:3]) from None
    except NotManaged:
        raise ApiError(409, "unmanaged") from None
    except AgentUnavailable as e:                              # handed over without an answer / never reached it
        raise ApiError(503, "busy" if e.sent else "agent_unreachable") from None
    if r["result"] == "error":
        raise ApiError(400, "invalid", problems=list(r.get("problems") or ["document:" + r.get("error", "invalid")])[:3])
    return _json({"result": r["result"]})                       # confirmed | pending | unchanged


def status(ui, req, token):
    return _json(view(ui))


def scan(ui, req, token):
    _body(req)
    net = _net(ui)
    if not (net and net.scan()):
        raise ApiError(503, "scan_failed")
    return _json({"ok": True})


def wifi(ui, req, token):
    data = _body(req)
    net = _net(ui)
    cfg = copy.deepcopy(_cfg(net))
    ssid = _field(data, "ssid", str).strip()
    psk = data.get("password", "")
    if type(psk) is not str or type(data.get("hidden", False)) is not bool:
        raise ApiError(400, "bad_field", field="password" if type(psk) is not str else "hidden")
    old = cfg.get("wifi")
    same = bool(old and old["ssid"] == ssid)
    if not psk and same:
        psk = old["psk"]                                       # re-join / toggle "hidden" without retyping
    new = {"ssid": ssid, "psk": psk, "hidden": bool(data.get("hidden", False))}
    if same:
        new.update(ipv4=old["ipv4"], ipv6=old["ipv6"])
    cfg["wifi"] = new
    country = data.get("country")
    if country:
        if type(country) is not str:
            raise ApiError(400, "bad_field", field="country")
        cfg["country"] = country
    return _save(ui, cfg)


def forget(ui, req, token):
    _body(req)
    cfg = copy.deepcopy(_cfg(_net(ui)))
    cfg["wifi"] = None
    return _save(ui, cfg)


def _ip_block(data: dict, version: str) -> dict:
    b = data.get(version)
    if type(b) is not dict:
        raise ApiError(400, "bad_field", field=version)
    method = b.get("method")
    if type(method) is not str:
        raise ApiError(400, "bad_field", field=version + ".method")
    if method != "static":
        return {"method": method}
    out = {"method": method}
    for k in ("address", "gateway", "dns"):
        v = b.get(k, "")
        if type(v) is not str:
            raise ApiError(400, "bad_field", field=f"{version}.{k}")
        out[k] = v
    return out


def ip(ui, req, token):
    data = _body(req)
    cfg = copy.deepcopy(_cfg(_net(ui)))
    iface = _field(data, "iface", str)
    block = {"ipv4": _ip_block(data, "ipv4"), "ipv6": _ip_block(data, "ipv6")}
    if iface == "ethernet":
        cfg["ethernet"] = block
    elif iface == "wifi" and cfg.get("wifi"):
        cfg["wifi"].update(block)
    else:
        raise ApiError(400, "bad_field", field="iface")
    return _save(ui, cfg)


def hotspot(ui, req, token):
    data = _body(req)
    cfg = copy.deepcopy(_cfg(_net(ui)))
    country, ssid, psk = data.get("country") or None, data.get("ssid", ""), data.get("password", "")
    if (country is not None and type(country) is not str) or type(ssid) is not str or type(psk) is not str:
        raise ApiError(400, "bad_field", field="hotspot")
    cfg["country"] = country
    ssid = ssid.strip()
    old = cfg.get("hotspot")
    if ssid or psk:
        if not psk and old:
            psk = old["psk"]                                   # rename only: keep the owner-known password
        cfg["hotspot"] = {"ssid": ssid, "psk": psk}
    return _save(ui, cfg)


def hotspot_remove(ui, req, token):
    _body(req)
    cfg = copy.deepcopy(_cfg(_net(ui)))
    cfg["hotspot"] = None
    return _save(ui, cfg)


def _answer(ok, done: str):
    """True done, False nothing waiting, None = the agent did not answer (the next status reconciles)."""
    return _json({"result": done if ok else ("busy" if ok is None else "too_late")})


def confirm(ui, req, token):
    _body(req)
    net = _net(ui)
    return _answer(net.confirm() if net else False, "kept")


def revert(ui, req, token):
    _body(req)
    net = _net(ui)
    return _answer(net.revert() if net else False, "undone")


WEB_ROUTES = {
    ("GET", "network/status"): status, ("POST", "network/scan"): scan, ("POST", "network/wifi"): wifi, ("POST", "network/forget"): forget,
    ("POST", "network/ip"): ip, ("POST", "network/hotspot"): hotspot, ("POST", "network/hotspot/remove"): hotspot_remove,
    ("POST", "network/confirm"): confirm, ("POST", "network/revert"): revert,
}
