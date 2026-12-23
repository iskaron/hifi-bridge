#!/usr/bin/env python3
"""Derive every icon from brand/mark.svg. Standard library only, so the result is reproducible anywhere.

    python3 scripts/render_brand.py           # write the assets
    python3 scripts/render_brand.py --check   # exit 1 if a committed asset differs from the mark
PNG pixels are compared, not bytes (zlib versions compress differently)."""
from __future__ import annotations

import json
import math
import re
import struct
import sys
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SVG = "{http://www.w3.org/2000/svg}"
CENTRE = (32.0, 32.25)                          # of the glyph's bounding box
DEV_DOT = (53.0, 11.0, 5.5, "#ef8a8a")          # debug builds only: a small dot, top right
STATIC = "bridge/btbridge/webui/static"
FLASH_LOGO = "flashtool/hififlash/gui/assets/logo.svg"
ANDROID = "app/android/app/src"
DENSITIES = (("mdpi", 48), ("hdpi", 72), ("xhdpi", 96), ("xxhdpi", 144), ("xxxhdpi", 192))


def themes() -> dict:
    return json.loads((ROOT / "brand/themes.json").read_text())


def spectrum() -> dict:
    t = themes()
    return t["themes"][t["default"]]


def mark() -> dict:
    """Geometry of the canonical SVG: bars (x, y, w, h, r), the arch and pier strokes, their width and the tile colour."""
    root = ET.parse(ROOT / "brand/mark.svg").getroot()
    group = root.find(f"{SVG}g")
    path = group.find(f"{SVG}path")
    lines, at = [], (0.0, 0.0)
    for command, args in re.findall(r"([MQV])([^MQV]*)", path.get("d")):
        n = [float(v) for v in args.split()]
        if command == "M":
            at = (n[0], n[1])
        elif command == "Q":
            lines.append(("Q", at, (n[0], n[1]), (n[2], n[3])))
            at = (n[2], n[3])
        else:
            lines.append(("L", at, (at[0], n[0])))
            at = (at[0], n[0])
    grad = root.find(f"{SVG}defs/{SVG}linearGradient")
    return {"bars": [tuple(float(r.get(k)) for k in ("x", "y", "width", "height", "rx")) for r in group.findall(f"{SVG}rect")],
            "lines": lines, "width": float(path.get("stroke-width")), "path": path.get("d"),
            "span": (float(grad.get("x1")), float(grad.get("x2"))), "tile": root.find(f"{SVG}rect").get("fill"),
            "stops": [s.get("stop-color") for s in grad]}


# ---------------------------------------------------------------- raster
def rgb(colour: str) -> tuple[int, ...]:
    return tuple(int(colour[i:i + 2], 16) for i in (1, 3, 5))


def blend(img: bytearray, i: int, c, a: float) -> None:
    under = img[i + 3] / 255
    out = a + under * (1 - a)
    for k in range(3):
        img[i + k] = round((c[k] * a + img[i + k] * under * (1 - a)) / out)
    img[i + 3] = round(out * 255)


def paint(img: bytearray, size: int, shape: tuple, colour) -> None:
    """A rounded rectangle (x, y, w, h, r) in pixels, anti-aliased by its signed distance; colour may depend on x."""
    x, y, w, h, r = shape
    cx, cy, hw, hh = x + w / 2, y + h / 2, w / 2 - r, h / 2 - r
    for px in range(max(0, int(x - 1)), min(size, math.ceil(x + w + 1))):
        c = colour(px + .5) if callable(colour) else rgb(colour)
        for py in range(max(0, int(y - 1)), min(size, math.ceil(y + h + 1))):
            dx, dy = abs(px + .5 - cx) - hw, abs(py + .5 - cy) - hh
            a = min(1.0, max(0.0, .5 - (math.hypot(max(dx, 0), max(dy, 0)) + min(max(dx, dy), 0) - r)))
            if a:
                blend(img, (py * size + px) * 4, c, a)


