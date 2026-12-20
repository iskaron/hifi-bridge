"""Typed settings schema with defaults and validation.  One source of truth for the store, the WebUI forms and MQTT.

Defaults follow docs/DECISIONS.md: pause `drop_restart` (#15), ICY off (#18), override on (#5), pairing window 5 min (#2)."""
from __future__ import annotations

import ipaddress
import re
import ssl
from dataclasses import dataclass
from typing import Any, Callable


class SettingError(ValueError):
    def __init__(self, key: str, code: str, detail: str = ""):
        super().__init__(f"{key}: {code}{(' - ' + detail) if detail else ''}")
        self.key, self.code, self.detail = key, code, detail


_HOST = re.compile(r"^(?=.{1,253}$)(?!-)[A-Za-z0-9-]{1,63}(?<!-)(\.(?!-)[A-Za-z0-9-]{1,63}(?<!-))*\.?$")
_TOPIC = re.compile(r"^[A-Za-z0-9_\-/]{1,64}$")
_PLAYER = re.compile(r"^[0-9a-fA-F]{2}(:[0-9a-fA-F]{2}){5}$|^[A-Za-z0-9._:\-]{1,64}$")
_MAC = re.compile(r"^[0-9A-F]{2}(:[0-9A-F]{2}){5}$")


def _host(v: str) -> str:
    v = v.strip()
    if v == "":
        return v
    try:
        return str(ipaddress.ip_address(v.strip("[]")))
    except ValueError:
        pass
    if not _HOST.match(v):
        raise ValueError("invalid_host")
    return v.lower()


def _device_name(v: str) -> str:
    v = " ".join(v.split())
    if not 1 <= len(v) <= 32 or any(ord(c) < 32 for c in v):
        raise ValueError("invalid_name")
    return v


def _player(v: str) -> str:
    v = v.strip()
    if v and not _PLAYER.match(v):
        raise ValueError("invalid_player")
    return v.lower() if re.match(r"^[0-9a-fA-F:]{17}$", v) else v


def _udn(v: str) -> str:
    from ..dlna.description import valid_id
    v = v.strip()
    if v and not valid_id(v):
        raise ValueError("invalid_player")
    return v


def _dlna_location(v: str) -> str:
    from ..dlna.netpolicy import DlnaError, check_device_url
    v = v.strip()
    if v:
        try:
            check_device_url(v)
        except DlnaError:
            raise ValueError("invalid_url") from None
    return v


def _topic(v: str) -> str:
    v = v.strip().strip("/")
    if not _TOPIC.match(v) or "//" in v:
        raise ValueError("invalid_topic")
    return v


def _label(v: str) -> str:
    v = v.strip().lower()
    if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", v):
        raise ValueError("invalid_hostname")
    return v


def _hostlist(v: str) -> str:
    items = [x.strip().lower().rstrip(".") for x in re.split(r"[,\s]+", v or "") if x.strip()]
    for x in items:
        if not _HOST.match(x):                     # a bare name (router search domain) is fine, too (review M9)
            raise ValueError("invalid_host")
    return ", ".join(dict.fromkeys(items))


def _netlist(v: str) -> str:
    items = [x.strip() for x in re.split(r"[,\s]+", v or "") if x.strip()]
    for x in items:
        try:
            ipaddress.ip_network(x, strict=False)
        except ValueError:
            raise ValueError("invalid_network") from None
    return ", ".join(dict.fromkeys(items))


def _pem_or_empty(v: str) -> str:
    """Empty, or PEM CA certificate(s) that TLS really accepts: markers alone used to pass and then crashed the MQTT/syslog
    start on every boot (review H4)."""
    v = v.strip()
    if not v:
        return ""
    if not (v.startswith("-----BEGIN CERTIFICATE-----") and v.rstrip().endswith("-----END CERTIFICATE-----")):
        raise ValueError("invalid_pem")
    try:
        ssl.create_default_context(cadata=v)
    except (ssl.SSLError, ValueError):
        raise ValueError("invalid_pem") from None
    return v + "\n"


def _instance_id(v: str) -> str:
    v = v.strip().lower()
    if v and not re.fullmatch(r"[a-z0-9]{6,16}", v):
        raise ValueError("invalid_instance_id")
    return v


