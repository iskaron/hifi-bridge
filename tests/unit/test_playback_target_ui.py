"""UNIT/SIMULATED (real WebUI + real service, fake Lyrion, loopback renderer from dlna_sim, no SSDP): the backend-aware display and the
common "Playback target" settings (0.3.16-dev, owner request after the 0.3.15-dev listening test).

Pinned defects: the status showed "Lyrion player RX-V575" and Lyrion-only help while UPnP/DLNA played; the Lyrion detail preselected the
player "Radio Wohnzimmer" although the saved target was the group "Wohnzimmer + Arbeitszimmer" (a group is addressed through its first
member, so both choices had the same value); choosing a renderer switched the playback system at once; a renderer without a name was
shown by its UUID. Payloads are modelled on the owner's real setup (group of two, its first member also listed as a player)."""
import json
import re

import pytest
from test_dlna_service import env, login, loopback  # noqa: F401  (fixtures)

from btbridge.webui import api_v1, i18n

GROUP_FIRST = "dev-4087ed2b"
TARGETS = [
    {"id": GROUP_FIRST, "kind": "group", "name": "Wohnzimmer + Arbeitszimmer", "members": [GROUP_FIRST, "aa:bb:cc:00:00:02"], "connected": True},
    {"id": GROUP_FIRST, "kind": "player", "name": "Radio Wohnzimmer", "model": "squeezelite", "connected": True},
    {"id": "aa:bb:cc:00:00:02", "kind": "player", "name": "Arbeitszimmer", "model": "squeezelite", "connected": True},
    {"id": "88:f1:55:54:1d:1c", "kind": "player", "name": "Küche", "model": "Squeezebox Radio", "connected": False},
]


def lyrion_setup(env, label="Wohnzimmer + Arbeitszimmer"):
    env.svc.store.update({"lms_host": "192.168.0.100", "lms_port": 9000, "target_player": GROUP_FIRST, "target_label": label})
    env.svc.list_targets = lambda host=None, port=None: [dict(x) for x in TARGETS]


def dlna_saved(env, active=True, label=None):
    env.svc.store.update({"dlna_renderer_id": env.sim.udn, "dlna_location": env.sim.location,
                          "dlna_renderer_label": env.sim.name if label is None else label,
                          "playback_backend": "dlna" if active else "lyrion"})


def checked(body):
    return re.findall(r'<input type="radio" name="(?:target_player|renderer_id)" value="([^"]+)"\s*checked', body)


def text(body):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", body))


# ------------------------------------------------------------------ status: hero, live data, API v1 for the app
def test_dashboard_names_the_system_and_its_target_for_dlna_without_lyrion_labels(env):
    login(env); lyrion_setup(env); dlna_saved(env)
    body = env.c.get("/").body
    assert 'id="live-backend">UPnP/DLNA<' in body and 'id="live-target">Sim Speaker<' in body
    assert "Playback system" in body and "Plays on" in body
    assert "Lyrion player" not in body and "Lyrion music" not in body and "selected Lyrion player" not in body
    assert env.sim.udn not in text(body)                                     # never the UUID


def test_dashboard_keeps_lyrion_server_and_group_for_lyrion(env):
    login(env); lyrion_setup(env); dlna_saved(env, active=False)
    body = env.c.get("/").body
    assert 'id="live-backend">Lyrion<' in body and 'id="live-target">Wohnzimmer + Arbeitszimmer<' in body
    assert "Sim Speaker" not in body


def test_dashboard_is_german_and_neutral(env):
    login(env); lyrion_setup(env); dlna_saved(env)
    env.svc.store.update({"language": "de"})
    body = env.c.get("/").body
    assert "Wiedergabesystem" in body and "Spielt auf" in body and "Lyrion-Musik" not in body and "Lyrion-Player" not in body