def stroke(img: bytearray, size: int, segments: list, half: float, colour) -> None:
    """Straight segments in pixels as ONE shape with round caps (distance to the nearest), so joints are not painted twice."""
    reach = half + 1
    for px in range(max(0, int(min(min(a[0], b[0]) for a, b in segments) - reach)),
                    min(size, math.ceil(max(max(a[0], b[0]) for a, b in segments) + reach))):
        x = px + .5
        near = [(a, b) for a, b in segments if min(a[0], b[0]) - reach <= x <= max(a[0], b[0]) + reach]
        if not near:
            continue
        c = colour(x)
        for py in range(max(0, int(min(min(a[1], b[1]) for a, b in near) - reach)),
                        min(size, math.ceil(max(max(a[1], b[1]) for a, b in near) + reach))):
            y, d = py + .5, 1e9
            for (ax, ay), (bx, by) in near:
                vx, vy = bx - ax, by - ay
                t = max(0.0, min(1.0, ((x - ax) * vx + (y - ay) * vy) / (vx * vx + vy * vy)))
                d = min(d, math.hypot(x - ax - t * vx, y - ay - t * vy))
            a = min(1.0, max(0.0, .5 - (d - half)))
            if a:
                blend(img, (py * size + px) * 4, c, a)


def segments(lines: list) -> list:
    out = []
    for line in lines:
        if line[0] == "L":
            out.append((line[1], line[2]))
            continue
        _, p, q, r = line
        points = [tuple((1 - t) ** 2 * p[k] + 2 * t * (1 - t) * q[k] + t * t * r[k] for k in (0, 1)) for t in (i / 40 for i in range(41))]
        out += list(zip(points, points[1:]))
    return out


def pixels(size: int, *, full_bleed: bool = False, scale: float = 0.82, dev: bool = False) -> bytearray:
    """The mark at size px. full_bleed: opaque square background (the platform cuts the shape); scale shrinks the glyph."""
    g = mark()
    img, u = bytearray(size * size * 4), size / 64
    if full_bleed:
        img[:] = bytes((*rgb(g["tile"]), 255)) * (size * size)
    else:
        paint(img, size, (0, 0, size, size, 14 * u), g["tile"])

    def at(x, y):
        return ((32 + (x - CENTRE[0]) * scale) * u, (32 + (y - CENTRE[1]) * scale) * u)

    def place(x, y, w, h, r):
        return (*at(x, y), w * scale * u, h * scale * u, r * scale * u)

    x1, x2 = (at(x, 0)[0] for x in g["span"])
    stops = [rgb(c) for c in g["stops"]]

    def gradient(x):
        t = max(0.0, min(1.0, (x - x1) / (x2 - x1))) * (len(stops) - 1)
        i = min(int(t), len(stops) - 2)
        return tuple(a + (b - a) * (t - i) for a, b in zip(stops[i], stops[i + 1]))

    for bar in g["bars"]:
        paint(img, size, place(*bar), gradient)
    stroke(img, size, [(at(*a), at(*b)) for a, b in segments(g["lines"])], g["width"] / 2 * scale * u, gradient)
    if dev:
        x, y, r, colour = DEV_DOT
        paint(img, size, place(x - r, y - r, 2 * r, 2 * r, r), colour)
    return img


def png(size: int, data: bytearray) -> bytes:
    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
    rows = b"".join(b"\0" + bytes(data[y * size * 4:(y + 1) * size * 4]) for y in range(size))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b""))


def ico(sizes) -> bytes:
    images = [png(s, pixels(s)) for s in sizes]
    offset, head, body = 6 + 16 * len(sizes), struct.pack("<HHH", 0, 1, len(sizes)), b""
    for s, image in zip(sizes, images):
        head += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(image), offset + len(body))
        body += image
    return head + body


def icns() -> bytes:
    parts, cache = b"", {}
    for kind, s in (("ic11", 32), ("ic12", 64), ("ic07", 128), ("ic13", 256), ("ic08", 256), ("ic14", 512), ("ic09", 512), ("ic10", 1024)):
        image = cache.get(s) or cache.setdefault(s, png(s, pixels(s)))
        parts += kind.encode() + struct.pack(">I", 8 + len(image)) + image
    return b"icns" + struct.pack(">I", 8 + len(parts)) + parts


