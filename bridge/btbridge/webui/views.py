"""Pages and actions of the owner WebUI.  Every user-visible string goes through ``req.t`` (i18n/en.json, i18n/de.json)."""
from __future__ import annotations

import functools
import hashlib
import json
import mimetypes
import os
import urllib.parse

from .. import PRODUCT_NAME, SOURCE_URL, __version__
from ..config import SettingError
from ..config.schema import _MAC
from .auth import AuthError, MIN_PASSWORD
from .mark import MARK

BAR_COLOUR = "#111827"                       # Spectrum's dark background (brand/themes.json); theme.js adjusts it

STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")


@functools.lru_cache(maxsize=None)
def asset(name: str) -> str:
    """The URL of a style sheet or script, carrying its content: browsers keep static files for an hour, and after an update an old
    sheet must not override the new one."""
    with open(os.path.join(STATIC_DIR, name), "rb") as fh:
        return f"/static/{name}?v={hashlib.sha256(fh.read()).hexdigest()[:10]}"
NAV = (("/", "nav.status"), ("/pairing", "nav.pairing"), ("/settings", "nav.settings"), ("/diagnostics", "nav.diagnostics"),
       ("/system", "nav.system"))
LIVE_KEYS = ("headline.", "state.", "live.", "backend.")


def _srv():
    from . import server
    return server


def esc(s) -> str:
    return _srv().esc(s)


def public(fn):
    fn.public = True
    return fn


def csrf(req) -> str:
    return f'<input type="hidden" name="csrf" value="{esc(req.session["csrf"])}">' if req.session else ""


def flash_parts(req) -> tuple[str, bool] | None:
    if not req.flash:
        return None
    raw = urllib.parse.unquote(req.flash)
    if raw[:2] in ("e:", "i:"):
        return raw[2:], raw[:2] == "e:"
    return raw, False


def flash_html(req) -> str:
    f = flash_parts(req)
    if not f:
        return ""
    msg, err = f
    if err:   # errors are announced at once and receive focus (app.js), so keyboard and screen-reader users notice them
        return f'<div class="flash error" role="alert" tabindex="-1" data-focus="1">{esc(msg)}</div>'
    return f'<div class="flash" role="status">{esc(msg)}</div>'


def live_strings(req) -> str:
    from .i18n import strings
    s = {k: v for k, v in strings(req.t.lang).items() if k.startswith(LIVE_KEYS)}
    return json.dumps(s).replace("</", "<\\/")


def page(ui, req, title: str, body: str, active: str | None = None, live: bool = False, status: int = 200, wizard: bool = False):
    t, svc = req.t, ui.svc
    theme = svc.store.get("theme")
    nav = ""
    if req.session and svc.store.get("setup_complete") and not wizard:
        items = "".join(f'<a href="{href}"{" aria-current=page" if href == active else ""}>{esc(t(key))}</a>' for href, key in NAV)
        nav = (f'<nav class="nav" aria-label="{esc(t("nav.label"))}">{items}</nav>'
               f'<form class="logout" method="post" action="/logout">{csrf(req)}<button class="link">{esc(t("nav.logout"))}</button></form>')
    r = _srv().Response(status, f"""<!doctype html>
<html lang="{req.t.lang}" data-theme="{esc(theme)}">
<head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="color-scheme" content="light dark"><title>{esc(title)} · {esc(svc.store.get("device_name"))} – {esc(PRODUCT_NAME)}</title>
<link rel="icon" href="/static/logo.svg" type="image/svg+xml"><link rel="stylesheet" href="{asset("themes.css")}"><link rel="stylesheet" href="{asset("app.css")}">
<link rel="manifest" href="/manifest.webmanifest"><link rel="apple-touch-icon" href="/static/apple-touch-icon.png">
<meta name="theme-color" content="{BAR_COLOUR}"><meta name="apple-mobile-web-app-title" content="{esc(PRODUCT_NAME)}">
<script src="{asset("theme-data.js")}"></script><script src="{asset("theme.js")}"></script><script src="{asset("app.js")}" defer></script></head>
<body{' data-live="1"' if live else ''}>
<a class="skip" href="#main">{esc(t("a11y.skip"))}</a>
<header class="top"><a class="brand" href="/">{MARK}
<span><strong>{esc(PRODUCT_NAME)}</strong><small><span class="sr">{esc(t("brand.device"))}: </span>{esc(svc.store.get("device_name"))}</small></span></a>{nav}</header>
{flash_html(req)}
<main id="main">{body}</main>
<footer class="foot"><span>{esc(PRODUCT_NAME)} {esc(__version__)} · {esc(t("brand.tagline"))}</span> · <a href="{esc(SOURCE_URL)}" rel="noopener">{esc(t("foot.source"))}</a></footer>
<script type="application/json" id="i18n">{live_strings(req)}</script>
</body></html>""")
    if req.flash:
        r.cookie("bab_flash", "", req.secure, max_age=0)
    return r


def not_found(ui, req) -> str:
    return f'<!doctype html><meta charset="utf-8"><title>404</title><p>{esc(req.t("error.not_found"))}</p><p><a href="/">→</a></p>'


def static(ui, req):
    name = req.path[len("/static/"):]
    if "/" in name or name.startswith(".") or not name:
        return _srv().Response(404, "not found", "text/plain")
    path = os.path.join(ui.static_dir, name)
    if not os.path.isfile(path):
        return _srv().Response(404, "not found", "text/plain")
    ctype = {".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".svg": "image/svg+xml"}.get(
        os.path.splitext(name)[1], mimetypes.guess_type(name)[0] or "application/octet-stream")
    with open(path, "rb") as fh:
        r = _srv().Response(200, fh.read(), ctype)
    r.headers.append(("Cache-Control", "public, max-age=3600"))
    return r


