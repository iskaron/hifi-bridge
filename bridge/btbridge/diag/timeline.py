"""The bridge's own bounded timeline of what BlueZ told it (and what the bridge did to a link), the collector's file, and the
correlation that goes into the owner's diagnostics export.

The timeline holds no audio, no titles, no pairing numbers: only event kinds, states, booleans and small numbers. Every entry has
BOTH clocks: ``mono`` (CLOCK_MONOTONIC, the clock of the collector and of the journal's short-monotonic output) and ``wall``.
Addresses are raw in memory and replaced by the per-device pseudonym when the diagnostics bundle is made (service.diagnostics_bundle).
"""
from __future__ import annotations

import json
import os
import threading
import time
from collections import deque

from . import mgmt

COLLECTOR_STATE = "/run/hifi-btevents/state.json"
MAX_COLLECTOR_BYTES = 262144
SIZE = 300
VOLUME_MIN_GAP_S = 1.0           # an absolute-volume slider must not flood the ring
MATCH_S = 3.0                    # the bridge's own entry for the same link end is expected this close to the kernel's event
ACTION_S = 5.0                   # a disconnect the bridge asked for counts if it came this shortly before the link ended


class BtTimeline:
    def __init__(self, size: int = SIZE, mono=time.monotonic, wall=time.time):
        self._mono, self._wall = mono, wall
        self._ring: deque = deque(maxlen=size)
        self._lock = threading.Lock()
        self._last_volume: dict = {}
        self.dropped = 0
        self.seq = 0

    def note(self, kind: str, device: str | None = None, **fields) -> None:
        """Never raises: a diagnostic must not be able to hurt the link handling."""
        try:
            now = self._mono()
            with self._lock:
                if kind == "transport" and set(fields) == {"volume"}:
                    if now - self._last_volume.get(device, -1e9) < VOLUME_MIN_GAP_S:
                        return
                    self._last_volume[device] = now
                if len(self._ring) == self._ring.maxlen:
                    self.dropped += 1
                self.seq += 1
                self._ring.append({"seq": self.seq, "mono": round(now, 3), "wall": round(self._wall(), 3), "kind": kind,
                                   "device": device, **fields})
        except Exception:                                            # noqa: BLE001
            pass

    def entries(self) -> list[dict]:
        with self._lock:
            return list(self._ring)


def read_collector(path: str | None = None) -> dict:
    """The collector's file as a dict, or {"available": False, "reason": ...}. Bounded, validated, never raises."""
    try:
        with open(path or COLLECTOR_STATE, "rb") as fh:
            raw = fh.read(MAX_COLLECTOR_BYTES + 1)
    except FileNotFoundError:
        return {"available": False, "reason": "collector not running (no state file)"}
    except PermissionError:
        return {"available": False, "reason": "state file not readable by the bridge"}
    except OSError as e:
        return {"available": False, "reason": f"state file: {type(e).__name__}"}
    if len(raw) > MAX_COLLECTOR_BYTES:
        return {"available": False, "reason": "state file too large"}
    try:
        doc = json.loads(raw)
    except ValueError:
        return {"available": False, "reason": "state file not valid"}
    if not isinstance(doc, dict) or doc.get("format") != "hifi-btevents/1" or not isinstance(doc.get("events"), list):
        return {"available": False, "reason": "state file has an unknown format"}
    doc["events"] = [e for e in doc["events"] if isinstance(e, dict) and isinstance(e.get("mono"), (int, float))][-64:]
    doc["excerpts"] = [e for e in doc.get("excerpts", []) if isinstance(e, dict)][-4:]
    return dict(doc, available=True)


def _near(entries, address, mono, before, after, pred):
    best = None
    for e in entries:
        if not pred(e) or (e.get("device") not in (None, address)):
            continue
        d = e["mono"] - mono
        if -before <= d <= after and (best is None or abs(d) < abs(best["mono"] - mono)):
            best = e
    return best


def verdict(rec: dict, bridge: list[dict]) -> dict:
    """For one kernel event: what ended the link, as far as the evidence reaches. The three parts stay apart:
    ``reason`` (the kernel's classification), ``initiator`` (who, from the reason plus the bridge's own record) and ``evidence``."""
    addr, mono, name = rec["address"], rec["mono"], rec.get("reason_name")
    seen = _near(bridge, addr, mono, MATCH_S, MATCH_S, lambda e: e["kind"] == "device" and e.get("Connected") is False)
    acted = _near(bridge, addr, mono, ACTION_S, 0.5, lambda e: e["kind"] == "bridge_disconnect")
    evidence = []
    if seen:
        evidence.append(f"bridge saw Connected=false {seen['mono'] - mono:+.2f} s from the kernel event")
    if acted:
        evidence.append(f"bridge asked for a disconnect {acted['mono'] - mono:+.2f} s ({acted.get('why', '?')})")
    if rec["event"] != "disconnected":
        initiator = "not a link end"
    elif name == "timeout":
        initiator = "nobody: the link was lost (supervision timeout)"
    elif name == "remote_host":
        initiator = "the remote device"
    elif name == "local_host":
        initiator = "the bridge (asked for it)" if acted else "this host's stack (BlueZ, kernel or PipeWire), NOT requested by the bridge"
    elif name == "auth_failure":
        initiator = "authentication failure (either side)"
    elif name == "local_suspend":
        initiator = "this host (suspend)"
    else:
        initiator = "unknown"
    if rec["event"] == "disconnected" and not evidence:
        evidence.append("no matching bridge entry (timeline may have been restarted or the entry is missing)")
    return {"initiator": initiator, "meaning": mgmt.REASON_MEANING.get(name or "", ""), "evidence": evidence}


def export(timeline: BtTimeline | None, path: str | None = None, mono=time.monotonic, wall=time.time) -> dict:
    """Everything for the diagnostics bundle (raw addresses; the bundle's scrub pseudonymises them)."""
    bridge = timeline.entries() if timeline is not None else []
    coll = read_collector(path)
    links = []
    if coll.get("available"):
        for rec in coll["events"]:
            if rec.get("event") in ("disconnected", "connect_failed", "auth_failed"):
                links.append(dict(rec, **verdict(rec, bridge)))
    return {"clock": {"mono_now": round(mono(), 3), "wall_now": round(wall(), 3)},
            "note": "mono = CLOCK_MONOTONIC seconds (same clock in the collector, the bridge and the journal's short-monotonic time); "
                    "wall = Unix time. 'reason' is the kernel's classification, not the raw HCI code (see docs/BT_LINK_DIAGNOSTICS.md)",
            "collector": {k: v for k, v in coll.items() if k not in ("events", "excerpts")},
            "link_ends": links, "kernel_events": coll.get("events", []), "journal_excerpts": coll.get("excerpts", []),
            "bridge_timeline": bridge, "bridge_timeline_dropped": timeline.dropped if timeline is not None else 0}