def test_live_status_carries_system_and_target_and_the_page_has_their_strings(env):
    """app.js switches the hero without a reload from /api/status (playback.backend, playback.target_label)."""
    login(env); lyrion_setup(env)
    st = json.loads(env.c.get("/api/status").body)
    assert st["playback"]["backend"] == "lyrion" and st["playback"]["target_label"] == "Wohnzimmer + Arbeitszimmer"
    dlna_saved(env)
    st = json.loads(env.c.get("/api/status").body)
    assert st["playback"]["backend"] == "dlna" and st["playback"]["target_label"] == "Sim Speaker"
    page = env.c.get("/").body
    live = json.loads(re.search(r'<script type="application/json" id="i18n">(.*?)</script>', page, re.S).group(1))
    assert {"backend.lyrion", "backend.dlna", "backend.unknown", "state.not_configured"} <= set(live)


def test_a_renderer_without_a_name_is_never_shown_by_its_uuid(env):
    login(env); lyrion_setup(env); dlna_saved(env, label="")
    st = env.svc.status()
    assert st["playback"]["target_label"] is None and st["playback"]["target"] == env.sim.udn   # the id stays available as the id
    for path in ("/", "/settings", "/settings/target", "/settings/dlna"):
        assert env.sim.udn not in text(env.c.get(path).body), path
    assert "Not configured" in env.c.get("/").body


def test_api_v1_gives_the_app_what_it_needs_for_both_systems(env):
    lyrion_setup(env); dlna_saved(env)
    v = api_v1.status_view(env.svc)
    assert v["playback"]["backend"] == "dlna" and v["playback"]["target_label"] == "Sim Speaker"
    assert v["lyrion"] == {"server": None, "target": None, "target_label": None}           # unchanged contract for old apps
    env.svc.use_lyrion()
    v = api_v1.status_view(env.svc)
    assert v["playback"]["backend"] == "lyrion" and v["lyrion"]["server"] == "192.168.0.100:9000"
    assert v["lyrion"]["target"] == GROUP_FIRST and v["lyrion"]["target_label"] == "Wohnzimmer + Arbeitszimmer"


# ------------------------------------------------------------------ settings overview and the common page
def test_overview_has_one_playback_target_entry_separate_from_playback(env):
    login(env); lyrion_setup(env); dlna_saved(env)
    body = env.c.get("/settings").body
    hrefs = re.findall(r'class="setting-link" href="([^"]+)"', body)
    assert hrefs[:2] == ["/settings/target", "/settings/playback"]
    assert "/settings/lyrion" not in hrefs and "/settings/dlna" not in hrefs                 # no two equal-looking entries
    assert "UPnP/DLNA · Sim Speaker" in text(body) and "(optional)" not in body
    env.svc.use_lyrion()
    assert "Lyrion · Wohnzimmer + Arbeitszimmer" in text(env.c.get("/settings").body)


def test_target_page_shows_active_and_saved_targets_and_offers_only_the_inactive_system(env):
    login(env); lyrion_setup(env); dlna_saved(env)
    body = env.c.get("/settings/target").body
    t = text(body)
    assert 'id="target-system">UPnP/DLNA<' in body and 'id="target-name">Sim Speaker<' in body
    assert "192.168.0.100:9000" in t and "Wohnzimmer + Arbeitszimmer" in t                   # Lyrion settings kept and shown
    assert body.count('action="/settings/target/activate"') == 1 and 'name="backend" value="lyrion"' in body
    assert "<button class=primary>Use Lyrion</button>" in body and "<button class=primary>Use UPnP/DLNA</button>" not in body
    assert '<details class="tech">' in body                                                 # technical notes folded
    env.svc.use_lyrion()
    body = env.c.get("/settings/target").body
    assert 'name="backend" value="dlna"' in body and 'name="backend" value="lyrion"' not in body


def test_an_unready_system_cannot_be_activated(env):
    login(env)
    body = env.c.get("/settings/target").body
    assert 'action="/settings/target/activate"' not in body and "Search for a UPnP/DLNA device and save it first." in body
    r = env.c.post("/settings/target/activate", {"backend": "dlna"})
    assert r.status == 303 and env.svc.store.get("playback_backend") == "lyrion"
    dlna_saved(env)
    r = env.c.post("/settings/target/activate", {"backend": "lyrion"})                     # no server/player saved
    assert r.status == 303 and env.svc.store.get("playback_backend") == "dlna"
    r = env.c.post("/settings/target/activate", {"backend": "other"})
    assert r.status == 303 and env.svc.store.get("playback_backend") == "dlna"


