"""Appliance service: composes persistent configuration, the audio bridge runtime, the source adapter (BlueZ or simulated), owner
authentication, system monitoring, logs/diagnostics and the optional MQTT bridge.  The WebUI and MQTT talk ONLY to this class.

Safety properties kept from phase 1 (tests: tests/unit/test_service.py):
  * every owner action goes through the Controller's ownership rules (no generic stop, URL-addressed release, no power-off);
  * without a configured LMS host AND target player the bridge talks to an ``UnconfiguredLms`` that is always unreachable, so an empty
    player id can never reach LMS as a command target;
  * settings are applied in place (no runtime rebuild), so a connected phone stays connected;
  * the stream token never appears in status, logs or diagnostics.
"""
from __future__ import annotations

import collections
import json
import os
import platform
import secrets
import socket
import ssl
import threading
import time
from typing import Callable

from . import __version__, bonds, livereset, privacy
from .app import BridgeRuntime, RuntimeConfig
from .config import ConfigStore
from .core.controller import Config
from .diag.timeline import export as btlink_export
from .dlna.backend import DLNA_SETTLE_S, DlnaBackend
from .lms import discovery
from .lms.client import LmsClient, LmsUnreachable, Observation, _Resolver
from .stream.server import redact
from .system import SystemMonitor
from .supervision import SessionJournal
from .webui.auth import Auth

TELEMETRY_S = 300          # MQTT/system metrics every 5 min (DECISIONS #11, #36)
SYSTEM_SAMPLE_S = 30       # full system sample for the UI
THERMAL_CHECK_S = 10       # fast, independent over-temperature check (DECISIONS #36): a warning never waits for telemetry
AUDIO_CHECK_S, AUDIO_RETRY_S = 60.0, 10.0     # audio stack probe: while usable / while not
HISTORY_SAMPLES = 240      # 2 h of 30 s samples for the trend graphs (PRODUCT_SPEC: "CPU graphs secondary")


class UnconfiguredLms:
    """Stand-in until server AND target are configured: every call is 'unreachable', nothing is ever sent."""
    commands_sent: list = []
    command_times: list = []

    def __init__(self):
        self.commands_sent, self.command_times = [], []

    def _no(self, *a, **k):
        raise LmsUnreachable("not configured")

    observe = play = release = power_on = volume_delta = server_version = players = sync_groups = targets = _no


def lms_url(host: str, port: int) -> str:
    h = f"[{host}]" if ":" in host else host
    return f"http://{h}:{port}"


def local_ip_for(host: str, port: int, resolver: "_Resolver | None" = None, connect=None) -> str | None:
    """The local address the bridge would use to reach ``host`` (= what LMS/players must use to reach the stream). No packet is sent.
    ``None`` when there is no route yet (Wi-Fi not up, no DHCP lease): the caller must then not advertise anything - the old
    fallback 127.0.0.1 sent every remote LMS an unreachable URL until the next restart (review H3). A host name is looked up
    through ``resolver`` (bounded, cached) because a UDP connect would otherwise block in getaddrinfo."""
    try:
        target = resolver.address() if resolver is not None else host
        fam = socket.AF_INET6 if ":" in target else socket.AF_INET
        with socket.socket(fam, socket.SOCK_DGRAM) as s:
            (connect or (lambda sock, addr: sock.connect(addr)))(s, (target, port))
            return s.getsockname()[0]
    except (OSError, LmsUnreachable):
        return None


class LogBuffer:
    """Recent log lines and the critical fault history, both in RAM and bounded, always token-redacted (DECISIONS #121: logs and
    diagnostics never go to the card). With ``faults_dir`` (the image passes the service's RUNTIME directory, /run/hifi-bridge on a
    tmpfs) the fault history is mirrored to a bounded file there, so it survives a restart of the service but not a reboot."""

    def __init__(self, faults_dir: str | None, size: int = 600, faults_keep: int = 200, echo: Callable[[str], None] | None = print):
        self.lines: collections.deque = collections.deque(maxlen=size)
        self.faults_path = os.path.join(faults_dir, "faults.jsonl") if faults_dir else None
        self.faults_keep, self.echo = faults_keep, echo
        self._faults: collections.deque = collections.deque(maxlen=faults_keep)
        self._lock = threading.Lock()
        self.secrets: list[str] = []
        self.forward: Callable[[str], None] | None = None
        for rec in self._read_faults():
            self._faults.append(rec)

    def _clean(self, msg: str) -> str:
        m = privacy.scrub(redact(str(msg)))            # MAC addresses -> per-device pseudonyms (review M10)
        for s in self.secrets:
            if s:
                m = m.replace(s, "***")
        return m

    def __call__(self, msg: str) -> None:
        m = self._clean(msg)
        with self._lock:
            self.lines.append((time.time(), m))
        if self.echo:
            self.echo(m)
        fwd = self.forward
        if fwd is not None:
            fwd(m)                                     # remote syslog: already redacted, non-blocking

    def fault(self, kind: str, detail: str) -> None:
        self(f"FAULT {kind}: {detail}")
        rec = {"t": time.time(), "kind": kind, "detail": self._clean(detail)}
        with self._lock:
            self._faults.append(rec)
            if not self.faults_path:
                return
            try:
                tmp = self.faults_path + ".tmp"
                with open(tmp, "w") as fh:
                    fh.write("".join(json.dumps(f) + "\n" for f in self._faults))
                os.replace(tmp, self.faults_path)      # RAM file system: no fsync (it does not survive a reboot by design)
            except OSError:
                pass

    def recent(self, n: int = 200) -> list[tuple[float, str]]:
        with self._lock:
            return list(self.lines)[-n:]

    def _read_faults(self) -> list[dict]:
        if not self.faults_path:
            return []
        try:
            return [json.loads(x) for x in open(self.faults_path).read().splitlines() if x.strip()][-self.faults_keep:]
        except (OSError, ValueError):
            return []

    def faults(self) -> list[dict]:
        with self._lock:
            return list(self._faults)


