"""The boundary between the bridge core and the system that plays its stream (docs/PLAYBACK_BACKEND.md).

Exactly one backend is active per bridge and it addresses exactly one *target*: an opaque string the backend understands. A target
may stand for a backend-managed group; the core never looks inside it and never creates, syncs or fans out anything itself.

The core (``Controller``) depends only on the names in this module. Lyrion is the one production implementation
(``btbridge.lms.client.LmsClient``); everything specific to its JSON-RPC protocol stays there.

The contract is deliberately the same small, ownership-safe verb set that Lyrion always had:

* ``observe``  - read-only snapshot of the target
* ``play``     - explicit takeover with the bridge's own stream URL
* ``release``  - remove exactly *that* URL; a harmless no-op if anything else is current. There is no generic stop/pause/clear.
* ``power_on`` / ``volume_delta`` - optional, announced through ``Capabilities``

Every call may raise ``BackendUnreachable`` (the server or the target cannot be asked); nothing else is expected to escape.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable


class BackendUnreachable(Exception):
    """The playback system could not be asked (network, timeout, not configured). The core treats it as an outage."""


@dataclass
class Observation:
    """What a backend reports about its target. Field names keep their historic meaning; "player" = the backend's target.

    ``url`` is only meaningful when ``url_known`` is true. A backend that cannot say which URI is current sets
    ``url_known=False``: the core then cannot recognise foreign sources by URL and falls back to the conservative rules in
    docs/PLAYBACK_BACKEND.md (never override what plays, never resurrect after a stop)."""
    reachable: bool = True
    player_known: bool = True        # the backend knows the target at all
    player_connected: bool = True    # the target can currently be reached/played to
    mode: str = "stop"               # play | pause | stop
    power: bool = True               # only consulted when Capabilities.power
    url: str | None = None           # current item URI (url_known only)
    volume: int | None = None        # only consulted when Capabilities.volume
    title: str | None = None
    time: float | None = None        # optional diagnostics (stream trace only)
    duration: float | None = None
    waiting: bool = False            # optional diagnostics: playing but buffering/waiting to sync (stream trace only)
    url_known: bool = True

    @property
    def playing_something(self) -> bool:
        return self.player_connected and self.mode == "play" and (self.url is not None or not self.url_known)


@dataclass(frozen=True)
class Capabilities:
    """What a backend can do beyond the mandatory verbs. The defaults describe Lyrion; a backend without a feature says so."""
    power: bool = True      # can wake a standby target (``power_on``); otherwise the core never calls it
    volume: bool = True     # can change the target's volume relatively (``volume_delta``) and report it in observations


@runtime_checkable
class PlaybackBackend(Protocol):
    """Control and status of one playback system. Implementations must be safe to call from several threads."""
    capabilities: Capabilities

    def observe(self, target: str) -> Observation: ...
    def play(self, target: str, url: str, title: str = "Bluetooth") -> None: ...
    def release(self, target: str, url: str) -> None: ...
    def power_on(self, target: str) -> None: ...
    def volume_delta(self, target: str, delta: int) -> None: ...


class TargetDiscovery(Protocol):
    """Optional: listing selectable targets for the setup wizard, one dict each: ``id`` (stored as the target), ``name``,
    ``kind`` (``player`` | ``group`` - a backend-managed group is ONE target), ``connected``, and optionally ``members``/``model``.
    Read-only; the bridge never creates or changes groups."""
    def targets(self) -> list[dict]: ...


def capabilities_of(backend) -> Capabilities:
    """Backends (and test fakes) that declare nothing behave like Lyrion."""
    return getattr(backend, "capabilities", None) or Capabilities()
