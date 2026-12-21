"""UNIT (real HTTPS server on localhost, FAKE LMS, FAKE SSDP scanner - no network discovery): /api/v1 endpoints of the "Playback
target" screen of the shared Flutter configuration (bridge/btbridge/webui/api_target.py) and the opt-in /app/ web build."""
import os

import pytest
from test_api_v1 import api  # noqa: F401  (fixture: real HTTPS, wizard finished, token helper)
from test_webui_access import TlsClient, ui  # noqa: F401

from btbridge.webui import flutter_web

WZ, ARB = "dev-4087ed2b", "aa:bb:cc:00:00:0a"
LIVE = [{"id": ARB, "kind": "group", "name": "Arbeitszimmer + Wohnzimmer", "members": [ARB, WZ], "connected": True},
        {"id": WZ, "kind": "player", "name": "Wohnzimmer", "model": "SqueezeESP32", "connected": True},
        {"id": ARB, "kind": "player", "name": "Arbeitszimmer", "model": "CastBridge", "connected": False}]
RX = {"id": "uuid:rx", "name": "RX-V575", "model": "Yamaha", "location": "http://192.168.0.10:8080/desc.xml"}
SIM = {"id": "uuid:sim", "name": "Küche", "model": "Sim", "location": "http://192.168.0.11:8080/desc.xml"}


@pytest.fixture
def t(api):                                                 # noqa: F811
    svc = api.svc
    lms = svc.lms_factory("http://10.0.0.5:9000")
    api.calls = []

    def targets():
        api.calls.append(1)
        if getattr(api, "offline", False):
            from btbridge.lms.client import LmsUnreachable
            raise LmsUnreachable("down")
        return [dict(x) for x in LIVE]
    lms.targets = targets
    svc.dlna_scanner = lambda: [dict(RX), dict(SIM)]
    svc.DLNA_SCAN_MIN_GAP_S = 0
    svc.store.update({"target_player": WZ, "target_label": "Wohnzimmer + Arbeitszimmer"})
    svc.targets_seen = None                                 # the wizard loaded another list; start as after a restart
    api.tok = api.token()
    api.get = lambda path, tok=None: api.call("GET", path, token=tok or api.tok)
    api.post = lambda path, body, tok=None: api.call("POST", path, body, token=tok or api.tok)
    return api


def test_overview_never_asks_a_server_and_labels_an_unconfirmed_name(t):
    st, body = t.get("playback/targets")
    assert st == 200 and t.calls == []
    assert body["active"] == "lyrion" and body["lyrion"]["saved"] == {"label": "Wohnzimmer + Arbeitszimmer"}
    assert body["lyrion"]["saved_state"] == "unconfirmed" and body["lyrion"]["host"] == "10.0.0.5" and body["lyrion"]["ready"]
    assert body["dlna"] == {"saved": None, "ready": False}
    assert WZ not in str(body)                                       # no ids on the overview


def test_lyrion_list_marks_nothing_for_a_stale_name_and_overview_follows(t):
    st, body = t.get("lyrion/targets")
    assert st == 200 and len(t.calls) == 1 and body["saved_state"] == "changed"
    assert [x["saved"] for x in body["targets"]] == [False, False, False]                # no guess, no wrong group
    assert t.get("playback/targets")[1]["lyrion"]["saved_state"] == "changed" and len(t.calls) == 1


def test_saving_a_target_switches_nothing_and_needs_a_listed_entry(t):
    t.svc.store.update({"playback_backend": "dlna", "dlna_renderer_id": "uuid:rx", "dlna_location": RX["location"],
                        "dlna_renderer_label": "RX-V575"})
    st, body = t.post("lyrion/target", {"kind": "group", "id": ARB})
    assert st == 200 and body["active"] == "dlna" and body["lyrion"]["saved"] == {"label": "Arbeitszimmer + Wohnzimmer"}
    assert t.svc.store.get("target_player") == ARB
    assert t.post("lyrion/target", {"kind": "group", "id": WZ}) == (404, {"error": "unknown_target"})   # WZ is no group today
    assert t.post("lyrion/target", {"kind": "room", "id": WZ}) == (400, {"error": "bad_field", "field": "kind"})
    assert t.post("lyrion/target", {"kind": "player"})[0] == 400
    assert t.get("lyrion/targets")[1]["targets"][0]["saved"] is True


def test_server_change_is_validated_and_switches_nothing(t):
    st, body = t.post("lyrion/server", {"host": "lms.home.arpa", "port": 9001})
    assert st == 200 and body["lyrion"]["host"] == "lms.home.arpa" and body["lyrion"]["port"] == 9001 and body["active"] == "lyrion"
    assert t.post("lyrion/server", {"host": "bad host!", "port": 9000}) == (400, {"error": "bad_field", "field": "host"})
    assert t.post("lyrion/server", {"host": "lms", "port": 70000}) == (400, {"error": "bad_field", "field": "port"})
    assert t.post("lyrion/server", {"host": "lms", "port": "9000"}) == (400, {"error": "bad_field", "field": "port"})
    assert t.post("lyrion/server", {"host": "", "port": 9000})[0] == 400
    assert t.svc.store.get("lms_host") == "lms.home.arpa"