# ---------------------------------------------------------------- Android vectors
def vector(dev: bool, mono: bool) -> str:
    """Adaptive-icon layer: 108 dp canvas, glyph inside the 66 dp safe circle."""
    g = mark()

    def rounded(x, y, w, h, r):
        return (f"M{x + r:g},{y:g}h{w - 2 * r:g}a{r:g},{r:g} 0 0 1 {r:g},{r:g}v{h - 2 * r:g}a{r:g},{r:g} 0 0 1 {-r:g},{r:g}"
                f"h{-(w - 2 * r):g}a{r:g},{r:g} 0 0 1 {-r:g},{-r:g}v{-(h - 2 * r):g}a{r:g},{r:g} 0 0 1 {r:g},{-r:g}z")

    def path(data, stroked=False, colour=None):
        attr = "strokeColor" if stroked else "fillColor"
        extra = f' android:strokeWidth="{g["width"]:g}" android:strokeLineCap="round"' if stroked else ""
        if mono or colour:
            return f'        <path android:{attr}="{"#FFFFFFFF" if mono else colour}"{extra} android:pathData="{data}"/>\n'
        items = "".join(f'                    <item android:offset="{i / 2:g}" android:color="{c}"/>\n' for i, c in enumerate(g["stops"]))
        return (f'        <path{extra} android:pathData="{data}">\n            <aapt:attr name="android:{attr}">\n'
                f'                <gradient android:type="linear" android:startX="{g["span"][0]:g}" android:startY="0" '
                f'android:endX="{g["span"][1]:g}" android:endY="0">\n{items}                </gradient>\n'
                '            </aapt:attr>\n        </path>\n')

    body = "".join(path(rounded(*bar)) for bar in g["bars"]) + path(g["path"], stroked=True)
    if dev:
        x, y, r, colour = DEV_DOT
        body += path(rounded(x - r, y - r, 2 * r, 2 * r, r), colour=colour)
    scale = 0.84
    dx, dy = (round(54 - c * scale, 2) for c in CENTRE)
    return ('<?xml version="1.0" encoding="utf-8"?>\n<!-- Generated by scripts/render_brand.py from brand/mark.svg. -->\n'
            '<vector xmlns:android="http://schemas.android.com/apk/res/android" xmlns:aapt="http://schemas.android.com/aapt"\n'
            '    android:width="108dp" android:height="108dp" android:viewportWidth="108" android:viewportHeight="108">\n'
            f'    <group android:scaleX="{scale}" android:scaleY="{scale}" android:translateX="{dx}" android:translateY="{dy}">\n'
            f'{body}    </group>\n</vector>\n')


ADAPTIVE = '''<?xml version="1.0" encoding="utf-8"?>
<!-- Generated by scripts/render_brand.py. -->
<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">
    <background android:drawable="@color/ic_launcher_background"/>
    <foreground android:drawable="@drawable/ic_launcher_foreground"/>
    <monochrome android:drawable="@drawable/ic_launcher_monochrome"/>
</adaptive-icon>
'''


def background() -> str:
    return resources({"ic_launcher_background": mark()["tile"]})


def resources(colours: dict) -> str:
    body = "".join(f'    <color name="{n}">#FF{c[1:].upper()}</color>\n' for n, c in colours.items())
    return ('<?xml version="1.0" encoding="utf-8"?>\n<!-- Generated by scripts/render_brand.py from brand/. -->\n'
            f'<resources>\n{body}</resources>\n')


# ---------------------------------------------------------------- colour tokens
WIDGET_COLOURS = {"w_surface": "surface", "w_text": "ink", "w_dim": "muted", "w_on": "accent", "w_on_icon": "accent-ink", "w_off": "line"}
CLASSIC_RING = "radial-gradient(circle at 38% 32%, #f3dfae, var(--accent) 55%, #5a431c 100%)"


def themes_css() -> str:
    t = themes()["themes"]

    def block(name, mode, pad="  "):
        theme = t[name]
        lines = [" ".join(f"--{k}: {v};" for k, v in theme[mode].items()), f"color-scheme: {mode};"]
        if mode == "light":
            g = theme["gradient"]
            lines.append(f"--grad1: {g[0]}; --grad2: {g[1]}; --grad3: {g[2]}; --tile: {t[name]['dark']['bg']};")
            lines.append("--heading: var(--serif); --rule: none; --ring: " + CLASSIC_RING + ";" if theme["headings"] == "serif" else
                         "--heading: var(--sans); --rule: linear-gradient(90deg, var(--grad1), var(--grad2), var(--grad3));"
                         " --ring: linear-gradient(135deg, var(--grad1), var(--grad2), var(--grad3));")
        return "".join(f"{pad}{line}\n" for line in lines)

    out = "/* Generated by scripts/render_brand.py from brand/themes.json. Spectrum is the default; Classic is data-family=classic. */\n"
    for name, root in (("spectrum", ":root"), ("classic", ':root[data-family="classic"]')):
        out += f"{root} {{\n{block(name, 'light')}}}\n"
        out += (f'@media (prefers-color-scheme: dark) {{\n  {root}:not([data-theme="light"]) {{\n'
                f"{block(name, 'dark', '    ')}  }}\n}}\n")
        out += f'{root}[data-theme="dark"] {{\n{block(name, "dark")}}}\n'
    return out


