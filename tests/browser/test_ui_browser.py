"""BROWSER (real Chromium + Firefox via Playwright) against the appliance container (real service + WebUI, SIMULATED phone, REAL lab LMS).
Checks what HTTP tests cannot: KEYBOARD-ONLY setup, focus visibility, skip link, error focus for screen readers, the accessibility tree,
rendering at phone and desktop widths, light/dark, JavaScript live updates, CSP/console errors, horizontal overflow, an automated WCAG
audit (axe-core), and HTTPS with the device's local CA: trusted by WebKit after installing the CA in the (disposable) container's system
store - the documented Linux trust step - and refused by Chromium, whose NSS store does not have it (no exceptions anywhere).
Screenshots: reports/screenshots/. Not a substitute for a manual screen-reader test or real phone browsers."""
import json
import os
import time
import urllib.request

import pytest
from playwright.sync_api import Error as PwError
from playwright.sync_api import expect, sync_playwright

BASE = os.environ.get("BASE_URL", "http://hifi-bridge.local:8080")
HTTPS = os.environ.get("HTTPS_URL", "https://hifi-bridge.local:8443")
SIM = os.environ.get("SIM_URL", "http://appliance:8099")
NET = os.environ.get("NET_URL", "http://appliance:8098")                       # SIMULATED radio/Ethernet of the lab appliance
SHOTS = "/work/reports/screenshots"
PW = "a good long passphrase"
MOBILE = dict(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
DESKTOP = dict(viewport={"width": 1280, "height": 860})
AUDITS: dict = {}
STATE: dict = {}


def sim(action):
    with urllib.request.urlopen(f"{SIM}/{action}", timeout=10) as r:
        return json.loads(r.read())


@pytest.fixture(scope="module")
def pw():
    os.makedirs(SHOTS, exist_ok=True)
    with sync_playwright() as p:
        yield p


@pytest.fixture(scope="module")
def chromium(pw):
    b = pw.chromium.launch(); yield b; b.close()


def new_page(browser, errors, scheme="light", **ctx):
    c = browser.new_context(color_scheme=scheme, locale="en-US", **ctx)
    page = c.new_page()
    page.on("console", lambda m: errors.append(f"console {m.type}: {m.text}") if m.type in ("error", "warning") else None)
    page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
    return c, page


def no_overflow(page):
    w = page.evaluate("[document.documentElement.scrollWidth, window.innerWidth]")
    assert w[0] <= w[1], f"horizontal overflow {w} on {page.url}"


def axe_ok(page, name):
    from axe_playwright_python.sync_playwright import Axe
    r = Axe().run(page)
    bad = [v for v in r.response["violations"] if v.get("impact") in ("serious", "critical")]
    AUDITS[name] = [{"id": v["id"], "impact": v["impact"], "nodes": len(v["nodes"])} for v in r.response["violations"]]
    assert not bad, (name, [(v["id"], v["impact"], v["help"]) for v in bad])


def shot(page, name):
    page.screenshot(path=f"{SHOTS}/{name}.png", full_page=True)


def submit(page):
    """Press Enter on the focused control and wait for the resulting navigation (PRG redirect)."""
    with page.expect_navigation():
        page.keyboard.press("Enter")


def tab_to(page, selector, max_tabs=40):
    """Reach an element with the Tab key only; asserts it is reachable and that focus is VISIBLE (outline drawn)."""
    for _ in range(max_tabs):
        page.keyboard.press("Tab")
        if page.evaluate("(s) => document.activeElement && document.activeElement.matches(s)", selector):
            style = page.evaluate("() => { const s = getComputedStyle(document.activeElement); return [s.outlineStyle, s.outlineWidth]; }")
            assert style[0] != "none" and style[1] != "0px", f"focus not visible on {selector}: {style}"
            return
    raise AssertionError(f"{selector} not reachable by keyboard on {page.url}")


def test_01_keyboard_only_setup_with_error_focus_and_skip_link(chromium):
    errors = []
    code = open("/appliance-data/setup-code.txt").read().strip()
    ctx, page = new_page(chromium, errors, **MOBILE)
    page.goto(BASE + "/")
    expect(page).to_have_url(BASE + "/setup")
    page.keyboard.press("Tab")                                                  # first Tab: the skip link
    assert page.evaluate("document.activeElement.className") == "skip"
    no_overflow(page); axe_ok(page, "setup"); shot(page, "01-setup-mobile-light")
    # wrong code first: the error must be announced (role=alert) and receive focus
    tab_to(page, 'input[name="code"]'); page.keyboard.type("AAAA-BBBB-CCCC")
    tab_to(page, 'input[name="password"]'); page.keyboard.type(PW)
    tab_to(page, 'input[name="confirm"]'); page.keyboard.type(PW)
    submit(page)
    assert page.evaluate("document.activeElement.getAttribute('role')") == "alert"
    assert "Wrong setup code" in page.evaluate("document.activeElement.textContent")
    tab_to(page, 'input[name="code"]'); page.keyboard.type(code.lower())
    tab_to(page, 'input[name="password"]'); page.keyboard.type(PW)
    tab_to(page, 'input[name="confirm"]'); page.keyboard.type(PW)
    submit(page)
    # the network step (DECISIONS #122): the lab appliance has no Ethernet link and no hotspot credentials yet (SIMULATED radio)
    expect(page).to_have_url(BASE + "/setup/network")
    expect(page.locator("h1")).to_have_text("Home network")
    expect(page.locator('form[action="/setup/network/wifi"]')).to_be_visible()
    no_overflow(page); axe_ok(page, "wizard-network-offline"); shot(page, "01b-wizard-network-offline-mobile-light")
    urllib.request.urlopen(NET + "/ethernet/on", timeout=5).read()                # plug in the (simulated) cable and look again
    for _ in range(30):                                                         # the agent observes the link once per second
        page.reload()
        if page.locator(".net-online").count():
            break
        time.sleep(0.5)
    expect(page.locator(".net-online")).to_contain_text("Connected via Ethernet as 192.168.1.20")
    expect(page.locator("details.net-more summary")).to_have_text("Set up Wi-Fi anyway")
    no_overflow(page); axe_ok(page, "wizard-network-ethernet"); shot(page, "01c-wizard-network-ethernet-mobile-light")
    tab_to(page, 'a.button.primary[href="/setup/bluetooth"]'); submit(page)
    urllib.request.urlopen(NET + "/ethernet/off", timeout=5).read()
    expect(page).to_have_url(BASE + "/setup/bluetooth")
    tab_to(page, 'input[name="device_name"]'); page.keyboard.press("Control+A"); page.keyboard.type("Wohnzimmer"); submit(page)
    expect(page).to_have_url(BASE + "/setup/playback")
    no_overflow(page); axe_ok(page, "playback"); shot(page, "02a-playback-mobile-light")
    tab_to(page, 'a.button.choice[href="/setup/lyrion"]'); submit(page)
    expect(page).to_have_url(BASE + "/setup/lyrion")
    no_overflow(page); axe_ok(page, "lyrion"); shot(page, "02-lyrion-mobile-light")
    # the Lyrion step leads back to the wizard's network step; the network settings stay reachable before the wizard is finished
    # (review N-1) and lead back to the step shown last
    tab_to(page, 'a[href="/setup/network"]'); submit(page)
    expect(page).to_have_url(BASE + "/setup/network")
    page.goto(BASE + "/settings/network")
    expect(page.locator("h1")).to_have_text("Network")
    expect(page.locator('form[action="/settings/network/wifi"]')).to_be_visible()
    no_overflow(page); axe_ok(page, "network-during-setup"); shot(page, "02b-network-during-setup-mobile-light")
    tab_to(page, 'a[href="/setup/network"]'); submit(page)
    expect(page).to_have_url(BASE + "/setup/network")
    page.goto(BASE + "/setup/lyrion")
    tab_to(page, "form.server button.choice"); submit(page)     # real UDP discovery of the lab LMS
    expect(page).to_have_url(BASE + "/setup/target")
    tab_to(page, 'input[name="target_player"]')
    for _ in range(8):                                                          # arrow keys move within the radio group
        if "lab-player1" in page.evaluate("document.activeElement.closest('label').textContent"):
            break
        page.keyboard.press("ArrowDown")
    page.keyboard.press("Space")
    no_overflow(page); axe_ok(page, "target"); shot(page, "03-target-mobile-light")
    tab_to(page, "button.primary"); submit(page)
    expect(page).to_have_url(BASE + "/setup/finish")
    tab_to(page, 'form[action="/setup/finish"] button'); submit(page)
    expect(page).to_have_url(BASE + "/")
    STATE["storage"] = ctx.storage_state()
    ctx.close()
    assert not errors, errors


def test_02_dashboard_live_updates_accessibility_tree_and_pairing(chromium):
    errors = []
    ctx, page = new_page(chromium, errors, storage_state=STATE["storage"], **MOBILE)
    page.goto(BASE + "/")
    expect(page.locator("#live-headline")).to_have_text("Ready")
    brand = page.locator(".brand").text_content()                              # DOM text (CSS shows the device line in small caps)
    assert "Hi-Fi Bridge" in brand and "Wohnzimmer" in brand                    # product and device name, separately
    no_overflow(page); axe_ok(page, "dashboard-ready"); shot(page, "04-dashboard-ready-mobile-light")
    tree = page.locator("main").aria_snapshot()
    for needle in ('heading "Ready" [level=1]', 'heading "Pair a phone" [level=2]', 'button "Allow pairing for 5 minutes"',
                   'button "Play test sound"'):
        assert needle in tree, (needle, tree)
    assert 'navigation "Main navigation"' in page.locator("header").aria_snapshot()
    marker = page.evaluate("window.__marker = Math.random()")
    sim("connect"); sim("metadata"); sim("play")
    expect(page.locator("#live-headline")).to_have_text("Playing", timeout=15000)
    expect(page.locator("#live-now")).to_have_text("Lab Band - Lab Song", timeout=10000)
    assert page.evaluate("window.__marker") == marker, "page must update live, not reload"
    shot(page, "05-dashboard-playing-mobile-light")
    tab_to(page, 'form[action="/pairing/open"] button'); submit(page)
    cd = page.locator("#live-pairing")
    expect(cd).to_be_visible()
    first = cd.inner_text(); time.sleep(2.2)
    assert cd.inner_text() != first, "countdown should tick"
    ticked = cd.inner_text()                                                    # review M6: guests must be told the DEVICE name
    assert "Wohnzimmer" in ticked and "Hi-Fi Bridge" not in ticked, ticked
    shot(page, "06-pairing-open-mobile-light")
    page.get_by_role("button", name="Stop pairing").click()
    ctx.close()
    assert not errors, errors


def test_03_settings_overview_and_sections_on_a_phone(chromium):
    errors = []
    ctx, page = new_page(chromium, errors, storage_state=STATE["storage"], **MOBILE)
    page.goto(BASE + "/settings")
    links = page.locator(".settings-list a")
    assert links.count() == 11                                                  # ONE "Playback target" entry (Lyrion | UPnP/DLNA)
    assert [links.nth(i).get_attribute("href") for i in range(11)] == [f"/settings/{n}" for n in (
        "target", "playback", "bluetooth", "access", "mqtt", "logging", "appearance", "security", "network", "update", "backup")]
    expect(links.nth(0)).to_contain_text("Playback target")
    expect(links.nth(0)).to_contain_text("Lyrion ·")                            # Lyrion is active after the wizard
    no_overflow(page); axe_ok(page, "settings"); shot(page, "07-settings-overview-mobile-light")
    for name, path in (("access", "/settings/access"), ("mqtt", "/settings/mqtt"), ("logging", "/settings/logging")):
        page.goto(BASE + path)
        expect(page.get_by_role("link", name="‹ Settings")).to_be_visible()
        no_overflow(page); axe_ok(page, f"settings-{name}"); shot(page, f"07-settings-{name}-mobile-light")
    for name, path in (("target", "/settings/target"), ("lyrion", "/settings/lyrion"), ("dlna", "/settings/dlna")):
        page.goto(BASE + path)
        back = "‹ Settings" if name == "target" else "‹ Playback target"     # detail views lead back to the common page
        expect(page.get_by_role("link", name=back)).to_be_visible()
        no_overflow(page); axe_ok(page, f"settings-{name}"); shot(page, f"07-settings-{name}-mobile-light")
    page.goto(BASE + "/settings/dlna")                                          # nothing is sent until "Search now"
    expect(page.get_by_text("UPnP/DLNA is not active")).to_be_visible()
    expect(page.get_by_role("button", name="Search now")).to_be_visible()
    mqtt_tree = page.goto(BASE + "/settings/mqtt") and page.locator("main").aria_snapshot()
    assert 'checkbox "Allow opening the pairing window via MQTT"' in mqtt_tree and "[checked]" not in mqtt_tree.split("pairing window via MQTT")[1][:20]
    for path, name in (("/pairing", "pairing"), ("/diagnostics", "diagnostics"), ("/system", "system"), ("/trust", "trust")):
        page.goto(BASE + path); no_overflow(page); axe_ok(page, name); shot(page, f"07-{name}-mobile-light")
    page.goto(BASE + "/diagnostics")                                             # authenticated fetch -> blob, not a navigation download
    with page.expect_download() as dl:
        page.get_by_role("link", name="Download").click()
    assert dl.value.url.startswith("blob:") and dl.value.suggested_filename == "bridge-diagnostics.json"
    assert "audio_capture" in json.load(open(dl.value.path()))
    page.goto(BASE + "/system")
    expect(page.get_by_role("heading", name="Last 2 hours")).to_be_visible()      # trend card; graphs need >= 2 samples (30 s apart)
    graphs = page.locator("figure.spark svg[role=img]").count()
    assert graphs in (0, 3) and (graphs == 3 or page.locator(".sparks p.muted").count() == 3)
    man = page.evaluate("async () => { const l = document.querySelector('link[rel=manifest]'); const r = await fetch(l.href); "
                        "const m = await r.json(); const i = await fetch(m.icons[0].src); return [r.status, m.display, i.status]; }")
    assert man == [200, "standalone", 200]
    ctx.close()
    assert not errors, errors


def test_03b_themes_are_per_browser_strict_and_readable(chromium):
    """Spectrum/Classic/imported theme in the real browser under the real CSP; the app judges the same theme files."""
    errors = []
    with open("/work/brand/theme-vectors.json") as f:
        vectors = json.load(f)
    ctx, page = new_page(chromium, errors, storage_state=STATE["storage"], accept_downloads=True, **MOBILE)
    other_ctx, other = new_page(chromium, errors, storage_state=STATE["storage"], **MOBILE)
    page.goto(BASE + "/settings/appearance")

    def css(name, p=page):
        return p.evaluate("n => getComputedStyle(document.documentElement).getPropertyValue(n).trim()", name)

    def family():
        return page.evaluate("document.documentElement.getAttribute('data-family')")

    def heading_font():
        return page.evaluate("getComputedStyle(document.querySelector('h1')).fontFamily")

    expect(page.locator("#browser-theme")).to_be_visible()
    assert (family(), css("--accent"), css("--bg")) == ("spectrum", "#4a4bc4", "#f4f6fb")
    assert "Palatino" not in heading_font()
    assert page.locator(".brand svg.mark").is_visible()
    for text in vectors["valid"]:
        assert "theme" in page.evaluate("t => window.hbTheme.parse(t)", text), text[:80]
    for why, text in vectors["invalid"].items():
        assert "error" in page.evaluate("t => window.hbTheme.parse(t)", text), why
    for look in ("spectrum", "classic"):
        page.select_option("#theme-family", look)
        for mode in ("light", "dark"):
            page.select_option("#theme-mode", mode)
            no_overflow(page); axe_ok(page, f"theme-{look}-{mode}"); shot(page, f"21-theme-{look}-{mode}-mobile")
    assert "Palatino" in heading_font() and css("--accent") == "#d2ac63"
    page.reload()                                                              # persisted in this browser only
    assert (family(), css("--bg")) == ("classic", "#111113")
    other.goto(BASE + "/")
    assert css("--bg", other) == "#f4f6fb"

    custom = json.loads(vectors["valid"][0])
    custom["name"], custom["dark"]["accent"] = "Mine", "#67e8f9"
    custom_text = json.dumps(custom)

    def upload(text):
        page.set_input_files("#theme-file", files=[{"name": "t.json", "mimeType": "application/json", "buffer": text.encode()}])

    upload(vectors["invalid"]["injection"])
    expect(page.locator("#theme-status")).to_contain_text("not allowed")
    upload(vectors["invalid"]["unreadable text"])
    expect(page.locator("#theme-status")).to_contain_text("hard to read")
    upload(vectors["invalid"]["too large"])
    expect(page.locator("#theme-status")).to_contain_text("too large")
    assert family() == "classic"
    upload(custom_text)
    expect(page.locator("#theme-status")).to_have_text("Theme imported.")
    assert (family(), css("--accent")) == ("custom", "#67e8f9")
    page.reload()
    assert (family(), css("--accent")) == ("custom", "#67e8f9")
    page.select_option("#theme-mode", "light")
    assert css("--accent") == custom["light"]["accent"]
    with page.expect_download() as download:
        page.click("#theme-export")
    with open(download.value.path()) as f:
        assert json.load(f) == custom
    page.click("#theme-reset")
    assert (family(), css("--accent")) == ("spectrum", "#4a4bc4")
    page.evaluate("localStorage.setItem('hb-theme', '{\"family\":\"custom\",\"custom\":\"{\"}')")
    page.reload()                                                              # a damaged entry means the default
    assert family() == "spectrum" and page.evaluate("document.querySelector('#theme-family option[value=custom]').disabled")
    page.set_viewport_size({"width": 320, "height": 700})
    no_overflow(page); shot(page, "22-theme-card-320px")
    ctx.close(); other_ctx.close()
    assert not errors, errors


def test_04_dark_desktop_layout_and_german(chromium):
    errors = []
    for scheme, size, label in (("dark", MOBILE, "mobile-dark"), ("dark", DESKTOP, "desktop-dark"), ("light", DESKTOP, "desktop-light")):
        c, p = new_page(chromium, errors, scheme=scheme, storage_state=STATE["storage"], **size)
        p.goto(BASE + "/")
        expect(p.locator("#live-headline")).to_have_text("Playing", timeout=10000)
        bg = p.evaluate("getComputedStyle(document.body).backgroundColor")
        assert (bg == "rgb(17, 24, 39)") == (scheme == "dark"), (scheme, bg)        # Spectrum dark
        no_overflow(p); axe_ok(p, f"dashboard-{label}"); shot(p, f"08-dashboard-{label}")
        if label == "desktop-light":
            cards = p.evaluate("[...document.querySelectorAll('.grid.three > .card')].map(c => Math.round(c.getBoundingClientRect().top))")
            assert len(cards) == 4 and len(set(cards[:3])) == 1, cards                    # three cards in one row, system strip below
            p.goto(BASE + "/settings"); shot(p, "09-settings-desktop-light")
            p.goto(BASE + "/diagnostics"); shot(p, "09-diagnostics-desktop-light")
            p.goto(BASE + "/settings/appearance")
            p.get_by_label("Language").select_option("de"); p.get_by_role("button", name="Save").click()
            p.goto(BASE + "/"); expect(p.locator("#live-headline")).to_have_text("Spielt", timeout=10000); shot(p, "10-dashboard-desktop-light-de")
            p.goto(BASE + "/settings/appearance"); p.get_by_label("Sprache").select_option("en"); p.get_by_role("button", name="Speichern").click()
        c.close()
    sim("pause"); sim("disconnect")
    assert not errors, errors


def test_05_https_trusted_after_installing_the_local_ca_refused_without_it(pw, chromium):
    import subprocess
    # Documented Linux trust step (trust page, "Linux" 3): copy the CA into the system store. Done in this disposable container only.
    subprocess.run(["cp", "/appliance-data/certs/ca.crt", "/usr/local/share/ca-certificates/hifi-bridge-local-ca.crt"], check=True)
    subprocess.run(["update-ca-certificates"], check=True, capture_output=True)
    wk = pw.webkit.launch()
    try:
        page = wk.new_page()
        page.goto(HTTPS + "/trust")                                   # NO ignore_https_errors: the installed CA is the only trust
        expect(page.get_by_role("heading", level=1)).to_have_text("Trust this device")
        fp = page.locator("#ca-fp").inner_text()
        assert len(fp) == 95 and fp.count(":") == 31
        shot(page, "11-trust-https-webkit")
    finally:
        wk.close()
    c = chromium.new_context()
    with pytest.raises(PwError) as e:
        c.new_page().goto(HTTPS + "/trust")
    assert "ERR_CERT_AUTHORITY_INVALID" in str(e.value)               # CA not in Chromium's NSS store -> refused, never accepted silently
    c.close()
    with open(f"{SHOTS}/axe-results.json", "w") as fh:
        json.dump(AUDITS, fh, indent=1, sort_keys=True)


def test_06_device_switch_and_the_mp3_only_playback_page(chromium):
    errors = []
    ctx, page = new_page(chromium, errors, storage_state=STATE["storage"], **MOBILE)
    page.goto(BASE + "/")                                                       # the language the earlier tests left
    page.locator('form[action="/lang"] button[value="en"]').click() if page.locator('form[action="/lang"] button[value="en"]').count() else None
    sim("connect")
    page.goto(BASE + "/pairing")
    german = page.locator("html").get_attribute("lang") == "de"
    state = "Deaktiviert – kann sich nicht verbinden" if german else "Switched off – cannot connect"
    row = page.locator("li.device").first
    name = row.locator('input[name="label"]')
    sw = row.locator('form[action="/devices/enabled"] button[role="switch"]')
    rename = row.locator("button.rename-toggle")
    forget = row.locator('form[action="/devices/remove"] button')
    assert not name.is_visible() and not row.locator("code.mac").is_visible(), "name field and address are details, closed by default"
    assert sw.is_visible() and rename.is_visible() and forget.is_visible(), "switch and both icon buttons are in the row"
    assert sw.get_attribute("aria-checked") == "true" and rename.get_attribute("aria-expanded") == "false"
    assert row.bounding_box()["height"] < 70, f"a phone row must be compact, got {row.bounding_box()['height']}px"
    for b in (sw, rename, forget):                                                  # touch targets and the row staying on one line
        box = b.bounding_box(); assert box["width"] >= 40 and box["height"] >= 40, box
        assert abs(box["y"] + box["height"] / 2 - (row.bounding_box()["y"] + 30)) < 30
    # keyboard only: the switch, then rename, then forget are reached by Tab; Enter on rename opens the field with focus in it
    sw.focus()
    page.keyboard.press("Tab")
    assert page.evaluate("document.activeElement.className").startswith("icon rename-toggle")
    page.keyboard.press("Enter")
    assert rename.get_attribute("aria-expanded") == "true" and page.evaluate("document.activeElement.name") == "label"
    assert name.is_visible() and name.bounding_box()["width"] > 100 and row.locator("code.mac").is_visible()
    page.keyboard.press("Escape")
    assert not name.is_visible() and page.evaluate("document.activeElement.className").startswith("icon rename-toggle")
    rename.click()
    no_overflow(page); axe_ok(page, "pairing-rename-open"); shot(page, "19-pairing-rename-open-mobile")
    name.fill("Kitchen phone")
    page.keyboard.press("Enter")                                              # Enter in the field saves, as with any form
    expect(page.locator("li.device strong").first).to_have_text("Kitchen phone")
    row = page.locator("li.device").first
    forget = row.locator('form[action="/devices/remove"] button')
    page.once("dialog", lambda d: d.dismiss())                                 # forgetting always asks first
    forget.click()
    assert page.locator("li.device strong").first.inner_text() == "Kitchen phone", "a dismissed confirmation forgets nothing"
    no_overflow(page); axe_ok(page, "pairing-switch"); shot(page, "15-pairing-device-switch-mobile")
    sw = row.locator('form[action="/devices/enabled"] button[role="switch"]')
    page.once("dialog", lambda d: d.accept())
    sw.click()
    expect(page.locator("li.device").first).to_contain_text(state)
    sw = page.locator('li.device form[action="/devices/enabled"] button[role="switch"]')
    assert sw.get_attribute("aria-checked") == "false"
    assert sim("connect")["status"]["bridge"]["bluetooth_connection"] == "disconnected", "a switched-off phone must not connect"
    no_overflow(page); axe_ok(page, "pairing-switched-off"); shot(page, "16-pairing-switched-off-mobile")
    sw.click()                                                                  # switching on needs no confirmation
    expect(page.locator('li.device form[action="/devices/enabled"] button[role="switch"]')).to_have_attribute("aria-checked", "true")
    expect(page.locator("li.device strong").first).to_have_text("Kitchen phone")     # the name survived off and on
    page.set_viewport_size({"width": 1000, "height": 800})
    no_overflow(page); shot(page, "18-pairing-device-switch-wide")
    page.goto(BASE + "/settings/playback")
    assert page.locator('select[name="stream_format"]').count() == 0 and page.locator('input[name="icy_mp3"]').count() == 1
    expect(page.locator("main")).to_contain_text("MP3 320 kbit/s")
    no_overflow(page); axe_ok(page, "settings-playback-mp3-only"); shot(page, "17-settings-playback-mp3-only-mobile")
    ctx.close()
    assert not errors, errors


def test_06b_header_and_phone_rows_stay_compact_on_the_narrowest_phones(chromium):
    errors = []
    for width in (320, 360):
        ctx, page = new_page(chromium, errors, storage_state=STATE["storage"], viewport={"width": width, "height": 700},
                             device_scale_factor=2, is_mobile=True, has_touch=True)
        for path in ("/", "/pairing", "/settings", "/diagnostics"):
            page.goto(BASE + path)
            no_overflow(page)
            top = page.locator("header.top").bounding_box()
            assert top["height"] <= 110, f"{path} at {width}px: the header takes {top['height']}px"
            links = page.locator("header nav.nav a")
            ys = {round(links.nth(i).bounding_box()["y"]) for i in range(links.count())}
            assert len(ys) == 1, f"{path} at {width}px: the navigation must stay on one row, got {sorted(ys)}"
            assert page.evaluate("getComputedStyle(document.querySelector('header.top')).position") == "static", "no sticky header on a phone"
        page.goto(BASE + "/pairing")
        row = page.locator("li.device").first
        assert row.bounding_box()["height"] < (100 if width < 340 else 80) and row.bounding_box()["width"] <= width, row.bounding_box()   # at 320 px a longer name wraps to two lines
        for b in row.locator("button:visible").all():
            box = b.bounding_box(); assert box["x"] + box["width"] <= width and box["width"] >= 38, box
        axe_ok(page, f"pairing-{width}"); shot(page, f"20-pairing-{width}px")
        ctx.close()
    assert not errors, errors


def test_07_level_settings_meter_and_the_mqtt_opt_ins(chromium):
    errors = []
    ctx, page = new_page(chromium, errors, storage_state=STATE["storage"], **MOBILE)
    page.goto(BASE + "/settings/playback")
    assert page.locator('input[name="bridge_gain_db"]').input_value() == "0"
    assert not page.locator('input[name="audio_meter"]').is_checked()
    page.locator('input[name="audio_meter"]').check()
    page.locator('input[name="bridge_gain_db"]').fill("-3")
    page.locator('form[action="/settings/playback"] button').click()
    sim("connect"); sim("play")
    page.wait_for_timeout(11500)                                              # one full 10 s window of the simulated tone
    page.goto(BASE + "/settings/playback")
    expect(page.locator("main")).to_contain_text("dBFS")
    no_overflow(page); axe_ok(page, "settings-playback-meter"); shot(page, "19-settings-playback-meter-mobile")
    page.locator('input[name="audio_meter"]').uncheck()
    page.locator('input[name="bridge_gain_db"]').fill("0")
    page.locator('form[action="/settings/playback"] button').click()
    sim("disconnect")
    page.goto(BASE + "/settings/mqtt")
    for name in ("mqtt_allow_devices", "mqtt_expose_pairing_code"):
        box = page.locator(f'input[name="{name}"]')
        assert box.is_visible() and not box.is_checked()
    no_overflow(page); axe_ok(page, "settings-mqtt-optins"); shot(page, "20-settings-mqtt-optins-mobile")
    ctx.close()
    assert not errors, errors
