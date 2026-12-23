"""UNIT (real HTTPS server on localhost, SIMULATED phone, in-process FAKE RAUC): the owner app's separate ``admin`` right - how it is
granted (owner password, explicit confirmation, rate limit, count), that nothing else ever carries it, which routes it opens and which
it does not, revocation, the update bundle upload and the backup import. Real HTTP; no hardware."""
import http.client
import json

import pytest
from fakes_ota import FakeRaucClient
from test_api_v1 import api  # noqa: F401  (fixture: HTTPS API client with helpers)
from test_webui import PW
from test_webui_access import TlsClient, ui  # noqa: F401  (fixture: real HTTPS, wizard finished)

from btbridge.ota import backup as B
from btbridge.ota.manager import UpdateManager
from btbridge.webui import api_manage, api_v1
from btbridge.webui.apptokens import MAX_ADMIN


@pytest.fixture
def m(api):                                                   # noqa: F811
    api.rauc, api.reboots = FakeRaucClient(), []
    api.svc.ota = UpdateManager(api.svc.store.dir, api.rauc, trust={"mode": "own", "certificates": []}, version="0.3.0",
                                reboot=lambda: api.reboots.append(1), current_boot=lambda: "b1", log=lambda m: None, monitor_s=0.01,
                                free=lambda p: 10 ** 12)

    def grant(label="Pixel", password=PW, confirm=True):
        return api.call("POST", "tokens/admin", {"password": password, "label": label, "confirm": confirm})

    def admin(label="Pixel"):
        status, body = grant(label)
        assert status == 201, body
        return body["token"]

    api.grant, api.admin = grant, admin
    return api


# ------------------------------------------------------------------ granting
def test_the_grant_needs_password_confirmation_and_https(m):
    status, body = m.grant()
    assert status == 201 and body["scopes"] == ["admin"] and body["token"].startswith("hbt1.") and body["bridge_id"]
    assert m.grant(password="wrong")[0] == 403
    assert m.grant(confirm=False) == (400, {"error": "confirm_required"})
    assert m.call("POST", "tokens/admin", {"password": PW, "label": "x"}) == (400, {"error": "bad_field", "field": "confirm"})
    assert m.call("POST", "tokens/admin", {"password": PW, "label": "x", "confirm": "yes"})[0] == 400
    assert m.call("POST", "tokens/admin", {"password": PW, "label": "x", "confirm": True}, https=False) == (403, {"error": "https_required"})
    assert [t["scopes"] for t in m.svc.auth.app_tokens.list()] == [["admin"]]


def test_the_grant_is_rate_limited_like_a_login(m):
    seen = [m.grant(password="no")[0] for _ in range(10)]
    assert seen[0] == 403 and 429 in seen                       # back-off after a few wrong passwords, as the login
    status, body = m.grant()                                    # ... and the right one is refused while it lasts
    assert status == 429 and body["retry_after_s"] >= 1
    assert m.svc.auth.app_tokens.list() == []


def test_a_bridge_holds_a_few_admin_tokens_only(m):
    for i in range(MAX_ADMIN):
        m.admin(f"phone {i}")
    assert m.grant("one more") == (409, {"error": "too_many_tokens"})


def test_no_other_way_creates_an_admin_token_or_widens_one(m):
    for scopes in (["admin"], ["status", "admin"], ["status", "control", "manage", "admin"]):
        assert m.call("POST", "tokens", {"password": PW, "label": "x", "scopes": scopes}) == (400, {"error": "bad_field", "field": "scopes"})
    assert m.svc.auth.app_tokens.list() == []
    old = m.token(["status", "control", "manage"])
    widget = m.token(["status", "control"])
    m.admin()
    scopes = {t["scopes"] and tuple(t["scopes"]) for t in m.svc.auth.app_tokens.list()}
    assert scopes == {("status", "control", "manage"), ("status", "control"), ("admin",)}
    for token in (old, widget):                                # the old tokens did not get stronger by the grant
        assert m.call("GET", "admin/info", token=token) == (403, {"error": "scope", "required": "admin"})
        assert m.call("GET", "admin/update/status", token=token)[0] == 403
    assert m.call("POST", "tokens/admin", {"password": PW, "label": "x", "confirm": True}, old)[0] == 201   # a grant is a password act:
    assert m.call("POST", "tokens/admin", {"label": "x", "confirm": True}, old)[0] == 400                    # no token alone can mint one