def test_activation_in_both_directions_keeps_both_settings(env):
    login(env); lyrion_setup(env); dlna_saved(env, active=False)
    before = {k: env.svc.store.get(k) for k in ("lms_host", "lms_port", "target_player", "target_label", "dlna_renderer_id",
                                                 "dlna_renderer_label", "dlna_location")}
    r = env.c.post("/settings/target/activate", {"backend": "dlna"})
    assert r.status == 303 and env.svc.store.get("playback_backend") == "dlna"
    r = env.c.post("/settings/target/activate", {"backend": "lyrion"})
    assert r.status == 303 and env.svc.store.get("playback_backend") == "lyrion"
    assert {k: env.svc.store.get(k) for k in before} == before


def test_activation_needs_csrf_and_same_origin(env):
    lyrion_setup(env); dlna_saved(env, active=False)
    assert env.c.post("/settings/target/activate", {"backend": "dlna"}, csrf=False).status in (302, 303, 401, 403)
    login(env)
    r = env.c.post("/settings/target/activate", {"backend": "dlna"}, headers={"Origin": "http://evil.example"})
    assert r.status == 403 and env.svc.store.get("playback_backend") == "lyrion"


# ------------------------------------------------------------------ detail views: saving never switches
def test_lyrion_view_preselects_the_saved_group_not_its_first_player(env):
    login(env); lyrion_setup(env); dlna_saved(env)
    body = env.c.get("/settings/lyrion").body
    assert checked(body) == [f"group:{GROUP_FIRST}"]
    assert 'Wohnzimmer + Arbeitszimmer</strong><small>Synchronised group · online · <em class="saved-mark">saved' in body
    assert "Lyrion is not active – UPnP/DLNA plays on Sim Speaker." in text(body) and "<button class=primary>Use Lyrion</button>" in body


def test_lyrion_view_preselects_the_player_when_the_player_was_saved(env):
    login(env); lyrion_setup(env, label="Radio Wohnzimmer")
    assert checked(env.c.get("/settings/lyrion").body) == [f"player:{GROUP_FIRST}"]


def test_saving_a_lyrion_player_stores_its_own_name_and_switches_nothing(env):
    login(env); lyrion_setup(env); dlna_saved(env)
    r = env.c.post("/settings/target", {"target_player": f"player:{GROUP_FIRST}"})
    assert r.status == 303 and env.svc.store.get("playback_backend") == "dlna"
    assert env.svc.store.get("target_player") == GROUP_FIRST and env.svc.store.get("target_label") == "Radio Wohnzimmer"
    assert "Saved for Lyrion. Nothing switched" in env.c.get("/settings/lyrion").body
    env.c.post("/settings/target", {"target_player": f"group:{GROUP_FIRST}"})
    assert env.svc.store.get("target_label") == "Wohnzimmer + Arbeitszimmer" and env.svc.store.get("playback_backend") == "dlna"


def test_old_bare_id_form_still_saves(env):
    login(env); lyrion_setup(env)
    r = env.c.post("/settings/target", {"target_player": "aa:bb:cc:00:00:02"})
    assert r.status == 303 and env.svc.store.get("target_player") == "aa:bb:cc:00:00:02"
    assert env.svc.store.get("target_label") == "Arbeitszimmer"


def test_lyrion_server_save_while_dlna_plays_switches_nothing(env):
    login(env); lyrion_setup(env); dlna_saved(env)
    r = env.c.post("/settings/lyrion", {"lms_host": "192.168.0.101", "lms_port": "9000"})
    assert r.status == 303 and env.svc.store.get("playback_backend") == "dlna" and env.svc.store.get("lms_host") == "192.168.0.101"
    assert "Nothing switched" in env.c.get("/settings/lyrion").body