def test_offline_server(t):
    t.offline = True
    assert t.get("lyrion/targets") == (503, {"error": "lms_unreachable"})
    assert t.post("lyrion/target", {"kind": "player", "id": WZ}) == (503, {"error": "lms_unreachable"})
    assert t.svc.store.get("target_player") == WZ                                        # unchanged
    assert t.get("playback/targets")[1]["lyrion"]["saved_state"] == "unconfirmed"


def test_dlna_search_select_and_explicit_activation(t):
    assert t.post("playback/activate", {"backend": "dlna"}) == (409, {"error": "not_ready"})
    st, body = t.post("dlna/search", {})
    assert st == 200 and [x["name"] for x in body["renderers"]] == ["RX-V575", "Küche"] and "location" not in str(body)
    assert t.svc.store.get("playback_backend") == "lyrion"                               # searching switches nothing
    st, body = t.post("dlna/renderer", {"id": "uuid:sim"})
    assert st == 200 and body["dlna"] == {"saved": {"label": "Küche"}, "ready": True} and body["active"] == "lyrion"
    assert t.post("dlna/renderer", {"id": "http://evil/desc.xml"}) == (404, {"error": "unknown_renderer"})
    st, body = t.post("playback/activate", {"backend": "dlna"})
    assert st == 200 and body["active"] == "dlna"
    st, body = t.post("playback/activate", {"backend": "lyrion"})
    assert st == 200 and body["active"] == "lyrion"
    assert t.post("playback/activate", {"backend": "spotify"}) == (400, {"error": "bad_field", "field": "backend"})


def test_wizard_list_without_the_saved_id_says_missing(t):
    t.svc.list_targets()                                                                 # e.g. the wizard or the web page loaded it
    t.svc.lms_factory("http://10.0.0.5:9000").targets = lambda: [{"id": "x", "kind": "player", "name": "Kitchen", "connected": True}]
    t.svc.list_targets()
    assert t.get("playback/targets")[1]["lyrion"]["saved_state"] == "missing"


def test_a_renderer_with_an_unacceptable_address_is_refused_not_a_crash(t):
    t.svc.dlna_scanner = lambda: [dict(RX, location="file:///etc/passwd")]
    assert t.post("dlna/search", {})[0] == 200
    assert t.post("dlna/renderer", {"id": "uuid:rx"}) == (409, {"error": "bad_renderer"})
    assert t.svc.store.get("dlna_renderer_id") == ""


def test_dlna_search_failures(t):
    from btbridge.dlna.netpolicy import DlnaError

    def broken():
        raise DlnaError("no route")
    t.svc.dlna_scanner = broken
    assert t.post("dlna/search", {}) == (503, {"error": "search_network"})


def test_lyrion_not_ready_and_no_server(t):
    t.svc.store.update({"lms_host": "", "target_player": ""})
    assert t.get("lyrion/targets") == (409, {"error": "no_server"})
    assert t.post("playback/activate", {"backend": "lyrion"}) == (409, {"error": "not_ready"})
    assert t.get("playback/targets")[1]["lyrion"]["saved_state"] == "none"


def test_scopes_https_origin_and_tokens(t):
    status_only = t.token(scopes=("status",))
    assert t.get("playback/targets", status_only)[0] == 200
    assert t.get("lyrion/targets", status_only) == (403, {"error": "scope", "required": "manage"})
    assert t.post("playback/activate", {"backend": "lyrion"}, status_only)[0] == 403
    assert t.call("GET", "playback/targets")[0] == 401
    assert t.call("GET", "playback/targets", token=t.tok, https=False)[0] == 403
    st, _ = t.call("POST", "playback/activate", {"backend": "dlna"}, token=t.tok, headers={"Origin": "https://evil.example"})
    assert st == 403
    owner = t.owner()                                                                    # a browser session alone is not enough
    assert owner.req("GET", "/api/v1/playback/targets").status == 401
    assert t.call("POST", "playback/activate", {"backend": "dlna"}, token=t.tok, headers={"Content-Type": "text/plain"})[0] in (400, 415)


def test_unknown_routes_keep_the_named_404(t):
    assert t.get("playback/nothing") == (404, {"error": "not_found"})


# ------------------------------------------------------------------ opt-in /app/ (web build)
def test_app_path_does_not_exist_without_the_opt_in(t, monkeypatch):
    monkeypatch.delenv(flutter_web.ENV, raising=False)
    c = TlsClient(t.tls_port, t.ca)
    assert c.req("GET", "/app/").status == 404