def duration_text(req, seconds: int) -> str:
    """'5 minutes' / '90 seconds' in the UI language (the pairing window is configurable: 60-1800 s; review L9)."""
    seconds = int(seconds)
    if seconds % 60:
        return req.t("duration.seconds", n=seconds)
    return req.t("duration.minute") if seconds == 60 else req.t("duration.minutes", n=seconds // 60)


CERT_ERRORS = ("expired", "key_mismatch", "name_not_covered", "openssl not available", "pem_format")


def cert_err_text(req, e: Exception) -> str:
    """Known certificate error codes have their own text; anything else (openssl's English stderr) gets a generic one."""
    code = str(e).split(":")[0]
    return req.t("error.cert." + (code if code in CERT_ERRORS else "invalid"))


def err_text(req, e: Exception) -> str:
    if isinstance(e, SettingError):
        return req.t("error.setting", field=req.t("field." + e.key), reason=req.t("error." + e.code))
    if isinstance(e, AuthError):
        if e.code == "rate_limited":
            return req.t("error.rate_limited", seconds=int(e.retry_after) + 1)
        if e.code.startswith("weak_password:"):
            return req.t("error.weak_password", reasons=", ".join(req.t("error.pw." + p) for p in e.code.split(":", 1)[1].split(",")))
        return req.t("error." + e.code)
    return req.t("error.generic")


def headline_card(req, st) -> str:
    t = req.t
    dev = st["bluetooth"]["connected_device"]
    h = st["headline"]
    now = st["now_playing"]
    return f"""<section class="hero state-{esc(h)}" aria-live="polite" data-headline="{esc(h)}">
<div class="ring" aria-hidden="true"><span></span></div>
<div class="hero-text"><p class="eyebrow">{esc(t("dash.now"))}</p>
<h1 id="live-headline">{esc(t("headline." + h))}</h1>
<p id="live-detail" class="detail">{esc(t("headline." + h + ".detail"))}</p>
<dl class="facts">
<div><dt>{esc(t("dash.device"))}</dt><dd id="live-device">{esc(dev["name"]) if dev else esc(t("state.no_device"))}</dd></div>
<div><dt>{esc(t("dash.playing"))}</dt><dd id="live-now">{esc(now) if now else "–"}</dd></div>
<div><dt>{esc(t("dash.backend"))}</dt><dd id="live-backend">{esc(backend_name(t, (st.get("playback") or {}).get("backend")))}</dd></div>
<div><dt>{esc(t("dash.plays_on"))}</dt><dd><span id="live-target">{esc(target_name(req, st))}</span>{hero_saved_note(req, st)}</dd></div>
</dl></div></section>"""


def target_name(req, st) -> str:
    """Name of what plays now: the renderer's name for UPnP/DLNA (never its UUID or address), the saved player/group for Lyrion."""
    pb = st.get("playback") or {}
    if pb.get("backend") == "dlna":
        return pb.get("target_label") or req.t("state.not_configured")
    tid = st["lyrion"]["target"]
    return (req.ui.svc.store.get("target_label") or tid) if tid else req.t("state.not_configured")


def hero_saved_note(req, st) -> str:
    """Status hero: "(saved name)" next to a Lyrion target ONLY when the last loaded Lyrion list shows that the saved name no longer
    matches (no request here). app.js hides it as soon as the system or the name changes live."""
    from .views_target import lyrion_saved_state
    pb = st.get("playback") or {}
    if pb.get("backend") != "lyrion" or not lyrion_saved_state(req)[1]:
        return ""
    return (f' <span class="saved-name" id="live-target-note" data-backend="lyrion" data-label="{esc(pb.get("target_label") or "")}">'
            f'({esc(req.t("target.saved_name"))})</span>')


def backend_name(t, backend) -> str:
    from .views_target import backend_name as name
    return name(t, backend)


TARGET_KINDS = ("group", "player")


def split_target(value: str) -> tuple[str | None, str]:
    """Form value of a target choice -> (kind, id). A group is addressed through its first member, so a group and that member share
    the id; the choice therefore carries its kind ("group:<id>", "player:<id>"). A bare id (older form, API) has no kind."""
    kind, sep, rest = value.partition(":")
    return (kind, rest) if sep and kind in TARGET_KINDS and rest else (None, value)


def _with_label(req, changes: dict) -> dict:
    """Store the display name of the chosen player/group next to its id (read-only lookup at LMS)."""
    kind, tid = split_target(changes.get("target_player") or "")
    if changes.get("target_player"):
        changes["target_player"] = tid
    if tid:
        try:
            name = next((x["name"] for x in req.ui.svc.list_targets() if x["id"] == tid and (kind is None or x["kind"] == kind)), "")
        except Exception:
            name = ""
        changes["target_label"] = name
    return changes


def toggle_form(req, action: str, label: str, value: str, pressed: bool, extra: str = "") -> str:
    return (f'<form method="post" action="{action}">{csrf(req)}<input type="hidden" name="value" value="{value}">'
            f'<button class="toggle" aria-pressed="{"true" if pressed else "false"}">{esc(label)}</button>{extra}</form>')


# ============================================================== setup wizard
# The steps in order. The network step comes right after the owner account (DECISIONS #122, #137): every later step that talks to the
# home network (Lyrion discovery, players, the test sound) needs it, and a device set up over its own hotspot must change networks first.
WIZARD = (("wizard.step.account", "/setup"), ("wizard.step.network", "/setup/network"), ("wizard.step.bluetooth", "/setup/bluetooth"),
          ("wizard.step.playback", "/setup/playback"), ("wizard.step.target", "/setup/target"), ("wizard.step.finish", "/setup/finish"))
# The system-specific pages of the playback and target steps: Lyrion (server, then player or group) or UPnP/DLNA (search, then device)
WIZARD_SUBPAGES = ("/setup/lyrion", "/setup/dlna")
WIZARD_FIRST = "/setup/network"                  # where an owner with a password resumes when nothing else is known


def wizard_steps(req, current: int, banner: bool = True, at: str | None = None) -> str:
    """The progress list. Rendering a step also records it as the point where the wizard resumes (``WebUI.wizard_at``, RAM only:
    after a reboot the wizard resumes at the network step, which shows the network as it is and lets the owner continue)."""
    from . import views_network
    t = req.t
    if current:
        req.ui.wizard_at = at or WIZARD[current][1]
    items = "".join(f'<li class="{"done" if i < current else ("current" if i == current else "")}"'
                    f'{" aria-current=step" if i == current else ""}><span>{i + 1}</span>{esc(t(n))}</li>' for i, (n, _) in enumerate(WIZARD))
    shown = views_network.pending_banner(req) if current and banner else ""   # a network change made during the setup (review N-1)
    return f'{shown}<ol class="steps" aria-label="{esc(t("wizard.progress"))}">{items}</ol>'


def wizard_resume(req) -> str:
    """Where an owner who has a password but has not finished the wizard continues: the network step while a network change waits for
    confirmation (the owner reached the device again over the new network, possibly at another address and after a new login),
    else the step shown last. Never raises (it runs on every redirect into the wizard)."""
    from . import views_network
    if views_network.trial_pending(req):
        return WIZARD_FIRST
    at = getattr(req.ui, "wizard_at", None)
    return at if at in {p for _, p in WIZARD[1:]} | set(WIZARD_SUBPAGES) else WIZARD_FIRST


def lang_switch(req) -> str:
    t = req.t
    btns = "".join(f'<button name="lang" value="{code}" lang="{code}" class="chip"{" aria-pressed=true" if req.t.lang == code else ""}>'
                   f'{label}</button>' for code, label in (("de", "Deutsch"), ("en", "English")))   # each label in its own language
    return f'<form class="langs" method="post" action="/lang" aria-label="{esc(t("field.language"))}">{btns}</form>'


@public
def setup_get(req):
    ui, t = req.ui, req.t
    if ui.svc.auth.has_password():
        return _srv().redirect(wizard_resume(req) if req.session else "/login")
    body = f"""{wizard_steps(req, 0)}<section class="card narrow"><h1>{esc(t("wizard.welcome"))}</h1>
<p>{esc(t("wizard.welcome.text"))}</p>{lang_switch(req)}
<form method="post" action="/setup" class="stack">
<label>{esc(t("field.setup_code"))}<input name="code" autocomplete="one-time-code" required autocapitalize="characters" spellcheck="false"
 aria-describedby="code-help"></label><p id="code-help" class="help">{esc(t("wizard.code.help"))}</p>
<input type="text" name="username" value="owner" autocomplete="username" hidden>
<p id="password-rules" class="help">{esc(t("wizard.password.rules", min=MIN_PASSWORD))}</p>
<label>{esc(t("field.new_password"))}<input type="password" name="password" autocomplete="new-password" minlength="{MIN_PASSWORD}" maxlength="256"
 aria-describedby="password-rules" required></label>
<label>{esc(t("field.confirm_password"))}<input type="password" name="confirm" autocomplete="new-password" minlength="{MIN_PASSWORD}" maxlength="256" required></label>
<button class="primary">{esc(t("wizard.create_account"))}</button></form></section>"""
    return page(ui, req, t("wizard.welcome"), body, wizard=True)


@public
def setup_post(req):
    ui, t = req.ui, req.t
    if ui.svc.auth.has_password():
        return _srv().redirect("/login")
    f = req.form
    if f.get("password", "") != f.get("confirm", ""):
        return _srv().redirect("/setup", t("error.password_mismatch"), req.secure, error=True)
    try:
        sid, _ = ui.svc.auth.complete_setup(req.client, f.get("code", ""), f.get("password", ""))
    except AuthError as e:
        return _srv().redirect("/setup", err_text(req, e), req.secure, error=True)
    if req.cookies.get("bab_lang") in ("de", "en"):
        ui.svc.store.update({"language": req.cookies["bab_lang"]})
    return _srv().redirect(WIZARD_FIRST, t("flash.account_created"), req.secure).cookie(_srv().COOKIE, sid, req.secure)


@public
def lang_post(req):
    lang = req.form.get("lang")
    to = req.h.headers.get("Referer") or "/"
    r = _srv().redirect(local_path(urllib.parse.urlsplit(to).path or "/"))
    if lang in ("de", "en"):
        r.cookie(_srv().LANG_COOKIE, lang, req.secure, max_age=365 * 86400)
        if req.session:
            req.ui.svc.store.update({"language": lang})
    return r


def setup_bluetooth_get(req):
    t, svc = req.t, req.ui.svc
    body = f"""{wizard_steps(req, 2)}<section class="card narrow"><h1>{esc(t("wizard.bluetooth.title"))}</h1>
<p>{esc(t("wizard.bluetooth.text"))}</p><form method="post" action="/setup/bluetooth" class="stack">{csrf(req)}
<label>{esc(t("field.device_name"))}<input name="device_name" value="{esc(svc.store.get("device_name"))}" maxlength="32" required></label>
<p class="help">{esc(t("wizard.bluetooth.help"))}</p><button class="primary">{esc(t("wizard.next"))}</button></form></section>"""
    return page(req.ui, req, t("wizard.bluetooth.title"), body, wizard=True)


def setup_bluetooth_post(req):
    try:
        req.ui.svc.store.update({"device_name": req.form.get("device_name", "")})
    except SettingError as e:
        return _srv().redirect("/setup/bluetooth", err_text(req, e), req.secure, error=True)
    return _srv().redirect("/setup/playback")


def _back_to_playback(req) -> str:
    return f'<p class="back"><a href="/setup/playback">‹ {esc(req.t("wizard.playback.back"))}</a></p>'


def setup_playback_get(req):
    """Step 4: which system plays. Two equal ways; choosing one changes no setting - that happens with the target in the next step."""
    from . import views_network
    t, st = req.t, req.ui.svc.store
    current = st.get("playback_backend")
    cards = "".join(
        f'<a class="button choice" href="{href}"><strong>{esc(t("backend." + name))}</strong><small>{esc(t("wizard.playback." + name))}'
        f'{" · " + esc(t("target.saved_mark")) if current == name and req.ui.svc.configured() else ""}</small></a>'
        for name, href in (("lyrion", "/setup/lyrion"), ("dlna", "/setup/dlna")))
    body = f"""{wizard_steps(req, 3)}<section class="card narrow"><h1>{esc(t("wizard.playback.title"))}</h1>
<p>{esc(t("wizard.playback.text"))}</p><div class="choices">{cards}</div>{views_network.setup_hint(req)}</section>"""
    return page(req.ui, req, t("wizard.playback.title"), body, wizard=True)


def setup_dlna_get(req):
    """Step 5 for UPnP/DLNA. Opening the page sends nothing: only the search button does (docs/DLNA_BACKEND.md)."""
    t, svc = req.t, req.ui.svc
    c = svc.store.all()
    rows = "".join(
        f'<label class="choice radio"><input type="radio" name="renderer_id" value="{esc(r["id"])}"'
        f'{" checked" if r["id"] == c["dlna_renderer_id"] else ""} required><span><strong>{esc(r["name"])}</strong>'
        f'<small>{esc(r.get("model") or "")}</small></span></label>' for r in svc._scan_results)
    found = (f'<form method="post" action="/setup/dlna/select" class="stack">{csrf(req)}<fieldset><legend>{esc(t("target.dlna_choice"))}'
             f'</legend>{rows}</fieldset><button class="primary">{esc(t("wizard.next"))}</button></form>'
             if rows else f'<p class="muted">{esc(t("target.no_results"))}</p>')
    saved = ""
    if svc.dlna_ready():                                    # saved earlier (the list of a search does not survive a restart)
        name = c["dlna_renderer_label"] or t("state.not_configured")
        saved = (f'<form method="post" action="/setup/dlna/saved" class="stack">{csrf(req)}'
                 f'<p>{esc(t("target.saved_target"))}: <strong>{esc(name)}</strong></p>'
                 f'<button>{esc(t("wizard.dlna.use_saved"))}</button></form>')
    body = f"""{wizard_steps(req, 4, at="/setup/dlna")}<section class="card narrow"><h1>{esc(t("wizard.dlna.title"))}</h1>
<p>{esc(t("wizard.dlna.text"))}</p>{saved}<form method="post" action="/setup/dlna/scan" class="stack">{csrf(req)}
<button>{esc(t("dlna.search.button"))}</button></form>{found}{_back_to_playback(req)}</section>"""
    return page(req.ui, req, t("wizard.dlna.title"), body, wizard=True)


def setup_dlna_scan(req):
    t = req.t
    r = req.ui.svc.dlna_scan()
    if r["ok"]:
        return _srv().redirect("/setup/dlna", t("dlna.found", n=len(r["renderers"])), req.secure)
    return _srv().redirect("/setup/dlna", t("dlna.scan_failed." + r["error"]), req.secure, error=True)


def setup_dlna_select(req):
    """The wizard's explicit choice: save the device of the last search AND make UPnP/DLNA the playback system."""
    if not req.ui.svc.select_renderer(req.form.get("renderer_id", "")):
        return _srv().redirect("/setup/dlna", req.t("dlna.unknown_renderer"), req.secure, error=True)
    return _srv().redirect("/setup/finish")


def setup_dlna_saved(req):
    if not req.ui.svc.use_dlna():
        return _srv().redirect("/setup/dlna", req.t("target.not_ready.dlna"), req.secure, error=True)
    return _srv().redirect("/setup/finish")


def setup_lyrion_get(req):
    from . import views_network
    t, svc = req.t, req.ui.svc
    found = svc.discover_servers(timeout=1.5)
    opts = "".join(f"""<form method="post" action="/setup/lyrion" class="server">{csrf(req)}
<input type="hidden" name="lms_host" value="{esc(s["host"])}"><input type="hidden" name="lms_port" value="{esc(s["port"])}">
<button class="choice"><strong>{esc(s["name"] or s["host"])}</strong><small>{esc(s["host"])}:{esc(s["port"])} · Lyrion {esc(s["version"])}</small></button>
</form>""" for s in found) or f'<p class="muted">{esc(t("wizard.lyrion.none_found"))}</p>'
    body = f"""{wizard_steps(req, 3, at="/setup/lyrion")}<section class="card narrow"><h1>{esc(t("wizard.lyrion.title"))}</h1>
<p>{esc(t("wizard.lyrion.text"))}</p><h2>{esc(t("wizard.lyrion.found"))}</h2><div class="choices">{opts}</div>
<h2>{esc(t("wizard.lyrion.manual"))}</h2><form method="post" action="/setup/lyrion" class="stack inline">{csrf(req)}
<label>{esc(t("field.lms_host"))}<input name="lms_host" value="{esc(svc.store.get("lms_host"))}" required spellcheck="false" autocapitalize="off"></label>
<label class="port">{esc(t("field.lms_port"))}<input name="lms_port" value="{esc(svc.store.get("lms_port"))}" inputmode="numeric" required></label>
<button class="primary">{esc(t("wizard.lyrion.connect"))}</button></form>
{views_network.setup_hint(req)}{_back_to_playback(req)}</section>"""
    return page(req.ui, req, t("wizard.lyrion.title"), body, wizard=True)


def setup_lyrion_post(req):
    from ..config import validate
    t, svc = req.t, req.ui.svc
    try:
        v = validate({"lms_host": req.form.get("lms_host", ""), "lms_port": req.form.get("lms_port", "9000")})
    except SettingError as e:
        return _srv().redirect("/setup/lyrion", err_text(req, e), req.secure, error=True)
    if not v["lms_host"]:
        return _srv().redirect("/setup/lyrion", t("error.setting", field=t("field.lms_host"), reason=t("error.invalid_host")), req.secure,
                               error=True)
    chk = svc.check_server(v["lms_host"], v["lms_port"])
    if not chk["reachable"]:
        return _srv().redirect("/setup/lyrion", t("wizard.lyrion.unreachable", server=f'{v["lms_host"]}:{v["lms_port"]}'), req.secure, error=True)
    svc.store.update(v)
    return _srv().redirect("/setup/target", t("wizard.lyrion.connected", version=chk["version"]), req.secure)


def target_choices(req, selected: str, action: str) -> str:
    t, svc = req.t, req.ui.svc
    try:
        targets = svc.list_targets()
    except Exception:
        return f'<p class="error">{esc(t("wizard.target.unreachable"))}</p>'
    if not targets:
        return f'<p class="muted">{esc(t("wizard.target.none"))}</p>'
    from .views_target import describe_saved, saved_note
    rows = []
    label = req.ui.svc.store.get("target_label")
    info = describe_saved(targets, selected, label)
    chosen = info["chosen"]                       # preselected ONLY when the saved target is clearly identified
    for x in targets:
        kind = t("target.group") if x["kind"] == "group" else (x.get("model") or t("target.player"))
        state = t("target.online") if x["connected"] else t("target.offline")
        if x is chosen:
            mark = f' · <em class="saved-mark">{esc(t("target.saved_mark"))}</em>'
        elif chosen is None and selected and x["id"] == selected and not action.startswith("/setup"):
            mark = f' · <em class="saved-mark">{esc(t("target.saved_id"))}</em>'      # the stored id, not a confirmed target
        else:
            mark = ""
        rows.append(f"""<label class="choice radio"><input type="radio" name="target_player" value="{esc(x["kind"])}:{esc(x["id"])}"
{" checked" if x is chosen else ""} required><span><strong>{esc(x["name"])}</strong><small>{esc(kind)} · {esc(state)}{mark}</small></span></label>""")
    setup = action.startswith("/setup")
    pending = "" if setup else f' data-pending="{esc(t("target.pending"))}"'      # app.js: "not saved yet" once the choice changes
    note = "" if setup else saved_note(req, info, label)
    return f"""{note}<form method="post" action="{action}" class="stack"{pending}>{csrf(req)}<fieldset><legend>{esc(t("wizard.target.legend"))}</legend>
{"".join(rows)}</fieldset><p class="help">{esc(t("wizard.target.help"))}</p><button{' class="primary"' if setup else ""}>{esc(t("wizard.next") if setup else t("target.save_target"))}</button></form>"""


def saved_choice(targets: list, tid: str, label: str):
    """The ONE listed target that is clearly the saved one, else None (see views_target.describe_saved)."""
    from .views_target import describe_saved
    return describe_saved(targets, tid, label)["chosen"]


def setup_target_get(req):
    t = req.t
    body = f"""{wizard_steps(req, 4)}<section class="card narrow"><h1>{esc(t("wizard.target.title"))}</h1><p>{esc(t("wizard.target.text"))}</p>
{target_choices(req, req.ui.svc.store.get("target_player"), "/setup/target")}{_back_to_playback(req)}</section>"""
    return page(req.ui, req, t("wizard.target.title"), body, wizard=True)


def setup_target_post(req):
    try:
        req.ui.svc.store.update(_with_label(req, {"target_player": req.form.get("target_player", ""), "playback_backend": "lyrion"}))
    except SettingError as e:
        return _srv().redirect("/setup/target", err_text(req, e), req.secure, error=True)
    return _srv().redirect("/setup/finish")


def finish_target(req, st) -> str:
    """Wizard summary: Lyrion server + player as before; with UPnP/DLNA active (wizard opened again) the system and its renderer."""
    t = req.t
    if (st.get("playback") or {}).get("backend") == "dlna":
        return (f'<div><dt>{esc(t("dash.backend"))}</dt><dd>{esc(t("backend.dlna"))}</dd></div>'
                f'<div><dt>{esc(t("dash.plays_on"))}</dt><dd>{esc(target_name(req, st))}</dd></div>')
    return (f'<div><dt>{esc(t("dash.server"))}</dt><dd>{esc(st["lyrion"]["server"] or "–")}</dd></div>'
            f'<div><dt>{esc(t("dash.target"))}</dt><dd>{esc(target_name(req, st))}</dd></div>')


def setup_finish_get(req):
    t, svc = req.t, req.ui.svc
    st = svc.status()
    body = f"""{wizard_steps(req, 5)}<section class="card narrow"><h1>{esc(t("wizard.finish.title"))}</h1><p>{esc(t("wizard.finish.text"))}</p>
<dl class="facts"><div><dt>{esc(t("field.device_name"))}</dt><dd>{esc(svc.store.get("device_name"))}</dd></div>
{finish_target(req, st)}</dl>
<form method="post" action="/diagnostics/test" class="stack">{csrf(req)}<input type="hidden" name="back" value="/setup/finish">
<button>{esc(t("action.test_sound"))}</button><p class="help">{esc(t("diag.test.help"))}</p></form>
<form method="post" action="/setup/finish">{csrf(req)}<button class="primary">{esc(t("wizard.finish.done"))}</button></form></section>"""
    return page(req.ui, req, t("wizard.finish.title"), body, wizard=True)


def setup_finish_post(req):
    req.ui.svc.store.update({"setup_complete": True})
    return _srv().redirect("/", req.t("flash.setup_done"), req.secure)


# ============================================================== login / logout
LOGIN_RETURN = ("/app/",)        # the only pages a login may return to (the opt-in web build); never a free URL


def _login_next(value) -> str | None:
    return value if value in LOGIN_RETURN else None


@public
def login_get(req):
    t, ui = req.t, req.ui
    if not ui.svc.auth.has_password():
        return _srv().redirect("/setup")
    nxt = _login_next((req.query.get("next") or [""])[-1])
    if req.session:
        return _srv().redirect(nxt or "/")
    body = f"""<section class="card narrow"><h1>{esc(t("login.title"))}</h1>{lang_switch(req)}
<form method="post" action="/login" class="stack"><input type="text" name="username" value="owner" autocomplete="username" hidden>{f'<input type="hidden" name="next" value="{esc(nxt)}">' if nxt else ""}
<label>{esc(t("field.password"))}<input type="password" name="password" autocomplete="current-password" required autofocus></label>
<button class="primary">{esc(t("login.submit"))}</button></form><p class="help">{esc(t("login.help"))}</p></section>"""
    return page(ui, req, t("login.title"), body)


@public
def login_post(req):
    ui = req.ui
    nxt = _login_next(req.form.get("next"))
    try:
        sid, _ = ui.svc.auth.login(req.client, req.form.get("password", ""))
    except AuthError as e:
        return _srv().redirect("/login" + (f"?next={nxt}" if nxt else ""), err_text(req, e), req.secure, error=True)
    return _srv().redirect(nxt or "/").cookie(_srv().COOKIE, sid, req.secure)


def logout_post(req):
    req.ui.svc.auth.sessions.destroy(req.sid)
    return _srv().redirect("/login", req.t("flash.logged_out"), req.secure).cookie(_srv().COOKIE, "", req.secure, max_age=0)


def pairing_confirm_card(req) -> str:
    """The number to compare and the two answers; empty without a pending request. Also carries the last refusal."""
    t, svc = req.t, req.ui.svc
    st = svc.status()["bluetooth"]
    r = svc.pairing_request()
    if r is None:
        why = st.get("pairing_refusal")
        return (f'<section class="card warn wide" role="alert"><p>{esc(t("pairing.refused." + why))}</p></section>'
                if why and st["pairing_open"] else "")
    answer = lambda value, key, cls: (f'<form method="post" action="/pairing/confirm" class="inline">{csrf(req)}'
                                      f'<input type="hidden" name="id" value="{esc(r["id"])}"><input type="hidden" name="value" value="{value}">'
                                      f'<button class="{cls}">{esc(t(key))}</button></form>')
    return (f'<section class="card wide pair-confirm" role="alertdialog" aria-labelledby="pair-h">'
            f'<h2 id="pair-h">{esc(t("pairing.confirm.title", device=r["name"]))}</h2>'
            f'<p class="passkey" translate="no">{esc(r["code"])}</p>'
            f'<p>{esc(t("pairing.confirm.help", seconds=r["remaining_s"]))}</p>'
            f'{answer("allow", "pairing.confirm.allow", "primary")}{answer("deny", "pairing.confirm.deny", "danger")}</section>')


def pairing_confirm(req):
    allow = req.form.get("value") == "allow"
    ok = req.ui.svc.decide_pairing(req.form.get("id", ""), allow)
    key = ("flash.pairing_confirmed" if allow else "flash.pairing_denied") if ok else "error.pairing_request_gone"
    return _srv().redirect(safe_back(req, "/pairing"), req.t(key), req.secure, error=not ok)


# ============================================================== dashboard
def dashboard(req):
    t, svc = req.t, req.ui.svc
    st = svc.status()
    p = st["bluetooth"]
    allowed = st["bridge"]["audio_permission"] == "allowed"
    pairing = (toggle_form(req, "/pairing/close", t("pairing.close"), "off", True,
                           f'<p class="countdown" data-remaining="{p["pairing_remaining_s"]}" data-name="{esc(p["name"])}" id="live-pairing">'
                           f'{esc(t("pairing.open_for", name=p["name"], seconds=p["pairing_remaining_s"]))}</p>')
               if p["pairing_open"] else toggle_form(req, "/pairing/open", t("pairing.open", duration=duration_text(req, svc.store.get("pairing_seconds"))), "on", False,
                                                     f'<p class="help">{esc(t("pairing.help", name=p["name"]))}</p>'))
    degraded = "".join(f'<li>{esc(t("degraded." + d))}</li>' for d in st["degraded"])
    sysd = st["system"] or {}
    body = f"""{headline_card(req, st)}
<div id="live-confirm" data-request="{esc(p["pairing_request"])}">{pairing_confirm_card(req)}</div>
{f'<section class="card warn" role="alert"><h2>{esc(t("dash.attention"))}</h2><ul>{degraded}</ul></section>' if degraded else ''}
<div class="grid three">
<section class="card"><h2>{esc(t("dash.pairing"))}</h2>{pairing}</section>
<section class="card"><h2>{esc(t("dash.audio"))}</h2>{toggle_form(req, "/audio", t("audio.allowed") if allowed else t("audio.blocked"),
        "off" if allowed else "on", allowed, f'<p class="help">{esc(t("audio.help"))}</p>')}</section>
<section class="card"><h2>{esc(t("dash.test"))}</h2><form method="post" action="/diagnostics/test">{csrf(req)}<input type="hidden" name="back" value="/">
<button>{esc(t("action.test_sound"))}</button></form><p class="help">{esc(t("diag.test.help"))}</p></section>
<section class="card wide system-strip"><h2>{esc(t("dash.system"))}</h2><dl class="metrics strip">
<div><dt>{esc(t("sys.cpu"))}</dt><dd>{esc(fmt(sysd.get("cpu_percent"), "%"))}</dd></div>
<div><dt>{esc(t("sys.temp"))}</dt><dd>{esc(fmt(sysd.get("temperature_c"), " °C"))}</dd></div>
<div><dt>{esc(t("sys.memory"))}</dt><dd>{esc(fmt((sysd.get("memory") or {}).get("used_percent"), "%"))}</dd></div></dl>
<a href="/system">{esc(t("dash.more"))}</a></section></div>"""
    return page(req.ui, req, t("nav.status"), body, active="/", live=True)


def fmt(v, unit="") -> str:
    return "–" if v is None else f"{v}{unit}"


def pairing_open(req):
    if not req.ui.svc.open_pairing():
        key = "error.pairing_reset" if req.ui.svc.bond_reset_pending else "error.pairing_adapter"
        return _srv().redirect(safe_back(req, "/"), req.t(key), req.secure, error=True)
    return _srv().redirect(safe_back(req, "/"), req.t("flash.pairing_opened"), req.secure)


def pairing_close(req):
    if not req.ui.svc.close_pairing():
        return _srv().redirect(safe_back(req, "/"), req.t("error.pairing_adapter"), req.secure, error=True)
    return _srv().redirect(safe_back(req, "/"), req.t("flash.pairing_closed"), req.secure)


def audio_post(req):
    on = req.form.get("value") == "on"
    req.ui.svc.set_audio_allowed(on)
    return _srv().redirect(safe_back(req, "/"), req.t("flash.audio_on" if on else "flash.audio_off"), req.secure)


def safe_back(req, default: str) -> str:
    return local_path(req.form.get("back", ""), default)


def local_path(p: str, default: str = "/") -> str:
    """``p`` if it is a path on this device, else ``default``. Browsers treat a backslash like a slash, so "/\\evil" is
    "//evil" (another host); control characters would inject headers (review L10)."""
    if (not p or not p.startswith("/") or p.startswith("//") or "\\" in p or any(ord(c) < 0x20 or ord(c) == 0x7F for c in p)):
        return default
    u = urllib.parse.urlsplit(p)
    return p if not u.scheme and not u.netloc else default


# ============================================================== pairing page
_ICON_EDIT = ('<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" focusable="false"><path d="M4 20h4L19 9l-4-4L4 16v4z" '
              'fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round"/></svg>')
_ICON_TRASH = ('<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" focusable="false"><path d="M5 7h14M10 7V4h4v3M7 7l1 13h8l1-13" '
               'fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>')


def device_row(req, d: dict) -> str:
    """One compact row per bonded phone: state dot, name and status, the permission switch and two small icon buttons (rename,
    forget). Renaming opens an inline field (app.js; without script the field is simply shown); forgetting always asks first.
    The Bluetooth address is a detail inside the rename panel, not the headline."""
    t = req.t
    shown = d.get("label") or d["name"] or d["address"]
    hidden = f'<input type="hidden" name="address" value="{esc(d["address"])}">'
    uid = hashlib.sha256(str(d["address"]).encode()).hexdigest()[:8]
    status, kind = (t("state.connected"), "connected") if d["connected"] else (t("state.not_connected"), "idle")
    switch = ""
    if req.ui.svc.can_disable_devices() and _MAC.match(str(d["address"]).upper()):   # the policy is kept per Bluetooth address
        on = d.get("enabled", True) and not d.get("blocked")        # blocked in BlueZ without a switch: offer "on"
        if not d.get("enabled", True):
            status, kind = t("pairing.disabled.pending" if d.get("blocked") is False else "pairing.disabled"), "off"
        elif d.get("blocked"):
            status, kind = t("pairing.enabled.pending"), "off"
        confirm = f' data-confirm="{esc(t("pairing.disable.confirm"))}"' if on else ""
        switch = (f'<form method="post" action="/devices/enabled" class="device-switch"{confirm}>{csrf(req)}{hidden}'
                  f'<input type="hidden" name="enabled" value="{"0" if on else "1"}">'
                  f'<button type="submit" class="sw" role="switch" aria-checked="{"true" if on else "false"}" '
                  f'aria-label="{esc(t("pairing.allow.name", device=shown))}" title="{esc(t("pairing.disable" if on else "pairing.enable"))}"></button></form>')
    return f"""<li class="device" data-state="{kind}"><div class="device-head"><div class="device-id"><strong class="device-name">{esc(shown)}</strong>
<span class="device-status">{esc(status)}</span></div>{switch}
<button type="button" class="icon rename-toggle" hidden aria-expanded="true" aria-controls="rename-{uid}" aria-label="{esc(t("pairing.rename.name", device=shown))}" title="{esc(t("pairing.rename"))}">{_ICON_EDIT}</button>
<form method="post" action="/devices/remove" class="device-forget" data-confirm="{esc(t("pairing.remove.confirm"))}">{csrf(req)}{hidden}
<button type="submit" class="icon danger" aria-label="{esc(t("pairing.forget.name", device=shown))}" title="{esc(t("pairing.forget"))}">{_ICON_TRASH}</button></form></div>
<form method="post" action="/devices/label" class="device-rename" id="rename-{uid}">{csrf(req)}{hidden}
<label><span class="sr">{esc(t("pairing.label"))}</span><input name="label" value="{esc(d.get("label", ""))}" maxlength="40" placeholder="{esc(t("pairing.label"))}" autocomplete="off"></label>
<button class="small primary">{esc(t("action.save"))}</button>
<p class="muted">{esc(t("pairing.address"))}: <code class="mac" translate="no">{esc(d["address"])}</code></p></form></li>"""


def device_enabled(req):
    want = req.form.get("enabled", "")
    result = req.ui.svc.set_device_enabled(req.form.get("address", ""), want == "1") if want in ("0", "1") else "unknown"
    key = {"ok": "flash.device_enabled" if want == "1" else "flash.device_disabled", "pending": "flash.device_pending",
           "unknown": "flash.device_not_found"}[result]
    return _srv().redirect("/pairing", req.t(key), req.secure, error=result == "unknown")


def pairing_page(req):
    t, svc = req.t, req.ui.svc
    st = svc.status()["bluetooth"]
    devs = svc.paired_devices()
    rows = "".join(device_row(req, d) for d in devs)
    win = (toggle_form(req, "/pairing/close", t("pairing.close"), "off", True,
                       f'<input type="hidden" name="back" value="/pairing"><p class="countdown" data-remaining="{st["pairing_remaining_s"]}" data-name="{esc(st["name"])}" '
                       f'id="live-pairing">{esc(t("pairing.open_for", name=st["name"], seconds=st["pairing_remaining_s"]))}</p>')
           if st["pairing_open"] else toggle_form(req, "/pairing/open", t("pairing.open", duration=duration_text(req, svc.store.get("pairing_seconds"))), "on", False,
                                                  f'<input type="hidden" name="back" value="/pairing"><p class="help">{esc(t("pairing.help", name=st["name"]))}</p>'))
    body = f"""<h1>{esc(t("nav.pairing"))}</h1>
<div id="live-confirm" data-request="{esc(st["pairing_request"])}">{pairing_confirm_card(req)}</div><div class="grid two">
<section class="card"><h2>{esc(t("pairing.window"))}</h2>{win}<p class="help">{esc(t("pairing.guest_hint", name=st["name"]))}</p></section>
<section class="card wide"><h2>{esc(t("pairing.devices"))}</h2>{f'<ul class="devices">{rows}</ul>' if rows else f'<p class="muted">{esc(t("pairing.no_devices"))}</p>'}
<p class="help">{esc(t("pairing.one_source"))}</p></section></div>"""
    return page(req.ui, req, t("nav.pairing"), body, active="/pairing", live=True)


def device_remove(req):
    ok = req.ui.svc.remove_device(req.form.get("address", ""))
    return _srv().redirect("/pairing", req.t("flash.device_removed" if ok else "flash.device_not_found"), req.secure, error=not ok)


def device_label(req):
    try:
        req.ui.svc.set_device_label(req.form.get("address", ""), req.form.get("label", ""))
    except SettingError as e:
        return _srv().redirect("/pairing", err_text(req, e), req.secure, error=True)
    return _srv().redirect("/pairing", req.t("flash.saved"), req.secure)


# ============================================================== settings (overview + one page per section)
def field(req, key, value, kind="text", help_key: str | None = None, **attrs) -> str:
    t = req.t
    extra = " ".join(f'{k.replace("_", "-")}="{esc(v)}"' for k, v in attrs.items())
    desc = f' aria-describedby="help-{key}"' if help_key else ""
    helptext = f'<span class="help" id="help-{key}">{esc(t(help_key))}</span>' if help_key else ""
    if kind == "checkbox":
        return (f'<label class="check"><input type="checkbox" name="{key}" value="on"{" checked" if value else ""}{desc} {extra}>'
                f'<span>{esc(t("field." + key))}</span></label>{helptext}')
    if kind == "textarea":
        return (f'<label>{esc(t("field." + key))}<textarea name="{key}" rows="5" spellcheck="false"{desc} {extra}>{esc(value)}</textarea>'
                f'</label>{helptext}')
    return f'<label>{esc(t("field." + key))}<input type="{kind}" name="{key}" value="{esc(value)}"{desc} {extra}></label>{helptext}'


def select(req, key, value, choices, help_key: str | None = None) -> str:
    t = req.t
    desc = f' aria-describedby="help-{key}"' if help_key else ""
    opts = "".join(f'<option value="{c}"{" selected" if c == value else ""}>{esc(t("choice." + key + "." + c))}</option>' for c in choices)
    helptext = f'<span class="help" id="help-{key}">{esc(t(help_key))}</span>' if help_key else ""
    return f'<label>{esc(t("field." + key))}<select name="{key}"{desc}>{opts}</select></label>{helptext}'


SECTIONS = ("target", "playback", "bluetooth", "access", "mqtt", "logging", "appearance", "security", "network", "update", "backup")


def section_summary(req, name: str) -> str:
    t, c, svc = req.t, req.ui.svc.store.all(), req.ui.svc
    if name == "target":
        from .views_target import summary as target_summary
        return target_summary(req)
    if name == "lyrion":
        return f'{c["lms_host"] or t("state.not_configured")} · {c["target_label"] or c["target_player"] or "–"}'
    if name == "dlna":
        from .views_dlna import summary as dlna_summary
        return dlna_summary(req)
    if name == "playback":
        return f'{t("choice.pause_strategy." + c["pause_strategy"])} · {"MP3 320 kbit/s" if svc.mp3_only else c["stream_format"].upper()}'
    if name == "bluetooth":
        return f'{c["device_name"]} · {t("summary.pairing_minutes", minutes=c["pairing_seconds"] // 60)}'
    if name == "access":
        acc = svc.access
        return f'{acc.main_name() if acc else c["local_hostname"] + ".local"} · {t("choice.tls_mode." + c["tls_mode"])}'
    if name == "mqtt":
        if not c["mqtt_enabled"]:
            return t("mqtt.disabled")
        n = sum(1 for k in ("mqtt_allow_pairing", "mqtt_allow_audio", "mqtt_allow_test", "mqtt_allow_devices") if c[k])
        return f'{c["mqtt_host"]} · ' + (t("summary.read_only") if n == 0 else t("summary.controls", n=n))
    if name == "appearance":
        return f'{t("choice.language." + c["language"])} · {t("choice.theme." + c["theme"])}'
    if name == "logging":
        return f'{c["syslog_host"]}:{c["syslog_port"]} (TLS)' if c["syslog_enabled"] else t("summary.syslog_off")
    if name == "network":
        from .views_network import summary
        return summary(req)
    if name in ("update", "backup"):
        from .views_update import summary as update_summary
        return update_summary(req, name)
    return t("summary.security")


def settings_page(req):
    t = req.t
    from . import flutter_web
    href = lambda n: flutter_web.PREFIX + "/" if n == "target" and flutter_web.enabled() else f"/settings/{n}"   # noqa: E731
    items = "".join(f"""<li><a class="setting-link" href="{href(n)}"><span><strong>{esc(t("settings." + n))}</strong>
<small>{esc(section_summary(req, n))}</small></span><span aria-hidden="true" class="chev">›</span></a></li>""" for n in SECTIONS)
    body = f"""<h1>{esc(t("nav.settings"))}</h1><nav aria-label="{esc(t("nav.settings"))}"><ul class="settings-list">{items}</ul></nav>"""
    return page(req.ui, req, t("nav.settings"), body, active="/settings")


def section_page(req, name: str, inner: str, back: str = "/settings", back_key: str = "nav.settings"):
    t = req.t
    body = (f'<p class="back"><a href="{back}">‹ {esc(t(back_key))}</a></p><h1>{esc(t("settings." + name))}</h1>'
            f'<div class="stack-cards">{inner}</div>')
    return page(req.ui, req, t("settings." + name), body, active="/settings")


def form_card(req, title_key: str, action: str, inner: str, note_key: str | None = None, button_key: str = "action.save",
              danger: bool = False, confirm_key: str | None = None) -> str:
    t = req.t
    conf = f' data-confirm="{esc(t(confirm_key))}"' if confirm_key else ""
    note = f'<p class="help">{esc(t(note_key))}</p>' if note_key else ""
    return (f'<section class="card"><h2>{esc(t(title_key))}</h2><form method="post" action="{action}" class="stack"{conf}>{csrf(req)}'
            f'{inner}{note}<button{" class=danger" if danger else ""}>{esc(t(button_key))}</button></form></section>')


def settings_lyrion_get(req):
    from .views_target import state_line, tech, use_form
    c, svc = req.ui.svc.store.all(), req.ui.svc
    on = c["playback_backend"] == "lyrion"
    head = (f'<section class="card">{state_line(req, "lyrion")}'
            f'{use_form(req, "lyrion", back="/settings/lyrion") if not on and svc.lyrion_ready() else ""}</section>')
    inner = (head + form_card(req, "settings.lyrion_server", "/settings/lyrion",
                              field(req, "lms_host", c["lms_host"], spellcheck="false", autocapitalize="off") +
                              field(req, "lms_port", c["lms_port"], inputmode="numeric")) +
             f'<section class="card"><h2>{esc(req.t("target.lyrion_choice"))}</h2>{target_choices(req, c["target_player"], "/settings/target")}</section>'
             f'<section class="card">{tech(req, "target.tech.lyrion", "target.tech.both")}</section>')
    return section_page(req, "lyrion", inner, back="/settings/target", back_key="settings.target")


def settings_playback_get(req):
    c = req.ui.svc.store.all()
    if req.ui.svc.mp3_only:                                   # the appliance: one format, only its title switch
        media = (f'<p class="help">{esc(req.t("help.mp3_only"))}</p>' +
                 field(req, "icy_mp3", c["icy_mp3"], "checkbox", help_key="help.icy_mp3"))
    else:
        media = (select(req, "stream_format", c["stream_format"], ("wav", "flac", "mp3"), "help.stream_format") +
                 field(req, "icy_metadata", c["icy_metadata"], "checkbox", help_key="settings.playback.help") +
                 field(req, "icy_mp3", c["icy_mp3"], "checkbox", help_key="help.icy_mp3"))
    level = (field(req, "bridge_gain_db", c["bridge_gain_db"], "number", help_key="help.bridge_gain_db", min="-12", max="12", step="1") +
             field(req, "audio_meter", c["audio_meter"], "checkbox", help_key="help.audio_meter"))
    return section_page(req, "playback", form_card(req, "settings.playback", "/settings/playback",
                        field(req, "override_lms", c["override_lms"], "checkbox", help_key="help.override_lms") +
                        select(req, "pause_strategy", c["pause_strategy"], ("drop_restart", "keepalive_silence"), "help.pause_strategy") +
                        media + level) + meter_card(req))


def meter_card(req) -> str:
    """The meter's numbers as they are now (reload to update); nothing when the meter is off."""
    t, m = req.t, req.ui.svc.runtime.level.stats()
    if m is None:
        return ""
    r = m["last_10_s"] or m["session"]
    if not r["seconds"]:
        return f'<section class="card"><h2>{esc(t("meter.title"))}</h2><p>{esc(t("meter.none"))}</p></section>'
    show = lambda v: "–" if v is None else f"{v} dBFS"
    rows = (("meter.peak", show(r["peak_dbfs"])), ("meter.rms", show(r["rms_dbfs"])), ("meter.clipped", r["clipped_samples"]),
            ("meter.out_peak", show(r["output_peak_dbfs"])), ("meter.gain", f'{m["applied_gain_db"]} dB'))
    return (f'<section class="card"><h2>{esc(t("meter.title"))}</h2><dl class="facts stacked">' +
            "".join(f"<dt>{esc(t(k))}</dt><dd>{esc(v)}</dd>" for k, v in rows) + "</dl></section>")


def settings_bluetooth_get(req):
    c = req.ui.svc.store.all()
    return section_page(req, "bluetooth", form_card(req, "settings.bluetooth", "/settings/bluetooth",
                        field(req, "device_name", c["device_name"], maxlength="32", help_key="help.device_name") +
                        field(req, "pairing_seconds", c["pairing_seconds"], "number", min="60", max="1800", step="30") +
                        select(req, "pairing_mode", c["pairing_mode"], ("open", "confirm"), "help.pairing_mode")))


def settings_mqtt_get(req):
    c, s = req.ui.svc.store.all(), req.ui.svc.store
    pw_hint = req.t("settings.mqtt.password_keep") if s.secret("mqtt_password") else ""
    conn = (field(req, "mqtt_enabled", c["mqtt_enabled"], "checkbox") + field(req, "mqtt_host", c["mqtt_host"], spellcheck="false") +
            field(req, "mqtt_port", c["mqtt_port"], inputmode="numeric") + field(req, "mqtt_username", c["mqtt_username"], autocomplete="off") +
            f'<label>{esc(req.t("field.mqtt_password"))}<input type="password" name="mqtt_password" autocomplete="new-password" '
            f'placeholder="{esc(pw_hint)}"></label>' +
            field(req, "mqtt_tls", c["mqtt_tls"], "checkbox") + field(req, "mqtt_ca_pem", c["mqtt_ca_pem"], "textarea", help_key="help.mqtt_ca_pem") +
            field(req, "mqtt_base_topic", c["mqtt_base_topic"]) + field(req, "mqtt_discovery_prefix", c["mqtt_discovery_prefix"]) +
            field(req, "mqtt_telemetry_s", c["mqtt_telemetry_s"], "number", min="60", max="3600", step="60"))
    controls = (f'<fieldset><legend>{esc(req.t("settings.mqtt.controls"))}</legend>' +
                field(req, "mqtt_allow_pairing", c["mqtt_allow_pairing"], "checkbox") +
                field(req, "mqtt_allow_audio", c["mqtt_allow_audio"], "checkbox") +
                field(req, "mqtt_allow_test", c["mqtt_allow_test"], "checkbox") +
                field(req, "mqtt_allow_devices", c["mqtt_allow_devices"], "checkbox", help_key="help.mqtt_allow_devices") +
                field(req, "mqtt_expose_pairing_code", c["mqtt_expose_pairing_code"], "checkbox", help_key="help.mqtt_expose_pairing_code") +
                "</fieldset>")
    inner = (form_card(req, "settings.mqtt.connection", "/settings/mqtt", conn, "settings.mqtt.help") +
             form_card(req, "settings.mqtt.controls", "/settings/mqtt/controls", controls, "settings.mqtt.controls_help"))
    return section_page(req, "mqtt", inner)


def settings_logging_get(req):
    c, svc = req.ui.svc.store.all(), req.ui.svc
    st = svc.syslog.state() if svc.syslog else None
    status = (f'<p>{esc(req.t("syslog.state", sent=st["sent"], queued=st["queued"], dropped=st["dropped"]))}</p>'
              + (f'<p class="error">{esc(st["last_error"])}</p>' if st and st["last_error"] else "")) if st else ""
    return section_page(req, "logging", form_card(req, "settings.logging", "/settings/logging",
                        field(req, "syslog_enabled", c["syslog_enabled"], "checkbox") +
                        field(req, "syslog_host", c["syslog_host"], spellcheck="false", autocapitalize="off") +
                        field(req, "syslog_port", c["syslog_port"], inputmode="numeric") +
                        field(req, "syslog_ca_pem", c["syslog_ca_pem"], "textarea", help_key="help.syslog_ca_pem") + status,
                        "settings.logging.help"))


def settings_logging(req):
    return _save(req, ("syslog_host", "syslog_port", "syslog_ca_pem"), ("syslog_enabled",), back="/settings/logging")


def browser_theme_card(req) -> str:
    """Theme of THIS browser (localStorage, static/theme.js); hidden without JavaScript, where the bridge's setting applies."""
    t = req.t

    def options(select_id, label, values):
        items = "".join(f'<option value="{v}">{esc(t(key))}</option>' for v, key in values)
        return f'<label>{esc(t(label))}<select id="{select_id}">{items}</select></label>'

    said = "".join(f' data-{k}="{esc(t("theme.status." + k))}"' for k in ("ok", "size", "format", "value", "contrast", "reset", "nostore"))
    return (f'<section class="card" id="browser-theme" hidden><h2>{esc(t("theme.browser"))}</h2><p>{esc(t("theme.browser.help"))}</p>'
            + options("theme-family", "theme.family", (("spectrum", "theme.spectrum"), ("classic", "theme.classic"), ("custom", "theme.custom")))
            + options("theme-mode", "theme.mode", (("bridge", "theme.mode.bridge"), ("system", "choice.theme.auto"),
                                                    ("light", "choice.theme.light"), ("dark", "choice.theme.dark")))
            + f'<label>{esc(t("theme.import"))}<input type="file" id="theme-file" accept=".json,application/json"></label>'
            f'<p><button type="button" id="theme-export">{esc(t("theme.export"))}</button> '
            f'<button type="button" id="theme-reset">{esc(t("theme.reset"))}</button></p>'
            f'<p role="status" id="theme-status"{said}></p></section>')


def settings_appearance_get(req):
    c = req.ui.svc.store.all()
    return section_page(req, "appearance", form_card(req, "settings.appearance", "/settings/appearance",
                        select(req, "language", c["language"], ("auto", "de", "en")) + select(req, "theme", c["theme"], ("auto", "light", "dark"))) + browser_theme_card(req))


def settings_security_get(req):
    t = req.t
    pw = (f'<input type="text" name="username" value="owner" autocomplete="username" hidden>'
          f'<label>{esc(t("field.password"))}<input type="password" name="old" autocomplete="current-password" required></label>'
          f'<label>{esc(t("field.new_password"))}<input type="password" name="new" autocomplete="new-password" minlength="10" required></label>'
          f'<label>{esc(t("field.confirm_password"))}<input type="password" name="confirm" autocomplete="new-password" minlength="10" required></label>')
    inner = (form_card(req, "settings.change_password", "/settings/password", pw, button_key="settings.change_password") +
             form_card(req, "settings.token.title", "/settings/token", "", "settings.token.help", "settings.token.rotate", danger=True,
                       confirm_key="settings.token.confirm") + app_access_card(req))
    return section_page(req, "security", inner)


def app_access_card(req) -> str:
    """The companion apps that hold an access token, each with a revoke button (DECISIONS #160)."""
    t, tokens = req.t, req.ui.svc.auth.app_tokens.list()
    rows = ""
    for a in tokens:
        rights = ", ".join(t("apps.scope." + s) for s in a["scopes"])
        used = time_str(a["last_used"]) if a["last_used"] else t("apps.never")
        rows += (f'<li class="device"><div class="device-head"><div class="device-id"><strong class="device-name">{esc(a["label"])}</strong>'
                 f'<span class="device-status">{esc(rights)}</span><span class="device-status">'
                 f'{esc(t("apps.dates", created=time_str(a["created"]), used=used))}</span></div>'
                 f'<form method="post" action="/settings/apps/revoke" data-confirm="{esc(t("apps.revoke.confirm"))}">{csrf(req)}'
                 f'<input type="hidden" name="id" value="{esc(a["id"])}"><button type="submit" class="small danger" '
                 f'aria-label="{esc(t("apps.revoke.name", app=a["label"]))}">{esc(t("apps.revoke"))}</button></form></div></li>')
    every = (f'<form method="post" action="/settings/apps/revoke" data-confirm="{esc(t("apps.revoke_all.confirm"))}">{csrf(req)}'
             f'<input type="hidden" name="id" value="*"><button type="submit" class="danger">{esc(t("apps.revoke_all"))}</button></form>')
    body = f'<ul class="devices">{rows}</ul>{every}' if rows else f'<p class="muted">{esc(t("apps.none"))}</p>'
    return f'<section class="card wide"><h2>{esc(t("apps.title"))}</h2><p class="help">{esc(t("apps.help"))}</p>{body}</section>'


def settings_apps_revoke(req):
    tokens, ident = req.ui.svc.auth.app_tokens, req.form.get("id", "")
    if ident == "*":
        tokens.revoke_all()
        ok = True
    else:
        ok = tokens.revoke(ident)
    if ok:
        req.ui.svc.logs("app access revoked by the owner")
    return _srv().redirect("/settings/security", req.t("flash.app_revoked" if ok else "flash.app_not_found"), req.secure, error=not ok)


def settings_access_get(req):
    t, svc, c = req.t, req.ui.svc, req.ui.svc.store.all()
    acc = svc.access
    info = acc.info() if acc else {}
    srv, ca = info.get("server"), info.get("ca")
    status = "".join(f"<div><dt>{esc(t(k))}</dt><dd>{v}</dd></div>" for k, v in (
        ("access.name", esc(info.get("main_name", c["local_hostname"] + ".local"))),
        ("access.mdns", esc(info.get("mdns_backend", "off"))),
        ("access.https", esc(t("access.on_port", port=info.get("https_port"))) if info.get("tls_available") else esc(t("access.off"))),
        ("access.cert_until", esc((srv or {}).get("not_after", "–")[:10])),
        ("access.ca_fp", f'<code class="fp">{esc((ca or {}).get("sha256", "–"))}</code>')))
    err = f'<p class="error" role="alert">{esc(t("access.error", error=info["error"]))}</p>' if info.get("error") else ""
    names = (field(req, "local_hostname", c["local_hostname"], help_key="help.local_hostname", spellcheck="false", autocapitalize="off") +
             field(req, "mdns_enabled", c["mdns_enabled"], "checkbox") +
             select(req, "mdns_backend", c["mdns_backend"], ("auto", "avahi", "builtin"), "help.mdns_backend") +
             field(req, "extra_hostnames", c["extra_hostnames"], help_key="help.extra_hostnames", spellcheck="false", autocapitalize="off"))
    tls = (select(req, "tls_mode", c["tls_mode"], ("local_ca", "custom", "proxy"), "help.tls_mode") +
           field(req, "trusted_proxies", c["trusted_proxies"], help_key="help.trusted_proxies", spellcheck="false") +
           field(req, "https_only", c["https_only"], "checkbox", help_key="help.https_only"))
    custom = (field(req, "custom_cert_pem", "", "textarea") + field(req, "custom_key_pem", "", "textarea", help_key="help.custom_key_pem"))
    inner = (f'<section class="card"><h2>{esc(t("access.status"))}</h2><dl class="facts stacked">{status}</dl>{err}'
             f'<p><a class="button" href="/trust">{esc(t("access.trust_link"))}</a></p>'
             f'<form method="post" action="/settings/access/renew">{csrf(req)}<button>{esc(t("access.renew"))}</button></form></section>' +
             form_card(req, "access.names", "/settings/access/names", names) +
             form_card(req, "access.tls", "/settings/access/tls", tls) +
             form_card(req, "access.custom", "/settings/access/custom", custom, "access.custom_help", "access.custom_install"))
    return section_page(req, "access", inner)


def _save(req, keys: tuple[str, ...], checkboxes: tuple[str, ...] = (), back: str = "/settings", before=None, ok_text=None):
    """Save a settings form all-or-nothing; ``before`` (e.g. storing a secret) runs only once every field validated."""
    from ..config.schema import validate
    changes = {k: req.form.get(k, "") for k in keys if k in req.form}
    for k in checkboxes:
        changes[k] = req.form.get(k) == "on"
    try:
        validate(changes)
        if before is not None:
            before()
        req.ui.svc.store.update(changes)
    except SettingError as e:
        return _srv().redirect(back, err_text(req, e), req.secure, error=True)
    return _srv().redirect(back, ok_text(req) if ok_text else req.t("flash.saved"), req.secure)


def _lyrion_saved_text(req) -> str:
    return req.t("flash.saved") if req.ui.svc.store.get("playback_backend") == "lyrion" else req.t("target.saved.lyrion_inactive")


def settings_lyrion(req):
    return _save(req, ("lms_host", "lms_port"), back="/settings/lyrion", ok_text=_lyrion_saved_text)


def settings_target(req):
    """Save the Lyrion player/group (the URL is older than the "Wiedergabeziel" page). Never switches the playback system."""
    try:
        req.ui.svc.store.update(_with_label(req, {"target_player": req.form.get("target_player", "")}))
    except SettingError as e:
        return _srv().redirect("/settings/lyrion", err_text(req, e), req.secure, error=True)
    return _srv().redirect("/settings/lyrion", _lyrion_saved_text(req), req.secure)


def settings_playback(req):
    from ..stream.encoders import mp3_encoder_path
    if req.ui.svc.mp3_only:                                   # the other switches are not on the page: leave them as they are
        return _save(req, ("pause_strategy", "bridge_gain_db"), ("override_lms", "icy_mp3", "audio_meter"), back="/settings/playback")
    if req.form.get("stream_format") == "mp3" and req.ui.svc.store.get("stream_format") != "mp3" and mp3_encoder_path() is None:
        return _srv().redirect("/settings/playback", req.t("error.encoder_missing"), req.secure, error=True)   # never select what cannot play
    return _save(req, ("pause_strategy", "stream_format", "bridge_gain_db"), ("override_lms", "icy_metadata", "icy_mp3", "audio_meter"),
                 back="/settings/playback")


def settings_bluetooth(req):
    return _save(req, ("device_name", "pairing_seconds", "pairing_mode"), back="/settings/bluetooth")


def settings_mqtt(req):
    pw = req.form.get("mqtt_password", "")
    store_pw = (lambda: req.ui.svc.store.set_secret("mqtt_password", pw)) if pw else None   # only after the form validated (L2)
    return _save(req, ("mqtt_host", "mqtt_port", "mqtt_username", "mqtt_base_topic", "mqtt_discovery_prefix", "mqtt_telemetry_s",
                       "mqtt_ca_pem"), ("mqtt_enabled", "mqtt_tls"), back="/settings/mqtt", before=store_pw)


def settings_mqtt_controls(req):
    return _save(req, (), ("mqtt_allow_pairing", "mqtt_allow_audio", "mqtt_allow_test", "mqtt_allow_devices",
                          "mqtt_expose_pairing_code"), back="/settings/mqtt")


def settings_appearance(req):
    r = _save(req, ("language", "theme"), back="/settings/appearance")
    lang = req.form.get("language")
    if lang in ("de", "en"):
        r.cookie(_srv().LANG_COOKIE, lang, req.secure, max_age=365 * 86400)
    return r


def settings_access_names(req):
    return _save(req, ("local_hostname", "extra_hostnames", "mdns_backend"), ("mdns_enabled",), back="/settings/access")


def settings_access_tls(req):
    want_https_only = req.form.get("https_only") == "on"
    if want_https_only and not req.ui.svc.store.get("https_only") and not req.secure:
        # lock-out protection: HTTPS-only can only be switched on from a working HTTPS session (proves the certificate is trusted)
        return _srv().redirect("/settings/access", req.t("error.https_only_needs_https"), req.secure, error=True)
    r = _save(req, ("tls_mode", "trusted_proxies"), ("https_only",), back="/settings/access")
    if req.ui.svc.access is not None:
        req.ui.svc.access.ensure_certificates()
        req.ui.ensure_https()
    return r


def settings_access_custom(req):
    from ..net.certs import CertError
    acc = req.ui.svc.access
    if acc is None:
        return _srv().redirect("/settings/access", req.t("error.generic"), req.secure, error=True)
    try:
        acc.install_custom(req.form.get("custom_cert_pem", ""), req.form.get("custom_key_pem", ""))
    except CertError as e:
        return _srv().redirect("/settings/access", cert_err_text(req, e), req.secure, error=True)
    return _srv().redirect("/settings/access", req.t("flash.cert_installed"), req.secure)


def settings_access_renew(req):
    from ..net.certs import CertError
    acc = req.ui.svc.access
    if acc is not None and acc.mode == "local_ca":
        try:
            acc.certs.issue_server(acc.cert_names())
            acc._load_ctx()
        except CertError as e:
            return _srv().redirect("/settings/access", cert_err_text(req, e), req.secure, error=True)
    return _srv().redirect("/settings/access", req.t("flash.cert_renewed"), req.secure)


def settings_password(req):
    f = req.form
    if f.get("new") != f.get("confirm"):
        return _srv().redirect("/settings/security", req.t("error.password_mismatch"), req.secure, error=True)
    try:
        req.ui.svc.auth.change_password(f.get("old", ""), f.get("new", ""), client=req.client)
    except AuthError as e:
        return _srv().redirect("/settings/security", err_text(req, e), req.secure, error=True)
    sid, _ = req.ui.svc.auth.sessions.create()                 # all old sessions are gone; keep this browser logged in
    return _srv().redirect("/settings/security", req.t("flash.password_changed"), req.secure).cookie(_srv().COOKIE, sid, req.secure)


def settings_token(req):
    req.ui.svc.rotate_stream_token()
    return _srv().redirect("/settings/security", req.t("flash.token_rotated"), req.secure)


# ============================================================== home-screen shortcut (PRODUCT_SPEC: "WebUI shortcut")
@public
def manifest(req):
    svc = req.ui.svc
    data = {"name": f"{PRODUCT_NAME} – {svc.store.get('device_name')}", "short_name": PRODUCT_NAME, "start_url": "/", "scope": "/",
            "display": "standalone", "background_color": BAR_COLOUR, "theme_color": BAR_COLOUR, "lang": req.t.lang,
            "description": req.t("brand.tagline"),
            "icons": [{"src": "/static/icon-192.png", "sizes": "192x192", "type": "image/png"},
                      {"src": "/static/icon-512.png", "sizes": "512x512", "type": "image/png"},
                      {"src": "/static/icon-maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"}]}
    r = _srv().Response(200, json.dumps(data), "application/manifest+json")
    r.headers.append(("Cache-Control", "no-cache"))
    return r


def sparkline(values: list, label: str, unit: str, width: int = 320, height: int = 56) -> str:
    """Inline SVG trend (no JS, no inline style - CSP). Screen readers get a text summary via aria-label."""
    pts = [v for v in values if v is not None]
    if len(pts) < 2:
        return f'<p class="muted">{esc(label)}: –</p>'
    lo, hi = min(pts), max(pts)
    span = (hi - lo) or 1.0
    step = width / (len(values) - 1)
    coords = " ".join(f"{i * step:.1f},{height - 4 - (v - lo) / span * (height - 8):.1f}" for i, v in enumerate(values) if v is not None)
    summary = f"{label}: min {lo:g}{unit}, max {hi:g}{unit}, now {pts[-1]:g}{unit}"
    return (f'<figure class="spark"><svg viewBox="0 0 {width} {height}" role="img" aria-label="{esc(summary)}" preserveAspectRatio="none">'
            f'<polyline class="spark-line" fill="none" points="{coords}"/></svg><figcaption>{esc(summary)}</figcaption></figure>')


# ============================================================== trust (public) + health
@public
def trust_page(req):
    t, acc = req.t, req.ui.svc.access
    info = acc.info() if acc else {}
    ca = info.get("ca") or {}
    https = (f"https://{info.get('main_name')}:{info.get('https_port')}/" if info.get("tls_available") else None)
    steps = "".join(f'<section class="card"><h2>{esc(t("trust." + p))}</h2><ol class="steps-list">' +
                    "".join(f"<li>{esc(t(f'trust.{p}.{i}'))}</li>" for i in range(1, 4)) + "</ol></section>"
                    for p in ("ios", "android", "windows", "macos", "linux"))
    body = f"""<h1>{esc(t("trust.title"))}</h1><p class="lead">{esc(t("trust.intro"))}</p>
<section class="card"><h2>{esc(t("trust.fingerprint"))}</h2><p><code class="fp" id="ca-fp">{esc(ca.get("sha256", "–"))}</code></p>
<p class="help">{esc(t("trust.verify"))}</p>
<p class="actions"><a class="button primary" href="/ca.crt" download="hifi-bridge-ca.crt">{esc(t("trust.download_pem"))}</a>
<a class="button" href="/ca.der" download="hifi-bridge-ca.cer">{esc(t("trust.download_der"))}</a></p>
<p class="help">{esc(t("trust.scope"))}</p>
{f'<p><a href="{esc(https)}">{esc(t("trust.open_https", url=https))}</a></p>' if https else ""}</section>
<div class="grid two">{steps}</div>"""
    return page(req.ui, req, t("trust.title"), body)


@public
def ca_pem(req):
    acc = req.ui.svc.access
    if acc is None or not acc.certs.ca_info():
        return _srv().Response(404, "no local CA", "text/plain")
    r = _srv().Response(200, acc.certs.ca_pem(), "application/x-pem-file")
    r.headers.append(("Content-Disposition", 'attachment; filename="hifi-bridge-ca.crt"'))
    return r


@public
def ca_der(req):
    acc = req.ui.svc.access
    if acc is None or not acc.certs.ca_info():
        return _srv().Response(404, "no local CA", "text/plain")
    r = _srv().Response(200, acc.certs.ca_der(), "application/x-x509-ca-cert")
    r.headers.append(("Content-Disposition", 'attachment; filename="hifi-bridge-ca.cer"'))
    return r


@public
def trust_proof(req):
    """P7: lets the flash tool authenticate this device's CA with the one-time trust key from the provisioning file. Public on purpose:
    the answer is useless without the trust key, and it exists only until the owner password is set."""
    from .. import provisioning, trustproof
    svc = req.ui.svc
    key = svc.store.secret("trust_key")
    acc = svc.access
    if not key or acc is None or not acc.certs.ca_info():
        r = _srv().json_response({"error": "not_available"}, 404)
    else:
        try:
            r = _srv().json_response(trustproof.answer(provisioning.decode_trust_key(key), (req.query.get("nonce") or [""])[-1],
                                                       acc.certs.ca_der()), 200)
        except ValueError:
            r = _srv().json_response({"error": "bad_nonce"}, 400)
    r.headers.append(("Cache-Control", "no-store"))
    return r


@public
def healthz(req):
    """For the service supervisor/watchdog. Details only for local callers; never secrets."""
    h = req.ui.svc.health()
    if req.peer in ("127.0.0.1", "::1"):
        return _srv().json_response(h, 200 if h["status"] != "failed" else 503)
    return _srv().json_response({"status": h["status"]}, 200 if h["status"] != "failed" else 503)


# ============================================================== diagnostics + system
def diagnostics_page(req):
    t, svc = req.t, req.ui.svc
    st = svc.status()
    logs = "\n".join(f"{time_str(ts)}  {m}" for ts, m in svc.logs.recent(80))
    faults = "".join(f'<li>{esc(time_str(f["t"]))} · {esc(f["kind"])}: {esc(f["detail"])}</li>' for f in svc.logs.faults()[-20:])
    states = "".join(f'<div><dt>{esc(t("dim." + k))}</dt><dd>{esc(t("state." + str(v)) if v else "–")}</dd></div>'
                     for k, v in st["bridge"].items())
    body = f"""<h1>{esc(t("nav.diagnostics"))}</h1><div class="grid two">
<section class="card"><h2>{esc(t("diag.test"))}</h2><form method="post" action="/diagnostics/test">{csrf(req)}<input type="hidden" name="back" value="/diagnostics">
<button class="primary">{esc(t("action.test_sound"))}</button></form><p class="help">{esc(t("diag.test.help"))}</p></section>
<section class="card"><h2>{esc(t("diag.lyrion"))}</h2><form method="post" action="/diagnostics/check">{csrf(req)}<button>{esc(t("diag.check"))}</button></form>
<p class="help">{esc(t("diag.lyrion.help"))}</p></section>
<section class="card"><h2>{esc(t("diag.states"))}</h2><dl class="facts">{states}</dl></section>
<section class="card"><h2>{esc(t("diag.bundle"))}</h2><p class="help">{esc(t("diag.bundle.help"))}</p>
<a class="button" href="/api/diagnostics" download="bridge-diagnostics.json" data-blob-download>{esc(t("diag.download"))}</a></section>
<section class="card wide"><h2>{esc(t("diag.faults"))}</h2>{f"<ul class=faults>{faults}</ul>" if faults else f'<p class="muted">{esc(t("diag.no_faults"))}</p>'}</section>
<section class="card wide"><h2>{esc(t("diag.logs"))}</h2><pre class="log" tabindex="0">{esc(logs)}</pre></section></div>"""
    return page(req.ui, req, t("nav.diagnostics"), body, active="/diagnostics")


def time_str(ts: float) -> str:
    import time
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts))


