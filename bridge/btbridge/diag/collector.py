"""Collector for Bluetooth link events (separate, minimal service: docs/BT_LINK_DIAGNOSTICS.md).

Why a separate process: reading the management events needs CAP_NET_ADMIN and the journal needs the systemd-journal group. The web/bridge
process gets neither (its unit does not even allow AF_BLUETOOTH). This process has no network, writes one small file, and
  * reads the kernel's management events passively and sends nothing;
  * on a link that ended or failed (rate limited) runs three FIXED ``journalctl`` commands, keeps only lines around the event, and
    only lines that are about Bluetooth/audio, with sensitive words removed;
  * keeps everything in bounded rings (events, excerpts) and rewrites the file at most once per second, only after something happened.
Nothing is polled. No audio, no packets, no pairing numbers: events that carry them are dropped unread (mgmt.py).

State file (``/run/hifi-btevents/state.json``, RAM only, readable by group hifi-btlog): format hifi-btevents/1.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import select
import signal
import subprocess
import sys
import time
from collections import deque

from . import mgmt

FORMAT = "hifi-btevents/1"
MAX_EVENTS = 64
MAX_EXCERPTS = 4
MAX_LINES = 40                      # per source and excerpt
MAX_LINE = 180
WINDOW_BEFORE_S, WINDOW_AFTER_S = 45.0, 8.0
EXCERPT_DELAY_S = 1.5               # let the journal receive what the event caused
EXCERPT_MIN_GAP_S = 10.0
EXCERPT_MAX_PER_HOUR = 12
WRITE_MIN_GAP_S = 1.0
JOURNAL_TIMEOUT_S = 5.0
JOURNALCTL = "/usr/bin/journalctl"

# fixed commands, nothing from outside is ever put into them
SOURCES = (
    ("bluetoothd", [JOURNALCTL, "--no-pager", "-b", "-o", "short-monotonic", "-n", "120", "-u", "bluetooth.service"], None),
    ("kernel", [JOURNALCTL, "--no-pager", "-b", "-o", "short-monotonic", "-n", "400", "-k"],
     re.compile(r"(?i)bluetooth|\bhci\d|btusb|hci_uart|btbcm|brcm|firmware|a2dp|avdtp|avrcp")),
    ("audio", [JOURNALCTL, "--no-pager", "-b", "-o", "short-monotonic", "-n", "120", "-p", "warning",
               "-u", "pipewire.service", "-u", "wireplumber.service"], None),
)
SENSITIVE = re.compile(r"(?i)passkey|\bpin\b|link ?key|\bltk\b|\birk\b|\bcsrk\b|secret|password|token|confirm|numeric|\b\d{6}\b")
IPV4 = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
LINE = re.compile(r"^\[\s*(\d+\.\d+)\]\s+\S+\s+(.*)$")             # [ seconds] host rest (the host name is dropped)
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def clean(text: str) -> str | None:
    """One journal line made safe to keep: None if it may carry a secret; no control characters, no IPv4 address, bounded."""
    text = CONTROL.sub("", text).strip()
    if not text or SENSITIVE.search(text):
        return None
    return IPV4.sub("ip", text)[:MAX_LINE]


def run_journal(argv, timeout=JOURNAL_TIMEOUT_S) -> tuple[str, str]:
    """(stdout, error). ``error`` is "" or a short reason; never raises."""
    try:
        r = subprocess.run(argv, capture_output=True, text=True, errors="replace", timeout=timeout, stdin=subprocess.DEVNULL,
                           env={"LC_ALL": "C", "PATH": "/usr/bin"}, check=False)
    except FileNotFoundError:
        return "", "journalctl missing"
    except PermissionError:
        return "", "permission denied"
    except subprocess.TimeoutExpired:
        return "", "timeout"
    except OSError as e:
        return "", f"{type(e).__name__}"
    if r.returncode != 0:
        first = (r.stderr or "").strip().splitlines()[:1]
        return "", f"exit {r.returncode}" + (f": {clean(first[0]) or 'message withheld'}" if first else "")
    return r.stdout, ""


def excerpt(event_mono: float, journal=run_journal) -> dict:
    """The lines around ``event_mono`` (CLOCK_MONOTONIC, the clock of the journal's short-monotonic output) from the fixed sources."""
    out = {"around_mono": round(event_mono, 3), "window_s": [-WINDOW_BEFORE_S, WINDOW_AFTER_S], "sources": {}}
    for name, argv, keep in SOURCES:
        text, err = journal(argv)
        if err:
            out["sources"][name] = {"error": err, "lines": []}
            continue
        lines = []
        for raw in text.splitlines():
            m = LINE.match(raw)
            if not m:
                continue
            t = float(m.group(1))
            if not (event_mono - WINDOW_BEFORE_S <= t <= event_mono + WINDOW_AFTER_S):
                continue
            body = clean(m.group(2))
            if body is None or (keep is not None and not keep.search(body)):
                continue
            lines.append({"t": t, "line": body})
        out["sources"][name] = {"error": "", "lines": lines[-MAX_LINES:], "truncated": len(lines) > MAX_LINES}
    return out


class State:
    def __init__(self, mono=time.monotonic, wall=time.time):
        self.mono, self.wall = mono, wall
        self.started = (mono(), wall())
        self.events: deque = deque(maxlen=MAX_EVENTS)
        self.excerpts: deque = deque(maxlen=MAX_EXCERPTS)
        self.mgmt = "starting"
        self.ignored = 0                      # management packets of other kinds (never looked into)
        self.dropped_events = 0
        self.excerpts_skipped = 0
        self.seq = 0
        self._excerpt_times: deque = deque()
        self._last_excerpt = -1e9

    def add(self, rec: dict) -> dict:
        if len(self.events) == self.events.maxlen:
            self.dropped_events += 1
        self.seq += 1
        rec = dict(rec, seq=self.seq, mono=round(self.mono(), 3), wall=round(self.wall(), 3))
        self.events.append(rec)
        return rec

    def may_excerpt(self) -> bool:
        now = self.mono()
        while self._excerpt_times and now - self._excerpt_times[0] > 3600:
            self._excerpt_times.popleft()
        if now - self._last_excerpt < EXCERPT_MIN_GAP_S or len(self._excerpt_times) >= EXCERPT_MAX_PER_HOUR:
            self.excerpts_skipped += 1
            return False
        self._last_excerpt = now
        self._excerpt_times.append(now)
        return True

    def document(self) -> dict:
        return {"format": FORMAT, "started_mono": round(self.started[0], 3), "started_wall": round(self.started[1], 3),
                "written_mono": round(self.mono(), 3), "written_wall": round(self.wall(), 3), "mgmt": self.mgmt,
                "ignored_packets": self.ignored, "dropped_events": self.dropped_events, "excerpts_skipped": self.excerpts_skipped,
                "events": list(self.events), "excerpts": list(self.excerpts)}


def write_state(path: str, doc: dict) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, separators=(",", ":"))
    os.chmod(tmp, 0o640)
    os.replace(tmp, path)