def theme_js() -> str:
    return ("// Generated by scripts/render_brand.py from brand/themes.json.\nwindow.HB_THEMES = "
            + json.dumps(themes(), indent=1) + ";\n")


def dart() -> str:
    t, g = themes(), mark()

    def colour(c):
        return f"0xFF{c[1:].upper()}"

    out = ("// Generated by scripts/render_brand.py from brand/. Do not edit.\n// dart format off\n"
           f"const themeFormat = '{t['format']}';\nconst themeVersion = {t['version']};\n"
           f"const themeTokenNames = [{', '.join(repr(k) for k in t['tokens'])}];\n"
           "const themeContrast = <(String, String, double)>[\n"
           + "".join(f"  ('{f}', '{b}', {float(r)}),\n" for f, b, r in t["contrast"]) + "];\n"
           "const builtInThemes = <String, Map<String, Object>>{\n")
    for name, theme in t["themes"].items():
        out += f"  '{name}': {{\n    'name': '{theme['name']}', 'headings': '{theme['headings']}',\n"
        out += f"    'gradient': [{', '.join(repr(c) for c in theme['gradient'])}],\n"
        for mode in ("light", "dark"):
            out += f"    '{mode}': {{{', '.join(f'{k!r}: {v!r}' for k, v in theme[mode].items())}}},\n"
        out += "  },\n"
    out += "};\n\n// The mark, in its 64 x 64 view box.\n"
    out += f"const markCentre = ({CENTRE[0]}, {CENTRE[1]});\nconst markStroke = {g['width']};\n"
    out += f"const markSpan = ({g['span'][0]}, {g['span'][1]});\n"
    out += "const markBars = <(double, double, double, double, double)>[\n" + "".join(f"  {b},\n" for b in g["bars"]) + "];\n"
    quads = [(*line[1], *line[2], *line[3]) for line in g["lines"] if line[0] == "Q"]
    piers = [(*line[1], *line[2]) for line in g["lines"] if line[0] == "L"]
    out += "const markArches = <(double, double, double, double, double, double)>[" + ", ".join(map(str, quads)) + "];\n"
    out += "const markPiers = <(double, double, double, double)>[" + ", ".join(map(str, piers)) + "];\n"
    return out


def inline_mark() -> str:
    """The header logo of the WebUI: inline, so the theme's CSS can colour it (no style attributes: CSP)."""
    svg = (ROOT / "brand/mark.svg").read_text()
    svg = re.sub(r"\s*<!--.*?-->", "", svg, flags=re.S).replace(' role="img" aria-label="Bridge"',
                                                               ' class="mark" width="34" height="34" aria-hidden="true" focusable="false"')
    svg = "".join(line.strip() for line in svg.splitlines())
    return f'"""Generated by scripts/render_brand.py from brand/mark.svg."""\nMARK = (\'{svg}\')\n'


def theme_vectors() -> str:
    """Custom theme files the WebUI and the app must judge identically."""
    t = themes()
    base = {"format": t["format"], "version": t["version"], **spectrum(), "name": "Test"}
    valid = [{**base}, {"format": t["format"], "version": t["version"], **t["themes"]["classic"]},
             {**base, "name": "Ümlaut ✓", "headings": "serif", "light": {**base["light"], "bg": "#F4F6FB"}}]

    def changed(**kw):
        return json.dumps({**base, **kw})

    def mode(**kw):
        return changed(light={**base["light"], **{k.replace("_", "-"): v for k, v in kw.items()}})

    invalid = {
        "not json": "{", "array": "[]", "null": "null", "empty": "", "too large": changed() + " " * 9000,
        "wrong format": changed(format="x"), "future version": changed(version=2), "version string": changed(version="1"),
        "extra key": changed(css="body{}"), "missing key": json.dumps({k: v for k, v in base.items() if k != "dark"}),
        "empty name": changed(name="  "), "long name": changed(name="x" * 41), "markup name": changed(name="<img>"),
        "control name": changed(name="a\nb"), "font url": changed(headings="url(https://example.invalid/f)"),
        "two stops": changed(gradient=["#22c7ef", "#6869ef"]), "named colour": mode(bg="red"), "css function": mode(bg="url(x)"),
        "injection": mode(bg="#ffffff;} body{display:none"), "short hex": mode(bg="#fff"), "number colour": mode(bg=1),
        "unknown token": mode(extra="#000000"), "tokens not an object": changed(light=[]),
        "unreadable text": mode(ink="#dddddd"), "unreadable button": mode(accent_ink=base["light"]["accent"]),
        "invisible focus": mode(focus="#f4f6fb"), "invisible mark": changed(gradient=["#111827"] * 3),
        "proto key": changed()[:-1] + ', "__proto__": {"a": 1}}',
    }
    return json.dumps({"valid": [json.dumps(v) for v in valid], "invalid": invalid}, indent=1, ensure_ascii=False) + "\n"