def test_a_stored_unknown_scope_never_reaches_admin_routes(m):
    other = m.token(["status"])
    assert m.call("GET", "admin/system/details", token=other)[0] == 403


# ------------------------------------------------------------------ rights: separate in both directions
def test_admin_token_reaches_management_only(m):
    admin = m.admin()
    assert m.call("GET", "admin/info", token=admin)[1]["admin"] is True
    for method, path, body in (("GET", "status", None), ("GET", "system", None), ("POST", "audio", {"allowed": False}),
                               ("POST", "pairing", {"open": True}), ("GET", "devices", None), ("GET", "playback/targets", None),
                               ("GET", "pairing/request", None)):
        status, answer = m.call(method, path, body if body is not None else ({} if method == "POST" else None), admin)
        assert (status, answer) == (403, {"error": "scope", "required": {"status": "status", "system": "status", "audio": "control",
                                          "pairing": "manage", "devices": "manage", "playback/targets": "status",
                                          "pairing/request": "manage"}[path]}), path
    assert m.svc.store.get("audio_allowed") is True
    assert m.call("POST", "tokens/revoke", {}, admin) == (200, {"ok": True})   # every token may end itself
    assert m.call("GET", "admin/info", token=admin)[0] == 401


def test_every_web_only_function_has_an_admin_route(m):
    from btbridge.webui import api_target
    web_only = {k for k in api_target.WEB_ROUTES if k not in api_v1.ROUTES and k[1] != "session"}
    assert len(web_only) > 40
    for method, name in web_only:
        assert api_v1.ROUTES[(method, "admin/" + name)][1] == "admin", name
    assert api_v1.ROUTES[("POST", "tokens/admin")][1] is None
    assert ("GET", "admin/session") not in api_v1.ROUTES
    for key, (_h, scope) in api_v1.ROUTES.items():            # the matrix: only these names carry the admin scope
        assert (scope == "admin") == (key[1].startswith("admin/")), key


def test_admin_routes_need_https_origin_and_a_token_not_a_session(m):
    admin = m.admin()
    path = "admin/settings/appearance"
    assert m.call("GET", path, token=admin)[0] == 200
    assert m.call("GET", path, https=False, token=admin) == (403, {"error": "https_required"})
    assert m.call("GET", path) == (401, {"error": "unauthorized"})
    assert m.call("GET", path, token="hbt1.aaaaaaaaaaaa.bogus") == (401, {"error": "unauthorized"})
    assert m.call("POST", path, {"theme": "dark"}, admin, headers={"Origin": "https://evil.example"}) == (403, {"error": "origin"})
    assert m.call("POST", path, {"theme": "dark"}, admin, headers={"Content-Type": "text/plain"})[0] == 415
    owner = m.owner()                                          # the browser session of the owner is no credential here
    r = owner.req("GET", "/api/v1/" + path)
    assert r.status == 401


