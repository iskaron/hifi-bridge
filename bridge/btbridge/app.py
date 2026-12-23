"""Wiring: source adapter -> fusion/feeder/ring -> stream server; controller -> playback backend (Lyrion in production)."""
from __future__ import annotations

import math
import secrets
import struct
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass

from .core.bounded import BoundedList
from .core.clock import SystemClock
from .core.controller import Config, Controller, StreamAddressUnavailable
from .core.fusion import MediaFusion
from .core.pairing import PairingWindow
from .core.ring import PcmRing
from .lms.client import LmsClient
from .stream.feeder import LiveFeeder, RATE
from .core.level import LevelStage
from .stream.icy import clean_title
from .stream.server import StreamServer, redact
from .stream.trace import StreamTrace, enabled_from_env


DIAG_TAIL_S = 2.2        # > measured player lead (~1.56 s) so a diagnostic tone is not cut short


def member_fetcher(controller) -> Callable[[], list]:
    """Poll function for the trace's group-member rows. The CURRENT backend and target are resolved at every call: the server can be
    swapped at runtime (``set_lms``), and a method bound once at start would keep asking the old, released backend. A backend without
    the optional ``group_status`` (or no target) yields no rows."""
    def fetch() -> list:
        members = getattr(controller.backend, "group_status", None)
        target = controller.cfg.target_player
        return members(target) if members and target else []
    return fetch


@dataclass
class RuntimeConfig:
    lms_url: str = "http://lms:9000"
    advertise_host: str = "bridge"        # hostname/IP the LMS server + players use to reach us
    stream_port: int = 8090
    stream_format: str = "wav"            # wav | flac | mp3 (mp3 = experimental live MPEG-1 Layer III 320 kbit/s CBR from the lame CLI)
    ring_seconds: float = 6.0
    lead_in_ms: int = 1000
    icy_metadata: bool = False            # ICY titles on WAV (default off, DECISIONS #18)
    icy_mp3: bool = False                 # ICY titles on MP3 (separate switch; default off)
    pairing_s: float = 300.0
    gain_db: int = 0                      # the bridge's own gain before encoding; 0 = bit-exact
    level_meter: bool = False             # aggregate peak/RMS of the phone's audio (no audio kept)
    stream_trace: bool | None = None      # opt-in audio-path trace; None = from the environment (HIFI_STREAM_TRACE=1), default off


def display_title(title: str, artist: str, album: str = "") -> str:
    """The one-line "now playing" text for ICY and the WebUI: ``Artist - Title``; just the title or just the artist when only one is
    known; empty when the phone reports nothing (a deliberate fallback: Lyrion then shows its generic station name, never a stale
    track). The album has no field in ICY and is not appended (it would only lengthen the display line)."""
    t, a = clean_title(title or ""), clean_title(artist or "")
    return f"{a} - {t}" if (a and t) else (t or a)


