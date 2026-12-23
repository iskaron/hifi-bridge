"""BROWSER (real Chromium via Playwright) against the lab appliance with the REAL Lyrion lab server and two SIMULATED UPnP/DLNA renderers
(btkit.sim_dlna, loopback, no SSDP): Settings -> "Playback target" (0.3.16-dev).

Pinned: one entry instead of two equal ones; viewing, searching, choosing and saving switch NOTHING (checked through /api/status after
every step); only "Use ..." activates, in both directions (Lyrion also from the Lyrion view); a choice that is not saved yet says so;
exactly one radio is preselected (the saved one); the status hero names system and target and follows a switch WITHOUT reloading; DE/EN,
light/dark, phone (390 and 320 px) and desktop; axe-core; no overflow; no console/CSP errors. Leaves the appliance as it found it
(Lyrion, lab-player1, English). Runs after test_ui_browser.py (wizard). Screenshots: reports/screenshots/target-*.png."""
import json

from playwright.sync_api import expect
from test_ui_browser import AUDITS, BASE, DESKTOP, MOBILE, axe_ok, no_overflow, shot  # noqa: F401
from test_ui_browser import chromium, pw  # noqa: F401  (fixtures)
from test_ui_network import login

RX = "RX-V575 (SIMULATED)"
NARROW = dict(viewport={"width": 320, "height": 640}, device_scale_factor=2, is_mobile=True, has_touch=True)


def status(page) -> dict:
    return json.loads(page.evaluate("fetch('/api/status', {credentials: 'same-origin'}).then(r => r.text())"))


def backend(page) -> str:
    return status(page)["playback"]["backend"]


def checked(page) -> list:
    return page.evaluate("[...document.querySelectorAll('input[type=radio]:checked')].map(i => i.value)")


def click(page, name):
    with page.expect_navigation():
        page.get_by_role("button", name=name, exact=True).click()


def test_01_both_directions_explicit_activation_and_live_status(chromium):
    errors = []
    c, page = login(chromium, errors, **MOBILE)
    hero = c.new_page()                                               # a second tab on the status page: must switch WITHOUT a reload
    hero.goto(BASE + "/")
    expect(hero.locator("#live-backend")).to_have_text("Lyrion")
    expect(hero.locator("#live-target")).to_have_text("lab-player1")
    hero.evaluate("window.__marker = 42")

    page.goto(BASE + "/settings")
    expect(page.locator('.settings-list a[href="/settings/target"]')).to_contain_text("Lyrion · lab-player1")
    page.goto(BASE + "/settings/target")
    expect(page.locator("#target-system")).to_have_text("Lyrion")
    expect(page.locator("#target-name")).to_have_text("lab-player1")
    dl = page.locator(".system-card", has=page.get_by_role("heading", name="UPnP/DLNA"))
    expect(dl).to_contain_text("Not active")
    expect(dl).to_contain_text("Search for a UPnP/DLNA device and save it first.")
    expect(page.get_by_role("button", name="Use UPnP/DLNA")).to_have_count(0)        # nothing saved yet: nothing to activate
    expect(page.locator("details.tech")).not_to_have_attribute("open", "")            # technical notes folded
    no_overflow(page); axe_ok(page, "target-lyrion-active"); shot(page, "target-01-lyrion-active-mobile-light")

    # UPnP/DLNA: view, search, choose, save -> still Lyrion
    page.get_by_role("link", name="Search or change device").click()
    expect(page).to_have_url(BASE + "/settings/dlna")
    expect(page.get_by_text("UPnP/DLNA is not active – Lyrion plays on lab-player1.")).to_be_visible()
    click(page, "Search now")
    expect(page.get_by_text(RX)).to_be_visible()
    assert checked(page) == [] and backend(page) == "lyrion"                           # a search switches nothing, preselects nothing
    page.get_by_text(RX).click()
    expect(page.locator(".pending-note")).to_have_text("Selection not saved yet.")
    no_overflow(page); axe_ok(page, "target-dlna-pending"); shot(page, "target-02-dlna-choice-pending-mobile-light")
    assert backend(page) == "lyrion"
    click(page, "Save target")
    expect(page.locator(".flash")).to_contain_text("Saved for UPnP/DLNA. Nothing switched")
    assert backend(page) == "lyrion" and status(page)["playback"]["target_label"] == "lab-player1"
    expect(page.locator(".saved-mark")).to_have_count(1)
    expect(page.locator(".pending-note")).to_be_hidden()
    shot(page, "target-03-dlna-saved-not-active-mobile-light")

    # explicit activation from the common page
    page.get_by_role("link", name="‹ Playback target").click()
    expect(dl).to_contain_text(RX)
    click(page, "Use UPnP/DLNA")
    expect(page.locator(".flash")).to_contain_text(f"UPnP/DLNA is active now: plays on {RX}.")
    expect(page.locator("#target-system")).to_have_text("UPnP/DLNA")
    assert backend(page) == "dlna"
    expect(page.get_by_role("button", name="Use Lyrion")).to_be_visible()
    no_overflow(page); axe_ok(page, "target-dlna-active"); shot(page, "target-04-dlna-active-mobile-light")
    expect(hero.locator("#live-backend")).to_have_text("UPnP/DLNA", timeout=10000)
    expect(hero.locator("#live-target")).to_have_text(RX)
    assert hero.evaluate("window.__marker") == 42, "status must update live, not reload"
    assert "uuid:" not in hero.locator("main").inner_text()
    shot(hero, "target-05-dashboard-dlna-mobile-light")
    page.goto(BASE + "/settings")
    expect(page.locator('.settings-list a[href="/settings/target"]')).to_contain_text(f"UPnP/DLNA · {RX}")

    # Lyrion view while UPnP/DLNA plays: the saved player is the ONE preselected choice; saving another switches nothing
    page.goto(BASE + "/settings/lyrion")
    expect(page.get_by_text(f"Lyrion is not active – UPnP/DLNA plays on {RX}.")).to_be_visible()
    first = checked(page)
    assert len(first) == 1 and first[0].endswith(":02:00:00:00:00:01"), first
    page.locator("label.choice", has_text="lab-player2").click()
    expect(page.locator(".pending-note")).to_be_visible()
    click(page, "Save target")
    expect(page.locator(".flash")).to_contain_text("Saved for Lyrion. Nothing switched")
    assert backend(page) == "dlna"
    shot(page, "target-06-lyrion-saved-not-active-mobile-light")
    page.locator("label.choice", has_text="lab-player1").click()                       # back to the wizard's player
    click(page, "Save target")
    assert backend(page) == "dlna" and checked(page) == first

    # activation of Lyrion from the Lyrion view itself
    click(page, "Use Lyrion")
    expect(page.locator(".flash")).to_contain_text("Lyrion is active now: plays on lab-player1.")
    assert backend(page) == "lyrion"
    expect(page.get_by_text("Lyrion is active.")).to_be_visible()
    expect(hero.locator("#live-backend")).to_have_text("Lyrion", timeout=10000)
    expect(hero.locator("#live-target")).to_have_text("lab-player1")
    assert hero.evaluate("window.__marker") == 42
    c.close()
    assert not errors, errors