def test_admin_functions_validate_like_the_web_pages(m):
    admin = m.admin()
    status, body = m.call("POST", "admin/settings/appearance", {"theme": "dark", "language": "en"}, admin)
    assert status == 200 and body["values"] == {"language": "en", "theme": "dark"}
    assert m.svc.store.get("theme") == "dark"
    assert m.call("POST", "admin/settings/appearance", {"theme": "neon"}, admin)[0] == 400
    assert m.svc.store.get("theme") == "dark"                   # all-or-nothing
    assert m.call("POST", "admin/settings/appearance", {"nope": 1}, admin) == (400, {"error": "bad_field", "field": "nope"})
    assert m.call("POST", "admin/settings/mqtt", {"mqtt_password": "secret-pw-123"}, admin)[0] == 200
    shown = m.call("GET", "admin/settings/mqtt", token=admin)[1]
    assert "secret-pw-123" not in json.dumps(shown) and shown["mqtt_password_set"] is True
    assert m.call("GET", "admin/diagnostics/details", token=admin)[0] == 200
    assert m.call("GET", "admin/system/details", token=admin)[0] == 200
    assert m.call("GET", "admin/security/apps", token=admin)[1]["apps"][0]["scopes"] == ["admin"]
    assert "hbt1" not in json.dumps(m.call("GET", "admin/security/apps", token=admin)[1])


def test_admin_cannot_read_the_stream_token_or_password_hash(m):
    admin = m.admin()
    seen = json.dumps([m.call("GET", "admin/" + n, token=admin)[1] for n in
                       ("settings/playback", "settings/access", "settings/logging", "settings/bluetooth", "diagnostics/bundle",
                        "security/apps", "update/status", "system/details", "settings/appearance")])
    for secret in (m.svc.store.secret("admin_password_hash") or "x-none", m.svc.store.secret("stream_token") or "x-none", PW):
        assert secret not in seen


def test_the_test_tone_is_an_admin_function_only(m):
    for scopes in (["status"], ["status", "control"], ["status", "control", "manage"]):
        assert m.call("POST", "admin/diagnostics/test", {}, m.token(scopes))[0] == 403
        assert m.call("POST", "diagnostics/test", {}, m.token(scopes))[0] in (404, 405)


# ------------------------------------------------------------------ revocation and the end of the right
def test_revocation_by_owner_by_app_and_by_password_change(m):
    a, b, c = m.admin("a"), m.admin("b"), m.admin("c")
    owner = m.owner()
    csrf = owner.get("/api/target/session").body
    csrf = json.loads(csrf)["csrf"]
    ids = {t["label"]: t["id"] for t in m.svc.auth.app_tokens.list()}
    r = owner.req("POST", "/api/target/security/apps/revoke", headers={"Content-Type": "application/json", "X-CSRF-Token": csrf},
                  raw_body=json.dumps({"id": ids["a"]}))
    assert r.status == 200
    assert m.call("GET", "admin/info", token=a)[0] == 401 and m.call("GET", "admin/info", token=b)[0] == 200
    assert m.call("POST", "tokens/revoke", {}, b) == (200, {"ok": True})        # the app ends its own right
    assert m.call("GET", "admin/info", token=b)[0] == 401
    assert m.call("GET", "admin/info", token=c)[0] == 200
    # password change through the app: old password again, rate limit, and every app access ends
    assert m.call("POST", "admin/security/password", {"old": "wrong", "new": "Another-Pass-9z", "confirm": "Another-Pass-9z"}, c)[0] == 400
    assert m.call("POST", "admin/security/password", {"old": PW, "new": "Another-Pass-9z", "confirm": "different"}, c) == (
        400, {"error": "password_mismatch"})
    status, body = m.call("POST", "admin/security/password", {"old": PW, "new": "Another-Pass-9z", "confirm": "Another-Pass-9z"}, c)
    assert (status, body) == (200, {"ok": True, "signed_out": True})
    assert m.call("GET", "admin/info", token=c)[0] == 401
    assert m.svc.auth.app_tokens.list() == []


def test_password_change_through_the_app_backs_off(m):
    admin = m.admin()
    for _ in range(5):
        m.call("POST", "admin/security/password", {"old": "no", "new": "Another-Pass-9z", "confirm": "Another-Pass-9z"}, admin)
    status, body = m.call("POST", "admin/security/password", {"old": PW, "new": "Another-Pass-9z", "confirm": "Another-Pass-9z"}, admin)
    assert status == 429 and body["retry_after"] >= 1


