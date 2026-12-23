"""UNIT: one visual identity - every icon and colour token is derived from brand/; the built-in themes are readable."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import render_brand as R  # noqa: E402

THEMES = R.themes()


def test_generated_files_match_the_sources():
    r = subprocess.run([sys.executable, str(ROOT / "scripts/render_brand.py"), "--check"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def luminance(c: str) -> float:
    v = [x / 255 for x in R.rgb(c)]
    r, g, b = (x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in v)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    hi, lo = sorted((luminance(a), luminance(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def test_built_in_themes_meet_the_rules_imported_themes_must_meet():
    assert THEMES["default"] == "spectrum" and set(THEMES["themes"]) == {"spectrum", "classic"}
    for name, theme in THEMES["themes"].items():
        for mode in ("light", "dark"):
            assert list(theme[mode]) == THEMES["tokens"], (name, mode)
            for fg, bg, least in THEMES["contrast"]:
                assert contrast(theme[mode][fg], theme[mode][bg]) >= least, (name, mode, fg, bg)
        assert all(contrast(c, theme["dark"]["bg"]) >= 3 for c in theme["gradient"]), name


def test_mark_geometry_bars_do_not_touch_the_arch():
    g = R.mark()
    assert [b[:4] for b in g["bars"]] == [(9 + 10 * i, 35 - h, 6, h) for i, h in enumerate((12, 22, 32, 22, 12))]
    assert {b[4] for b in g["bars"]} == {2} and g["width"] == 5
    segments = R.segments(g["lines"])
    for x, y, w, h, _ in g["bars"]:
        near = [p for s in segments for p in s if x - 2.5 <= p[0] <= x + w + 2.5]
        assert min(p[1] for p in near) - g["width"] / 2 - (y + h) >= 2


def test_mark_has_no_text_and_no_external_reference():
    svg = (ROOT / "brand/mark.svg").read_text()
    assert "<text" not in svg and "href" not in svg and "url(http" not in svg
    assert R.mark()["stops"] == THEMES["themes"]["spectrum"]["gradient"]
    assert json.loads((ROOT / "brand/theme-vectors.json").read_text())["invalid"]