def test_app_path_serves_the_build_with_its_own_csp_and_no_escape(t, monkeypatch, tmp_path):
    build = tmp_path / "web"; build.mkdir()
    (build / "index.html").write_text("<html>flutter</html>")
    (build / "main.dart.js").write_text("console.log(1)")
    (tmp_path / "secret.txt").write_text("nope")
    os.symlink(tmp_path / "secret.txt", build / "link.txt")
    monkeypatch.setenv(flutter_web.ENV, str(build))
    c = TlsClient(t.tls_port, t.ca)
    r = c.req("GET", "/app/")
    assert r.status == 200 and "flutter" in r.body
    csp = r.headers.get("Content-Security-Policy")
    assert "'wasm-unsafe-eval'" in csp and "frame-ancestors 'none'" in csp and "https:" not in csp and "*" not in csp
    assert c.req("GET", "/app/main.dart.js").headers.get("Content-Type").startswith("text/javascript")
    for bad in ("/app/../secret.txt", "/app/link.txt", "/app/.hidden", "/app/%2e%2e/secret.txt", "/app/missing.js"):
        assert c.req("GET", bad).status == 404, bad
    assert c.req("GET", "/app").status == 302
    assert c.req("GET", "/login").headers.get("Content-Security-Policy") != csp                     # other pages keep theirs


# ------------------------------------------------------------------ web build: existing WebUI session, no app token
def _web(c, method, name, body=None, csrf=None, origin=True, ctype="application/json", extra=None):
    import json
    h = dict(extra or {})
    if body is not None:
        h["Content-Type"] = ctype
        if origin:
            h["Origin"] = f"https://{c.sni}:{c.port}"       # the TLS client sends Host: <sni>:<port>
    if csrf:
        h["X-CSRF-Token"] = csrf
    r = c.req(method, "/api/target/" + name, raw_body=None if body is None else json.dumps(body), headers=h)
    try:
        return r.status, json.loads(r.body)
    except ValueError:
        return r.status, r.body


def test_web_routes_use_the_existing_session_and_never_create_an_app_token(t):
    before = len(t.svc.auth.app_tokens.list())
    owner = t.owner()                                       # the normal WebUI login
    st, s = _web(owner, "GET", "session")
    assert st == 200 and set(s) == {"csrf"}
    assert _web(owner, "GET", "playback/targets")[1]["lyrion"]["saved_state"] == "unconfirmed"
    assert t.calls == []                                    # the overview asks no server
    st, view = _web(owner, "POST", "playback/activate", {"backend": "dlna"}, csrf=s["csrf"])
    assert st == 409 and view == {"error": "not_ready"}     # same rules as the app routes
    assert _web(owner, "POST", "dlna/search", {}, csrf=s["csrf"])[0] == 200
    st, view = _web(owner, "POST", "dlna/renderer", {"id": "uuid:rx"}, csrf=s["csrf"])
    assert st == 200 and view["active"] == "lyrion" and view["dlna"]["saved"] == {"label": "RX-V575"}
    st, rows = _web(owner, "GET", "lyrion/targets")
    assert st == 200 and rows["saved_state"] == "changed"     # the saved id is listed under another name
    # a reload asks for the session again: same cookie, same token, still nothing stored on the bridge
    assert _web(owner, "GET", "session") == (200, s)
    assert len(t.svc.auth.app_tokens.list()) == before


def test_web_routes_need_a_session_csrf_and_the_same_origin(t):
    anon = TlsClient(t.tls_port, t.ca)
    assert _web(anon, "GET", "session") == (401, {"error": "unauthenticated"})
    assert _web(anon, "GET", "playback/targets") == (401, {"error": "unauthenticated"})
    assert _web(anon, "POST", "playback/activate", {"backend": "dlna"}, csrf="x")[0] == 401
    owner = t.owner()
    csrf = _web(owner, "GET", "session")[1]["csrf"]
    t.svc.store.update({"dlna_renderer_id": "", "playback_backend": "lyrion"})
    assert _web(owner, "POST", "dlna/search", {}) == (403, {"error": "csrf"})                    # no token
    assert _web(owner, "POST", "dlna/search", {}, csrf="wrong") == (403, {"error": "csrf"})
    r = owner.req("POST", "/api/target/dlna/search", raw_body="{}", headers={
        "Content-Type": "application/json", "X-CSRF-Token": csrf, "Origin": "https://evil.example"})
    assert r.status == 403 and "origin" in r.body
    assert _web(owner, "POST", "dlna/search", {}, csrf=csrf, ctype="text/plain")[0] == 415
    assert _web(owner, "GET", "dlna/search")[0] == 405
    assert _web(owner, "GET", "tokens")[0] == 404                                                  # only the target functions
    assert _web(owner, "POST", "playback/activate", {"backend": "x"}, csrf=csrf) == (400, {"error": "bad_field", "field": "backend"})
    # an app token is no substitute for the session here, and the session still opens nothing under /api/v1
    r = anon.req("GET", "/api/target/playback/targets", headers={"X-Bridge-Token": t.tok})
    assert r.status == 401
    assert owner.req("GET", "/api/v1/playback/targets").status == 401
    # logging out on the WebUI ends the web build's access at once
    assert owner.post("/logout", {"csrf": csrf}, csrf=False, headers={"Origin": f"https://{owner.sni}:{t.tls_port}"}).status == 303
    assert _web(owner, "GET", "playback/targets")[0] == 401