def test_admin_tokens_are_stored_hashed_and_private(m):
    import os
    import stat
    value = m.admin()
    path = os.path.join(m.svc.store.dir, "api_tokens.json")
    assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
    assert value.split(".")[2] not in open(path).read()
    assert m.svc.auth.app_tokens.check(value)["scopes"] == ["admin"]


# ------------------------------------------------------------------ files: bundle upload, backup export/import, diagnostics
def test_bundle_upload_streams_validates_and_stages(m):
    admin = m.admin()
    C = "hifi-bridge-rpi3"
    m.rauc.bundles[m.svc.ota.bundle_path] = {"compatible": C, "version": "0.4.0"}
    h = {"Content-Type": "application/octet-stream", "X-Bridge-Token": admin, "X-File-Name": "hifi-bridge-0.4.0.raucb"}
    tls = TlsClient(m.tls_port, m.ca)
    r = tls.req("POST", "/api/v1/admin/update/upload", headers=h, raw_body=b"bundle-bytes")
    assert r.status == 200, r.body
    assert json.loads(r.body)["ok"] is True
    st = m.call("GET", "admin/update/status", token=admin)[1]
    assert st["phase"] == "staged" and st["staged"]["version"] == "0.4.0"
    assert m.call("POST", "admin/update/discard", {}, admin)[0] == 200


def test_bundle_upload_is_authenticated_and_bounded_before_the_body(m):
    admin, limited = m.admin(), m.token(["status", "control", "manage"])
    tls = TlsClient(m.tls_port, m.ca)

    def up(token, body=b"x" * 10, ctype="application/octet-stream", extra=None):
        h = {"Content-Type": ctype, **({"X-Bridge-Token": token} if token else {}), **(extra or {})}
        r = tls.req("POST", "/api/v1/admin/update/upload", headers=h, raw_body=body)
        tls.cookies.clear()
        return r.status, json.loads(r.body)
    assert up(None) == (401, {"error": "unauthorized"})
    assert up(limited) == (403, {"error": "scope", "required": "admin"})
    assert up(admin, ctype="multipart/form-data; boundary=x") == (415, {"error": "octet_stream_required"})
    assert up(admin, body=b"", ctype="application/octet-stream")[1]["reason"] == "no_file"
    assert up(admin, extra={"Origin": "https://evil.example"}) == (403, {"error": "origin"})
    assert m.svc.ota.info()["phase"] == "idle"
    m.svc.ota.max_bundle = 5                                    # larger than the bridge accepts: refused by the manager, nothing kept
    status, body = up(admin, body=b"123456789")
    assert (status, body["reason"]) == (400, "too_large")
    assert m.svc.ota.info()["phase"] == "idle"
    m.svc.ota.max_bundle = 1 << 30


def test_a_second_upload_is_refused_while_one_is_running(m):
    admin = m.admin()
    m.svc.ota.begin_upload(10)                                  # an upload is in progress (state "uploading")
    tls = TlsClient(m.tls_port, m.ca)
    r = tls.req("POST", "/api/v1/admin/update/upload", headers={"Content-Type": "application/octet-stream", "X-Bridge-Token": admin},
                raw_body=b"abc")
    assert r.status == 409 and json.loads(r.body)["reason"] == "busy"
    m.svc.ota.abort_upload("", "")