def test_dlna_view_marks_the_saved_device_and_search_switches_nothing(env):
    login(env); lyrion_setup(env); dlna_saved(env, active=False)
    env.c.post("/settings/dlna/scan")
    body = env.c.get("/settings/dlna").body
    assert checked(body) == [env.sim.udn] and "<button class=primary>Use UPnP/DLNA</button>" in body
    assert "UPnP/DLNA is not active – Lyrion plays on Wohnzimmer + Arbeitszimmer." in text(body)
    assert env.svc.store.get("playback_backend") == "lyrion"


def test_old_select_url_saves_without_switching_and_reports_it(env):
    login(env); lyrion_setup(env)
    env.c.post("/settings/dlna/scan")
    r = env.c.post("/settings/dlna/select", {"renderer_id": env.sim.udn})
    assert r.status == 303 and env.svc.store.get("playback_backend") == "lyrion"
    assert "Saved for UPnP/DLNA. Nothing switched" in env.c.get("/settings/dlna").body


def test_detail_views_lead_back_to_the_playback_target_page(env):
    login(env)
    for path in ("/settings/lyrion", "/settings/dlna"):
        assert '<p class="back"><a href="/settings/target">‹ Playback target</a></p>' in env.c.get(path).body, path


def test_status_and_help_texts_are_neutral_in_both_languages():
    for lang in ("en", "de"):
        s = i18n.strings(lang)
        for k in ("audio.help", "headline.playing.detail", "headline.audio_disabled.detail", "field.override_lms", "help.override_lms",
                  "dim.lyrion_reachability", "settings.target", "settings.dlna", "brand.tagline", "diag.test.help"):
            assert ("Lyrion" not in s[k] or "UPnP/DLNA" in s[k]) and "optional" not in s[k].lower(), (lang, k)
            assert "player" not in s[k].lower() or k == "field.override_lms", (lang, k)


@pytest.mark.parametrize("backend", [None, "", "airplay"])
def test_unknown_or_missing_backend_is_shown_safely(env, backend):
    from btbridge.webui.views_target import backend_name
    t = lambda k, **kw: i18n.strings("en")[k]  # noqa: E731
    assert backend_name(t, backend) == "Unknown"


def test_activation_returns_to_the_view_it_was_pressed_in_and_only_to_a_local_path(env):
    login(env); lyrion_setup(env); dlna_saved(env)
    assert 'name="back" value="/settings/lyrion"' in env.c.get("/settings/lyrion").body
    r = env.c.post("/settings/target/activate", {"backend": "lyrion", "back": "/settings/lyrion"})
    assert r.getheader("Location") == "/settings/lyrion" and env.svc.store.get("playback_backend") == "lyrion"
    r = env.c.post("/settings/target/activate", {"backend": "dlna", "back": "//evil.example/x"})
    assert r.getheader("Location") == "/settings/target" and env.svc.store.get("playback_backend") == "dlna"


def test_wizard_summary_names_the_renderer_neutrally_when_dlna_is_active(env):
    login(env); lyrion_setup(env); dlna_saved(env)
    body = env.c.get("/setup/finish").body
    assert "Playback system" in body and "Sim Speaker" in body and "Lyrion player" not in body
    env.svc.use_lyrion()
    body = env.c.get("/setup/finish").body
    assert "Lyrion server" in body and "Lyrion player" in body and "Wohnzimmer + Arbeitszimmer" in body


# ------------------------------------------------------------------ 0.3.17-dev: saved name vs. today's list (live finding 0.3.16-dev)
WZ, ARB = "dev-4087ed2b", "aa:bb:cc:00:00:0a"
LIVE = [   # the owner's server today: the group was re-formed with Arbeitszimmer first, so it is addressed via ARB, not via WZ
    {"id": ARB, "kind": "group", "name": "Arbeitszimmer + Wohnzimmer", "members": [ARB, WZ], "connected": True},
    {"id": WZ, "kind": "player", "name": "Wohnzimmer", "model": "SqueezeESP32", "connected": True},
    {"id": "88:f1:55:54:1d:1c", "kind": "player", "name": "Küche", "model": "CastBridge", "connected": True},
    {"id": ARB, "kind": "player", "name": "Arbeitszimmer", "model": "CastBridge", "connected": True},
]


