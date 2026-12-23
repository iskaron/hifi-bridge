"""Revocable, scoped access tokens for the owner's companion app (DECISIONS #160).

* A token is ``hbt1.<id>.<secret>``; only SHA-256 of the 256-bit secret is stored (``api_tokens.json``, mode 0600).
* A token is shown once, when it is created with the owner password over HTTPS. It never expires by itself; the owner revokes it
  in the WebUI, the app revokes its own, and a password change, password reset or factory reset removes all of them.
* Every token is bound to the owner password that was current when it was made (a fingerprint of the salted password hash). A
  change or reset by software that does not know this file (an older firmware in the other slot) therefore ends it too. Tokens
  without the binding (made by 0.3.9-dev / 0.3.10-dev) are not adopted: the app signs in once more.
* The file is deliberately not part of backups or update snapshots: restoring one must not revive a revoked token.
* An unreadable or damaged file means "no tokens" (the app signs in again); it never grants access.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import threading
import time

from ..config.store import _atomic_write

FILE_NAME = "api_tokens.json"
SCOPES = ("status", "control", "manage")          # read; playback permission; pairing and paired phones
ADMIN = "admin"                                   # full bridge management of the owner app: its own token, never part of SCOPES
MAX_TOKENS = 30
MAX_ADMIN = 3                                     # admin tokens per bridge (phones of the owner), counted within MAX_TOKENS
MAX_LABEL = 40
_LAST_USED_STEP_S = 3600                          # last use is written at most hourly (SD card wear)


class TokenLimit(Exception):
    pass


def _digest(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8", "replace")).hexdigest()


def clean_label(label: str) -> str:
    return "".join(c for c in str(label) if c.isprintable()).strip()[:MAX_LABEL] or "App"


class AppTokens:
    def __init__(self, data_dir: str, clock=time.time, log=lambda m: None, password_hash=None):
        """``password_hash``: returns the stored owner password hash; without it (recovery tools) nothing is checked or bound."""
        self.path, self.clock, self.log = os.path.join(data_dir, FILE_NAME), clock, log
        self._password_hash = password_hash
        self._lock = threading.Lock()
        self._tokens, self._stamp = {}, None
        self._refresh()

    def _file_stamp(self):
        try:
            s = os.stat(self.path)
        except OSError:
            return None
        return s.st_ino, s.st_mtime_ns, s.st_size

    def _refresh(self) -> None:
        """Re-read after another process changed the file (the console recovery tool removes all tokens): never write
        a revoked token back."""
        stamp = self._file_stamp()
        if stamp is None:
            self._tokens = {}
        elif stamp != self._stamp:
            self._tokens = self._load()
        self._stamp = stamp

    def _load(self) -> dict:
        try:
            with open(self.path, encoding="utf-8") as fh:
                data = json.load(fh)
            return {i: t for i, t in data["tokens"].items()
                    if isinstance(t["hash"], str) and isinstance(t["scopes"], list) and isinstance(t["label"], str)}
        except FileNotFoundError:
            return {}
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            self.log(f"app access tokens unreadable ({type(e).__name__}); apps have to sign in again")
            return {}

    def _binding(self) -> str | None:
        """"" without a password source; None while there is no password (then no token is valid)."""
        if self._password_hash is None:
            return ""
        value = self._password_hash()
        return _digest(value)[:32] if value else None

    def _prune(self) -> None:
        """Drop tokens of another (or no) password, so they neither work, show up nor count against the limit."""
        if self._password_hash is None:
            return
        current = self._binding()
        stale = [i for i, t in self._tokens.items() if current is None or t.get("pw") != current]
        if not stale:
            return
        for ident in stale:
            del self._tokens[ident]
        try:
            self._save()
        except OSError as e:
            self.log(f"app access tokens not saved ({type(e).__name__})")

    def _save(self) -> None:
        _atomic_write(self.path, {"tokens": self._tokens}, 0o600)
        self._stamp = self._file_stamp()

    def create(self, label: str, scopes) -> tuple[str, dict]:
        wanted = [s for s in SCOPES if s in scopes]
        if not wanted or any(s not in SCOPES for s in scopes):
            raise ValueError("scopes")
        with self._lock:
            self._refresh()
            self._prune()
            if len(self._tokens) >= MAX_TOKENS:
                raise TokenLimit()
            ident, secret = secrets.token_hex(6), secrets.token_urlsafe(32)
            self._tokens[ident] = {"label": clean_label(label), "scopes": wanted, "hash": _digest(secret),
                                   "created": int(self.clock()), "last_used": 0, "pw": self._binding() or ""}
            self._save()
            return f"hbt1.{ident}.{secret}", self._public(ident)

    def _own_admin(self, token: str | None) -> str | None:
        """The id of the admin token that ``token`` really is (id and secret match, scope ``admin``), else None. Caller holds the lock."""
        parts = (token or "").split(".")
        if len(parts) != 3 or parts[0] != "hbt1":
            return None
        t = self._tokens.get(parts[1])
        if t is None or ADMIN not in t["scopes"] or not hmac.compare_digest(t["hash"], _digest(parts[2])):
            return None
        return parts[1]

    def create_admin(self, label: str, replaces: str | None = None) -> tuple[str, dict]:
        """The one way to get the management right: a token that holds ``admin`` and nothing else. It is only called after the owner
        password was checked (api_manage.token_admin); ``create`` refuses the scope and no existing token is ever changed.

        ``replaces``: the full admin token the phone holds now. Only if it proves to be a valid admin token of this bridge it is
        swapped for the new one in one write, also when the limit is reached; the count never rises. Anything else (unknown, revoked,
        wrong secret, not an admin token) is ignored: it never frees or touches any other token."""
        with self._lock:
            self._refresh()
            self._prune()
            old_id = self._own_admin(replaces)
            old = self._tokens.pop(old_id) if old_id else None
            ident = None
            try:
                if len(self._tokens) >= MAX_TOKENS or sum(ADMIN in t["scopes"] for t in self._tokens.values()) >= MAX_ADMIN:
                    raise TokenLimit()
                ident, secret = secrets.token_hex(6), secrets.token_urlsafe(32)
                self._tokens[ident] = {"label": clean_label(label), "scopes": [ADMIN], "hash": _digest(secret),
                                       "created": int(self.clock()), "last_used": 0, "pw": self._binding() or ""}
                self._save()
            except BaseException:
                self._tokens.pop(ident, None)
                if old is not None:
                    self._tokens[old_id] = old
                raise
            record = self._public(ident)
            record["replaced"] = old is not None
            return f"hbt1.{ident}.{secret}", record

    def _public(self, ident: str) -> dict:
        t = self._tokens[ident]
        return {"id": ident, "label": t["label"], "scopes": list(t["scopes"]), "created": t.get("created", 0),
                "last_used": t.get("last_used", 0)}

    def check(self, token: str | None) -> dict | None:
        """The token's public record, or None."""
        parts = (token or "").split(".")
        if len(parts) != 3 or parts[0] != "hbt1":
            return None
        with self._lock:
            self._refresh()
            self._prune()
            t = self._tokens.get(parts[1])
            if t is None or not hmac.compare_digest(t["hash"], _digest(parts[2])):
                return None
            now = int(self.clock())
            if abs(now - t.get("last_used", 0)) >= _LAST_USED_STEP_S:
                t["last_used"] = now
                try:
                    self._save()
                except OSError as e:
                    self.log(f"app access tokens not saved ({type(e).__name__})")
            return self._public(parts[1])

    def list(self) -> list[dict]:
        with self._lock:
            self._refresh()
            self._prune()
            return sorted((self._public(i) for i in self._tokens), key=lambda t: (t["created"], t["id"]))

    def revoke(self, ident: str) -> bool:
        with self._lock:
            self._refresh()
            if self._tokens.pop(ident, None) is None:
                return False
            self._save()
            return True

    def revoke_all(self) -> None:
        with self._lock:
            self._tokens.clear()
            self._save()