def diagnostics_test(req):
    r = req.ui.svc.diagnostic_test()
    msg = req.t("diag.test.started") if r == "started" else req.t("diag.test.refused", reason=req.t("refusal." + r.split(":", 1)[-1]))
    return _srv().redirect(safe_back(req, "/diagnostics"), msg, req.secure, error=r != "started")


def diagnostics_check(req):
    svc = req.ui.svc
    host, port = svc.store.get("lms_host"), svc.store.get("lms_port")
    if not host:
        return _srv().redirect("/diagnostics", req.t("state.not_configured"), req.secure)
    r = svc.check_server(host, port)
    msg = req.t("diag.check.ok", version=r["version"]) if r["reachable"] else req.t("diag.check.fail", server=f"{host}:{port}")
    return _srv().redirect("/diagnostics", msg, req.secure, error=not r["reachable"])


def system_page(req):
    t, svc = req.t, req.ui.svc
    s = svc.status()["system"] or {}
    mem, sto = s.get("memory") or {}, s.get("storage") or {}
    net = "".join(f'<div><dt>{esc(name)}</dt><dd>{esc(t("sys.net_value", rx=round(v.get("rx_bytes", 0) / 2**20, 1), tx=round(v.get("tx_bytes", 0) / 2**20, 1)))}'
                  f'{esc(" · " + t("sys.wifi", dbm=v["wifi_signal_dbm"])) if "wifi_signal_dbm" in v else ""}</dd></div>'
                  for name, v in (s.get("network") or {}).items())
    body = f"""<h1>{esc(t("nav.system"))}</h1><div class="grid two">
<section class="card wide"><h2>{esc(t("sys.health"))}</h2><dl class="metrics big">
<div><dt>{esc(t("sys.cpu"))}</dt><dd>{esc(fmt(s.get("cpu_percent"), "%"))}</dd></div>
<div><dt>{esc(t("sys.temp"))}</dt><dd>{esc(fmt(s.get("temperature_c"), " °C"))}<small>{esc(t("thermal." + str(s.get("thermal_state", "unknown"))))}</small></dd></div>
<div><dt>{esc(t("sys.load"))}</dt><dd>{esc(" / ".join(str(x) for x in s["load"]) if s.get("load") else "–")}</dd></div>
<div><dt>{esc(t("sys.memory"))}</dt><dd>{esc(fmt(mem.get("used_percent"), "%"))}<small>{esc(fmt(mem.get("available_mb"), " MB"))} {esc(t("sys.free"))}</small></dd></div>
<div><dt>{esc(t("sys.storage"))}</dt><dd>{esc(fmt(sto.get("used_percent"), "%"))}<small>{esc(fmt(sto.get("free_mb"), " MB"))} {esc(t("sys.free"))}</small></dd></div>
<div><dt>{esc(t("sys.uptime"))}</dt><dd>{esc(duration(s.get("uptime_s")))}</dd></div></dl></section>
<section class="card wide"><h2>{esc(t("sys.trend"))}</h2><div class="sparks">
{sparkline([h[1] for h in svc.history], t("sys.cpu"), " %")}
{sparkline([h[2] for h in svc.history], t("sys.temp"), " °C")}
{sparkline([h[3] for h in svc.history], t("sys.memory"), " %")}</div></section>
<section class="card"><h2>{esc(t("sys.network"))}</h2><dl class="facts">{net or "<p class=muted>–</p>"}</dl></section>
<section class="card"><h2>{esc(t("sys.mqtt"))}</h2><p>{esc(mqtt_text(req))}</p></section></div>"""
    return page(req.ui, req, t("nav.system"), body, active="/system")