def test_02_german_dark_desktop_and_narrow_phone(chromium):
    errors = []
    c, page = login(chromium, errors, **DESKTOP)
    page.goto(BASE + "/settings/appearance")
    page.get_by_label("Language").select_option("de"); page.get_by_role("button", name="Save").click()
    try:
        for scheme, size, label in (("dark", DESKTOP, "desktop-dark"), ("light", NARROW, "320-light"), ("dark", MOBILE, "mobile-dark")):
            cc, p = login(chromium, errors, scheme=scheme, **size)
            p.goto(BASE + "/settings/target")
            expect(p.get_by_role("heading", name="Wiedergabeziel", level=1)).to_be_visible()
            expect(p.get_by_role("heading", name="Jetzt aktiv")).to_be_visible()
            expect(p.locator("#target-system")).to_have_text("Lyrion")
            expect(p.get_by_role("button", name="UPnP/DLNA verwenden")).to_be_visible()
            if label == "desktop-dark":                                   # the two systems side by side, equal width
                boxes = p.evaluate("[...document.querySelectorAll('.system-card')].map(c => c.getBoundingClientRect()).map(r => [Math.round(r.top), Math.round(r.width)])")
                assert len(boxes) == 2 and boxes[0] == boxes[1], boxes
                p.locator("details.tech summary").click()
                expect(p.get_by_text("Beide Systeme behalten ihre Einstellungen beim Umschalten.", exact=False)).to_be_visible()
            no_overflow(p); axe_ok(p, f"target-de-{label}"); shot(p, f"target-07-de-{label}")
            p.goto(BASE + "/")
            expect(p.locator("#live-backend")).to_have_text("Lyrion")
            expect(p.get_by_text("Wiedergabesystem")).to_be_visible()
            no_overflow(p); shot(p, f"target-08-dashboard-de-{label}")
            for path in ("/settings/dlna", "/settings/lyrion"):
                p.goto(BASE + path)
                expect(p.get_by_role("link", name="‹ Wiedergabeziel")).to_be_visible()
                no_overflow(p); axe_ok(p, f"target-de-{label}-{path.rsplit('/', 1)[1]}")
            shot(p, f"target-09-de-lyrion-{label}")
            cc.close()
    finally:
        page.goto(BASE + "/settings/appearance")
        page.get_by_label("Sprache").select_option("en"); page.get_by_role("button", name="Speichern").click()
    c.close()
    assert not errors, errors


LMS = "http://lms:9000/jsonrpc.js"            # the LAB Lyrion server of this compose project (never a real one)
P1, P2 = "02:00:00:00:00:01", "02:00:00:00:00:02"
NAMES = {P1: "lab-player1", P2: "lab-player2"}


