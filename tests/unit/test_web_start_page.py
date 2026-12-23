"""The static start page of the web build (app/web): names, start screen and its agreement with the brand sources."""
import json
import pathlib
import re
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parents[2]
WEB = ROOT / "app/web"
PAGE = (WEB / "index.html").read_text()


def test_names_and_descriptions():
    assert "<title>Hi-Fi Bridge</title>" in PAGE
    manifest = json.loads((WEB / "manifest.json").read_text())
    assert manifest["name"] == manifest["short_name"] == "Hi-Fi Bridge"
    for text in (PAGE, (WEB / "manifest.json").read_text()):
        for old in ("Wiedergabeziel", "Vorschau", "prototype"):
            assert old not in text
    assert "title: 'Hi-Fi Bridge'" in (ROOT / "app/lib/src/status_page/web_config_app.dart").read_text()


def test_start_screen_fits_the_csp_and_has_a_way_on_without_javascript():
    assert "<style" not in PAGE and " style=" not in PAGE
    assert re.findall(r"<script[^>]*>", PAGE) == ['<script src="flutter_bootstrap.js" async>']
    assert not re.search(r"\son\w+=", PAGE) and "http://" not in PAGE and "https://" not in PAGE
    assert "<noscript>" in PAGE and 'href="/"' in PAGE
    assert 'getElementById("splash")' in (WEB / "flutter_bootstrap.js").read_text() and 'id="splash"' in PAGE


def test_a_failed_start_offers_retry_and_the_classic_pages_without_any_script():
    stuck = PAGE[PAGE.index('<div id="stuck"'):PAGE.index("</div>", PAGE.index('<div id="stuck"'))]
    assert re.findall(r'href="([^"]*)"', stuck) == ["", "/"] and 'lang="en"' in stuck
    css = (WEB / "splash.css").read_text()
    assert "visibility: hidden; animation: stuck 0s linear 30s forwards" in css and "@keyframes stuck { to { visibility: visible; } }" in css
    assert "@media (scripting: none) { #stuck { display: none; } }" in css
    assert "location" not in (WEB / "flutter_bootstrap.js").read_text()          # nothing reloads or redirects by itself


def _shapes(svg: str):
    root = ET.fromstring(svg)
    return [(e.tag.split("}")[-1], {k: v for k, v in e.attrib.items() if k not in ("role", "aria-label", "aria-hidden")})
            for e in root.iter()]


def test_the_mark_is_the_canonical_one():
    inline = PAGE[PAGE.index("<svg"):PAGE.index("</svg>") + 6]
    assert _shapes(inline) == _shapes((ROOT / "brand/mark.svg").read_text())


def test_colours_and_measures_match_the_flutter_start_screen():
    css = (WEB / "splash.css").read_text()
    spectrum = json.loads((ROOT / "brand/themes.json").read_text())["themes"]["spectrum"]
    for mode in ("light", "dark"):
        assert f'--bg: {spectrum[mode]["bg"]}; --ink: {spectrum[mode]["ink"]}' in css
    dart = (ROOT / "app/lib/src/ui/splash.dart").read_text()
    value = {k: float(v) for k, v in re.findall(r"const (splash\w+) = ([\d.]+);", dart)}
    assert f'width: {value["splashMarkSize"]:g}px; height: {value["splashMarkSize"]:g}px; margin-bottom: {value["splashGap"]:g}px' in css
    assert f'700 {value["splashFontSize"]:g}px/{value["splashLineHeight"]:g} BridgeSans' in css
    assert (ROOT / "app/fonts/LiberationSans-Bold.ttf").is_file()


def test_the_stylesheet_is_staged_for_the_image():
    assert (ROOT / "scripts/stage_flutter_web.sh").read_text().count("splash.css") == 2