def live_lms(env, targets=LIVE, fail=False):
    """The REAL service.list_targets with a fake server at the saved address (so the in-memory 'last list' is exercised)."""
    env.svc.store.update({"lms_host": "192.168.0.100", "lms_port": 9000, "target_player": WZ, "target_label": "Wohnzimmer + Arbeitszimmer"})
    lms = env.lmses("http://192.168.0.100:9000")
    calls = []

    def targets_():
        calls.append(1)
        if fail:
            from btbridge.lms.client import LmsUnreachable
            raise LmsUnreachable("offline")
        return [dict(x) for x in targets]
    lms.targets = targets_
    return calls


def test_describe_saved_is_strict():
    from btbridge.webui.views_target import describe_saved
    d = describe_saved(LIVE, WZ, "Wohnzimmer + Arbeitszimmer")
    assert d["state"] == "changed" and d["chosen"] is None and d["player"]["name"] == "Wohnzimmer"
    assert [g["name"] for g in d["groups"]] == ["Arbeitszimmer + Wohnzimmer"]              # membership, NOT a selection
    assert describe_saved(LIVE, WZ, "Wohnzimmer")["chosen"]["kind"] == "player"
    assert describe_saved(LIVE, ARB, "Arbeitszimmer + Wohnzimmer")["chosen"]["kind"] == "group"
    assert describe_saved(LIVE, ARB, None)["state"] == "ambiguous"                         # group and its first player, no name
    assert describe_saved(LIVE, "02:00:00:00:00:99", "Bad")["state"] == "missing"
    assert describe_saved(LIVE, "", "x")["state"] == "none"
    assert describe_saved([x for x in LIVE if x["id"] != ARB or x["kind"] == "player"], WZ, None)["state"] == "match"


def test_live_situation_detail_marks_the_saved_name_and_preselects_nothing(env):
    login(env); live_lms(env); dlna_saved(env)
    body = env.c.get("/settings/lyrion").body
    t = text(body)
    assert checked(body) == []                                                              # no wrong group, no guess
    assert "Saved target: Wohnzimmer + Arbeitszimmer (saved name)" in t
    assert "Today this ID is the player “Wohnzimmer”." in t and "It is part of the group “Arbeitszimmer + Wohnzimmer” today." in t
    assert "Nothing is preselected" in t and "the bridge still uses the saved ID" in t
    assert body.count('class="saved-mark"') == 1
    assert 'Wohnzimmer</strong><small>SqueezeESP32 · online · <em class="saved-mark">saved ID</em>' in body
    assert env.svc.store.get("target_player") == WZ and env.svc.store.get("target_label") == "Wohnzimmer + Arbeitszimmer"   # display only


def test_live_situation_overview_says_the_same_without_asking_the_server(env):
    login(env); calls = live_lms(env); dlna_saved(env)
    t = text(env.c.get("/settings/target").body)
    assert "Wohnzimmer + Arbeitszimmer (saved name)" in t and "Today this ID" not in t and calls == []   # nothing loaded yet: no request
    env.c.get("/settings/lyrion")                                                            # the Lyrion view loads the list (1 request)
    assert calls == [1]
    for path in ("/settings/target", "/settings", "/", "/api/status"):
        env.c.get(path)
    assert calls == [1]                                                                      # overview/status never ask the inactive server
    t = text(env.c.get("/settings/target").body)
    assert "Wohnzimmer + Arbeitszimmer (saved name)" in t and "Today this ID is the player “Wohnzimmer”." in t
    assert "It is part of the group “Arbeitszimmer + Wohnzimmer” today." in t and "As of " in t


