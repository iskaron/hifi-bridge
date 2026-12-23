"""Settings -> "Playback target" / "Wiedergabeziel" (``/settings/target``): ONE place that shows which playback system is active (Lyrion or
UPnP/DLNA) and its target, the saved target of each system side by side, and an explicit "Use ..." button per system. Strings:
i18n/target.<lang>.json.

Rules (owner request 0.3.16-dev): viewing, searching or saving a target never switches the system - only the explicit activation does;
both systems keep their settings; the detail views stay at their old URLs (``/settings/lyrion``, ``/settings/dlna``); a renderer is
shown by its name only (never its UUID or address). Plain forms, CSRF through the normal session check, no JavaScript needed."""
from __future__ import annotations

BACKENDS = ("lyrion", "dlna")


def _v():
    from . import views
    return views


def backend_name(t, backend: str | None) -> str:
    return t("backend." + backend) if backend in BACKENDS else t("backend.unknown")


def active_target(req, st: dict | None = None) -> tuple[str, str]:
    """(system name, target name) of what plays now; a missing name reads "Not configured", never an id of a renderer."""
    t = req.t
    st = st or req.ui.svc.status()
    pb = st.get("playback") or {}
    return backend_name(t, pb.get("backend")), pb.get("target_label") or t("state.not_configured")


def lyrion_saved(req) -> tuple[str, str]:
    c, t = req.ui.svc.store.all(), req.t
    server = f'{c["lms_host"]}:{c["lms_port"]}' if c["lms_host"] else t("target.none_saved")
    return server, (c["target_label"] or c["target_player"] or t("target.none_saved"))


def describe_saved(targets: list, tid: str, label: str | None) -> dict:
    """How the saved Lyrion target (id + the name saved with it) relates to a current list of the server (pure function).

    state: "none" (nothing saved) | "match" (exactly one entry with that id and, if a name was saved, that name; or one entry with the
    id and no saved name) | "changed" (the id is listed, but no entry with it carries the saved name - e.g. the group was re-formed in
    another order and now has another id) | "ambiguous" (no saved name and the id belongs to a group and its first player) |
    "missing" (the id is not listed). Only "match" has a "chosen" entry: nothing else is ever preselected. "player" is the player that
    has the id today, "groups" the groups that contain it today (for an honest "today this id belongs to ..." line)."""
    out = {"state": "none", "chosen": None, "player": None, "groups": []}
    if not tid:
        return out
    same = [x for x in targets if x["id"] == tid]
    out["player"] = next((x for x in targets if x["kind"] == "player" and x["id"] == tid), None)
    out["groups"] = [x for x in targets if x["kind"] == "group" and tid in (x.get("members") or [x["id"]])]
    if label:
        named = [x for x in same if x["name"] == label]
        if len(named) == 1:
            out.update(state="match", chosen=named[0])
        else:
            out["state"] = "changed" if same else "missing"
    elif len(same) == 1:
        out.update(state="match", chosen=same[0])
    else:
        out["state"] = "ambiguous" if same else "missing"
    return out


def today_lines(req, info: dict) -> list[str]:
    """Sentences about what the saved id is TODAY (only for a target that is not clearly identified)."""
    t, lines = req.t, []
    if info["state"] == "missing":
        lines.append(t("target.now_missing"))
    elif info["player"]:
        lines.append(t("target.now_player", name=info["player"]["name"]))
    others = [g for g in info["groups"] if g is not info["chosen"]]
    if info["state"] != "match" and others:
        lines.append(t("target.now_in_group", group=" / ".join(g["name"] for g in others)))
    return lines


def saved_note(req, info: dict, label: str | None) -> str:
    """Notice above the Lyrion choices when the saved target is not clearly in today's list: the saved NAME as such, today's mapping
    separately, and why nothing is preselected."""
    if info["state"] in ("none", "match"):
        return ""
    t, esc = req.t, _v().esc
    saved = label or t("state.not_configured")
    parts = [f'<p><strong>{esc(t("target.saved_target"))}:</strong> {esc(saved)} <span class="saved-name">({esc(t("target.saved_name"))})</span></p>']
    parts += [f'<p>{esc(x)}</p>' for x in today_lines(req, info)]
    parts.append(f'<p class="help">{esc(t("target.no_preselect"))}</p>')
    return f'<div class="target-note" role="note">{"".join(parts)}</div>'


def seen_info(req) -> tuple[dict | None, float | None]:
    """describe_saved() on the list the Lyrion view loaded last (same server) - never a new request to the server."""
    svc = req.ui.svc
    seen = getattr(svc, "targets_seen", None)
    c = svc.store.all()
    if not seen or seen.get("host") != c["lms_host"] or seen.get("port") != c["lms_port"]:
        return None, None
    return describe_saved(seen["targets"], c["target_player"], c["target_label"]), seen["at"]


def dlna_saved(req) -> str:
    c = req.ui.svc.store.all()
    return c["dlna_renderer_label"] or (req.t("state.not_configured") if c["dlna_renderer_id"] else req.t("target.none_saved"))


def summary(req) -> str:
    system, target = active_target(req)
    return req.t("target.summary", system=system, target=target)


def badge(req, on: bool) -> str:
    t = req.t
    return f'<span class="badge{" on" if on else ""}">{_v().esc(t("target.active") if on else t("target.inactive"))}</span>'


def use_form(req, backend: str, primary: bool = True, back: str = "/settings/target") -> str:
    """The explicit activation; after it the browser returns to ``back`` (the view the button was pressed in)."""
    v = _v()
    return (f'<form method="post" action="/settings/target/activate" class="stack">{v.csrf(req)}'
            f'<input type="hidden" name="backend" value="{backend}"><input type="hidden" name="back" value="{v.esc(back)}">'
            f'<button{" class=primary" if primary else ""}>{v.esc(req.t("target.use_" + backend))}</button></form>')