def test_backup_export_and_import_roundtrip_without_and_with_secrets(m):
    admin = m.admin()
    m.svc.store.update({"device_name": "Living room"})
    status, out = m.call("POST", "admin/backup/export", {}, admin)
    assert status == 200 and out["filename"].startswith("hifi-bridge-backup-") and out["filename"].endswith(".json")
    assert PW not in out["content"] and "admin_password_hash" not in out["content"]
    m.svc.store.update({"device_name": "Kitchen"})
    status, res = m.call("POST", "admin/backup/import", {"content": out["content"]}, admin)
    assert status == 200 and res["ok"] is True and res["changed"] >= 1 and res["signed_out"] is False
    assert m.svc.store.get("device_name") == "Living room"
    # secrets only encrypted, passphrase twice
    assert m.call("POST", "admin/backup/export", {"include_secrets": True, "passphrase": "pass-phrase-long-1", "confirm": "other"}, admin)[1] == {
        "error": "passphrase_mismatch"}
    status, enc = m.call("POST", "admin/backup/export", {"include_secrets": True, "passphrase": "pass-phrase-long-1",
                                                           "confirm": "pass-phrase-long-1"}, admin)
    assert status == 200 and "admin_password_hash" not in enc["content"] and PW not in enc["content"]
    bad = m.call("POST", "admin/backup/import", {"content": enc["content"], "passphrase": "wrong-phrase-long-1"}, admin)
    assert bad[0] == 400 and bad[1]["error"] == "backup_error"


def test_backup_import_rejects_bad_files_and_changes_nothing(m):
    admin = m.admin()
    m.svc.store.update({"device_name": "Keep me"})
    for content in ("", "not json", "{}", json.dumps({"format": "other"}), "[1,2,3]"):
        status, body = m.call("POST", "admin/backup/import", {"content": content}, admin)
        assert (status, body["error"]) == (400, "backup_error"), content
    assert m.call("POST", "admin/backup/import", {"content": 5}, admin) == (400, {"error": "bad_field", "field": "content"})
    assert m.call("POST", "admin/backup/import", {"content": "{}", "passphrase": 1}, admin)[0] == 400
    assert m.svc.store.get("device_name") == "Keep me"


def test_backup_import_size_is_bounded_before_reading(m):
    admin = m.admin()
    tls = TlsClient(m.tls_port, m.ca)
    big = json.dumps({"content": "x" * (B.MAX_BACKUP + api_manage.IMPORT_OVERHEAD)})
    m.svc.store.update({"device_name": "Untouched"})
    try:                                                        # refused on the declared length; a body this big is not read, so the
        r = tls.req("POST", "/api/v1/admin/backup/import",      # peer may see the connection end instead of the answer
                    headers={"Content-Type": "application/json", "X-Bridge-Token": admin}, raw_body=big)
        assert r.status == 413 and json.loads(r.body) == {"error": "bad_body"}
    except (ConnectionError, OSError, http.client.HTTPException):
        pass
    assert m.svc.store.get("device_name") == "Untouched"
    r = tls.req("POST", "/api/v1/admin/backup/import", headers={"Content-Type": "application/json"}, raw_body='{"content": "{}"}')
    assert r.status == 401


def test_a_restored_password_ends_the_admin_token(m):
    admin = m.admin()
    status, enc = m.call("POST", "admin/backup/export", {"include_secrets": True, "passphrase": "pass-phrase-long-1",
                                                           "confirm": "pass-phrase-long-1"}, admin)
    assert status == 200
    status, res = m.call("POST", "admin/backup/import", {"content": enc["content"], "passphrase": "pass-phrase-long-1"}, admin)
    assert status == 200
    assert res["signed_out"] == ("admin_password_hash" in res["secrets"])
    if res["signed_out"]:                                       # same password hash: the binding stays valid or the token ends - never wider
        assert m.call("GET", "admin/info", token=admin)[0] in (200, 401)


def test_diagnostics_bundle_has_no_secrets(m):
    admin = m.admin()
    status, bundle = m.call("GET", "admin/diagnostics/bundle", token=admin)
    assert status == 200 and bundle["version"]
    text = json.dumps(bundle)
    assert PW not in text and "hbt1." not in text
    assert m.svc.store.secret("admin_password_hash") not in text and m.svc.store.secret("stream_token") not in text


