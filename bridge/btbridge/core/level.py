"""The bridge's own level stage between the phone's PCM and the encoder: an optional manual gain and an optional meter.

Gain (dB, default 0): applied to s16le stereo before any encoding. It never touches the Lyrion volume.
  * 0 dB is bit-exact: the very bytes that came in go out.
  * A boost rises slowly (RISE_DB_PER_S), never in one jump, and it backs off per 20 ms block so that it adds no clipping of its own:
    peaks stay at or below CEILING. It never goes below 0 dB for that, so a source that is already at full scale passes unchanged.
    Backing off is audible as "no louder" on loud material; that is the honest limit of boosting.
Meter (off by default): aggregate numbers only (peak, RMS, clipped samples of the INCOMING audio, peak after the gain). No audio
is kept, so nothing can be reconstructed from it."""
from __future__ import annotations

import array
import math
import sys
import threading
from operator import mul

FULL = 32768.0
CEILING = int(32767 * 10 ** (-1.0 / 20))     # -1 dBFS
RISE_DB_PER_S = 6.0
ACTIVE = 33                                  # blocks quieter than about -60 dBFS do not count towards the RMS
WINDOW_FRAMES = 44100 * 10
GAIN_MIN_DB, GAIN_MAX_DB = -12, 12


def dbfs(value: float) -> float | None:
    return round(20 * math.log10(value / FULL), 1) if value > 0 else None


class _Window:
    def __init__(self):
        self.frames = self.peak_in = self.peak_out = self.clipped = self.square_n = self.limited = 0
        self.square = 0

    def report(self) -> dict:
        return {"seconds": round(self.frames / 44100, 1), "peak_dbfs": dbfs(self.peak_in),
                "rms_dbfs": dbfs(math.sqrt(self.square / self.square_n)) if self.square_n else None,
                "clipped_samples": self.clipped, "output_peak_dbfs": dbfs(self.peak_out), "limited_blocks": self.limited}


class LevelStage:
    def __init__(self, gain_db: float = 0, meter: bool = False):
        self._lock = threading.Lock()
        self.current = 1.0
        self.meter = False
        self.reset()
        self.set(gain_db, meter)

    def set(self, gain_db: float | None = None, meter: bool | None = None) -> None:
        with self._lock:
            if gain_db is not None:
                self.gain_db = max(GAIN_MIN_DB, min(GAIN_MAX_DB, gain_db))
                self.target = 10 ** (self.gain_db / 20)
            if meter is not None and meter != self.meter:
                self.meter = meter
                self._clear()

    def _clear(self) -> None:
        self._window, self._last, self._session = _Window(), None, _Window()

    def reset(self) -> None:
        """A new phone: the numbers start again (the gain stays where it is)."""
        with self._lock:
            self._clear()

    def stats(self) -> dict | None:
        with self._lock:
            if not self.meter:
                return None
            return {"session": self._session.report(), "last_10_s": self._last, "applied_gain_db": round(20 * math.log10(self.current), 1)}

    def process(self, pcm: bytes) -> bytes:
        with self._lock:
            unity = self.current == 1.0 and self.target == 1.0
            if unity and not self.meter:
                return pcm
            samples = array.array("h")
            samples.frombytes(pcm[:len(pcm) // 4 * 4])
            if not samples:
                return pcm
            if sys.byteorder == "big":
                samples.byteswap()
            peak = max(max(samples), -min(samples))
            out, limited = (samples, False) if unity else self._gain(samples, peak)
            if self.meter:
                self._measure(samples, peak, out, limited)
            if unity:
                return pcm
            if sys.byteorder == "big":
                out.byteswap()
            return out.tobytes()

    def _gain(self, samples: array.array, peak: int) -> tuple[array.array, bool]:
        frames = len(samples) // 2
        start, new, limited = self.current, self.target, False
        if new > start:
            new = min(new, start * 10 ** (RISE_DB_PER_S * frames / 44100 / 20))
        if peak and (new > 1.0 or start > 1.0):
            limit = max(1.0, CEILING / peak)
            if new > limit:
                new, limited = limit, True
            start = min(start, limit)
        self.current = new
        if start == new:
            return array.array("h", map(int, map(new.__mul__, samples))), limited
        step = (new - start) / frames
        return array.array("h", [int(v * (start + step * (i >> 1))) for i, v in enumerate(samples)]), limited

    def _measure(self, samples, peak: int, out, limited: bool) -> None:
        clipped = samples.count(32767) + samples.count(-32768)
        square = sum(map(mul, samples, samples)) if peak >= ACTIVE else 0
        out_peak = peak if out is samples else max(max(out), -min(out))
        for w in (self._window, self._session):
            w.frames += len(samples) // 2
            w.peak_in, w.peak_out = max(w.peak_in, peak), max(w.peak_out, out_peak)
            w.clipped += clipped
            w.limited += limited
            if peak >= ACTIVE:
                w.square += square
                w.square_n += len(samples)
        if self._window.frames >= WINDOW_FRAMES:
            self._last, self._window = self._window.report(), _Window()