class BridgeRuntime:
    def __init__(self, rcfg: RuntimeConfig, ccfg: Config, source=None, clock=None, lms=None, log=print, token: str | None = None):
        self.rcfg, self.ccfg = rcfg, ccfg
        self.clock = clock or SystemClock()
        self.logf = log
        self.ring = PcmRing(int(rcfg.ring_seconds * RATE))
        self.feeder = LiveFeeder(self.ring)
        self.level = LevelStage(rcfg.gain_db, rcfg.level_meter)
        self.token = token or secrets.token_urlsafe(24)
        self._old_tokens: list[str] = []        # still redacted from logs after a rotation
        self.stream = StreamServer(self.ring, self.feeder, self.token, rcfg.stream_format, rcfg.lead_in_ms,
                                   rcfg.icy_metadata, log=lambda m: self.log(m), icy_mp3=rcfg.icy_mp3)
        self.lms = lms or LmsClient(rcfg.lms_url)
        self.fusion = MediaFusion(self.clock)
        self.pairing = PairingWindow(rcfg.pairing_s, self.clock, on_change=self._pairable_changed)
        self.port = 0
        self.controller = Controller(ccfg, self.lms, self.stream, self.clock, self._url_for, log=self._clog)
        self.source = source
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []
        self.heartbeat = time.monotonic()
        self.advertise = None                            # optional callable -> host for stream URLs, evaluated per session
        self.loop_ident: int | None = None               # control-loop thread (health: busy in a bounded LMS call != hung)
        self.on_controller_event = None                  # optional hook (service: crash-recovery journal)
        self.timeline: list[tuple] = BoundedList(2000)   # (wall, event, detail) probes; no tokens
        trace_on = rcfg.stream_trace if rcfg.stream_trace is not None else enabled_from_env()
        self.trace: StreamTrace | None = None
        if trace_on:                                     # docs/STREAM_TRACE.md; off by default: no hook runs at all
            self.trace = StreamTrace(self.log)
            self.trace.feeder, self.trace.ring = self.feeder, self.ring
            self.trace.lms_observation = lambda: self.controller.last_observation
            self.trace.lms_poll = lambda: self.controller.last_poll
            self.stream.trace = self.trace

    # -- logging (always redacted) -------------------------------------------
    def log(self, msg: str) -> None:
        m = redact(str(msg))
        for t in (self.token, *self._old_tokens):
            m = m.replace(t, "***")
        self.logf(m)

    # -- in-place reconfiguration (owner settings; never rebuilds the runtime, so a connected phone stays connected) --
    def set_lms(self, lms, target_player: str | None = None) -> None:
        """Switch to another LMS server (optionally with a new target): release OUR stream on the old server (URL-addressed, as
        always), then continue on the new one."""
        self.lms = lms
        self.controller.change_server(lms, target_player)

    def reconfigure_stream(self, fmt: str | None = None, icy: bool | None = None, icy_mp3: bool | None = None) -> None:
        """Format/ICY apply to new sessions; a running session of ours is restarted with the new format."""
        def apply() -> bool:
            changed = ((fmt is not None and fmt != self.stream.fmt) or (icy is not None and icy != self.stream.icy)
                       or (icy_mp3 is not None and icy_mp3 != self.stream.icy_mp3))
            if changed:
                if fmt is not None:
                    self.stream.fmt = self.rcfg.stream_format = fmt
                if icy is not None:
                    self.stream.icy = self.rcfg.icy_metadata = icy
                if icy_mp3 is not None:
                    self.stream.icy_mp3 = self.rcfg.icy_mp3 = icy_mp3
            return changed
        self.controller.restart_session("stream_reconfigure", apply)

    def rotate_token(self, new_token: str) -> None:
        """New stream URLs use the new token; the running session continues (docs/OPEN_QUESTIONS.md #11)."""
        self._old_tokens.append(self.token)
        self.token = new_token
        self.stream.rotate_token(new_token)

    def _clog(self, name, detail=""):
        self.timeline.append((time.time(), name, str(detail)))
        self.log(f"[ctl] {name} {detail}")
        if self.on_controller_event:
            try:
                self.on_controller_event(name, str(detail))
            except Exception as e:                      # journaling must never break the control path
                self.logf(f"controller event hook error: {type(e).__name__}: {e}")

    def _url_for(self, sid: str) -> str:
        host = self.advertise() if self.advertise is not None else self.rcfg.advertise_host
        if not host:
            raise StreamAddressUnavailable()
        if ":" in host and not host.startswith("["):
            host = f"[{host}]"
        return self.stream.url(host, self.port, sid)

    def _pairable_changed(self, on: bool) -> None:
        if self.source:
            self.source.set_pairable(on)

    # -- source callbacks -----------------------------------------------------
    def _on_connect(self, dev: str) -> bool:
        ok = self.controller.on_connected(dev)
        if ok:
            self.fusion.reset()
            self.level.reset()
        return ok

    def _on_disconnect(self, dev: str) -> None:
        self.controller.on_disconnected(dev)
        self.fusion.reset()

    def _refresh_media(self) -> None:
        self.controller.on_media(self.fusion.playing())

    def _on_transport(self, state: str) -> None:
        self.fusion.on_transport(state)
        self._refresh_media()

    def _on_avrcp(self, status) -> None:
        self.fusion.on_avrcp(status)
        self._refresh_media()

    def _on_pcm(self, pcm: bytes) -> None:
        first = self.fusion.last_pcm is None
        self.fusion.on_pcm()
        if self.trace:
            self.trace.ingress(pcm)                  # the trace sees what the phone delivered, before any gain
        self.feeder.push(self.level.process(pcm))
        if first:
            self._refresh_media()

    def _on_metadata(self, title: str, artist: str, album: str) -> None:
        self.controller.on_metadata(display_title(title, artist, album))

    # -- lifecycle ------------------------------------------------------------
    def start(self) -> None:
        self.port = self.stream.start(port=self.rcfg.stream_port)
        self._threads = [threading.Thread(target=self.feeder.run, args=(self._stop,), daemon=True, name="feeder"),
                         threading.Thread(target=self._loop, daemon=True, name="controller")]
        for t in self._threads:
            t.start()
        if self.trace:
            self.log("[trace] audio-path trace ON (HIFI_STREAM_TRACE): one summary line per second, see docs/STREAM_TRACE.md")
            self.trace.start(self._stop)
            c = self.controller
            # group member diagnostics are an optional backend feature (Lyrion has it); without it the trace simply has no member rows
            self.trace.start_member_poll(self._stop, member_fetcher(c))
        if self.source:
            class CB:
                on_connect = staticmethod(self._on_connect)
                on_disconnect = staticmethod(self._on_disconnect)
                on_transport = staticmethod(self._on_transport)
                on_avrcp = staticmethod(self._on_avrcp)
                on_volume = staticmethod(self.controller.on_volume)
                on_metadata = staticmethod(self._on_metadata)
                on_pcm = staticmethod(self._on_pcm)
            self.callbacks = CB
            self.source.attach(CB)
            self.source.start()

    def _loop(self) -> None:
        self.loop_ident = threading.get_ident()
        while not self._stop.wait(0.1):
            self.heartbeat = time.monotonic()           # supervision: a hung control loop (e.g. a deadlock) stops this
            try:
                self.pairing.tick()
                self._refresh_media()           # fusion has time-based rules (PCM timeout)
                self.controller.tick()
            except Exception as e:              # never let the control loop die
                self.log(f"[ctl] tick error: {type(e).__name__}: {e}")

    def stop(self, stop_source: bool = True) -> None:
        self._stop.set()
        if self.source and stop_source:
            self.source.stop()
        self.controller.release("shutdown")
        self.stream.stop()

    def diagnostic_test(self, duration_s: float = 3.0) -> str:
        """Owner diagnostic: 440 Hz test tone through the real stream path. Refused if the target is busy."""
        ok, reason, sid = self.controller.begin_diagnostic()
        if not ok:
            return "refused:" + reason
        threading.Thread(target=self._tone, args=(sid, duration_s), daemon=True, name="diag-tone").start()
        return "started"

    def _tone(self, sid: str, duration_s: float) -> None:
        n = RATE // 50                                   # 20 ms chunks, real-time paced
        t_next, i = time.monotonic(), 0
        while time.monotonic() - t_next < duration_s and not self._stop.is_set():
            buf = bytearray()
            for k in range(n):
                v = int(8000 * math.sin(2 * math.pi * 440 * (i + k) / RATE))
                buf += struct.pack("<hh", v, v)
            i += n
            self.feeder.push(bytes(buf))
            time.sleep(0.02)
        # the player still holds ~1.5 s of lead (LMS start threshold, see docs/FINDINGS.md): keep the
        # session (silence-filled) until the tone has actually been played, then release only our session
        self._stop.wait(DIAG_TAIL_S)
        self.controller.end_diagnostic(sid)

    def status(self) -> dict:
        s = self.controller.status()
        s.update(pairing_open=self.pairing.is_open(), feeder={
            "silence_frames": self.feeder.silence_frames, "dropped_frames": self.feeder.dropped_frames,
            "pushed_frames": self.feeder.pushed_frames}, stream=dict(self.stream.stats))
        return s