class ApplianceService:
    def __init__(self, data_dir: str, source=None, stream_port: int = 8090, advertise_host: str = "auto",
                 lms_factory: Callable[[str], object] = LmsClient, dlna_factory: Callable[[str, str], object] = DlnaBackend,
                 dlna_scanner: Callable[[], list] | None = None, monitor: SystemMonitor | None = None,
                 mqtt_factory: Callable | None = None, discover: Callable = discovery.discover, echo=print, auth_iterations: int | None = None,
                 run_dir: str | None = None, own_bluetooth: bool = False, mp3_only: bool = False):
        self.data_dir, self.own_bluetooth, self.mp3_only = data_dir, own_bluetooth, mp3_only
        self._policy_lock = threading.RLock()
        self.bond_reset_pending = False
        self._bond_error = ""
        self._bond_thread: threading.Thread | None = None
        self.restart_requested = threading.Event()      # a factory reset was made while this process runs (livereset)
        self.factory_reset_incomplete = self.network_reset_pending = False
        self._old_request = (livereset.request(data_dir) or {}).get("id")    # one that was there at start never restarts us
        self.logs = LogBuffer(run_dir, echo=echo)      # never the data directory (DECISIONS #121); run_dir is a tmpfs on the image
        self.store = ConfigStore(data_dir, log=self.logs)
        salt = self.store.secret("log_salt")
        if not salt:
            salt = secrets.token_hex(16)
            self.store.set_secret("log_salt", salt)
        privacy.configure(bytes.fromhex(salt))
        self.logs.secrets = [self.store.secret("stream_token") or ""]
        if mp3_only:
            self._apply_media_profile()                 # before the runtime reads the format
        self.auth = Auth(self.store, log=self.logs, **({"iterations": auth_iterations} if auth_iterations else {}))
        self.lms_factory, self.discover, self.advertise_cfg = lms_factory, discover, advertise_host
        self.dlna_factory, self.dlna_scanner = dlna_factory, dlna_scanner
        self._scan_lock, self._scan_last, self._scan_results = threading.Lock(), 0.0, []
        self.monitor = monitor or SystemMonitor(data_dir=data_dir)
        self.mqtt_factory, self.mqtt = mqtt_factory, None
        self.mqtt_failed = False                        # enabled but could not be started (shown as degraded)
        self.syslog = None
        self.access = None                              # LocalAccess (names, HTTPS, mDNS) - set by the appliance entry point
        self.network = None                             # net.netclient.NetworkService - set by the appliance entry point
        self.ota = None                                 # ota.manager.UpdateManager (RAUC) - set by the appliance entry point
        c = self.store.all()
        rc = RuntimeConfig(lms_url=lms_url(c["lms_host"], c["lms_port"]) if c["lms_host"] else "http://127.0.0.1:9",
                           advertise_host="" if advertise_host == "auto" else advertise_host, stream_port=stream_port, stream_format=self._format_for(c),
                           icy_metadata=c["icy_metadata"], icy_mp3=c["icy_mp3"], pairing_s=float(c["pairing_seconds"]),
                           gain_db=c["bridge_gain_db"], level_meter=c["audio_meter"])
        cc = Config(target_player=self._target_for(c), audio_allowed=c["audio_allowed"], override_lms=c["override_lms"],
                    pause_strategy=c["pause_strategy"], **self._settle_for(c))
        self.runtime = BridgeRuntime(rc, cc, source=source, lms=self._lms_for(c), log=self.logs, token=self.store.secret("stream_token"))
        self._resolvers: dict[tuple, _Resolver | None] = {}
        if advertise_host == "auto":
            self.runtime.advertise = self.stream_host           # per session: follows Wi-Fi coming up and DHCP changes
        self.journal = SessionJournal(data_dir)
        self.runtime.on_controller_event = self._journal_event
        self.source = source
        self.store.on_change(self._apply)
        self._listeners: list[Callable[[str, dict], None]] = []
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []
        self._last_key = None
        self.started_at = time.time()
        self.started_mono = time.monotonic()           # uptime: not affected by the NTP jump after boot (no RTC; review L8)
        self.last_system: dict = {}
        self._thermal = {"state": "unknown", "temperature_c": None, "checked_at": None}
        self.watch_heartbeat = time.monotonic()
        self.watch_ident: int | None = None
        self.audio_stack = {"state": "unknown", "reason": ""}          # unknown | ok | unavailable (audio_probe of the source)
        self._audio_thread: threading.Thread | None = None
        self.history: collections.deque = collections.deque(maxlen=HISTORY_SAMPLES)    # (t, cpu %, temp C, memory %) for the trend graphs

    def _apply_media_profile(self) -> None:
        """Appliance image (``--mp3-only``): MP3 320 kbit/s is the one format. WAV/FLAC settings of an earlier version move to
        MP3; titles wanted on WAV stay on. A device whose setup is not finished starts with titles on (they can be switched off)."""
        c = self.store.all()
        changes = {}
        if c["stream_format"] != "mp3" and c["icy_metadata"]:
            changes["icy_mp3"] = True
        if not c["setup_complete"]:
            changes["icy_mp3"] = True
        if c["stream_format"] != "mp3":
            self.logs(f"stream format {c['stream_format']} changed to mp3 (MP3 320 kbit/s is the only format of this device)")
        if changes:
            self.store.update(changes)
        self.store.pin({"stream_format": "mp3"})

    # ------------------------------------------------------------------ lifecycle
    def _journal_event(self, name: str, detail: str) -> None:
        """Keep <data>/session.json in sync with the LMS item the bridge owns (crash recovery, see supervision.py)."""
        ctl = self.runtime.controller
        if name == "session_start" and ctl.session is not None:
            self.journal.record(ctl.cfg.target_player, ctl.session.url)
        elif name in ("session_release", "session_parked", "ownership_lost", "stream_died", "restart_after_outage"):
            # released by us, or no longer ours: nothing to clean up after a crash. A release is reported after its LMS call
            # (outside the controller lock), so a newer session may already own the journal: keep that entry.
            s, j = ctl.session, self.journal.pending()
            if not (s is not None and not s.released_at_lms and ctl.ownership == "owned" and j and j.get("url") == s.url):
                self.journal.clear()

    def recover_stale_session(self) -> str:
        """After a crash: release the URL a previous process left at LMS (URL-addressed: harmless if anything else plays now)."""
        j = self.journal.pending()
        if not j:
            return "none"
        if isinstance(self.runtime.lms, UnconfiguredLms):
            self.journal.clear_if(j["url"])
            return "dropped_unconfigured"
        try:
            self.runtime.controller.io.call(self.runtime.lms.release, j["player"], j["url"])
        except LmsUnreachable:
            return "pending"                             # retried by the watch loop until LMS is reachable
        self.journal.clear_if(j["url"])                  # a session started meanwhile keeps its own entry
        self.logs("recovered: released the stream item a previous (crashed) process left at Lyrion")
        return "released"

    def bluetooth_unavailable(self) -> bool:
        """The real adapter could not be brought up (yet). Sources without that notion (simulator) are always available."""
        return getattr(self.source, "ready", True) is False

    # ------------------------------------------------------------------ factory reset: Bluetooth bonds (btbridge.bonds)
    def _prepare_bond_reset(self) -> None:
        if not bonds.pending(self.data_dir):
            return
        if not self.own_bluetooth:
            self.logs.fault("bluetooth_reset", "factory reset: pairings NOT removed, this installation shares the host's Bluetooth "
                                               "(remove them with bluetoothctl)")
            try:
                bonds.clear(self.data_dir)
            except OSError as e:
                self.logs(f"could not clear the bond removal request: {e}")
            return
        self.bond_reset_pending = True
        if self.source is not None:
            self.source.locked = True

    def remove_bonds_if_pending(self) -> None:
        """Retried by the watch loop until BlueZ confirms. In its own thread: many D-Bus calls against a hung bluetoothd must not
        stall start-up or the watch loop (and with it the service watchdog)."""
        if not self.bond_reset_pending or (self._bond_thread is not None and self._bond_thread.is_alive()):
            return
        self._bond_thread = threading.Thread(target=self._remove_bonds, daemon=True, name="bond-reset")
        self._bond_thread.start()

    def _remove_bonds(self) -> None:
        """Success is claimed only after BlueZ confirmed it and the request is cleared."""
        try:
            remove = getattr(self.source, "remove_all_bonds", None)
            if remove is None:
                raise RuntimeError("the audio source cannot remove Bluetooth bonds")
            count = remove()
            bonds.clear(self.data_dir)
        except Exception as e:
            msg = f"{type(e).__name__}: {e}"
            if msg != self._bond_error:                   # once per cause, not on every retry
                self._bond_error = msg
                self.logs.fault("bluetooth_reset", f"Bluetooth pairings not removed yet, retrying: {msg}")
            return
        self.bond_reset_pending, self._bond_error = False, ""
        self.source.locked = False
        self.logs(f"factory reset: {count} Bluetooth pairing(s) removed")

    def check_factory_reset(self) -> None:
        """Appliance only: a successful reset by another process ends this one; the supervisor starts a clean one."""
        if not self.own_bluetooth or self.restart_requested.is_set():
            return
        req = livereset.request(self.data_dir)
        if req and req.get("state") == "done" and req.get("id") != self._old_request:
            self.logs("factory reset: restarting the service")
            self.restart_requested.set()

    def start(self) -> None:
        self.recover_stale_session()
        self._prepare_bond_reset()                      # before the source starts: no old phone gets in first
        self._apply_pairing_mode()                      # before the source starts: the agent is registered with it
        self._apply_device_policy()                     # ... and no switched-off phone gets in first
        self.runtime.start()
        self.remove_bonds_if_pending()
        if self.source is not None and hasattr(self.source, "set_alias"):
            try:
                self.source.set_alias(self.store.get("device_name"))
            except Exception as e:
                self.logs(f"could not set Bluetooth name: {type(e).__name__}: {e}")
        if self.bluetooth_unavailable():
            self.logs.fault("bluetooth", f"Bluetooth is not available, retrying: {getattr(self.source, 'error', '')}")
        self.last_system = self.monitor.sample()
        self._threads = [threading.Thread(target=self._watch, daemon=True, name="service-watch")]
        for t in self._threads:
            t.start()
        if callable(getattr(self.source, "audio_probe", None)):
            self._audio_thread = threading.Thread(target=self._watch_audio, daemon=True, name="audio-probe")
            self._audio_thread.start()
        self._restart_mqtt()
        self._restart_syslog()
        self.logs(f"service started (version {__version__})")

    def stop(self) -> None:
        self._stop.set()
        if self.mqtt:
            self.mqtt.stop()
        if self.syslog:
            self.logs("service stopping")
            self.syslog.stop()
        if self.access is not None:
            self.access.stop()                         # mDNS goodbye
        if self.network is not None:
            self.network.stop()
        self.runtime.stop()

    # ------------------------------------------------------------------ config -> runtime
    @staticmethod
    def _target_for(c: dict) -> str:
        """The one target of the ONE active backend (opaque to the core): Lyrion player/group id, or the renderer's UDN."""
        return c["dlna_renderer_id"] if c["playback_backend"] == "dlna" else c["target_player"]

    @staticmethod
    def _settle_for(c: dict) -> dict:
        return {"settle_s": DLNA_SETTLE_S} if c["playback_backend"] == "dlna" else {}

    @staticmethod
    def _format_for(c: dict) -> str:
        """The DLNA backend streams MP3 only (what renderers can play live); the stored stream_format is kept for switching back."""
        return "mp3" if c["playback_backend"] == "dlna" else c["stream_format"]

    def _lms_for(self, c: dict):
        if c["playback_backend"] == "dlna":
            if not c["dlna_renderer_id"] or not c["dlna_location"]:
                return UnconfiguredLms()
            return self.dlna_factory(c["dlna_renderer_id"], c["dlna_location"])
        if not c["lms_host"] or not c["target_player"]:
            return UnconfiguredLms()
        return self.lms_factory(lms_url(c["lms_host"], c["lms_port"]))

    def stream_host(self) -> str | None:
        """Host LMS and its players use to fetch the stream, computed per session (route toward the LMS host)."""
        if self.advertise_cfg != "auto":
            return self.advertise_cfg
        if self.store.get("playback_backend") == "dlna":      # route toward the renderer (an IP literal, checked when stored)
            from urllib.parse import urlsplit
            try:
                u = urlsplit(self.store.get("dlna_location"))
                host, port = u.hostname, u.port or 80
            except ValueError:
                return None
            if not host:
                return None
            self._resolvers = {(host, port): None}
            return local_ip_for(host, port)
        host, port = self.store.get("lms_host"), self.store.get("lms_port")
        if not host:
            return None
        key = (host, port)
        if key not in self._resolvers:
            try:
                socket.inet_pton(socket.AF_INET6 if ":" in host else socket.AF_INET, host)
                self._resolvers = {key: None}                 # IP literal: nothing to look up
            except OSError:
                self._resolvers = {key: _Resolver(host, int(port))}
        return local_ip_for(host, port, resolver=self._resolvers[key])

    def _step(self, what: str, fn: Callable, *args) -> None:
        """One independent part of applying settings: a failure is logged and the remaining parts still apply (review H4)."""
        try:
            fn(*args)
        except Exception as e:
            self.logs(f"{what} failed: {type(e).__name__}: {e}")

    def _apply(self, ch: dict) -> None:
        rt, ctl = self.runtime, self.runtime.controller
        c = self.store.all()
        if "device_name" in ch and self.source is not None and hasattr(self.source, "set_alias"):
            try:
                self.source.set_alias(ch["device_name"])
            except Exception as e:
                self.logs(f"could not set Bluetooth name: {type(e).__name__}: {e}")
        if "pairing_mode" in ch:
            self._apply_pairing_mode()
        if "device_policy" in ch:
            self._step("device policy", self._apply_device_policy)
        if {"bridge_gain_db", "audio_meter"} & set(ch):
            self._step("level stage", rt.level.set, c["bridge_gain_db"], c["audio_meter"])
        if "pairing_seconds" in ch:
            rt.pairing.duration = float(ch["pairing_seconds"])
        with ctl.lock:
            if "override_lms" in ch:
                ctl.cfg.override_lms = ch["override_lms"]
            if "pause_strategy" in ch:
                ctl.cfg.pause_strategy = ch["pause_strategy"]
        if "audio_allowed" in ch:
            self._step("audio permission", ctl.set_audio_allowed, ch["audio_allowed"])
        dlna_on = c["playback_backend"] == "dlna"
        backend_change = "playback_backend" in ch or (dlna_on and {"dlna_renderer_id", "dlna_location"} & set(ch))
        if backend_change:
            self._step("playback backend change", self._switch_backend, c)
        if {"stream_format", "icy_metadata", "icy_mp3"} & set(ch):
            fmt = self._format_for(c) if "stream_format" in ch else None
            self._step("stream reconfiguration", rt.reconfigure_stream, fmt, ch.get("icy_metadata"), ch.get("icy_mp3"))
        if backend_change or dlna_on:
            pass                                              # Lyrion settings are stored but inactive while DLNA is the backend
        elif {"lms_host", "lms_port"} & set(ch) or ("target_player" in ch and (not c["target_player"] or isinstance(rt.lms, UnconfiguredLms))):
            self._step("Lyrion server change", lambda: rt.set_lms(self._lms_for(c), c["target_player"] if "target_player" in ch else None))
        elif "target_player" in ch:
            self._step("target change", ctl.set_target, c["target_player"])
        if any(k.startswith("mqtt_") for k in ch):
            self._restart_mqtt()
        if any(k.startswith("syslog_") for k in ch) or "device_name" in ch:
            self._restart_syslog()
        if self.access is not None and {"local_hostname", "mdns_enabled", "mdns_backend", "extra_hostnames", "tls_mode", "device_name"} & set(ch):
            self._step("local access reconfiguration", self.access.reconfigure, set(ch))
        self._emit("settings_changed", {"keys": sorted(ch)})

    def _switch_backend(self, c: dict) -> None:
        """Another backend or renderer: release OUR stream on the old one first (URL-addressed, never another source), take the format
        of the new backend while nothing of ours plays, then continue on the new one."""
        rt = self.runtime
        # No separate release first: between a release and the swap the controller tick (every second) sees "phone wanted, no
        # session" and could start a session on the OLD target. Format and settle time only affect NEW sessions, so they are set
        # directly; set_lms then releases at the old backend and swaps to the new one in a single step under the controller lock.
        fmt = self._format_for(c)
        with rt.controller.lock:
            rt.controller.cfg.settle_s = self._settle_for(c).get("settle_s", Config.settle_s)
            if fmt is not None:
                rt.stream.fmt = rt.rcfg.stream_format = fmt
        rt.set_lms(self._lms_for(c), self._target_for(c))
        self.logs(f"playback backend: {c['playback_backend']}")

    def _restart_syslog(self) -> None:
        if self.syslog:
            self.logs.forward = None
            self.syslog.stop(flush_s=0.5)
            self.syslog = None
        st = self.store
        if st.get("syslog_enabled") and st.get("syslog_host"):
            from .system.syslog import RemoteSyslog
            try:
                self.syslog = RemoteSyslog(st.get("syslog_host"), st.get("syslog_port"), st.get("syslog_ca_pem"),
                                           hostname=(st.get("local_hostname") or "hifi-bridge"))
                self.syslog.start()
            except ssl.SSLError as e:
                self.syslog = None
                self.logs(f"remote syslog: invalid CA certificate ({e})")
                return
            except Exception as e:                       # an optional integration never aborts start or settings (review H4)
                self.syslog = None
                self.logs(f"remote syslog could not start: {type(e).__name__}: {e}")
                return
            self.logs.forward = self.syslog.emit

    def _restart_mqtt(self) -> None:
        if self.mqtt:
            old, self.mqtt = self.mqtt, None
            try:
                old.stop()
            except Exception as e:
                self.logs(f"MQTT stop failed: {type(e).__name__}: {e}")
        self.mqtt_failed = False
        if self.mqtt_factory and self.store.get("mqtt_enabled") and self.store.get("mqtt_host"):
            try:
                m = self.mqtt_factory(self)
                m.start()
                self.mqtt = m
            except Exception as e:                       # an optional integration never aborts start or settings (review H4)
                self.mqtt_failed = True
                self.logs(f"MQTT could not start: {type(e).__name__}: {e}")

    # ------------------------------------------------------------------ events
    def on_event(self, fn: Callable[[str, dict], None]) -> None:
        self._listeners.append(fn)

    def off_event(self, fn: Callable[[str, dict], None]) -> None:
        try:
            self._listeners.remove(fn)
        except ValueError:
            pass

    def _emit(self, kind: str, data: dict) -> None:
        for fn in list(self._listeners):
            try:
                fn(kind, data)
            except Exception as e:
                self.logs(f"event listener error: {type(e).__name__}: {e}")

    def record_history(self, s: dict) -> None:
        self.history.append((s.get("sampled_at"), s.get("cpu_percent"), s.get("temperature_c"), (s.get("memory") or {}).get("used_percent")))

    def thermal(self) -> dict:
        return dict(self._thermal)

    def check_thermal(self) -> None:
        """Read the temperature now; on a state change log a fault (warning/critical) and emit 'thermal' at once."""
        temp, state = self.monitor.temperature()
        prev = self._thermal["state"]
        self._thermal = {"state": state, "temperature_c": temp, "checked_at": time.time()}
        if self.last_system:
            self.last_system["temperature_c"], self.last_system["thermal_state"] = temp, state
        if state != prev:
            if state in ("warning", "critical"):
                self.logs.fault("thermal", f"{state}: {temp} C")
            elif prev in ("warning", "critical"):
                self.logs(f"thermal state back to {state} ({temp} C)")
            self._emit("thermal", self.thermal())

    def check_audio_stack(self) -> None:
        try:
            res = self.source.audio_probe()
        except Exception as e:                                 # a broken probe must be visible, never fatal
            res = (False, f"audio probe failed: {type(e).__name__}")
        if res is None:
            return
        ok, reason = res
        state = "ok" if ok else "unavailable"
        if state != self.audio_stack["state"]:
            if not ok:
                self.logs.fault("audio", f"audio system is not usable, no sound can be captured: {reason}")
            elif self.audio_stack["state"] == "unavailable":
                self.logs("audio system is usable now")
        self.audio_stack = {"state": state, "reason": "" if ok else reason}

    def _watch_audio(self) -> None:
        wait = 2.0                                             # let the session manager connect after boot
        while not self._stop.wait(wait):
            self.check_audio_stack()                           # own thread: pw-dump may take seconds
            wait = AUDIO_CHECK_S if self.audio_stack["state"] == "ok" else AUDIO_RETRY_S

    def _watch(self) -> None:
        next_sys = time.monotonic() + 2.0                 # second sample soon: CPU % needs two /proc/stat readings
        next_thermal = time.monotonic()
        self.watch_ident = threading.get_ident()
        while not self._stop.wait(0.5):
            self.watch_heartbeat = time.monotonic()
            try:
                self.check_factory_reset()
                now = time.monotonic()
                if now >= next_thermal:
                    next_thermal = now + THERMAL_CHECK_S
                    self.check_thermal()
                    if self.bluetooth_unavailable() and self.source.ensure_ready():
                        self.logs("Bluetooth is available now")
                    self.remove_bonds_if_pending()
                    getattr(self.source, "enforce_pairing", lambda: None)()
                    self.enforce_devices()
                    if self.journal.pending() and self.runtime.controller.session is None:
                        self.recover_stale_session()
                if now >= next_sys:
                    next_sys = now + SYSTEM_SAMPLE_S
                    self.last_system = self.monitor.sample()
                    self.record_history(self.last_system)
                    self.last_system.update(temperature_c=self._thermal["temperature_c"] if self._thermal["checked_at"] else
                                            self.last_system.get("temperature_c"))
                st = self.status()
                key = (st["headline"], st["bridge"]["bluetooth_connection"], st["bridge"]["bt_media_activity"],
                       st["bridge"]["target_ownership"], st["bridge"]["lyrion_reachability"], st["bluetooth"]["pairing_open"],
                       st["bridge"]["audio_permission"], st["bluetooth"]["connected_device"] and st["bluetooth"]["connected_device"]["address"],
                       st["now_playing"])
                if key != self._last_key:
                    self._last_key = key
                    self._emit("status_changed", st)
            except Exception as e:
                self.logs(f"watch error: {type(e).__name__}: {e}")

    # ------------------------------------------------------------------ health (supervision, /healthz)
    HEARTBEAT_STALE_S = 5.0
    LMS_CALL_HANG_S = 60.0          # an LMS call is bounded by the client's timeouts (lms/client.py); longer = a real hang

    def health(self) -> dict:
        """'failed' = a vital internal loop is dead or hung -> the service supervisor must restart the process (watchdog stops pinging).
        'degraded' = running but something outside is wrong (LMS, MQTT, thermal) -> no restart, shown in the UI."""
        now = time.monotonic()
        rt = self.runtime
        threads = {t.name: t.is_alive() for t in rt._threads}
        checks = {
            # waiting in a slow LMS call (outage, DNS) is not a hang: degraded, never a restart (review H2)
            "control_loop": bool(threads.get("controller")) and rt.controller.io.alive(
                rt.loop_ident, rt.heartbeat, self.HEARTBEAT_STALE_S, self.LMS_CALL_HANG_S, now),
            "feeder": bool(threads.get("feeder")),
            "service_watch": any(t.is_alive() for t in self._threads) and rt.controller.io.alive(
                self.watch_ident, self.watch_heartbeat, self.HEARTBEAT_STALE_S, self.LMS_CALL_HANG_S, now),
            "stream_server": rt.stream.httpd is not None,
        }
        st = self.status()
        status = "failed" if not all(checks.values()) else ("degraded" if st["degraded"] else "ok")
        return {"status": status, "checks": checks, "degraded": st["degraded"], "version": __version__,
                "uptime_s": int(time.monotonic() - self.started_mono)}

    # ------------------------------------------------------------------ status
    def instance_id(self) -> str:
        iid = self.store.get("instance_id")
        if not iid:
            iid = secrets.token_hex(4)
            self.store.update({"instance_id": iid})
        return iid

    def configured(self) -> bool:
        if self.store.get("playback_backend") == "dlna":
            return bool(self.store.get("dlna_renderer_id") and self.store.get("dlna_location"))
        return bool(self.store.get("lms_host") and self.store.get("target_player"))

    def status(self) -> dict:
        rt = self.runtime
        b = rt.status()
        device_addr = rt.controller.device
        labels = self.store.get("device_labels")
        dev = None
        if device_addr:
            name = labels.get(str(device_addr).upper())
            if not name:
                for d in self.paired_devices():
                    if d["address"].upper() == str(device_addr).upper():
                        name = d["name"]
            dev = {"address": device_addr, "name": name or device_addr}
        dlna = self.store.get("playback_backend") == "dlna"
        degraded = []
        if self.bluetooth_unavailable():
            degraded.append("bluetooth_unavailable")
        if self.audio_stack["state"] == "unavailable":
            degraded.append("audio_unavailable")
        if self.bond_reset_pending:
            degraded.append("bluetooth_reset_pending")
        if self.factory_reset_incomplete:
            degraded.append("factory_reset_incomplete")
        if self.network_reset_pending:
            degraded.append("network_reset_pending")
        if not self.configured():
            degraded.append("not_configured")
        elif b["lyrion_reachability"] == "unreachable":
            degraded.append("renderer_unreachable" if dlna else "lyrion_unreachable")
        if b["blocked_reason"] == "stream_address_unavailable":
            degraded.append("stream_address_unavailable")
        if b["blocked_reason"] == "stream_encoder_unavailable" or (self.mp3_only and rt.stream.encoder_error()):
            degraded.append("stream_encoder_unavailable")       # mp3_only: nothing can play, visible before anyone tries
        if self._thermal["state"] in ("warning", "critical"):
            degraded.append("thermal_" + self._thermal["state"])
        if (self.mqtt and not self.mqtt.state().get("connected")) or (self.mqtt is None and self.mqtt_failed):
            degraded.append("mqtt_disconnected")
        if self.runtime.pairing.error:
            degraded.append("pairing_adapter_error")
        headline = self._headline(b, degraded)
        return {
            "version": __version__,
            "headline": headline,
            "setup_complete": self.store.get("setup_complete"),
            "configured": self.configured(),
            "degraded": degraded,
            "audio_stack": dict(self.audio_stack),
            "bridge": {k: b[k] for k in ("bluetooth_connection", "bt_media_activity", "audio_permission", "lyrion_reachability",
                                          "target_ownership", "stream_transport", "blocked_reason")},
            "bluetooth": {"name": self.store.get("device_name"), "pairing_open": rt.pairing.is_open(),
                          "pairing_remaining_s": int(rt.pairing.remaining()), "connected_device": dev,
                          "pairing_mode": self.store.get("pairing_mode"),
                          "pairing_request": self._pairing_request_id(),      # an id, never the number
                          "pairing_refusal": getattr(self.source, "pairing_refusal", "")},
            "lyrion": ({"server": None, "target": None} if dlna else
                       {"server": f"{self.store.get('lms_host')}:{self.store.get('lms_port')}" if self.store.get("lms_host") else None,
                        "target": self.store.get("target_player") or None}),
            "playback": self.playback_view(),
            "now_playing": rt.stream.title or None,
            "mqtt": self.mqtt.state() if self.mqtt else {"enabled": bool(self.store.get("mqtt_enabled")), "connected": False},
            "system": self.last_system,
            "uptime_s": int(time.monotonic() - self.started_mono),
        }

    @staticmethod
    def _headline(b: dict, degraded: list[str]) -> str:
        if "bluetooth_reset_pending" in degraded:            # phones are refused: never "ready"
            return "bluetooth_reset"
        if "not_configured" in degraded:
            return "not_configured"
        if "bluetooth_unavailable" in degraded:
            return "bluetooth_unavailable"
        if "audio_unavailable" in degraded:                  # never "ready" or "playing" when nothing can be captured
            return "audio_unavailable"
        if "stream_encoder_unavailable" in degraded:         # ... or when nothing can be sent
            return "stream_encoder_unavailable"
        if b["audio_permission"] == "blocked":
            return "audio_disabled"
        if "lyrion_unreachable" in degraded:
            return "lyrion_unreachable"
        if "renderer_unreachable" in degraded:
            return "renderer_unreachable"
        if b["bluetooth_connection"] != "connected":
            return "ready"
        if b["target_ownership"] == "owned" and b["bt_media_activity"] == "playing":
            return "playing"
        if b["blocked_reason"] in ("override_disabled", "notification_filter"):
            return "waiting_for_target"
        if b["bt_media_activity"] == "paused":
            return "paused"
        return "connected"

    # ------------------------------------------------------------------ strict pairing (numeric comparison)
    def _apply_pairing_mode(self) -> None:
        set_mode = getattr(self.source, "set_pairing_mode", None)
        if not callable(set_mode):
            return
        try:
            set_mode(self.store.get("pairing_mode"))
        except Exception as e:                          # the adapter is now "not ready" and retried; never silently open
            self.logs.fault("bluetooth", f"pairing mode not applied: {type(e).__name__}: {e}")

    def _pairing_request_id(self) -> str:
        approvals = getattr(self.source, "approvals", None)
        p = approvals.pending() if approvals is not None else None
        return p.id if p is not None else ""

    def pairing_request(self) -> dict | None:
        """The pending comparison, for the owner's page only: the one place besides the agent that sees the number."""
        approvals = getattr(self.source, "approvals", None)
        p = approvals.pending() if approvals is not None else None
        if p is None:
            return None
        code = p.code
        return {"id": p.id, "name": p.name, "code": code,
                "remaining_s": max(0, int(p.deadline - approvals.clock.now()))} if code else None

    def decide_pairing(self, request_id: str, allow: bool) -> bool:
        decide = getattr(self.source, "decide_pairing", None)
        ok = bool(callable(decide) and decide(request_id, allow))
        self.logs(f"pairing request {'allowed' if allow else 'denied'} by the owner" if ok else "pairing answer for a request that is gone")
        return ok

    # ------------------------------------------------------------------ owner actions
    def open_pairing(self) -> bool:
        """False when the Bluetooth adapter refused the change (retried in the background, shown as degraded), or while the
        bonds of before a factory reset are not removed yet (nothing is retried then)."""
        if self.bond_reset_pending:
            self.logs("pairing window refused: old Bluetooth pairings are not removed yet")
            return False
        ok = self.runtime.pairing.open()
        self.logs("pairing window opened" if ok else f"pairing window: the adapter refused to open ({self.runtime.pairing.error}); retrying")
        return ok

    def close_pairing(self) -> bool:
        ok = self.runtime.pairing.close()
        self.logs("pairing window closed" if ok else f"pairing window: the adapter refused to close ({self.runtime.pairing.error}); retrying")
        return ok

    def set_audio_allowed(self, allowed: bool) -> None:
        self.store.update({"audio_allowed": allowed})

    def paired_devices(self) -> list[dict]:
        src = self.source
        if src is None or not hasattr(src, "paired_devices"):
            return []
        try:
            devs = src.paired_devices()
        except Exception as e:
            self.logs(f"paired_devices failed: {type(e).__name__}: {e}")
            return []
        labels, policy = self.store.get("device_labels"), self.store.get("device_policy")
        return [dict(d, label=labels.get(str(d["address"]).upper(), ""), enabled=policy.get(str(d["address"]).upper()) != "off")
                for d in devs]

    def known_devices(self) -> list[dict] | None:
        """The paired devices, or None when they cannot be known right now (adapter missing, factory reset in progress, error).
        "None" and "none paired" must stay apart for anything that deletes on absence (the MQTT device entities)."""
        if self.source is None or not hasattr(self.source, "paired_devices") or self.bluetooth_unavailable() or self.bond_reset_pending:
            return None
        try:
            self.source.paired_devices()
        except Exception:
            return None
        return self.paired_devices()

    def remove_device(self, address: str) -> bool:
        try:
            ok = bool(self.source is not None and hasattr(self.source, "remove_device") and self.source.remove_device(address))
        except Exception as e:                          # the bond is still there: keep its name and its switch
            self.logs(f"paired device not removed: {type(e).__name__}: {e}")
            return False
        with self._policy_lock:
            labels, policy = self.store.get("device_labels"), self.store.get("device_policy")
            changes = {}
            if labels.pop(str(address).upper(), None) is not None:
                changes["device_labels"] = labels
            if policy.pop(str(address).upper(), None) is not None:
                changes["device_policy"] = policy
            if changes:
                self.store.update(changes)
        self.logs(f"paired device removed: {'ok' if ok else 'not found'}")
        return ok

    def set_device_label(self, address: str, label: str) -> None:
        with self._policy_lock:
            labels = self.store.get("device_labels")
            labels[str(address).upper()] = label
            self.store.update({"device_labels": labels})

    # ------------------------------------------------------------------ switching a bonded device off and on
    def can_disable_devices(self) -> bool:
        return callable(getattr(self.source, "set_device_policy", None))

    def set_device_enabled(self, address: str, enabled: bool) -> str:
        """"ok" | "pending" (stored and refused by the bridge, BlueZ not yet updated) | "unknown" (no such paired device).
        The bond stays; switching on never connects anything."""
        address = str(address).upper()
        d = next((d for d in self.paired_devices() if d["address"].upper() == address), None)
        if not self.can_disable_devices() or d is None:
            return "unknown"
        with self._policy_lock:
            policy = self.store.get("device_policy")
            if enabled and address not in policy and not d.get("blocked"):
                return "ok"
            policy[address] = "unblock" if enabled else "off"
            self.store.update({"device_policy": policy})          # the listener applies it
        self.logs(f"paired device {'switched on' if enabled else 'switched off'} by the owner")
        self.enforce_devices()
        d = next((d for d in self.paired_devices() if d["address"].upper() == address), None)
        return "pending" if d is not None and bool(d.get("blocked", not enabled)) == enabled else "ok"

    def _apply_device_policy(self) -> None:
        set_policy = getattr(self.source, "set_device_policy", None)
        if not callable(set_policy):
            return
        policy = self.store.get("device_policy")
        try:
            set_policy({a for a, v in policy.items() if v == "off"}, {a for a, v in policy.items() if v == "unblock"})
        except Exception as e:                          # the watch loop enforces again
            self.logs.fault("bluetooth", f"device switches not applied yet: {type(e).__name__}: {e}")

    def enforce_devices(self) -> None:
        """Retry what BlueZ has not taken yet, and drop the entries of devices that are switched on and unblocked."""
        enforce = getattr(self.source, "enforce_devices", None)
        if not callable(enforce):
            return
        policy = self.store.get("device_policy")
        if not policy:
            return
        if any(v == "unblock" for v in policy.values()):
            self._apply_device_policy()
        try:
            done = enforce() or set()
        except Exception as e:
            self.logs(f"device switches: {type(e).__name__}: {e}")
            return
        with self._policy_lock:
            policy = self.store.get("device_policy")
            left = {a: v for a, v in policy.items() if not (v == "unblock" and a in done)}
            if left != policy:
                self.store.update({"device_policy": left})

    def discover_servers(self, timeout: float = 2.0) -> list[dict]:
        """LMS servers answering the discovery broadcast. Answers come from the LAN (untrusted): one with a malformed port is
        skipped instead of failing the wizard page (review L6)."""
        try:
            answers = self.discover(timeout=timeout)
        except OSError as e:
            self.logs(f"discovery failed: {e}")
            return []
        out = []
        for d in answers:
            raw = str(d.get("JSON") or "9000").strip()
            port = int(raw) if raw.isascii() and raw.isdigit() else 0
            if not d.get("address") or not 0 < port < 65536:
                self.logs(f"discovery: ignoring an answer with an unusable port ({raw[:20]!r})")
                continue
            out.append({"host": d.get("address"), "port": port, "name": d.get("NAME", ""), "version": d.get("VERS", "")})
        return out

    # ------------------------------------------------------------------ DLNA/UPnP renderer (optional backend)
    DLNA_SCAN_MIN_GAP_S = 5.0

    def playback_view(self) -> dict:
        """Which backend is active, its one target and what it can do (truthful: DLNA here has no power and no volume)."""
        from .core.backend import capabilities_of
        c = self.store.all()
        dlna = c["playback_backend"] == "dlna"
        caps = capabilities_of(self.runtime.lms)
        # display name only: a renderer without a name shows none (never its UUID or address); Lyrion keeps its id fallback
        label = c["dlna_renderer_label"] if dlna else (c["target_label"] or c["target_player"])
        return {"backend": c["playback_backend"], "target": self._target_for(c) or None, "target_label": label or None,
                "capabilities": {"power": caps.power, "volume": caps.volume},
                "stream_format": "mp3" if dlna else c["stream_format"]}

    def dlna_scan(self) -> dict:
        """Owner-requested, bounded, read-only search for renderers (the only place SSDP is used). At most one at a time and not
        more often than every few seconds; the result is kept so a selection can be made by id without a client-supplied URL."""
        if not self._scan_lock.acquire(blocking=False):
            return {"ok": False, "error": "busy", "renderers": list(self._scan_results)}
        try:
            wait = self.DLNA_SCAN_MIN_GAP_S - (time.monotonic() - self._scan_last)
            if self._scan_last and wait > 0:
                return {"ok": False, "error": "too_soon", "renderers": list(self._scan_results)}
            self._scan_last = time.monotonic()
            from .dlna import ssdp
            from .dlna.netpolicy import DlnaError
            try:
                found = (self.dlna_scanner or ssdp.scan)()
            except (DlnaError, OSError) as e:
                self.logs(f"renderer search failed: {type(e).__name__}")
                return {"ok": False, "error": "network", "renderers": []}
            self._scan_results = found
            self.logs(f"renderer search: {len(found)} found")
            return {"ok": True, "renderers": list(found)}
        finally:
            self._scan_lock.release()

    def select_renderer(self, renderer_id: str) -> bool:
        """Make a renderer of the last search the one target and DLNA the backend. False if it was not in the last search."""
        return self.save_renderer(renderer_id) and self.use_dlna()

    def save_renderer(self, renderer_id: str) -> bool:
        """Store a renderer of the last search as the DLNA target WITHOUT changing which system plays (WebUI "Wiedergabeziel": saving
        and activating are separate steps). False if it was not in the last search."""
        r = next((x for x in self._scan_results if x["id"] == renderer_id), None)
        if r is None:
            return False
        self.store.update({"dlna_renderer_id": r["id"], "dlna_renderer_label": r["name"], "dlna_location": r["location"]})
        return True

    def lyrion_ready(self) -> bool:
        """A Lyrion server and a player/group are saved (Lyrion can be activated)."""
        return bool(self.store.get("lms_host") and self.store.get("target_player"))

    def dlna_ready(self) -> bool:
        """A renderer is saved (UPnP/DLNA can be activated)."""
        return bool(self.store.get("dlna_renderer_id") and self.store.get("dlna_location"))

    def use_dlna(self) -> bool:
        """Activate the saved renderer (explicit owner action). False (nothing changes) if none is saved."""
        if not self.dlna_ready():
            return False
        self.store.update({"playback_backend": "dlna"})
        return True

    def use_lyrion(self) -> None:
        self.store.update({"playback_backend": "lyrion"})

    def check_server(self, host: str, port: int) -> dict:
        try:
            return {"reachable": True, "version": self.lms_factory(lms_url(host, port)).server_version()}
        except LmsUnreachable as e:
            return {"reachable": False, "error": str(e)[:200]}

    def list_targets(self, host: str | None = None, port: int | None = None) -> list[dict]:
        host = host or self.store.get("lms_host")
        port = port or self.store.get("lms_port")
        if not host:
            return []
        targets = self.lms_factory(lms_url(host, port)).targets()
        # the last list the Lyrion view loaded, so the "Playback target" page can describe the saved target without asking the server
        # (memory only, never stored; matched against the current server before use)
        self.targets_seen = {"at": time.time(), "host": host, "port": port, "targets": targets}
        return targets

    def diagnostic_test(self) -> str:
        if not self.configured():
            return "refused:not_configured"
        r = self.runtime.diagnostic_test()
        self.logs(f"diagnostic test: {r}")
        return r

    def apply_restored_secrets(self, keys) -> None:
        """A backup restore wrote these secrets to the store: use them now (docs/OTA.md section 7)."""
        if "stream_token" in keys:
            tok = self.store.secret("stream_token")
            self.logs.secrets.append(tok)
            self.runtime.rotate_token(tok)
        if "mqtt_password" in keys:
            self._restart_mqtt()
        if "admin_password_hash" in keys:
            self.auth.sessions.destroy_all()            # the restored password applies; everyone logs in again
            self.auth.app_tokens.revoke_all()

    def rotate_stream_token(self) -> None:
        new = secrets.token_urlsafe(24)
        self.logs.secrets.append(new)
        self.store.set_secret("stream_token", new)
        self.runtime.rotate_token(new)
        self.logs("stream token rotated (new sessions use the new URL)")

    def _capture_status(self):
        get = getattr(self.source, "capture_status", None)
        if not callable(get):
            return None
        try:
            return get()
        except Exception as e:                                 # diagnostics must never fail because of the audio plane
            return {"error": type(e).__name__}

    def bt_link(self) -> dict:
        """Why and by whom a link ended: bounded, no audio, no titles, no pairing numbers. Never fails the diagnostics."""
        try:
            ctl = getattr(self.runtime, "controller", None)
            out = btlink_export(getattr(self.source, "timeline", None))
            out["controller_clock_now"] = round(ctl.clock.now(), 3) if ctl is not None else None     # the base of controller_events
            return out
        except Exception as e:                                  # noqa: BLE001
            return {"error": type(e).__name__}

    def audio_levels(self) -> dict:
        """Where the level could be lost: the phone's AVRCP volume, the PipeWire node's volume, the bridge gain, the meter."""
        info = getattr(self.source, "audio_levels_info", None)
        try:
            src = info() if callable(info) else {}
        except Exception as e:
            src = {"error": type(e).__name__}
        return {"bridge_gain_db": self.store.get("bridge_gain_db"), "meter": self.runtime.level.stats(), **src}

    def diagnostics_bundle(self) -> dict:
        """Owner download: everything needed to debug, nothing secret. No stream token or password hash; every MAC address
        (phones, players) is replaced by its salted per-device pseudonym as in the logs; device labels and phone names are left
        out (review M10). Tests: test_service.py, test_review_service.py."""
        cfg = self.store.export_redacted()
        labels = cfg["settings"].get("device_labels") or {}
        cfg["settings"]["device_labels"] = f"{len(labels)} label(s), not included"
        policy = cfg["settings"].get("device_policy") or {}
        cfg["settings"]["device_policy"] = f"{sum(v == 'off' for v in policy.values())} device(s) switched off, not included"
        st = self.status()
        if st["bluetooth"].get("connected_device"):
            st["bluetooth"]["connected_device"] = {"address": st["bluetooth"]["connected_device"]["address"]}
        return privacy.scrub_data({
            "generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "version": __version__,
            "python": platform.python_version(), "platform": platform.platform(),
            "config": cfg, "status": st,
            "stream": dict(self.runtime.stream.stats), "lms_commands": [c[0] for c in getattr(self.runtime.lms, "commands_sent", [])][-50:],
            "controller_events": [(round(t, 2), n, str(d)) for t, n, d in list(self.runtime.controller.events)[-100:]],
            "logs": [(round(t, 2), m) for t, m in self.logs.recent(300)], "faults": self.logs.faults(),
            "network": self.network.diagnostics() if self.network is not None else None,     # passwords redacted (netconfig.redact)
            "audio_capture": self._capture_status(),          # transport state + capture worker (G1); MACs pseudonymised below
            "audio_levels": self.audio_levels(),
            "bt_link": self.bt_link(),            # kernel link-end events, journal excerpts and the bridge's own timeline (docs/BT_LINK_DIAGNOSTICS.md)
            "note": "stream token, password hash and other secrets are never included; MAC addresses are pseudonymised",
        })