def _labels(v: Any) -> dict:
    if not isinstance(v, dict):
        raise ValueError("invalid_labels")
    out = {}
    for k, name in v.items():
        k = str(k).upper()
        if not _MAC.match(k):
            raise ValueError("invalid_address")
        name = " ".join(str(name).split())[:40]
        if name:
            out[k] = name
    return out


def _policy(v: Any) -> dict:
    """Per bonded device: "off" = switched off by the owner; "unblock" = switched on again, BlueZ not yet told."""
    if not isinstance(v, dict) or len(v) > 64:
        raise ValueError("invalid_policy")
    out = {}
    for k, state in v.items():
        k = str(k).upper()
        if not _MAC.match(k):
            raise ValueError("invalid_address")
        if state not in ("off", "unblock"):
            raise ValueError("invalid_policy")
        out[k] = state
    return out


@dataclass(frozen=True)
class Setting:
    key: str
    type: type
    default: Any
    choices: tuple | None = None
    min: int | None = None
    max: int | None = None
    check: Callable[[Any], Any] | None = None
    group: str = "general"
    restart: bool = False          # needs a runtime rebuild when changed (e.g. LMS server)


SETTINGS: dict[str, Setting] = {s.key: s for s in [
    Setting("device_name", str, "Hi-Fi Bridge", check=_device_name, group="bluetooth"),
    Setting("pairing_seconds", int, 300, min=60, max=1800, group="bluetooth"),
    Setting("pairing_mode", str, "open", choices=("open", "confirm"), group="bluetooth"),   # confirm = owner compares the number
    Setting("audio_allowed", bool, True, group="playback"),
    Setting("bridge_gain_db", int, 0, min=-12, max=12, group="playback"),     # own gain before encoding, never the Lyrion volume
    Setting("audio_meter", bool, False, group="playback"),                    # aggregate peak/RMS of the phone's audio
    Setting("override_lms", bool, True, group="playback"),
    Setting("pause_strategy", str, "drop_restart", choices=("drop_restart", "keepalive_silence"), group="playback"),
    Setting("stream_format", str, "wav", choices=("wav", "flac", "mp3"), group="playback", restart=True),   # mp3 = experimental live 320 kbit/s CBR (DECISIONS #147)
    Setting("icy_metadata", bool, False, group="playback", restart=True),            # ICY titles on WAV (DECISIONS #18: off)
    Setting("icy_mp3", bool, False, group="playback", restart=True),                 # ICY titles on MP3 only; a separate switch so WAV never changes with it
    Setting("lms_host", str, "", check=_host, group="lyrion", restart=True),
    Setting("lms_port", int, 9000, min=1, max=65535, group="lyrion", restart=True),
    Setting("target_player", str, "", check=_player, group="lyrion"),
    Setting("target_label", str, "", check=lambda v: " ".join(v.split())[:80], group="lyrion"),
    # optional UPnP/DLNA renderer backend (docs/DLNA_BACKEND.md): one backend, one target; "lyrion" stays the default
    Setting("playback_backend", str, "lyrion", choices=("lyrion", "dlna"), group="playback"),
    Setting("dlna_renderer_id", str, "", check=_udn, group="dlna"),
    Setting("dlna_renderer_label", str, "", check=lambda v: " ".join(v.split())[:80], group="dlna"),
    Setting("dlna_location", str, "", check=_dlna_location, group="dlna"),
    # local access (DECISIONS #35; docs/LOCAL_ACCESS_TLS.md)
    Setting("local_hostname", str, "hifi-bridge", check=_label, group="access", restart=True),
    Setting("mdns_enabled", bool, True, group="access", restart=True),
    # DECISIONS #49: Avahi preferred; the built-in responder only where no Avahi daemon is reachable (auto) or explicitly chosen
    Setting("mdns_backend", str, "auto", choices=("auto", "avahi", "builtin"), group="access", restart=True),
    Setting("extra_hostnames", str, "", check=_hostlist, group="access", restart=True),
    Setting("tls_mode", str, "local_ca", choices=("local_ca", "custom", "proxy"), group="access", restart=True),
    Setting("https_only", bool, False, group="access"),
    Setting("trusted_proxies", str, "", check=_netlist, group="access"),
    # optional secure remote syslog (TLS only, RFC 5425)
    Setting("syslog_enabled", bool, False, group="system", restart=True),
    Setting("syslog_host", str, "", check=_host, group="system", restart=True),
    Setting("syslog_port", int, 6514, min=1, max=65535, group="system", restart=True),
    Setting("syslog_ca_pem", str, "", check=_pem_or_empty, group="system", restart=True),
    Setting("language", str, "auto", choices=("auto", "de", "en"), group="ui"),
    Setting("theme", str, "auto", choices=("auto", "light", "dark"), group="ui"),
    Setting("mqtt_enabled", bool, False, group="mqtt", restart=True),
    Setting("mqtt_host", str, "", check=_host, group="mqtt", restart=True),
    Setting("mqtt_port", int, 1883, min=1, max=65535, group="mqtt", restart=True),
    Setting("mqtt_username", str, "", group="mqtt", restart=True),
    Setting("mqtt_tls", bool, False, group="mqtt", restart=True),
    Setting("mqtt_base_topic", str, "btbridge", check=_topic, group="mqtt", restart=True),
    Setting("mqtt_discovery_prefix", str, "homeassistant", check=_topic, group="mqtt", restart=True),
    # MQTT is READ-ONLY by default (DECISIONS #36): every control function is enabled separately and explicitly
    Setting("mqtt_allow_pairing", bool, False, group="mqtt", restart=True),
    Setting("mqtt_allow_audio", bool, False, group="mqtt", restart=True),
    Setting("mqtt_allow_test", bool, False, group="mqtt", restart=True),
    Setting("mqtt_allow_devices", bool, False, group="mqtt", restart=True),        # list paired phones with their switches
    Setting("mqtt_expose_pairing_code", bool, False, group="mqtt", restart=True),  # sensitive: the number of a pending pairing
    Setting("mqtt_telemetry_s", int, 300, min=60, max=3600, group="mqtt", restart=True),
    Setting("mqtt_ca_pem", str, "", check=_pem_or_empty, group="mqtt", restart=True),
    Setting("device_labels", dict, {}, check=_labels, group="bluetooth"),
    Setting("device_policy", dict, {}, check=_policy, group="bluetooth"),
    Setting("setup_complete", bool, False, group="system"),
    Setting("instance_id", str, "", check=_instance_id, group="system"),
]}