def test_login_returns_only_to_the_web_build(t):
    c = TlsClient(t.tls_port, t.ca)
    page = c.req("GET", "/login?next=/app/").body
    assert 'name="next" value="/app/"' in page
    assert 'name="next"' not in c.req("GET", "/login?next=https://evil.example/").body
    from test_webui import PW
    r = c.post("/login", {"password": PW, "next": "/app/"}, csrf=False)
    assert r.status == 303 and r.getheader("Location") == "/app/"
    assert c.req("GET", "/login?next=/app/").getheader("Location") == "/app/"                     # already signed in
    other = TlsClient(t.tls_port, t.ca)
    r = other.post("/login", {"password": PW, "next": "//evil.example/"}, csrf=False)
    assert r.status == 303 and r.getheader("Location") == "/"
    r = other.post("/login", {"password": "wrong", "next": "/app/"}, csrf=False)
    assert r.getheader("Location") in ("/login?next=/app/",)


def test_settings_lead_to_the_web_build_only_when_one_is_installed(t, monkeypatch, tmp_path):
    owner = t.owner()
    monkeypatch.setenv(flutter_web.ENV, str(tmp_path / "missing"))                 # the image's path without a staged build
    page = owner.req("GET", "/settings").body
    assert 'href="/settings/target"' in page and 'href="/app/"' not in page
    assert owner.req("GET", "/app/").status == 404
    (tmp_path / "empty").mkdir()
    monkeypatch.setenv(flutter_web.ENV, str(tmp_path / "empty"))                   # a directory without a build is not enough
    assert 'href="/app/"' not in owner.req("GET", "/settings").body
    build = tmp_path / "web"; build.mkdir(); (build / "index.html").write_text("<html>flutter</html>")
    monkeypatch.setenv(flutter_web.ENV, str(build))
    page = owner.req("GET", "/settings").body
    assert page.count('href="/app/"') == 1 and 'href="/settings/target"' not in page
    for kept in ("/settings/target", "/settings/lyrion", "/settings/dlna", "/settings/network"):      # the rest of the web stays
        assert owner.req("GET", kept).status == 200, kept
    anon = TlsClient(t.tls_port, t.ca)
    assert anon.req("GET", "/app/").status == 200                                   # public files; data only with a session
    assert anon.req("GET", "/setup").status in (200, 303)


def test_web_build_start_screen_follows_the_theme_setting(t, monkeypatch, tmp_path):
    (tmp_path / "index.html").write_text('<!DOCTYPE html>\n<html lang="de">\n<body></body></html>')
    monkeypatch.setenv(flutter_web.ENV, str(tmp_path))
    anon = TlsClient(t.tls_port, t.ca)
    for theme, tag in (("auto", '<html lang="de">'), ("dark", '<html lang="de" data-theme="dark">'),
                       ("light", '<html lang="de" data-theme="light">')):
        t.svc.store.update({"theme": theme})
        r = anon.req("GET", "/app/")
        assert r.status == 200 and tag in r.body and r.headers.get("Content-Security-Policy") == flutter_web.CSP, theme


def test_image_unit_points_at_the_installed_web_build():
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[2]
    unit = (root / "packaging/systemd/hifi-bridge.service").read_text()
    assert "Environment=BTBRIDGE_FLUTTER_WEB=/usr/lib/hifi-bridge/flutter-web" in unit.splitlines()
    mk = (root / "os/br2-external/package/hifi-bridge/hifi-bridge.mk").read_text()
    assert "$(TARGET_DIR)/usr/lib/hifi-bridge/flutter-web/" in mk


# ------------------------------------------------------------------ status page functions (shared Flutter status page)
def test_status_additions_pairing_seconds_and_saved_name_rule(t):
    st, body = t.get("status")
    assert st == 200 and body["pairing_seconds"] == t.svc.store.get("pairing_seconds")
    assert body["appearance"] == {"language": t.svc.store.get("language"), "theme": t.svc.store.get("theme")}
    assert body["saved_name_unconfirmed"] is False          # no list loaded yet: not a known mismatch, like the classic page
    t.get("lyrion/targets")                                  # the loaded list shows the saved name is gone
    assert t.get("status")[1]["saved_name_unconfirmed"] is True


def test_diagnostics_test_is_not_an_app_token_route_for_any_scope(t):
    """Regression (review M1): the test tone must not extend the rights of app/widget tokens. No scope combination reaches it."""
    import itertools
    from btbridge.webui import api_v1
    calls = []
    t.svc.diagnostic_test = lambda: calls.append(1) or "started"          # FAKE: no audio runtime in this test
    assert ("POST", "diagnostics/test") not in api_v1.ROUTES
    combos = [c for n in (1, 2, 3) for c in itertools.combinations(("status", "control", "manage"), n)]
    assert len(combos) == 7
    for combo in combos:
        tok = t.token(combo)
        assert t.post("diagnostics/test", {}, tok=tok)[0] in (404, 405), combo       # the route does not exist for tokens
        assert t.call("GET", "diagnostics/test", None, tok)[0] in (404, 405), combo
    assert t.call("POST", "diagnostics/test", {})[0] in (404, 405)                    # no token at all
    assert calls == []                                                                 # the service was never reached
    # a token cannot stand in for the web session on the session route either
    anon = TlsClient(t.tls_port, t.ca)
    assert _web(anon, "POST", "diagnostics/test", {}, extra={"X-Bridge-Token": t.token(("status", "control", "manage"))})[0] == 401
    assert calls == []