def lms(player, *cmd):
    import urllib.request
    body = json.dumps({"id": 1, "method": "slim.request", "params": [player, list(cmd)]}).encode()
    with urllib.request.urlopen(urllib.request.Request(LMS, body, {"Content-Type": "application/json"}), timeout=10) as r:
        return json.loads(r.read())


def wait_list(page, has_group: bool, timeout=30):
    import time
    for _ in range(timeout):
        page.goto(BASE + "/settings/lyrion")
        if (page.locator("label.choice", has_text="Synchronised group").count() > 0) == has_group:
            return
        time.sleep(1)
    raise AssertionError(f"group present={not has_group} after {timeout}s")


def test_03_saved_group_that_was_dissolved_is_shown_as_a_saved_name(chromium):
    """0.3.17-dev, the live finding of 0.3.16-dev: a target saved as a group whose group no longer exists in that form. Both pages
    must say the same thing: the saved NAME as such, today's mapping separately, nothing preselected, nothing switched."""
    errors = []
    c, page = login(chromium, errors, **MOBILE)
    try:
        lms(P1, "sync", P2)                                                   # lab-player2 joins lab-player1's group
        wait_list(page, True)
        group = page.locator("label.choice", has_text="Synchronised group").first
        gname = group.locator("strong").inner_text()
        gid = group.locator("input").get_attribute("value").split(":", 1)[1]
        group.click()
        click(page, "Save target")
        assert checked(page) == [f"group:{gid}"]
        lms(P2, "sync", "-")                                                  # the group is dissolved (as the owner's was re-formed)
        wait_list(page, False)
        assert checked(page) == []                                            # no guess, no wrong group
        note = page.locator(".target-note")
        expect(note).to_contain_text(f"Saved target: {gname} (saved name)")
        expect(note).to_contain_text(f"Today this ID is the player “{NAMES[gid]}”.")
        expect(note).to_contain_text("Nothing is preselected")
        expect(page.locator(".saved-mark")).to_have_text(["saved ID"])
        assert backend(page) == "lyrion" and status(page)["playback"]["target_label"] == gname   # nothing changed
        no_overflow(page); axe_ok(page, "target-stale-lyrion"); shot(page, "target-10-stale-name-lyrion-mobile-light")
        page.goto(BASE + "/settings/target")
        card = page.locator(".system-card", has=page.get_by_role("heading", name="Lyrion"))
        expect(card).to_contain_text(f"{gname} (saved name)")
        expect(card).to_contain_text(f"Today this ID is the player “{NAMES[gid]}”.")
        expect(card).to_contain_text("As of ")
        expect(page.locator("#target-name")).to_contain_text(f"{gname} (saved name)")      # "Active now" says the same (Lyrion active)
        no_overflow(page); axe_ok(page, "target-stale-overview"); shot(page, "target-11-stale-name-overview-mobile-light")
        page.goto(BASE + "/")
        expect(page.locator("#live-target")).to_have_text(gname)
        expect(page.locator("#live-target-note")).to_have_text("(saved name)")
        page.wait_for_timeout(2500)                                           # one live poll later the note is still right
        expect(page.locator("#live-target-note")).to_be_visible()
        no_overflow(page); shot(page, "target-14-stale-name-dashboard-mobile-light")
        cd, pd = login(chromium, errors, scheme="dark", **DESKTOP)            # German, dark, desktop (language per device: set and reset)
        pd.goto(BASE + "/settings/appearance"); pd.get_by_label("Language").select_option("de"); pd.get_by_role("button", name="Save").click()
        try:
            pd.goto(BASE + "/settings/lyrion")
            expect(pd.locator(".target-note")).to_contain_text(f"Gespeichertes Ziel: {gname} (gespeicherter Name)")
            expect(pd.locator(".target-note")).to_contain_text(f"Heute gehört diese ID zum Player „{NAMES[gid]}“.")
            no_overflow(pd); axe_ok(pd, "target-stale-de"); shot(pd, "target-12-stale-name-lyrion-de-desktop-dark")
            pd.goto(BASE + "/settings/target")
            expect(pd.locator(".system-card").first).to_contain_text("(gespeicherter Name)")
            shot(pd, "target-13-stale-name-overview-de-desktop-dark")
        finally:
            pd.goto(BASE + "/settings/appearance"); pd.get_by_label("Sprache").select_option("en"); pd.get_by_role("button", name="Speichern").click()
            cd.close()
    finally:                                                                  # leave the lab as found: no group, lab-player1 saved
        lms(P2, "sync", "-")
        page.goto(BASE + "/settings/lyrion")
        page.locator("label.choice", has_text="lab-player1").last.click()      # players are listed after groups
        click(page, "Save target")
    assert checked(page) == [f"player:{P1}"] and page.locator(".target-note").count() == 0
    c.close()
    assert not errors, errors