def coerce(s: Setting, value: Any) -> Any:
    """Convert form/JSON input to the setting's type; raises SettingError."""
    try:
        if s.type is bool:
            if isinstance(value, bool):
                v = value
            elif str(value).lower() in ("1", "true", "on", "yes"):
                v = True
            elif str(value).lower() in ("0", "false", "off", "no", ""):
                v = False
            else:
                raise ValueError("invalid_bool")
        elif s.type is int:
            if isinstance(value, bool):
                raise ValueError("invalid_int")
            try:
                v = int(str(value).strip())
            except ValueError:
                raise ValueError("invalid_int") from None
        elif s.type is str:
            if not isinstance(value, (str, int, float)):
                raise ValueError("invalid_str")
            v = str(value)
            if len(v) > (16384 if s.key.endswith("_pem") else 256):
                raise ValueError("too_long")
        else:
            v = value
        if s.check:
            v = s.check(v)
    except ValueError as e:
        code = str(e) if re.fullmatch(r"(invalid|too)_[a-z_]+", str(e)) else "invalid"     # never leak Python messages
        raise SettingError(s.key, code) from None
    if s.choices is not None and v not in s.choices:
        raise SettingError(s.key, "invalid_choice")
    if s.min is not None and v < s.min:
        raise SettingError(s.key, "too_small", str(s.min))
    if s.max is not None and v > s.max:
        raise SettingError(s.key, "too_large", str(s.max))
    return v


def validate(changes: dict) -> dict:
    """Validate a dict of changes; unknown keys are rejected (never silently stored)."""
    out = {}
    for k, v in changes.items():
        if k not in SETTINGS:
            raise SettingError(k, "unknown_setting")
        out[k] = coerce(SETTINGS[k], v)
    return out


def defaults() -> dict:
    return {k: (dict(s.default) if isinstance(s.default, dict) else s.default) for k, s in SETTINGS.items()}