def test_web_status_page_functions_need_session_csrf_origin(t):
    t.svc.diagnostic_test = lambda: "started"
    anon = TlsClient(t.tls_port, t.ca)
    for method, name in (("GET", "status"), ("GET", "system"), ("GET", "pairing/request")):
        assert _web(anon, method, name) == (401, {"error": "unauthenticated"})
    owner = t.owner()
    csrf = _web(owner, "GET", "session")[1]["csrf"]
    assert _web(owner, "GET", "status")[1]["version"]
    assert "cpu_percent" in _web(owner, "GET", "system")[1]
    assert _web(owner, "GET", "pairing/request") == (200, {"request": None})
    for name, body in (("audio", {"allowed": False}), ("pairing", {"open": False}), ("diagnostics/test", {})):
        assert _web(owner, "POST", name, body) == (403, {"error": "csrf"})
    st, view = _web(owner, "POST", "audio", {"allowed": False}, csrf=csrf)
    assert st == 200 and view["audio_allowed"] is False
    assert _web(owner, "POST", "audio", {"allowed": "no"}, csrf=csrf)[0] == 400
    assert _web(owner, "POST", "diagnostics/test", {}, csrf=csrf) == (200, {"ok": True})
    t.svc.diagnostic_test = lambda: "refused:target_busy"
    assert _web(owner, "POST", "diagnostics/test", {}, csrf=csrf) == (409, {"error": "refused", "reason": "target_busy"})
    assert _web(anon, "POST", "diagnostics/test", {}, csrf=csrf) == (401, {"error": "unauthenticated"})
    assert _web(owner, "POST", "diagnostics/test", {}, csrf="wrong")[1] == {"error": "csrf"}
    r = owner.req("POST", "/api/target/diagnostics/test", raw_body="{}", headers={
        "Content-Type": "application/json", "X-CSRF-Token": csrf, "Origin": "https://evil.example"})
    assert r.status == 403 and "origin" in r.body                                      # foreign origin refused
    r = owner.req("POST", "/api/target/diagnostics/test", raw_body="{}", headers={"X-CSRF-Token": csrf,
                  "Origin": f"https://{owner.sni}:{owner.port}"})
    assert r.status == 415                                                             # JSON body required
    assert _web(owner, "GET", "diagnostics/test")[0] == 405
    t.svc.diagnostic_test = lambda: "started"
    assert _web(owner, "POST", "pairing/confirm", {"id": "gone", "allow": True}, csrf=csrf) == (409, {"error": "request_gone"})
    r = owner.req("POST", "/api/target/audio", raw_body='{"allowed": true}', headers={
        "Content-Type": "application/json", "X-CSRF-Token": csrf, "Origin": "https://evil.example"})
    assert r.status == 403 and "origin" in r.body
    assert _web(owner, "GET", "devices")[1]["available"] in (True, False)
    assert _web(owner, "POST", "devices/remove", {"address": "AA:BB:CC:DD:EE:FF"}, csrf=csrf) == (404, {"error": "unknown_device"})
    assert _web(owner, "GET", "info")[0] == 404            # still not everything of /api/v1
    assert _web(owner, "POST", "tokens", {}, csrf=csrf)[0] == 404