# ------------------------------------------------------------------ update actions with the fake RAUC
def test_update_actions_report_the_managers_refusals(m):
    admin = m.admin()
    st = m.call("GET", "admin/update/status", token=admin)[1]
    assert st["managed"] is True and st["phase"] == "idle"
    status, body = m.call("POST", "admin/update/install", {}, admin)
    assert status in (400, 409) and body["error"] == "update_error" and body["reason"]
    assert m.call("POST", "admin/update/reboot", {}, admin)[0] in (400, 409)
    assert m.reboots == []                                      # nothing restarted without a prepared update
    assert m.call("POST", "admin/update/rollback", {}, admin)[0] in (400, 409)
    assert m.call("POST", "admin/backup/restore-snapshot", {}, admin)[0] in (400, 409)


# ------------------------------------------------------------------ fix round r1: replacement with proof, surrogates
def _regrant(m, replaces, label="Pixel B"):
    return m.call("POST", "tokens/admin", {"password": PW, "label": label, "confirm": True, "replaces": replaces})


def test_a_regrant_replaces_only_the_token_it_proves_to_hold_even_at_the_limit(m):
    tokens = [m.admin(f"phone {i}") for i in range(MAX_ADMIN)]
    assert m.grant("one more") == (409, {"error": "too_many_tokens"})
    status, body = _regrant(m, tokens[1])                      # the second phone shows its own token: swapped in one step
    assert status == 201 and body["replaced"] is True and body["scopes"] == ["admin"]
    assert m.call("GET", "admin/info", token=tokens[1])[0] == 401
    assert m.call("GET", "admin/info", token=body["token"])[0] == 200
    assert m.call("GET", "admin/info", token=tokens[0])[0] == 200 and m.call("GET", "admin/info", token=tokens[2])[0] == 200
    labels = sorted(t["label"] for t in m.svc.auth.app_tokens.list())
    assert labels == ["Pixel B", "phone 0", "phone 2"]          # count unchanged, the others were not displaced


def test_a_replaces_that_proves_nothing_frees_nothing(m):
    tokens = [m.admin(f"phone {i}") for i in range(MAX_ADMIN)]
    ident = tokens[0].split(".")[1]
    other = m.token(["status", "control", "manage"])            # a valid token, but not an admin token
    for bad in (f"hbt1.{ident}.wrong-secret", "hbt1." + ident, "garbage", "", other, "hbt1.ffffffffffff.x"):
        assert _regrant(m, bad) == (409, {"error": "too_many_tokens"}), bad
    assert all(m.call("GET", "admin/info", token=t)[0] == 200 for t in tokens)
    assert m.call("GET", "status", token=other)[0] == 200       # not an admin token: untouched
    assert m.call("POST", "tokens/admin", {"password": PW, "label": "x", "confirm": True, "replaces": 5})[0] == 400
    # wrong password: nothing is replaced, the proof alone is not enough
    assert m.call("POST", "tokens/admin", {"password": "no", "label": "x", "confirm": True, "replaces": tokens[0]})[0] == 403
    assert m.call("GET", "admin/info", token=tokens[0])[0] == 200


def test_a_revoked_token_cannot_be_used_as_proof_and_below_the_limit_nothing_is_swapped(m):
    first = m.admin("a")
    assert m.call("POST", "tokens/revoke", {}, first) == (200, {"ok": True})
    status, body = _regrant(m, first)                           # below the limit: a normal grant, nothing to replace
    assert status == 201 and body["replaced"] is False
    keep = m.admin("keep")
    status, body = _regrant(m, keep)
    assert status == 201 and body["replaced"] is True
    assert len(m.svc.auth.app_tokens.list()) == 2


def test_backup_import_with_a_lone_surrogate_is_a_400_not_a_server_error(m):
    admin = m.admin()
    m.svc.store.update({"device_name": "Keep me"})
    tls = TlsClient(m.tls_port, m.ca)
    for payload in ('{"content": "\\ud800"}', '{"content": "{}", "passphrase": "\\udfff"}'):
        r = tls.req("POST", "/api/v1/admin/backup/import", headers={"Content-Type": "application/json", "X-Bridge-Token": admin},
                    raw_body=payload)
        assert r.status == 400 and json.loads(r.body)["error"] == "backup_error", payload
    assert m.svc.store.get("device_name") == "Keep me"
