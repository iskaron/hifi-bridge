"""UNIT (real WebUI, service and adapter; scripted BlueZ bus - SIMULATED): the compact pairing page. One card per bonded phone,
the address only in a detail, renaming and forgetting behind two separate native disclosure widgets, every form with its CSRF
token, nothing loaded from outside. Real browsers are covered by tests/browser; real phones are UNVERIFIED."""
import re

from fakes_bluez import addr
from test_device_switch import rig, start_playing  # noqa: F401  (fixture)
from test_webui import PW, Client

from btbridge.webui.server import WebUI


def login(rig, lang="en"):
    ui = WebUI(rig.svc, "127.0.0.1", 0)
    port = ui.start()
    c = Client(port)
    rig.svc.store.update({"setup_complete": False})
    code = open(rig.svc.auth.code_file).read().strip()
    assert c.post("/setup", {"code": code, "password": PW, "confirm": PW}, csrf=False).status == 303
    rig.svc.store.update({"setup_complete": True, "language": lang})
    return ui, c


def rows(page):
    return re.findall(r'<li class="device".*?</li>', page, re.S)


def visible(row):
    """The row as a person sees it: tags and the hidden form fields removed."""
    return re.sub(r"<[^>]+>", " ", row)


def test_each_bonded_phone_is_one_compact_row_with_name_state_switch_and_two_icon_buttons(rig):
    ui, c = login(rig)
    try:
        c.post("/devices/label", {"address": addr(1), "label": "Kitchen phone"})
        c.post("/devices/label", {"address": addr(2), "label": "Guest"})
        r = rows(c.get("/pairing").body)
        assert len(r) == 2
        for n, row in enumerate(r, 1):
            head = row.split('<form method="post" action="/devices/label"', 1)[0]      # everything on the one line
            assert 'class="device-name">' in head and 'class="device-status">' in head
            assert addr(n) not in visible(head), "the address is a detail, not the headline"
            assert 'role="switch"' in head and 'aria-checked="true"' in head, "the permission switch sits in the row"
            assert head.count("<svg") == 2 and head.count('class="icon') == 2, "two small icon buttons: rename and forget"
            assert visible(row).count(addr(n)) == 1, "the address appears once, in the rename panel"
        assert 'class="device-name">Kitchen phone<' in r[0]
    finally:
        ui.stop()


def test_icon_buttons_switch_and_fields_are_labelled_confirmed_and_csrf_protected(rig):
    ui, c = login(rig)
    try:
        c.post("/devices/label", {"address": addr(1), "label": "Kitchen phone"})
        row = rows(c.get("/pairing").body)[0]
        assert row.count('name="csrf"') == 3 and row.count("<form") == 3                 # switch, forget, rename
        assert 'aria-label="Kitchen phone may connect and play"' in row and 'role="switch"' in row
        assert 'aria-label="Rename Kitchen phone"' in row and 'aria-label="Forget Kitchen phone"' in row
        assert 'data-confirm="Switch this phone off?' in row                              # switching off asks
        assert 'action="/devices/remove" class="device-forget" data-confirm="Remove this phone? It must pair again later."' in row
        assert 'class="rename-toggle' not in row.split("<svg")[0] or "hidden" in row       # the toggle is hidden until the script runs
        assert re.search(r'<button type="button" class="icon rename-toggle" hidden aria-expanded="true" aria-controls="rename-(\w+)"', row)
        assert re.search(r'<form method="post" action="/devices/label" class="device-rename" id="rename-\w+">', row)
        assert '<span class="sr">Name</span>' in row and 'maxlength="40"' in row
        assert "<script" not in row and "onclick" not in row
        # a switched-off phone offers "on", with no confirmation
        c.post("/devices/enabled", {"address": addr(1), "enabled": "0"})
        off = rows(c.get("/pairing").body)[0]
        assert 'aria-checked="false"' in off and 'name="enabled" value="1"' in off and 'data-confirm="Switch this phone off?' not in off
        assert 'data-state="off"' in off and "Switched off" in off
    finally:
        ui.stop()


def test_the_page_stays_german_and_loads_nothing_from_outside(rig):
    ui, c = login(rig, "de")
    try:
        c.cookies.pop("bab_lang", None)
        page = c.get("/pairing").body
        assert 'title="Umbenennen"' in page and 'title="Dieses Telefon vergessen"' in page and "Bluetooth-Adresse" in page
        assert "darf sich verbinden und spielen" in page and "Telefon entfernen?" in page
        assert not re.search(r'(?:src="|<link[^>]*href=")(?:https?:)?//', page)          # no script, style, font or image from outside
    finally:
        ui.stop()


def test_forgetting_and_renaming_still_need_a_login_and_a_csrf_token_and_change_only_that_phone(rig):
    ui, c = login(rig)
    try:
        form = {"address": addr(1), "label": "X"}
        assert Client(ui.port).post("/devices/label", form, csrf=False).getheader("Location") == "/login"
        assert c.post("/devices/remove", {"address": addr(1)}, csrf=False).getheader("Location") == "/login"
        assert {d["address"] for d in rig.svc.paired_devices()} == {addr(1), addr(2)}
        assert c.post("/devices/label", form).getheader("Location") == "/pairing"
        assert [d["label"] for d in rig.svc.paired_devices()] == ["X", ""]
        assert c.post("/devices/remove", {"address": addr(2)}).getheader("Location") == "/pairing"
        assert [d["address"] for d in rig.svc.paired_devices()] == [addr(1)] and len(rows(c.get("/pairing").body)) == 1
    finally:
        ui.stop()


def test_a_connected_phone_is_marked_and_the_pairing_window_and_number_card_are_untouched(rig):
    ui, c = login(rig)
    try:
        start_playing(rig)
        page = c.get("/pairing").body
        first = rows(page)[0]
        assert 'data-state="connected"' in first and ">Connected<" in first
        assert 'id="live-confirm"' in page and 'action="/pairing/open"' in page and 'class="card"><h2>Pairing window' in page
    finally:
        ui.stop()