def test_web_settings_pages_playback_bluetooth_appearance(t):
    """Same validation/store as the classic forms; web session only (an app token gets no settings); refused field changes nothing."""
    anon = TlsClient(t.tls_port, t.ca)
    assert _web(anon, "GET", "settings/playback") == (401, {"error": "unauthenticated"})
    owner = t.owner()
    csrf = _web(owner, "GET", "session")[1]["csrf"]
    st, v = _web(owner, "GET", "settings/bluetooth")
    assert st == 200 and set(v["values"]) == {"device_name", "pairing_seconds", "pairing_mode"}
    assert _web(owner, "POST", "settings/bluetooth", {"device_name": "X"}) == (403, {"error": "csrf"})
    st, v = _web(owner, "POST", "settings/bluetooth", {"device_name": "Küche", "pairing_seconds": 120, "pairing_mode": "confirm"}, csrf=csrf)
    assert st == 200 and v["values"] == {"device_name": "Küche", "pairing_seconds": 120, "pairing_mode": "confirm"}
    assert t.svc.store.get("device_name") == "Küche"
    # refused: nothing at all is saved (all-or-nothing), the field and reason are named
    st, e = _web(owner, "POST", "settings/bluetooth", {"device_name": "Neu", "pairing_seconds": 5}, csrf=csrf)
    assert st == 400 and e["error"] == "bad_field" and e["field"] == "pairing_seconds" and e["reason"]
    assert t.svc.store.get("device_name") == "Küche"
    for bad in ({"pairing_seconds": "120"}, {"pairing_seconds": True}, {"nope": 1}, {}, {"pairing_mode": "other"}):
        assert _web(owner, "POST", "settings/bluetooth", bad, csrf=csrf)[0] == 400
    # playback
    st, v = _web(owner, "GET", "settings/playback")
    assert st == 200 and "bridge_gain_db" in v["values"] and "mp3_encoder" in v and v["meter"] is None
    st, v = _web(owner, "POST", "settings/playback", {"bridge_gain_db": 3, "audio_meter": True, "pause_strategy": "keepalive_silence"}, csrf=csrf)
    assert st == 200 and v["values"]["bridge_gain_db"] == 3 and t.svc.store.get("audio_meter") is True
    assert _web(owner, "POST", "settings/playback", {"bridge_gain_db": 99}, csrf=csrf)[1]["field"] == "bridge_gain_db"
    from btbridge.stream import encoders
    real = encoders.mp3_encoder_path
    encoders.mp3_encoder_path = lambda: None
    try:
        before = t.svc.store.get("stream_format")
        if not t.svc.mp3_only:
            assert _web(owner, "POST", "settings/playback", {"stream_format": "mp3"}, csrf=csrf) == (409, {"error": "encoder_missing"})
            assert t.svc.store.get("stream_format") == before
    finally:
        encoders.mp3_encoder_path = real
    # appearance
    st, v = _web(owner, "POST", "settings/appearance", {"language": "en", "theme": "dark"}, csrf=csrf)
    assert st == 200 and v["values"] == {"language": "en", "theme": "dark"}
    assert _web(owner, "POST", "settings/appearance", {"theme": "pink"}, csrf=csrf)[1]["field"] == "theme"
    # logging (remote syslog): the same validation; the state comes from the service
    st, v = _web(owner, "GET", "settings/logging")
    assert st == 200 and set(v["values"]) == {"syslog_enabled", "syslog_host", "syslog_port", "syslog_ca_pem"} and "syslog" in v
    st, v = _web(owner, "POST", "settings/logging", {"syslog_host": "log.example", "syslog_port": 6514, "syslog_enabled": False}, csrf=csrf)
    assert st == 200 and t.svc.store.get("syslog_host") == "log.example"
    assert _web(owner, "POST", "settings/logging", {"syslog_port": 70000}, csrf=csrf)[1]["field"] == "syslog_port"
    assert _web(owner, "POST", "settings/logging", {"syslog_ca_pem": "not a pem"}, csrf=csrf)[1]["field"] == "syslog_ca_pem"
    # no other section, and never through an app token
    assert _web(owner, "GET", "settings/security")[0] == 404 and _web(owner, "GET", "settings/backup")[0] == 404
    assert t.get("settings/playback")[0] == 404 and t.post("settings/bluetooth", {"device_name": "x"})[0] == 404


def test_web_diagnostics_and_system_details_web_session_only(t):
    """Logs, faults, the Lyrion check, the diagnostics file and the trends: the classic pages' data, session only, no app token."""
    anon = TlsClient(t.tls_port, t.ca)
    for name in ("diagnostics/details", "diagnostics/bundle", "system/details"):
        assert _web(anon, "GET", name) == (401, {"error": "unauthenticated"})
    owner = t.owner()
    csrf = _web(owner, "GET", "session")[1]["csrf"]
    t.svc.logs("a line of the log")
    st, d = _web(owner, "GET", "diagnostics/details")
    assert st == 200 and any(x["text"].endswith("a line of the log") or "a line of the log" in x["text"] for x in d["logs"])
    assert len(d["logs"]) <= 80 and len(d["faults"]) <= 20 and isinstance(d["faults"], list)
    st, b = _web(owner, "GET", "diagnostics/bundle")
    assert st == 200 and isinstance(b, dict) and b            # the same bundle as /api/diagnostics (redacted there)
    st, s = _web(owner, "GET", "system/details")
    assert st == 200 and set(s["trend"]) == {"cpu", "temperature", "memory"} and isinstance(s["network"], list)
    assert s["mqtt"]["enabled"] in (True, False)
    # the check asks the SAVED server only; a client cannot name one
    assert _web(owner, "POST", "diagnostics/check", {}) == (403, {"error": "csrf"})
    t.svc.store.update({"lms_host": ""})
    assert _web(owner, "POST", "diagnostics/check", {}, csrf=csrf) == (409, {"error": "not_configured"})
    t.svc.store.update({"lms_host": "10.0.0.5"})
    asked = []
    t.svc.check_server = lambda h, p: asked.append((h, p)) or {"reachable": True, "version": "9.0"}
    assert _web(owner, "POST", "diagnostics/check", {"host": "evil.example", "port": 1}, csrf=csrf) == (
        200, {"reachable": True, "version": "9.0", "server": "10.0.0.5:9000"})
    assert asked == [("10.0.0.5", 9000)]
    t.svc.check_server = lambda h, p: {"reachable": False, "error": "secret detail"}
    st, r = _web(owner, "POST", "diagnostics/check", {}, csrf=csrf)
    assert r == {"reachable": False, "version": None, "server": "10.0.0.5:9000"}           # the error text is not passed on
    for name in ("diagnostics/details", "diagnostics/bundle", "system/details"):
        assert t.get(name)[0] == 404
    assert t.post("diagnostics/check", {})[0] == 404


