"""Setup wizard: step 4 offers Lyrion and UPnP/DLNA as equals, and the DLNA way reaches the end without any Lyrion server."""
import re

from test_webui import setup_account, ui  # noqa: F401  (ui: fixture)

RENDERER = {"id": "uuid:avr-1", "name": "AV receiver", "model": "AVR 1", "location": "http://10.0.0.9:49152/desc.xml"}


def location(r):
    return r.getheader("Location")


def to_playback(u):
    setup_account(u)
    u.c.get("/setup/network")
    assert location(u.c.post("/setup/bluetooth", {"device_name": "Wohnzimmer"})) == "/setup/playback"


def scanner(u, found, calls):
    u.svc.dlna_scanner = lambda: calls.append(1) or found


def test_password_rules_are_shown_before_anything_is_typed(ui):
    page = ui.c.get("/setup").body
    rules = page.index('id="password-rules"')
    assert rules < page.index('name="password"') and 'aria-describedby="password-rules"' in page
    assert "at least 10 characters" in page and "4 different" in page
    ui.c.post("/lang", {"lang": "de"}, csrf=False)
    assert "mindestens 10 Zeichen" in ui.c.get("/setup").body


def test_both_playback_systems_are_offered_as_equals_and_choosing_changes_nothing(ui):
    to_playback(ui)
    before = ui.svc.store.all()
    page = ui.c.get("/setup/playback").body
    choices = re.findall(r'<a class="button choice" href="([^"]+)"><strong>([^<]+)</strong>', page)
    assert choices == [("/setup/lyrion", "Lyrion"), ("/setup/dlna", "UPnP/DLNA")]
    ui.c.get("/setup/dlna"), ui.c.get("/setup/lyrion")
    assert ui.svc.store.all() == before


def test_dlna_from_start_to_finish_without_lyrion(ui):
    calls = []
    scanner(ui, [RENDERER], calls)
    to_playback(ui)
    page = ui.c.get("/setup/dlna").body
    assert not calls and "AV receiver" not in page                          # opening the page searches nothing
    assert location(ui.c.post("/setup/dlna/scan")) == "/setup/dlna" and calls == [1]
    assert "AV receiver" in ui.c.get("/setup/dlna").body
    assert location(ui.c.post("/setup/dlna/select", {"renderer_id": "uuid:other"})) == "/setup/dlna"
    assert ui.svc.store.get("playback_backend") == "lyrion"                 # an unknown id switches nothing
    assert location(ui.c.post("/setup/dlna/select", {"renderer_id": RENDERER["id"]})) == "/setup/finish"
    assert ui.svc.store.get("playback_backend") == "dlna" and ui.svc.configured()
    done = ui.c.get("/setup/finish").body
    assert "AV receiver" in done and "UPnP/DLNA" in done and RENDERER["id"] not in done
    assert location(ui.c.post("/setup/finish")) == "/"
    assert ui.svc.store.get("setup_complete") and ui.svc.store.get("lms_host") == ""


def test_resume_returns_to_the_dlna_page_and_a_saved_device_can_be_used(ui):
    to_playback(ui)
    ui.c.get("/setup/dlna")
    assert location(ui.c.get("/")) == "/setup/dlna" and location(ui.c.get("/settings")) == "/setup/dlna"
    assert location(ui.c.post("/setup/dlna/saved")) == "/setup/dlna"         # nothing saved: refused
    ui.svc.store.update({"dlna_renderer_id": RENDERER["id"], "dlna_renderer_label": RENDERER["name"],
                         "dlna_location": RENDERER["location"]})
    assert "Continue with the saved device" in ui.c.get("/setup/dlna").body
    assert location(ui.c.post("/setup/dlna/saved")) == "/setup/finish"
    assert ui.svc.store.get("playback_backend") == "dlna"


def test_the_lyrion_way_selects_lyrion_again_after_dlna(ui):
    scanner(ui, [RENDERER], [])
    to_playback(ui)
    ui.c.post("/setup/dlna/scan")
    ui.c.post("/setup/dlna/select", {"renderer_id": RENDERER["id"]})
    assert location(ui.c.post("/setup/lyrion", {"lms_host": "10.0.0.5", "lms_port": "9000"})) == "/setup/target"
    assert ui.svc.store.get("playback_backend") == "dlna"                    # the server alone switches nothing
    from test_service import P1
    assert location(ui.c.post("/setup/target", {"target_player": P1})) == "/setup/finish"
    assert ui.svc.store.get("playback_backend") == "lyrion"


def test_the_dlna_search_and_selection_need_the_session_token(ui):
    calls = []
    scanner(ui, [RENDERER], calls)
    to_playback(ui)
    ui.c.post("/setup/dlna/scan", csrf=False)
    assert not calls and ui.c.post("/setup/dlna/select", {"renderer_id": RENDERER["id"]}, csrf=False).getheader("Location") == "/login"


def test_dlna_pages_are_not_reachable_without_login(ui):
    setup_account(ui)
    ui.c.cookies.clear()
    for path in ("/setup/playback", "/setup/dlna"):
        assert location(ui.c.get(path)) == "/login"
