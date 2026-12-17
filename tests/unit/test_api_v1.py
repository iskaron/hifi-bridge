"""UNIT (real HTTP server on localhost, SIMULATED phone, FAKE LMS): the companion app API /api/v1 and app access tokens."""
import json
import os
import stat

import pytest
from test_webui import PW, Client
from test_webui_access import TlsClient, ui  # noqa: F401  (fixture: real HTTPS, wizard finished)

from btbridge import recovery
from btbridge.webui.apptokens import MAX_TOKENS, AppTokens, TokenLimit



@pytest.fixture
def api(ui):                                                 # noqa: F811
    tls, plain = TlsClient(ui.tls_port, ui.ca), Client(ui.port)          # the app has no cookies

    def call(method, path, body=None, token=None, headers=None, https=True):
        h = {"X-Bridge-Token": token} if token else {}
        raw = None
        if body is not None:
            h["Content-Type"], raw = "application/json", json.dumps(body)
        h.update(headers or {})
        client = tls if https else plain
        r = client.req(method, "/api/v1/" + path, headers=h, raw_body=raw)
        client.cookies.clear()
        return r.status, json.loads(r.body) if r.body.startswith("{") else r.body

    def token(scopes=("status", "control", "manage"), label="Pixel"):
        status, body = call("POST", "tokens", {"password": PW, "label": label, "scopes": list(scopes)})
        assert status == 201, body
        return body["token"]

    def owner():
        """A browser session of the owner over HTTPS."""
        c = TlsClient(ui.tls_port, ui.ca)
        assert c.post("/login", {"password": PW}, csrf=False).status == 303
        return c

    ui.call, ui.token, ui.owner = call, token, owner
    return ui


def test_token_is_shown_once_stored_hashed_and_private(api):
    value = api.token()
    path = os.path.join(api.svc.store.dir, "api_tokens.json")
    text = open(path, encoding="utf-8").read()
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    assert value.split(".")[2] not in text and PW not in text
    assert value not in "".join(m for _, m in api.svc.logs.recent(200))
    assert api.call("GET", "status", token=value)[0] == 200


def test_https_password_and_setup_are_required(api):
    body = {"password": PW, "label": "x", "scopes": ["status"]}
    assert api.call("POST", "tokens", body, https=False) == (403, {"error": "https_required"})
    assert api.call("POST", "tokens", dict(body, password="wrong"))[0] == 403
    assert api.call("GET", "status", token=api.token(), https=False)[0] == 403
    assert api.call("GET", "info", https=False) == (200, {"api": 1, "bridge_id": api.svc.instance_id()})
    api.svc.store.update({"setup_complete": False})
    assert api.call("POST", "tokens", body) == (409, {"error": "setup_incomplete"})


def test_password_guessing_backs_off(api):
    for _ in range(5):
        assert api.call("POST", "tokens", {"password": "no", "label": "x", "scopes": ["status"]})[0] == 403
    status, body = api.call("POST", "tokens", {"password": PW, "label": "x", "scopes": ["status"]})
    assert status == 429 and body["retry_after_s"] >= 1


@pytest.mark.parametrize("body", [
    {"password": PW, "label": "x", "scopes": []}, {"password": PW, "label": "x", "scopes": ["root"]},
    {"password": PW, "label": "x", "scopes": "status"}, {"password": PW, "scopes": ["status"]}, []])
def test_bad_token_requests(api, body):
    assert api.call("POST", "tokens", body)[0] == 400
    assert api.svc.auth.app_tokens.list() == []


def test_browser_requests_cannot_use_the_api(api):
    """CSRF: a session cookie is worth nothing here, and a foreign Origin or a form body is refused."""
    value, browser = api.token(), api.owner()
    assert browser.cookies.get("bab_session") and browser.req("GET", "/api/v1/status").status == 401
    r = browser.req("POST", "/api/v1/audio", form={"allowed": "false", "csrf": browser.csrf()})
    assert r.status == 401
    assert api.call("POST", "audio", {"allowed": False}, value, headers={"Origin": "https://evil.example"})[0] == 403
    assert api.call("POST", "audio", {"allowed": False}, value, headers={"Content-Type": "text/plain"})[0] == 415
    assert api.svc.store.get("audio_allowed") is True


def test_scopes_limit_what_a_token_can_do(api):
    reader = api.token(["status"])
    assert api.call("GET", "status", token=reader)[0] == 200
    assert api.call("POST", "audio", {"allowed": False}, reader) == (403, {"error": "scope", "required": "control"})
    assert api.call("GET", "devices", token=reader)[0] == 403
    widget = api.token(["status", "control"])
    assert api.call("POST", "pairing", {"open": True}, widget)[0] == 403
    assert api.svc.store.get("audio_allowed") is True and not api.svc.runtime.pairing.is_open()


def test_playback_permission_reports_the_bridge_state(api):
    value = api.token()
    status, body = api.call("POST", "audio", {"allowed": False}, value)
    assert status == 200 and body["audio_allowed"] is False and api.svc.store.get("audio_allowed") is False
    assert api.call("GET", "status", token=value)[1]["audio_allowed"] is False
    assert api.call("POST", "audio", {"allowed": "true"}, value)[0] == 400      # no truthiness
    assert api.call("POST", "audio", {"allowed": True}, value)[1]["audio_allowed"] is True