def test_web_mqtt_settings_password_is_write_only(t):
    owner = t.owner()
    csrf = _web(owner, "GET", "session")[1]["csrf"]
    st, v = _web(owner, "GET", "settings/mqtt")
    assert st == 200 and v["mqtt_password_set"] is False and "mqtt_password" not in v["values"] and len(v["values"]) == 14
    st, v = _web(owner, "POST", "settings/mqtt", {"mqtt_host": "broker.example", "mqtt_port": 8883, "mqtt_tls": True, "mqtt_password": "s3cret-pw!"}, csrf=csrf)
    assert st == 200 and v["mqtt_password_set"] is True and "s3cret-pw!" not in str(v)
    assert t.svc.store.secret("mqtt_password") == "s3cret-pw!" and t.svc.store.get("mqtt_host") == "broker.example"
    # an empty password keeps the stored one (classic behaviour); a refused form stores no new password either
    assert _web(owner, "POST", "settings/mqtt", {"mqtt_username": "u", "mqtt_password": ""}, csrf=csrf)[0] == 200
    assert t.svc.store.secret("mqtt_password") == "s3cret-pw!"
    st, e = _web(owner, "POST", "settings/mqtt", {"mqtt_port": 0, "mqtt_password": "other-pw-123"}, csrf=csrf)
    assert st == 400 and e["field"] == "mqtt_port" and t.svc.store.secret("mqtt_password") == "s3cret-pw!"
    assert _web(owner, "POST", "settings/mqtt", {"mqtt_password": 5}, csrf=csrf)[1]["field"] == "mqtt_password"
    assert _web(owner, "POST", "settings/mqtt", {"mqtt_password": ""}, csrf=csrf)[0] == 400        # nothing to save
    st, v = _web(owner, "POST", "settings/mqtt", {"mqtt_allow_pairing": True, "mqtt_allow_devices": True}, csrf=csrf)
    assert st == 200 and v["values"]["mqtt_allow_pairing"] is True
    assert "s3cret-pw!" not in str(_web(owner, "GET", "diagnostics/details")) and "s3cret-pw!" not in str(_web(owner, "GET", "status"))
    assert t.get("settings/mqtt")[0] == 404


def test_web_access_settings_lockout_protection_and_certificates(t):
    from test_webui import PW
    from test_webui_access import Client
    owner = t.owner()
    csrf = _web(owner, "GET", "session")[1]["csrf"]
    st, v = _web(owner, "GET", "settings/access")
    assert st == 200 and set(v["values"]) == {"local_hostname", "mdns_enabled", "mdns_backend", "extra_hostnames", "tls_mode",
                                              "trusted_proxies", "https_only"} and "main_name" in v["status"]
    assert "PRIVATE" not in str(v)
    st, v = _web(owner, "POST", "settings/access", {"mdns_backend": "builtin", "mdns_enabled": False}, csrf=csrf)
    assert st == 200 and t.svc.store.get("mdns_backend") == "builtin"
    assert _web(owner, "POST", "settings/access", {"local_hostname": "not valid!"}, csrf=csrf)[1]["field"] == "local_hostname"
    assert _web(owner, "POST", "settings/access", {"tls_mode": "bogus"}, csrf=csrf)[1]["field"] == "tls_mode"
    # HTTPS-only can only be switched on from an HTTPS session: a plain HTTP session of the owner is refused, nothing changes
    plain = Client(t.port)
    assert plain.post("/login", {"password": PW}, csrf=False).status == 303
    r = plain.req("GET", "/api/target/session")
    pcsrf = __import__("json").loads(r.body)["csrf"]
    r = plain.req("POST", "/api/target/settings/access", raw_body='{"https_only": true}', headers={
        "Content-Type": "application/json", "X-CSRF-Token": pcsrf, "Origin": f"http://127.0.0.1:{t.port}"})
    assert r.status == 409 and "https_only_needs_https" in r.body, (r.status, r.body)
    assert t.svc.store.get("https_only") is False
    assert _web(owner, "POST", "settings/access", {"https_only": True}, csrf=csrf)[0] == 200       # from HTTPS it is allowed
    assert t.svc.store.get("https_only") is True
    # certificates: errors name a known reason and never echo the key
    st, e = _web(owner, "POST", "settings/access/custom", {"cert": "nope", "key": "PRIVATE-KEY-TEXT"}, csrf=csrf)
    assert st == 400 and e["error"] == "cert_error" and "PRIVATE" not in str(e)
    assert _web(owner, "POST", "settings/access/custom", {"cert": "x"}, csrf=csrf)[0] == 400
    assert _web(owner, "POST", "settings/access/custom", {"cert": "x", "key": "y"}) == (403, {"error": "csrf"})
    assert _web(owner, "POST", "settings/access/renew", {}, csrf=csrf)[0] == 200
    assert t.post("settings/access/renew", {})[0] == 404


