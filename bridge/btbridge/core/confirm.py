"""One pending Numeric Comparison request, decided by the owner (strict pairing mode, DECISIONS).

The six-digit number is negotiated by the two controllers for this one pairing. It exists only here, in memory, while the request
is pending: it is never logged, never stored and not part of status or diagnostics (``repr`` leaves it out)."""
from __future__ import annotations

import secrets
import threading

from .clock import SystemClock

CONFIRM_TIMEOUT_S = 25.0      # phones and controllers give up on a pairing after about 30 s


class Pending:
    def __init__(self, device: str, name: str, passkey: int, deadline: float):
        self.id, self.device, self.name, self.deadline = secrets.token_hex(8), device, name, deadline
        self.code = f"{passkey:06d}"                     # leading zeros are part of the number the phone shows
        self.decided = threading.Event()
        self.allowed, self.why = False, ""

    def __repr__(self) -> str:                           # never the code
        return f"<Pending {self.id} allowed={self.allowed} why={self.why!r}>"


class Approvals:
    def __init__(self, timeout_s: float = CONFIRM_TIMEOUT_S, clock=None):
        self.timeout_s, self.clock = timeout_s, clock or SystemClock()
        self._lock = threading.Lock()
        self._pending: Pending | None = None

    def open(self, device: str, name: str, passkey: int) -> Pending | None:
        """None while another request is pending: the owner compares exactly one number at a time."""
        with self._lock:
            if self._pending is not None:
                return None
            self._pending = Pending(device, name, passkey, self.clock.now() + self.timeout_s)
            return self._pending

    def pending(self) -> Pending | None:
        return self._pending

    def decide(self, request_id: str, allow: bool) -> bool:
        """Owner's answer for exactly the request that was shown; False when it is gone or expired."""
        with self._lock:
            p = self._pending
            if p is None or not request_id or not secrets.compare_digest(p.id.encode(), request_id.encode()) \
                    or self.clock.now() >= p.deadline:
                return False
            self._finish(p, allow, "allowed" if allow else "denied")
            return True

    def cancel(self, why: str) -> None:
        with self._lock:
            if self._pending is not None:
                self._finish(self._pending, False, why)

    def wait(self, p: Pending) -> tuple[bool, str]:
        """Block until decided, cancelled or expired (expired = refused)."""
        p.decided.wait(max(0.0, p.deadline - self.clock.now()))
        with self._lock:
            if not p.decided.is_set():
                self._finish(p, False, "timeout")
        return p.allowed, p.why

    def _finish(self, p: Pending, allow: bool, why: str) -> None:
        if p.decided.is_set():
            return
        p.allowed, p.why = allow, why
        p.code = ""
        if self._pending is p:
            self._pending = None
        p.decided.set()