def assets() -> dict:
    """path -> text/bytes, or (size, pixels) for a PNG."""
    svg = (ROOT / "brand/mark.svg").read_text()
    out: dict = {f"{STATIC}/logo.svg": svg, FLASH_LOGO: svg}
    out[f"{STATIC}/themes.css"] = themes_css()
    out[f"{STATIC}/theme-data.js"] = theme_js()
    out["bridge/btbridge/webui/mark.py"] = inline_mark()
    out["app/lib/src/theme_tokens.g.dart"] = dart()
    out["brand/theme-vectors.json"] = theme_vectors()
    out["app/test_support/theme-vectors.json"] = out["brand/theme-vectors.json"]     # the app tests see app/ only
    s_ = spectrum()
    out["flashtool/hififlash/gui/tokens.py"] = (
        '"""Generated by scripts/render_brand.py from brand/themes.json: the default theme (Spectrum) at build time."""\n'
        f'LIGHT = {json.dumps(s_["light"])}\nDARK = {json.dumps(s_["dark"])}\n')
    for folder, mode in (("values", "light"), ("values-night", "dark")):
        out[f"{ANDROID}/main/res/{folder}/colors.xml"] = resources({n: s_[mode][k] for n, k in WIDGET_COLOURS.items()})
    for name, size, scale in (("apple-touch-icon", 180, .8), ("icon-192", 192, .82), ("icon-512", 512, .82),
                              ("icon-maskable-512", 512, .66)):
        out[f"{STATIC}/{name}.png"] = (size, pixels(size, full_bleed=True, scale=scale))
    res = f"{ANDROID}/main/res"
    out[f"{res}/mipmap-anydpi-v26/ic_launcher.xml"] = ADAPTIVE
    out[f"{res}/values/ic_launcher_background.xml"] = background()
    for variant, dev in (("main", False), ("debug", True)):
        res = f"{ANDROID}/{variant}/res"
        out[f"{res}/drawable/ic_launcher_foreground.xml"] = vector(dev, mono=False)
        out[f"{res}/drawable/ic_launcher_monochrome.xml"] = vector(dev, mono=True)
        for density, size in DENSITIES:                               # Android 7 (API 24/25) has no adaptive icons
            out[f"{res}/mipmap-{density}/ic_launcher.png"] = (size, pixels(size, dev=dev))
    out["flashtool/packaging/windows/hifi-bridge-flash.ico"] = ico((16, 24, 32, 48, 64, 128, 256))
    out["flashtool/packaging/macos/hifi-bridge-flash.icns"] = icns()
    return out


def png_content(data: bytes) -> tuple[bytes, bytes]:
    """(header, decompressed image data) of every PNG inside data, which may be an ICO/ICNS container."""
    heads, bodies, at = [], [], data.find(b"\x89PNG")
    while at >= 0:
        pos, idat = at + 8, b""
        while True:
            length, kind = struct.unpack(">I4s", data[pos:pos + 8])
            body = data[pos + 8:pos + 8 + length]
            if kind == b"IHDR":
                heads.append(body)
            idat += body if kind == b"IDAT" else b""
            pos += 12 + length
            if kind == b"IEND":
                break
        bodies.append(zlib.decompress(idat))
        at = data.find(b"\x89PNG", pos)
    return b"".join(heads), b"".join(bodies)


def main(argv: list[str]) -> int:
    check, stale = "--check" in argv, []
    for name, value in assets().items():
        data = png(*value) if isinstance(value, tuple) else value.encode() if isinstance(value, str) else value
        path = ROOT / name
        if check:
            old = path.read_bytes() if path.is_file() else b""
            same = png_content(old) == png_content(data) if b"\x89PNG" in data[:200] else old == data
            stale += [] if same else [name]
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
    for name in stale:
        print(f"stale: {name}")
    print("ok" if not stale else "run scripts/render_brand.py")
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