def test_web_security_password_token_and_app_access(t):
    from test_webui import PW
    owner = t.owner()
    csrf = _web(owner, "GET", "session")[1]["csrf"]
    tok = t.token(label="Pixel A")
    t.token(label="Pixel B")
    st, v = _web(owner, "GET", "security/apps")
    assert st == 200 and sorted(a["label"] for a in v["apps"]) == ["Pixel", "Pixel A", "Pixel B"] and tok not in str(v) and "hash" not in str(v)
    ident = next(a["id"] for a in v["apps"] if a["label"] == "Pixel A")
    assert _web(owner, "POST", "security/apps/revoke", {"id": ident}) == (403, {"error": "csrf"})
    st, v = _web(owner, "POST", "security/apps/revoke", {"id": ident}, csrf=csrf)
    assert st == 200 and sorted(a["label"] for a in v["apps"]) == ["Pixel", "Pixel B"]
    assert t.get("status", tok)[0] == 401                                            # the revoked app is out
    assert _web(owner, "POST", "security/apps/revoke", {"id": ident}, csrf=csrf) == (404, {"error": "app_not_found"})
    assert _web(owner, "POST", "security/apps/revoke", {"id": "*"}, csrf=csrf)[1] == {"apps": []}
    # stream token: rotated, the new value is not in the answer
    before = t.svc.store.secret("stream_token")
    st, v = _web(owner, "POST", "security/token", {}, csrf=csrf)
    assert st == 200 and v == {"ok": True} and t.svc.store.secret("stream_token") != before
    assert _web(owner, "POST", "security/token", {}) == (403, {"error": "csrf"})
    # password: the old one is needed again, mismatch / weak / wrong are refused and change nothing
    new = "a-much-better-pass-42"
    for body, code in (({"old": PW, "new": new, "confirm": "different-one-123"}, "password_mismatch"),
                       ({"old": "wrong-old-pw", "new": new, "confirm": new}, "bad_password"),
                       ({"old": PW, "new": "short", "confirm": "short"}, "weak_password")):
        st, e = _web(owner, "POST", "security/password", body, csrf=csrf)
        assert st == 400 and e["error"] == code, (body, e)
    assert _web(owner, "POST", "security/password", {"old": PW, "new": new}, csrf=csrf)[0] == 400
    from btbridge.webui.auth import verify_password
    assert verify_password(PW, t.svc.store.secret("admin_password_hash"))
    t.token(label="Pixel C")
    st, v = _web(owner, "POST", "security/password", {"old": PW, "new": new, "confirm": new}, csrf=csrf)
    assert st == 200 and v["ok"] and v["new_csrf"] and v["new_csrf"] != csrf
    assert verify_password(new, t.svc.store.secret("admin_password_hash")) and t.svc.auth.app_tokens.list() == []   # every app ended
    assert _web(owner, "GET", "security/apps")[0] == 200                              # this browser keeps a (new) session ...
    assert _web(owner, "POST", "security/token", {}, csrf=csrf) == (403, {"error": "csrf"})   # ... with the new token only
    assert _web(owner, "POST", "security/token", {}, csrf=v["new_csrf"])[0] == 200
    assert t.get("security/apps")[0] == 404 and t.post("security/password", {})[0] == 404


def test_round3_routes_are_web_session_only(t):
    """Rights of the Android app tokens do not change: none of the round-3 functions (MQTT/access/security, network, update, backup) exists
    in /api/v1, whatever the scope of the token (404/405). That /api/target/ takes no token instead of the session is pinned by
    test_web_routes_need_a_session_csrf_and_the_same_origin."""
    from btbridge.webui import api_admin, api_network, api_settings, api_target, api_update, api_v1
    names = {n for mod in (api_admin, api_network, api_update) for (_m, n) in mod.WEB_ROUTES}
    assert {"security/password", "network/wifi", "update/install", "backup/export", "settings/access/custom"} <= names
    manage = t.token(scopes=("status", "control", "manage"))
    for name in sorted(names | {"settings/mqtt", "settings/access"}):
        assert all(n != name for (_m, n) in api_v1.ROUTES), name
        for call in (t.get, lambda n, tok=None: t.post(n, {}, tok=tok)):
            assert call(name, tok=manage)[0] in (404, 405), name
    assert api_target.WEB_ROUTES.keys() >= {("POST", "network/wifi"), ("POST", "security/password"), ("POST", "backup/export")}
    assert api_settings.SECTIONS.keys() >= {"mqtt", "access"} and "security" not in api_settings.SECTIONS
