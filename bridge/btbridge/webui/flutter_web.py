"""Delivery of the shared Flutter configuration's web build under ``/app/`` (docs/FLUTTER_MIGRATION.md).

Only active when ``BTBRIDGE_FLUTTER_WEB`` names a directory with a ``flutter build web`` output (the image sets it to
/usr/lib/hifi-bridge/flutter-web, filled only when a build was staged); otherwise ``/app/`` does not exist (404) and Settings ->
Playback target stays the server-rendered page. The files are public like ``/static/``: they hold no data - the page works with
the WebUI session of the normal login (``api_target.handle_web``). Own CSP: CanvasKit needs
``'wasm-unsafe-eval'`` and Flutter adds style elements; everything is still loaded from this origin only (no CDN, no fonts from
elsewhere), framing stays forbidden."""
from __future__ import annotations

import mimetypes
import os

PREFIX = "/app"
ENV = "BTBRIDGE_FLUTTER_WEB"
CSP = ("default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
       "font-src 'self' data:; connect-src 'self'; worker-src 'self' blob:; frame-ancestors 'none'; form-action 'none'; "
       "base-uri 'self'; object-src 'none'")
TYPES = {".js": "text/javascript; charset=utf-8", ".mjs": "text/javascript; charset=utf-8", ".wasm": "application/wasm",
         ".json": "application/json", ".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".otf": "font/otf", ".ttf": "font/ttf", ".woff2": "font/woff2", ".png": "image/png", ".svg": "image/svg+xml"}


def root() -> str | None:
    d = os.environ.get(ENV, "")
    return os.path.realpath(d) if d and os.path.isfile(os.path.join(d, "index.html")) else None


def enabled() -> bool:
    """A web build is there: Settings -> Playback target leads to it."""
    return root() is not None


def matches(path: str) -> bool:
    return path == PREFIX or path.startswith(PREFIX + "/")


def serve(req):
    from .server import Response
    base = root()
    if base is None or req.method not in ("GET", "HEAD"):
        return Response(404, "not found", "text/plain")
    if req.path == PREFIX:
        r = Response(302, b"", "text/plain")
        r.headers.append(("Location", PREFIX + "/"))
        return r
    rel = req.path[len(PREFIX) + 1:] or "index.html"
    if "\\" in rel or "\x00" in rel or any(p in ("", ".", "..") or p.startswith(".") for p in rel.split("/")):
        return Response(404, "not found", "text/plain")
    path = os.path.realpath(os.path.join(base, rel))
    if os.path.commonpath([base, path]) != base or not os.path.isfile(path):          # no way out of the build directory
        return Response(404, "not found", "text/plain")
    with open(path, "rb") as fh:
        data = fh.read()
    if rel == "index.html":                                # the start screen follows the bridge's light/dark setting, like the classic pages
        theme = req.ui.svc.store.get("theme")
        if theme in ("light", "dark"):
            data = data.replace(b'<html lang="de">', b'<html lang="de" data-theme="%s">' % theme.encode(), 1)
    r = Response(200, data, TYPES.get(os.path.splitext(path)[1], mimetypes.guess_type(path)[0] or "application/octet-stream"))
    r.csp = CSP
    if rel != "index.html" and not rel.endswith(("flutter_bootstrap.js", "version.json")):
        r.headers.append(("Cache-Control", "public, max-age=300"))
    return r
