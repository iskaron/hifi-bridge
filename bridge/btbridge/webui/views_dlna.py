"""UPnP/DLNA renderer backend: detail settings view (docs/DLNA_BACKEND.md). Strings: i18n/dlna.<lang>.json, i18n/target.<lang>.json.

``/settings/dlna`` (reached from Settings -> "Playback target", views_target.py): whether UPnP/DLNA is active, the saved renderer, an
explicit "search" button (the ONLY thing that sends SSDP), and the result list from which one renderer is saved by id. Saving never
switches the playback system; only "Use UPnP/DLNA" does. The search result lives in the service; the browser never supplies a URL.
Plain forms, CSRF through the normal session check, no JavaScript needed."""
from __future__ import annotations


def _v():
    from . import views
    return views


def summary(req) -> str:
    c = req.ui.svc.store.all()
    if c["playback_backend"] != "dlna":
        return req.t("dlna.summary.off")
    return req.t("dlna.summary.on", name=c["dlna_renderer_label"] or "–")          # a name only, never the UUID


def dlna_get(req):
    """Detail view of the UPnP/DLNA system (reached from "Wiedergabeziel"): is it active, the saved device, an explicit search, the
    result list as a choice, "Save target" (switches nothing) and - only while inactive - "Use UPnP/DLNA"."""
    from .views_target import state_line, tech, use_form
    v, t, svc = _v(), req.t, req.ui.svc
    esc, csrf = v.esc, v.csrf(req)
    c = svc.store.all()
    on = c["playback_backend"] == "dlna"
    saved = c["dlna_renderer_label"] or (t("state.not_configured") if c["dlna_renderer_id"] else t("target.none_saved"))
    head = (f'<section class="card">{state_line(req, "dlna")}<dl class="facts"><div><dt>{esc(t("target.saved_target"))}</dt>'
            f'<dd>{esc(saved)}</dd></div></dl>{use_form(req, "dlna", back="/settings/dlna") if not on and svc.dlna_ready() else ""}</section>')
    rows = []
    for r in svc._scan_results:
        is_saved = r["id"] == c["dlna_renderer_id"]
        mark = f' · <em class="saved-mark">{esc(t("target.saved_mark"))}</em>' if is_saved else ""
        rows.append(f'<label class="choice radio"><input type="radio" name="renderer_id" value="{esc(r["id"])}"{" checked" if is_saved else ""} required>'
                    f'<span><strong>{esc(r["name"])}</strong><small>{esc(r.get("model") or "")}{mark}</small></span></label>')
    found = (f'<form method="post" action="/settings/dlna/select" class="stack" data-pending="{esc(t("target.pending"))}">{csrf}'
             f'<fieldset><legend>{esc(t("target.dlna_choice"))}</legend>{"".join(rows)}</fieldset>'
             f'<button>{esc(t("target.save_target"))}</button></form>') if rows else f'<p class="muted">{esc(t("target.no_results"))}</p>'
    search = (f'<section class="card"><h2>{esc(t("dlna.search"))}</h2><form method="post" action="/settings/dlna/scan" class="stack">{csrf}'
              f'<button>{esc(t("dlna.search.button"))}</button></form>{found}</section>')
    inner = head + search + f'<section class="card">{tech(req, "target.tech.dlna", "target.tech.both")}</section>'
    return v.section_page(req, "dlna", inner, back="/settings/target", back_key="settings.target")


def dlna_scan(req):
    v, t = _v(), req.t
    r = req.ui.svc.dlna_scan()
    if r["ok"]:
        return v._srv().redirect("/settings/dlna", t("dlna.found", n=len(r["renderers"])), req.secure)
    return v._srv().redirect("/settings/dlna", t("dlna.scan_failed." + r["error"]), req.secure, error=True)


def dlna_select(req):
    """Save a renderer of the last search as the UPnP/DLNA target. Switches nothing: while Lyrion plays it stays saved until "Use
    UPnP/DLNA" (/settings/target/activate); while UPnP/DLNA is active the new device applies at once (same as a new Lyrion player)."""
    v, t, svc = _v(), req.t, req.ui.svc
    if not svc.save_renderer(req.form.get("renderer_id", "")):
        return v._srv().redirect("/settings/dlna", t("dlna.unknown_renderer"), req.secure, error=True)
    on = svc.store.get("playback_backend") == "dlna"
    return v._srv().redirect("/settings/dlna", t("flash.saved") if on else t("target.saved.dlna_inactive"), req.secure)


def dlna_lyrion(req):
    """Older URL ("Go back to Lyrion"): an explicit activation of Lyrion, kept compatible."""
    v = _v()
    req.ui.svc.use_lyrion()
    return v._srv().redirect("/settings/dlna", req.t("flash.saved"), req.secure)


def routes(ui):
    return {("GET", "/settings/dlna"): dlna_get, ("POST", "/settings/dlna/scan"): dlna_scan,
            ("POST", "/settings/dlna/select"): dlna_select, ("POST", "/settings/dlna/lyrion"): dlna_lyrion}