def test_pairing_and_devices(api):
    mac = "AA:BB:CC:00:11:22"
    api.svc.source._paired = {mac: {"address": mac, "name": "Simulated phone", "trusted": True}}
    value = api.token()
    status, body = api.call("POST", "pairing", {"open": True}, value)
    assert status == 200 and body["pairing"]["open"] and body["pairing"]["remaining_s"] > 0
    assert api.call("POST", "pairing", {"open": False}, value)[1]["pairing"]["open"] is False
    assert api.call("GET", "pairing/request", token=value) == (200, {"request": None})
    assert api.call("POST", "pairing/confirm", {"id": "gone", "allow": True}, value) == (409, {"error": "request_gone"})
    devices = api.call("GET", "devices", token=value)[1]
    assert devices["available"] and devices["devices"]
    address = devices["devices"][0]["address"]
    status, body = api.call("POST", "devices/label", {"address": address, "label": "Anna"}, value)
    assert status == 200, (status, body)
    assert body["devices"][0]["label"] == "Anna"
    assert address == mac and body["devices"][0]["switchable"]
    assert api.call("POST", "devices/label", {"address": mac, "label": "x" * 200}, value)[0] == 400
    off = api.call("POST", "devices/enabled", {"address": address, "enabled": False}, value)[1]
    assert off["devices"][0]["enabled"] is False
    assert api.call("POST", "devices/remove", {"address": "00:00:00:00:00:00"}, value)[0] == 404
    after = api.call("POST", "devices/remove", {"address": address}, value)[1]
    assert address not in [d["address"] for d in after["devices"]]


def test_system_and_status_carry_no_secrets(api):
    value = api.token()
    text = json.dumps([api.call("GET", p, token=value)[1] for p in ("status", "system", "devices")])
    assert api.svc.store.secret("stream_token") not in text and PW not in text


def test_revocation_by_app_owner_password_and_recovery(api):
    one, two = api.token(label="one"), api.token(label="two")
    assert api.call("POST", "tokens/revoke", {}, one) == (200, {"ok": True})
    assert api.call("GET", "status", token=one)[0] == 401 and api.call("GET", "status", token=two)[0] == 200

    browser = api.owner()
    page = browser.get("/settings/security")
    ident = two.split(".")[1]
    assert page.status == 200 and "two" in page.body and ident in page.body and two.split(".")[2] not in page.body
    assert browser.post("/settings/apps/revoke", {"id": ident}, csrf=False).getheader("Location") == "/login"
    assert api.call("GET", "status", token=two)[0] == 200                       # no CSRF token, nothing happens
    browser.post("/settings/apps/revoke", {"id": ident})
    assert api.call("GET", "status", token=two)[0] == 401
    api.token(label="x"), api.token(label="y")
    browser.post("/settings/apps/revoke", {"id": "*"})
    assert api.svc.auth.app_tokens.list() == []

    three = api.token()
    api.svc.auth.change_password(PW, PW + " changed")
    assert api.call("GET", "status", token=three)[0] == 401


def test_a_reset_by_another_process_is_not_undone(api):
    value = api.token()
    recovery.reset_owner_password(api.svc.store.dir)
    assert api.call("GET", "status", token=value)[0] == 401
    assert AppTokens(api.svc.store.dir).list() == []


def test_tokens_end_with_the_password_they_were_made_under(tmp_path):
    current = {"hash": "pbkdf2$old"}

    def open_store():
        return AppTokens(str(tmp_path), password_hash=lambda: current["hash"])

    value, _ = open_store().create("app", ["status"])
    assert open_store().check(value)
    # changed or reset by software that knows nothing about this file (older firmware in the other slot)
    for later in ("pbkdf2$new", None):
        current["hash"] = later
        assert open_store().check(value) is None and open_store().list() == []
        current["hash"] = "pbkdf2$old"                        # and it does not come back
        assert open_store().check(value) is None
        value, _ = open_store().create("app", ["status"])


def test_tokens_without_a_binding_are_not_adopted(tmp_path):
    value, _ = AppTokens(str(tmp_path)).create("from 0.3.10-dev", ["status"])
    assert AppTokens(str(tmp_path), password_hash=lambda: "pbkdf2$x").check(value) is None


def test_the_bridge_binds_tokens_to_the_owner_password(api):
    value = api.token()
    assert api.call("GET", "status", token=value)[0] == 200
    api.svc.store.set_secret("admin_password_hash", "pbkdf2_sha256$1$00$00")     # as an older version would
    assert api.call("GET", "status", token=value)[0] == 401


def test_factory_reset_removes_the_token_file(tmp_path):
    AppTokens(str(tmp_path)).create("x", ["status"])
    assert "api_tokens.json" in recovery.factory_reset(str(tmp_path), live=False)


def test_damaged_file_and_limit(tmp_path):
    (tmp_path / "api_tokens.json").write_text("{broken")
    store = AppTokens(str(tmp_path))
    assert store.list() == [] and store.check("hbt1.a.b") is None
    for n in range(MAX_TOKENS):
        store.create(f"app {n}\x00\n", ["status"])
    assert store.list()[0]["label"].isprintable()
    with pytest.raises(TokenLimit):
        store.create("one more", ["status"])


def test_forwarded_proto_counts_only_from_a_trusted_proxy(api):
    body = {"password": PW, "label": "x", "scopes": ["status"]}
    https = {"X-Forwarded-Proto": "https"}
    assert api.call("POST", "tokens", body, https=False, headers=https) == (403, {"error": "https_required"})
    api.svc.store.update({"trusted_proxies": "127.0.0.1/32"})
    status, created = api.call("POST", "tokens", body, https=False, headers=https)
    assert status == 201
    basic = dict(https, Authorization="Basic cHJveHk6c2VjcmV0")            # the proxy's header is left alone
    assert api.call("GET", "status", token=created["token"], https=False, headers=basic)[0] == 200