def mqtt_text(req) -> str:
    m = req.ui.svc.status()["mqtt"]
    if not m.get("enabled"):
        return req.t("mqtt.disabled")
    return req.t("mqtt.connected", broker=m.get("broker", "")) if m.get("connected") else req.t("mqtt.disconnected", error=m.get("last_error") or "–")


def duration(s) -> str:
    if s is None:
        return "–"
    d, rem = divmod(int(s), 86400)
    h, rem = divmod(rem, 3600)
    return f"{d}d {h}h {rem // 60}m" if d else f"{h}h {rem // 60}m"


# ============================================================== JSON API (used by app.js; same auth + CSRF rules)
def api_status(req):
    return _srv().json_response(req.ui.svc.status())


def api_diagnostics(req):
    r = _srv().json_response(req.ui.svc.diagnostics_bundle())
    r.headers.append(("Content-Disposition", 'attachment; filename="bridge-diagnostics.json"'))
    return r


def routes(ui):
    from .views_network import routes as network_routes
    from .views_setup_network import routes as setup_network_routes
    from .views_update import routes as update_routes
    from .views_dlna import routes as dlna_routes
    from .views_target import routes as target_routes
    return target_routes(ui) | dlna_routes(ui) | network_routes(ui) | setup_network_routes(ui) | update_routes(ui) | {
        ("GET", "/setup"): setup_get, ("POST", "/setup"): setup_post, ("POST", "/lang"): lang_post,
        ("GET", "/setup/bluetooth"): setup_bluetooth_get, ("POST", "/setup/bluetooth"): setup_bluetooth_post,
        ("GET", "/setup/playback"): setup_playback_get, ("GET", "/setup/dlna"): setup_dlna_get,
        ("POST", "/setup/dlna/scan"): setup_dlna_scan, ("POST", "/setup/dlna/select"): setup_dlna_select,
        ("POST", "/setup/dlna/saved"): setup_dlna_saved,
        ("GET", "/setup/lyrion"): setup_lyrion_get, ("POST", "/setup/lyrion"): setup_lyrion_post,
        ("GET", "/setup/target"): setup_target_get, ("POST", "/setup/target"): setup_target_post,
        ("GET", "/setup/finish"): setup_finish_get, ("POST", "/setup/finish"): setup_finish_post,
        ("GET", "/login"): login_get, ("POST", "/login"): login_post, ("POST", "/logout"): logout_post,
        ("GET", "/"): dashboard, ("POST", "/pairing/open"): pairing_open, ("POST", "/pairing/close"): pairing_close,
        ("POST", "/pairing/confirm"): pairing_confirm,
        ("POST", "/audio"): audio_post, ("GET", "/pairing"): pairing_page, ("POST", "/devices/remove"): device_remove,
        ("POST", "/devices/label"): device_label, ("POST", "/devices/enabled"): device_enabled, ("GET", "/settings"): settings_page, ("POST", "/settings/lyrion"): settings_lyrion,
        ("GET", "/settings/lyrion"): settings_lyrion_get, ("GET", "/settings/playback"): settings_playback_get,
        ("GET", "/settings/bluetooth"): settings_bluetooth_get, ("GET", "/settings/access"): settings_access_get,
        ("GET", "/settings/mqtt"): settings_mqtt_get, ("GET", "/settings/appearance"): settings_appearance_get,
        ("GET", "/settings/security"): settings_security_get, ("GET", "/settings/logging"): settings_logging_get,
        ("POST", "/settings/logging"): settings_logging, ("POST", "/settings/mqtt/controls"): settings_mqtt_controls,
        ("POST", "/settings/access/names"): settings_access_names, ("POST", "/settings/access/tls"): settings_access_tls,
        ("POST", "/settings/access/custom"): settings_access_custom, ("POST", "/settings/access/renew"): settings_access_renew,
        ("GET", "/trust"): trust_page, ("GET", "/manifest.webmanifest"): manifest, ("GET", "/ca.crt"): ca_pem, ("GET", "/ca.der"): ca_der, ("GET", "/healthz"): healthz, ("GET", "/trust/proof"): trust_proof,
        ("POST", "/settings/target"): settings_target, ("POST", "/settings/playback"): settings_playback,
        ("POST", "/settings/bluetooth"): settings_bluetooth, ("POST", "/settings/mqtt"): settings_mqtt,
        ("POST", "/settings/appearance"): settings_appearance, ("POST", "/settings/password"): settings_password,
        ("POST", "/settings/token"): settings_token, ("POST", "/settings/apps/revoke"): settings_apps_revoke,
        ("GET", "/diagnostics"): diagnostics_page,
        ("POST", "/diagnostics/test"): diagnostics_test, ("POST", "/diagnostics/check"): diagnostics_check,
        ("GET", "/system"): system_page, ("GET", "/api/status"): api_status, ("GET", "/api/diagnostics"): api_diagnostics,
    }