def state_line(req, backend: str) -> str:
    """The sentence at the top of a detail view: is this system active, and if not, what plays instead."""
    t, esc = req.t, _v().esc
    cur = req.ui.svc.store.get("playback_backend")
    if cur == backend:
        return f'<p class="target-state">{badge(req, True)} {esc(t("target.state." + backend + "_active"))}</p>'
    system, name = active_target(req)
    return f'<p class="target-state">{badge(req, False)} {esc(t("target.state." + backend + "_inactive", system=system, name=name))}</p>'


def tech(req, *keys: str) -> str:
    t, esc = req.t, _v().esc
    return (f'<details class="tech"><summary>{esc(t("target.tech"))}</summary>' +
            "".join(f'<p class="help">{esc(t(k))}</p>' for k in keys) + "</details>")


def lyrion_saved_state(req) -> tuple[bool, bool]:
    """(unconfirmed, known_mismatch) for the saved Lyrion target, from the last loaded list only (never a request):
    unconfirmed = not shown to match today's list (also when no list was loaded); known_mismatch = a loaded list shows it does not."""
    if not req.ui.svc.store.get("target_player"):
        return False, False
    info, _at = seen_info(req)
    ok = bool(info and info["state"] == "match")
    return not ok, bool(info and not ok)


def current_card(req) -> str:
    t, esc = req.t, _v().esc
    system, name = active_target(req)
    if req.ui.svc.store.get("playback_backend") == "lyrion" and lyrion_saved_state(req)[0]:
        name_html = f'{esc(name)} <span class="saved-name">({esc(t("target.saved_name"))})</span>'     # same rule as the Lyrion card
    else:
        name_html = esc(name)
    return (f'<section class="card current-target" aria-labelledby="cur-h"><h2 id="cur-h">{esc(t("target.current"))}</h2>'
            f'<dl class="facts"><div><dt>{esc(t("dash.backend"))}</dt><dd id="target-system">{esc(system)}</dd></div>'
            f'<div><dt>{esc(t("dash.plays_on"))}</dt><dd id="target-name">{name_html}</dd></div></dl>'
            f'<p class="help">{esc(t("target.current.help"))}</p></section>')


def system_card(req, backend: str) -> str:
    t, esc, svc = req.t, _v().esc, req.ui.svc
    on = svc.store.get("playback_backend") == backend
    extra = ""
    if backend == "lyrion":
        server, saved = lyrion_saved(req)
        info, at = seen_info(req)
        if svc.store.get("target_player") and not (info and info["state"] == "match"):
            # not confirmed against today's list: the name is what was saved, said as such (no request to an inactive server here)
            saved_dd = f'{esc(saved)} <span class="saved-name">({esc(t("target.saved_name"))})</span>'
            if info and info["state"] != "none":
                import time as _time
                lines = today_lines(req, info) + [t("target.as_of", time=_time.strftime("%H:%M", _time.localtime(at)))]
                extra = "".join(f'<p class="help">{esc(x)}</p>' for x in lines)
        else:
            saved_dd = esc(saved)
        facts = (f'<div><dt>{esc(t("target.server"))}</dt><dd>{esc(server)}</dd></div>'
                 f'<div><dt>{esc(t("target.saved_target"))}</dt><dd>{saved_dd}</dd></div>')
        ready = svc.lyrion_ready()
    else:
        facts = f'<div><dt>{esc(t("target.saved_target"))}</dt><dd>{esc(dlna_saved(req))}</dd></div>'
        ready = svc.dlna_ready()
    action = "" if on else (use_form(req, backend) if ready else f'<p class="help">{esc(t("target.not_ready." + backend))}</p>')
    return (f'<section class="card system-card{" active" if on else ""}" aria-labelledby="sys-{backend}">'
            f'<h2 id="sys-{backend}">{esc(t("backend." + backend))} {badge(req, on)}</h2>'
            f'<p class="help">{esc(t("target." + backend + ".text"))}</p><dl class="facts stacked">{facts}</dl>{extra}'
            f'<div class="actions">{action}<a class="button" href="/settings/{backend}">{esc(t("target.edit_" + backend))}</a></div></section>')


def target_get(req):
    v, t = _v(), req.t
    inner = (current_card(req) + f'<div class="grid two systems">{system_card(req, "lyrion")}{system_card(req, "dlna")}</div>' +
             f'<section class="card">{tech(req, "target.tech.lyrion", "target.tech.dlna", "target.tech.both")}</section>')
    return v.section_page(req, "target", inner)


def activate(req):
    """Explicit activation of a system with its SAVED target (the only place in the WebUI that switches it)."""
    v, t, svc = _v(), req.t, req.ui.svc
    backend = req.form.get("backend", "")
    back = v.local_path(req.form.get("back", ""), "/settings/target")
    if backend not in BACKENDS:
        return v._srv().redirect(back, t("target.bad_backend"), req.secure, error=True)
    if backend == "dlna":
        if not svc.use_dlna():
            return v._srv().redirect(back, t("target.not_ready.dlna"), req.secure, error=True)
    else:
        if not svc.lyrion_ready():
            return v._srv().redirect(back, t("target.not_ready.lyrion"), req.secure, error=True)
        svc.use_lyrion()
    _system, name = active_target(req)
    return v._srv().redirect(back, t("target.activated." + backend, name=name), req.secure)


def routes(ui):
    return {("GET", "/settings/target"): target_get, ("POST", "/settings/target/activate"): activate}