class Collector:
    def __init__(self, run_dir: str, open_socket=mgmt.open_mgmt, journal=run_journal, mono=time.monotonic, wall=time.time):
        self.path = os.path.join(run_dir, "state.json")
        self.open_socket, self.journal, self.mono = open_socket, journal, mono
        self.state = State(mono, wall)
        self.sock = None
        self.dirty, self._written = True, -1e9
        self._pending: list[tuple[float, float]] = []       # (due, event_mono)
        self.stop = False

    def start(self) -> None:
        try:
            self.sock = self.open_socket()
            self.state.mgmt = "ok"
        except (OSError, AttributeError, ValueError, ImportError) as e:   # no permission, no Bluetooth in the kernel, no adapter support
            self.state.mgmt = f"unavailable: {type(e).__name__}" + (f" (errno {e.errno})" if getattr(e, "errno", None) else "")
        self.flush(force=True)

    def handle_packet(self, packet: bytes) -> None:
        rec = mgmt.parse_packet(packet)
        if rec is None:
            self.state.ignored += 1
            return
        rec = self.state.add(rec)
        self.dirty = True
        if rec["event"] in ("disconnected", "connect_failed", "auth_failed") and self.state.may_excerpt():
            self._pending.append((self.mono() + EXCERPT_DELAY_S, rec["mono"]))

    def due(self) -> None:
        now = self.mono()
        for item in [p for p in self._pending if p[0] <= now]:
            self._pending.remove(item)
            self.state.excerpts.append(excerpt(item[1], self.journal))
            self.dirty = True

    def flush(self, force: bool = False) -> None:
        if not (self.dirty or force) or (not force and self.mono() - self._written < WRITE_MIN_GAP_S):
            return
        try:
            write_state(self.path, self.state.document())
            self.dirty, self._written = False, self.mono()
        except OSError:
            self._written = self.mono()                      # try again later; never crash for a diagnostic file

    def step(self, timeout: float = 1.0) -> None:
        """One turn of the loop: wait for a packet (or the next due excerpt), handle it, write if needed."""
        wait = timeout
        if self._pending:
            wait = max(0.0, min(wait, min(p[0] for p in self._pending) - self.mono()))
        if self.sock is not None:
            ready, _, _ = select.select([self.sock], [], [], wait)
            if ready:
                try:
                    self.handle_packet(self.sock.recv(mgmt.MAX_PACKET))
                except OSError as e:
                    self.state.mgmt = f"error: {type(e).__name__}"
                    self.sock, self.dirty = None, True
        else:
            time.sleep(wait)
        self.due()
        self.flush()

    def run(self) -> int:
        self.start()
        while not self.stop:
            self.step()
        return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Hi-Fi Bridge Bluetooth link event collector")
    ap.add_argument("--run-dir", required=True)
    a = ap.parse_args(argv)
    c = Collector(a.run_dir)
    signal.signal(signal.SIGTERM, lambda *_: setattr(c, "stop", True))
    signal.signal(signal.SIGINT, lambda *_: setattr(c, "stop", True))
    return c.run()


if __name__ == "__main__":
    sys.exit(main())