def test_after_an_explicit_save_the_target_is_clear_on_both_pages(env):
    login(env); live_lms(env); dlna_saved(env)
    env.c.post("/settings/target", {"target_player": f"group:{ARB}"})
    assert env.svc.store.get("target_player") == ARB and env.svc.store.get("target_label") == "Arbeitszimmer + Wohnzimmer"
    assert env.svc.store.get("playback_backend") == "dlna"                                   # saving switched nothing
    body = env.c.get("/settings/lyrion").body
    assert checked(body) == [f"group:{ARB}"] and "saved name" not in body and 'class="target-note"' not in body
    t = text(env.c.get("/settings/target").body)
    assert "Arbeitszimmer + Wohnzimmer" in t and "(saved name)" not in t and "Today this ID" not in t


def test_server_unreachable_shows_the_saved_name_as_such(env):
    login(env); calls = live_lms(env, fail=True); dlna_saved(env)
    body = env.c.get("/settings/lyrion").body
    assert env.svc.store.get("target_player") == WZ and checked(body) == []
    t = text(env.c.get("/settings/target").body)
    assert "Wohnzimmer + Arbeitszimmer (saved name)" in t and "Today this ID" not in t and len(calls) == 1


def test_missing_id_and_a_list_from_another_server_are_not_mixed_up(env):
    login(env); live_lms(env, targets=[x for x in LIVE if x["id"] != WZ and WZ not in x.get("members", [])]); dlna_saved(env)
    t = text(env.c.get("/settings/lyrion").body)
    assert "This ID is not in the server’s list right now" in t and "Today this ID is the player" not in t
    env.svc.store.update({"lms_host": "192.168.0.101"})                                     # another server: the old list is not used
    t = text(env.c.get("/settings/target").body)
    assert "(saved name)" in t and "not in the server’s list" not in t and "As of" not in t


def test_ambiguous_id_without_a_saved_name_preselects_nothing(env):
    login(env); live_lms(env); dlna_saved(env)
    env.svc.store.update({"target_player": ARB, "target_label": ""})
    body = env.c.get("/settings/lyrion").body
    assert checked(body) == [] and "Nothing is preselected" in text(body)


def test_live_situation_in_german(env):
    login(env); live_lms(env); dlna_saved(env)
    env.svc.store.update({"language": "de"})
    t = text(env.c.get("/settings/lyrion").body)
    assert "Gespeichertes Ziel: Wohnzimmer + Arbeitszimmer (gespeicherter Name)" in t
    assert "Heute gehört diese ID zum Player „Wohnzimmer“." in t and "Er gehört heute zur Gruppe „Arbeitszimmer + Wohnzimmer“." in t
    assert "Nichts ist vorausgewählt" in t
    t = text(env.c.get("/settings/target").body)
    assert "(gespeicherter Name)" in t and "Stand " in t


def test_lyrion_active_with_a_stale_name_is_marked_the_same_everywhere(env):
    login(env); live_lms(env)                                                # Lyrion is the active system here
    assert env.svc.store.get("playback_backend") == "lyrion"
    assert 'id="live-target-note"' not in env.c.get("/").body               # no list loaded: the hero shows the name as before
    t = text(env.c.get("/settings/target").body)
    assert "Plays on Wohnzimmer + Arbeitszimmer (saved name)" in t          # the page says what its Lyrion card says
    env.c.get("/settings/lyrion")                                            # list loaded: the mismatch is known
    body = env.c.get("/").body
    assert 'id="live-target">Wohnzimmer + Arbeitszimmer</span>' in body and 'id="live-target-note"' in body
    assert 'data-label="Wohnzimmer + Arbeitszimmer"' in body and "(saved name)" in body
    env.c.post("/settings/target", {"target_player": f"group:{ARB}"})       # explicit save: clear again everywhere
    assert 'id="live-target-note"' not in env.c.get("/").body
    t = text(env.c.get("/settings/target").body)
    assert "Plays on Arbeitszimmer + Wohnzimmer Only" in t and "(saved name)" not in t
