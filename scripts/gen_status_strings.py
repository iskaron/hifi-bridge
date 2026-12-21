#!/usr/bin/env python3
"""Write app/lib/src/status_page/strings.g.dart: the web UI texts the Flutter status page uses, copied from the WebUI dictionaries
(bridge/btbridge/webui/i18n/*.json) so both pages say exactly the same. Run after changing one of those texts; app/test/status_page_test.dart
fails while the copy is out of date."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
I18N = ROOT / "bridge/btbridge/webui/i18n"
OUT = ROOT / "app/lib/src/status_page/strings.g.dart"
KEYS = ("nav.status", "nav.pairing", "nav.settings", "nav.diagnostics", "nav.system", "nav.logout", "nav.label", "brand.device",
        "brand.tagline", "foot.source", "dash.now", "dash.device", "dash.playing", "dash.backend", "dash.plays_on", "dash.attention",
        "dash.pairing", "dash.audio", "dash.test", "dash.system", "dash.more", "state.no_device", "state.not_configured", "target.saved_name",
        "pairing.open", "pairing.help", "pairing.close", "pairing.open_for", "audio.allowed", "audio.blocked", "audio.help",
        "action.test_sound", "diag.test.help", "diag.test.unavailable", "diag.test.started", "diag.test.refused", "sys.cpu", "sys.temp", "sys.memory",
        "duration.minutes", "duration.minute", "duration.seconds", "backend.lyrion", "backend.dlna", "flash.audio_on", "flash.audio_off",
        "flash.pairing_opened", "flash.pairing_closed", "error.pairing_adapter",
        # live status page, pairing, settings hub, diagnostics, system (Flutter views of the same classic pages)
        "live.offline", "error.pairing_request_gone", "error.pairing_reset", "flash.pairing_confirmed", "flash.pairing_denied",
        "pairing.confirm.allow", "pairing.confirm.deny", "pairing.confirm.help", "pairing.confirm.title", "pairing.refused.denied",
        "pairing.refused.timeout", "pairing.refused.unconfirmable", "pairing.devices", "pairing.no_devices", "pairing.one_source",
        "pairing.guest_hint", "pairing.window", "pairing.rename", "pairing.rename.name", "pairing.forget", "pairing.forget.name",
        "pairing.remove.confirm", "pairing.disable", "pairing.disable.confirm", "pairing.disable.name", "pairing.disabled",
        "pairing.disabled.pending", "pairing.enable", "pairing.enable.name", "pairing.enabled.pending", "pairing.label",
        "pairing.address", "pairing.allow.name", "state.connected", "state.not_connected", "action.save", "flash.saved",
        "flash.device_disabled", "flash.device_enabled", "flash.device_not_found", "flash.device_pending", "flash.device_removed",
        "refusal.bridge_session_active", "refusal.lyrion_unreachable", "refusal.not_configured", "refusal.start_failed",
        "refusal.target_busy", "sys.free", "sys.health", "sys.load", "sys.mqtt", "sys.network", "sys.storage", "sys.uptime",
        "diag.test", "diag.states", "settings.target", "settings.playback", "settings.bluetooth", "settings.access", "settings.mqtt",
        "settings.logging", "settings.appearance", "settings.security", "settings.network", "settings.update", "settings.backup",
        "mqtt.disabled", "state.unreachable", "target.offline",
        # settings pages "Playback", "Bluetooth", "Appearance" (api_settings.py); names, helps and refusal reasons of their fields
        "diag.lyrion", "diag.lyrion.help", "diag.check", "diag.check.ok", "diag.check.fail", "diag.bundle", "diag.bundle.help",
        "diag.download", "diag.faults", "diag.no_faults", "diag.logs", "sys.trend", "sys.net_value", "sys.wifi", "mqtt.connected",
        "mqtt.disconnected",
        "field.syslog_enabled", "field.syslog_host", "field.syslog_port", "field.syslog_ca_pem", "help.syslog_ca_pem",
        "settings.logging.help", "syslog.state",
        "settings.playback.help", "error.setting", "error.encoder_missing", "error.generic", "error.too_large", "error.too_small",
        "field.device_name", "field.pairing_seconds", "field.pairing_mode", "field.override_lms", "field.pause_strategy",
        "field.stream_format", "field.icy_metadata", "field.icy_mp3", "field.bridge_gain_db", "field.audio_meter",
        "field.language", "field.theme", "help.device_name", "help.pairing_mode", "help.override_lms", "help.pause_strategy",
        "help.stream_format", "help.icy_mp3", "help.bridge_gain_db", "help.audio_meter", "help.mp3_only")
PREFIXES = ("headline.", "degraded.", "dim.", "state.", "thermal.", "meter.", "error.invalid", "choice.language.", "choice.theme.",
            "choice.pairing_mode.", "choice.pause_strategy.", "choice.stream_format.",
            # round 3: MQTT, access, security, network, update, backup (all their texts, the same as the classic pages)
            "access.", "apps.", "settings.", "field.", "help.", "choice.", "error.", "flash.", "net.", "upd.", "bak.", "syslog.", "mqtt.")


def strings(lang: str) -> dict[str, str]:
    d = json.loads((I18N / f"{lang}.json").read_text(encoding="utf-8"))
    for extra in sorted(I18N.glob(f"*.{lang}.json")):
        d.update(json.loads(extra.read_text(encoding="utf-8")))
    return d


def main() -> int:
    langs = {lang: strings(lang) for lang in ("de", "en")}
    keys = list(dict.fromkeys(KEYS)) + sorted(k for k in langs["en"] if k.startswith(PREFIXES) and k not in KEYS)
    lines = ["// Generated by scripts/gen_status_strings.py from bridge/btbridge/webui/i18n. Do not edit.", "// dart format off",
             "const statusStrings = <String, Map<String, String>>{"]
    for lang, d in langs.items():
        lines.append(f"  '{lang}': {{")
        for k in keys:
            if k not in d:
                print(f"missing {lang}:{k}", file=sys.stderr)
                return 1
            lines.append(f"    {json.dumps(k)}: {json.dumps(d[k], ensure_ascii=False)},".replace("$", "\\$"))
        lines.append("  },")
    lines.append("};")
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{OUT.relative_to(ROOT)}: {len(keys)} keys")
    return 0


if __name__ == "__main__":
    sys.exit(main())
