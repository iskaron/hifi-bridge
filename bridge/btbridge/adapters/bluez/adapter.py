"""BlueZ/PipeWire ``AudioSourceAdapter`` - composition of bus + translator + PCM capture + pairing.

  * Control plane (connections, AVRCP, volume, pairing): ``BlueZBus`` + ``BluezModel``.
  * Audio plane: ``PcmCapture`` is started while the active phone's transport is pending/active and stopped on idle/disconnect.
  * Pairing: ``set_pairable`` mirrors the bridge's 5-minute pairing window to ``Adapter1.Pairable``/``Discoverable``;
    the pairing agent accepts authorization only while that window is open.

STATUS: logic verified hardware-free (UNIT with scripted events; INTEGRATION against a *fake* BlueZ service on a private
D-Bus daemon).  NOT verified against a real bluetoothd, real phones or a Pi.  Never reported as a working hardware adapter
until docs/HARDWARE_VALIDATION_PLAN.md has been executed.
"""
from __future__ import annotations

import threading
import time
from typing import Callable

from ...core.confirm import Approvals
from ...diag.timeline import BtTimeline
from .bus import (IF_ADAPTER, IF_DEVICE, BlueZBus, BusError, InterfacesAdded, InterfacesRemoved, PropertiesChanged, Rejected,
                  ServiceAppeared, ServiceVanished)
from .model import BluezModel, device_id
from .pcm import PcmCapture

AGENT_PATH = "/org/btbridge/agent"
ADAPTER_PATH_DEFAULT = "/org/bluez/hci0"
PAIRING_MODES = {"open": "NoInputNoOutput", "confirm": "DisplayYesNo"}      # agent IO capability per mode
APPROVAL_VALID_S = 60.0          # an owner approval covers the bond that follows it, not a later one


class BluezAdapter:
    def __init__(self, bus: BlueZBus, pcm: PcmCapture, adapter_path: str = ADAPTER_PATH_DEFAULT,
                 log: Callable[[str], None] = lambda m: None):
        self.bus, self.pcm, self.adapter_path, self.log = bus, pcm, adapter_path, log
        self.cb = None
        self.model: BluezModel | None = None
        self.pairable = False
        self.timeline = BtTimeline()                        # bounded record of the link's life (diag/timeline.py)
        self.locked = False                                 # True while bonds are being removed: no phone, no pairing
        self.active_address: str | None = None
        self.errors: list[str] = []
        self._lock = threading.RLock()
        self._started = False
        self.ready = False                                  # agent registered, snapshot loaded, adapter present
        self.error: str | None = None                       # why not (shown by the service)
        self._agent_tried = False
        self.alias: str | None = None
        self._capturing_for: str | None = None             # address the one capture worker runs for (None = no worker)
        self._transport_state: str | None = None
        # strict pairing ("confirm"): a bond that is MADE while strict needs the owner's approval. Bonds that BlueZ loads from
        # its storage (at start, after a restart, when the adapter appears late) are never judged: only the live change to Paired is.
        self.pairing_mode = "open"
        self.approvals = Approvals()
        self.pairing_refusal = ""                           # "" | unconfirmable | denied | timeout | busy (for the UI)
        self._unconfirmed: set[str] = set()                 # new bonds without approval: refused until the object is gone
        self._to_remove: set[str] = set()                   # ... and those BlueZ has not yet removed
        self._approved: dict[str, float] = {}               # device path -> until when the owner's approval counts
        # devices the owner switched off: the bond is kept, BlueZ blocks them (Device1.Blocked) and the bridge refuses them itself
        self.disabled: set[str] = set()                     # addresses
        self._unblock: set[str] = set()                     # switched on again, BlueZ not yet told
        self._removing: set[str] = set()                    # being forgotten: never block them again on the way out

    # ---- AudioSourceAdapter ------------------------------------------------------------------------------
    def attach(self, cb) -> None:
        self.cb = cb
        adapter = self

        class Wrapped:                                      # same callbacks, plus PCM lifecycle
            @staticmethod
            def on_connect(dev):
                if adapter.locked or dev.upper() in adapter.disabled:
                    return False                            # the model disconnects the device
                ok = cb.on_connect(dev)
                if ok is not False:
                    adapter.active_address = dev
                return ok

            @staticmethod
            def on_disconnect(dev):
                adapter._capture_stop()
                adapter.active_address = None
                adapter._transport_state = None
                cb.on_disconnect(dev)

            @staticmethod
            def on_transport(state):
                adapter._on_transport_state(state)
                cb.on_transport(state)

            on_avrcp = staticmethod(lambda s: cb.on_avrcp(s))
            on_volume = staticmethod(lambda v: cb.on_volume(v))
            on_metadata = staticmethod(lambda t, a, b: cb.on_metadata(t, a, b))
            on_pcm = staticmethod(lambda b: cb.on_pcm(b))

        self.model = BluezModel(Wrapped, self.bus, self.log)
        self.model.timeline = self.timeline

    def start(self) -> None:
        if self.model is None:
            raise RuntimeError("attach() first")
        with self._lock:
            self.bus.subscribe(self._on_event)              # subscribe first, snapshot second: no missed event window
            self._started = True
            self.ensure_ready()

    def ensure_ready(self) -> bool:
        """Never raises: without bluetoothd or an adapter the appliance must still serve the WebUI (first setup, diagnosis, update).
        The service calls this again until it succeeds."""
        with self._lock:
            if self.ready or not self._started:
                return self.ready
            try:
                if self._agent_tried and self.pairing_mode == "confirm":
                    self.bus.set_agent_capability(PAIRING_MODES[self.pairing_mode])     # never keep an agent with the old one
                elif self._agent_tried:
                    self.bus.reregister_agent()
                else:
                    self._agent_tried = True
                    self.bus.register_agent(AGENT_PATH, PAIRING_MODES[self.pairing_mode], self._agent)
                self._removing.clear()
                self.model.load(self.bus.managed_objects())
                self._enforce_devices()
                self._apply_pairable(self.pairable)         # closed at start; the pairing window opens explicitly
                if self.alias is not None:
                    self.bus.set_property(self.adapter_path, IF_ADAPTER, "Alias", "s", self.alias)
            except BusError as e:
                self.error = str(e)
                return False
            self.ready, self.error = True, None
            return True

    def stop(self) -> None:
        self.approvals.cancel("stopped")
        self._capturing_for = None
        self.pcm.stop()                                     # always (idempotent): no worker survives the adapter
        try:
            self._apply_pairable(False)
        except BusError:
            pass
        self.bus.close()

    def set_pairable(self, enabled: bool) -> None:
        if enabled and self.locked:
            raise BusError("pairing is locked until the old Bluetooth bonds are removed")
        self.pairable = bool(enabled)
        if not self.pairable:
            self.approvals.cancel("window_closed")
        else:
            self.pairing_refusal = ""
        self._apply_pairable(self.pairable)

    # ---- strict pairing --------------------------------------------------------------------------------------
    def set_pairing_mode(self, mode: str) -> None:
        """"open" (Just Works inside the window) or "confirm" (the owner compares the six-digit number). Raises ``BusError``
        when BlueZ did not take the capability; the adapter then stays not ready and is retried - never silently "open"."""
        if mode not in PAIRING_MODES:
            raise ValueError(mode)
        with self._lock:
            if mode == self.pairing_mode:
                return
            self.approvals.cancel("mode_changed")
            self.pairing_mode, self.pairing_refusal = mode, ""
            self._approved.clear()
            if not self._agent_tried:
                return                                      # registered with this capability at start
            try:
                self.bus.set_agent_capability(PAIRING_MODES[mode])
            except BusError as e:
                self.ready, self.error = False, f"pairing agent not registered: {e}"
                raise

    def decide_pairing(self, request_id: str, allow: bool) -> bool:
        p = self.approvals.pending()
        if p is None or p.id != request_id:
            return False
        if allow:
            if not self.pairable or self.locked:
                return False
            self._approved[p.device] = time.monotonic() + APPROVAL_VALID_S      # before BlueZ can report the bond
        if self.approvals.decide(request_id, allow):
            return True
        self._approved.pop(p.device, None)
        return False

    def _bond_accepted(self, path: str) -> bool:
        props = self.model.devices.get(path) if self.model is not None else None
        return bool(props and props.get("Paired")) and path not in self._unconfirmed

    def _new_bond(self, path: str) -> None:
        """BlueZ just changed ``path`` to Paired. This, not the agent, is what guarantees strict mode: the kernel can complete a
        Just Works pairing without asking any agent (a peer without input/output, when this side started authentication)."""
        until = self._approved.pop(path, None)
        if self.pairing_mode != "confirm":
            return
        if until is not None and time.monotonic() <= until:
            self._unconfirmed.discard(path)
            self._to_remove.discard(path)
            self._trust(path)
            self.log("pairing confirmed by the owner")
            return
        self._unconfirmed.add(path)
        self._to_remove.add(path)
        self.pairing_refusal = "unconfirmable"
        self.enforce_pairing()

    def enforce_pairing(self) -> None:
        """Remove every new bond the owner did not confirm; called again until BlueZ took it."""
        with self._lock:
            for path in sorted(self._to_remove):
                try:
                    self.bus.call(self.adapter_path, IF_ADAPTER, "RemoveDevice", "o", (path,))
                    self._to_remove.discard(path)
                    self.log("removed a pairing that the owner did not confirm (strict pairing mode)")
                except BusError as e:                        # stays unaccepted: no audio, retried by the next event/tick
                    if "DoesNotExist" in str(e):
                        self._to_remove.discard(path)
                    else:
                        self.log(f"could not remove an unconfirmed pairing, retrying: {e}")

    # ---- devices switched off by the owner ----------------------------------------------------------------------
    def set_device_policy(self, disabled, unblock=()) -> None:
        """``disabled``: never connect (bond kept). ``unblock``: switched on again, lift BlueZ's block. Never connects anything."""
        with self._lock:
            self.disabled = {a.upper() for a in disabled}
            self._unblock = {a.upper() for a in unblock} - self.disabled
            p = self.approvals.pending()
            if p is not None and device_id({}, p.device) in self.disabled:
                self.approvals.cancel("device_disabled")
            self._enforce_devices()

    def enforce_devices(self) -> set[str]:
        """Bring BlueZ in line with the policy; called again by the service until it is. Returns the switched-on addresses
        whose block is lifted (or that have nothing to lift)."""
        with self._lock:
            return self._enforce_devices()

    def _enforce_devices(self) -> set[str]:
        m = self.model
        if m is None or self.locked:
            return set()
        done, seen = set(), set()
        for path, props in list(m.devices.items()):
            addr = device_id(props, path)
            seen.add(addr)
            if addr in self._removing:
                continue
            if addr in self.disabled:
                m.drop(path)                                 # releases our own playback at once, whatever BlueZ does
                if not props.get("Blocked") and not self._set_blocked(path, True) and props.get("Connected"):
                    try:
                        self.timeline.note("bridge_disconnect", addr, why="policy: device switched off")
                        self.bus.call(path, IF_DEVICE, "Disconnect")
                    except BusError as e:
                        self.log(f"could not disconnect a disabled device: {e}")
            elif addr in self._unblock:
                if not props.get("Blocked") or self._set_blocked(path, False):
                    done.add(addr)
                    m.ignored.discard(path)
        if self.ready:                                       # only a loaded snapshot proves that there is no such device
            done |= self._unblock - seen
        return done                                          # the service drops these entries and sets the policy again

    def _set_blocked(self, path: str, value: bool) -> bool:
        try:
            self.bus.set_property(path, IF_DEVICE, "Blocked", "b", value)
        except BusError as e:
            self.log(f"could not {'block' if value else 'unblock'} a device, retrying: {e}")
            return False
        props = self.model.devices.get(path) if self.model is not None else None
        if props is not None:
            props["Blocked"] = value
        return True

    def disconnect_device(self, device_id: str) -> None:
        m = self.model
        if m is None:
            return
        for path, props in m.devices.items():
            if str(props.get("Address", "")).upper() == device_id.upper() and props.get("Connected"):
                self.timeline.note("bridge_disconnect", device_id.upper(), why="requested through the service")
                self.bus.call(path, "org.bluez.Device1", "Disconnect")

    # ---- device management (DeviceManagement) ---------------------------------------------------------------
    def paired_devices(self) -> list[dict]:
        m = self.model
        if m is None:
            return []
        with self._lock:
            return sorted(({"address": str(p.get("Address", "")).upper(), "name": str(p.get("Alias") or p.get("Name") or ""),
                            "connected": bool(p.get("Connected")), "trusted": bool(p.get("Trusted")),
                            "enabled": str(p.get("Address", "")).upper() not in self.disabled,
                            "blocked": bool(p.get("Blocked"))}
                           for p in m.devices.values() if p.get("Paired")), key=lambda d: d["name"].lower())

    def remove_device(self, address: str) -> bool:
        """``Adapter1.RemoveDevice(path)``: BlueZ disconnects and forgets the device. A blocked one is unblocked first:
        BlueZ does not do that on removal, and the kernel would keep rejecting it (BlueZ 5.79 ``device_remove``)."""
        with self._lock:
            m = self.model
            if m is None:
                return False
            path = next((p for p, props in m.devices.items() if str(props.get("Address", "")).upper() == address.upper()), None)
            if path is None:
                return False
            addr = address.upper()
            self._removing.add(addr)
            try:
                if m.devices[path].get("Blocked"):
                    self.bus.set_property(path, IF_DEVICE, "Blocked", "b", False)
                self.bus.call(self.adapter_path, IF_ADAPTER, "RemoveDevice", "o", (path,))
            except BusError:
                self._removing.discard(addr)
                self._enforce_devices()                      # still there: block it again if it is switched off
                raise
            return True

    def remove_all_bonds(self) -> int:
        """Factory reset: ``Adapter1.RemoveDevice`` for every bonded or trusted device of every adapter, then ask BlueZ again.
        Returns the number of bonds removed; raises ``BusError`` unless BlueZ confirms that none is left."""
        def bonded() -> list[tuple[str, str, bool]]:
            objects = self.bus.managed_objects()            # a fresh snapshot, never the event model
            if not any(IF_ADAPTER in ifaces for ifaces in objects.values()):
                raise BusError("no Bluetooth adapter present: stored bonds cannot be checked")
            out = []
            for path, ifaces in objects.items():
                d = ifaces.get(IF_DEVICE)
                if d is not None and (d.get("Paired") or d.get("Bonded") or d.get("Trusted") or d.get("Blocked")):
                    out.append((str(d.get("Adapter") or path.rsplit("/", 1)[0]), path, bool(d.get("Blocked"))))
            return out

        found = bonded()
        errors = []
        for adapter_path, path, blocked in found:
            try:
                if blocked:                                  # see remove_device; left in place (and retried) if it fails
                    self.bus.set_property(path, IF_DEVICE, "Blocked", "b", False)
                self.bus.call(adapter_path, IF_ADAPTER, "RemoveDevice", "o", (path,))
            except BusError as e:
                errors.append(str(e))                       # go on: remove as many as possible, the check below decides
        left = bonded()
        if left:
            raise BusError(f"{len(left)} of {len(found)} bond(s) still present" + (f": {errors[0]}" if errors else ""))
        return len(found)

    def set_alias(self, name: str) -> None:
        self.alias = name                                   # applied again whenever the adapter (re)appears
        self.bus.set_property(self.adapter_path, IF_ADAPTER, "Alias", "s", name)

    def capture_status(self) -> dict:
        """Diagnostics of the audio plane (no secrets): transport state and the capture worker's state, if it reports one."""
        st = getattr(self.pcm, "status", None)
        return {"transport": self._transport_state, "capturing_for": self._capturing_for, **(st() if callable(st) else {})}

    def audio_levels_info(self) -> dict:
        """For diagnostics: the transport's AVRCP volume (0-127, None without absolute volume) and the capture node's volume."""
        out: dict = {"avrcp_volume": None, "node": None}
        m = self.model
        if m is None:
            return out
        with self._lock:
            out["avrcp_volume"] = next((int(t["Volume"]) for t in m.transports.values() if "Volume" in t and m._belongs_to_active(t)), None)
        node = (self.pcm.status() if callable(getattr(self.pcm, "status", None)) else {}).get("node")
        volume = getattr(self.pcm, "node_volume", None)
        if node and callable(volume):
            out["node"] = volume(node)
        return out

    def audio_probe(self) -> tuple[bool, str] | None:
        """(ok, reason) for the audio stack, None when the capture object cannot tell (simulated capture in tests)."""
        probe = getattr(self.pcm, "probe", None)
        return probe() if callable(probe) else None

    # ---- internals -----------------------------------------------------------------------------------------
    def _on_transport_state(self, state: str) -> None:
        """One capture worker per streaming phone: start on pending/active (once, however often BlueZ repeats the state or the
        model replays it), stop on idle. Every transition is logged once (G1: the event path must be visible on hardware)."""
        addr = self.active_address
        if state != self._transport_state:
            self._transport_state = state
            self.log(f"transport {state} ({addr or 'no active phone'})")
        if state in ("pending", "active") and addr and self.pairing_mode == "confirm" and not self._address_accepted(addr):
            return                                          # never capture from an unconfirmed device
        if state in ("pending", "active") and addr:
            if self._capturing_for != addr:
                self._capture_stop()
                self.pcm.start(addr, self.cb.on_pcm)
                self._capturing_for = addr
        elif state == "idle":
            self._capture_stop()

    def _address_accepted(self, address: str) -> bool:
        m = self.model
        return m is not None and any(str(p.get("Address", "")).upper() == address.upper() and self._bond_accepted(path)
                                     for path, p in list(m.devices.items()))

    def _capture_stop(self) -> None:
        if self._capturing_for is not None:
            self._capturing_for = None
            self.pcm.stop()

    def _on_event(self, ev) -> None:
        with self._lock:
            if self.model is not None:
                try:
                    if isinstance(ev, ServiceAppeared):          # bluetoothd (re)started: redo agent, snapshot and pairing state
                        self.ready = False
                        self.ensure_ready()
                        return
                    if isinstance(ev, ServiceVanished) or (isinstance(ev, InterfacesRemoved) and ev.path == self.adapter_path
                                                           and IF_ADAPTER in ev.interfaces):
                        self.ready, self.error = False, "Bluetooth service or adapter gone"
                    new_bond = (isinstance(ev, PropertiesChanged) and ev.interface == IF_DEVICE and ev.changed.get("Paired") is True
                                and not (self.model.devices.get(ev.path) or {}).get("Paired"))
                    if isinstance(ev, InterfacesAdded) and IF_DEVICE in ev.interfaces:
                        self._removing.discard(device_id({}, ev.path))      # it is (back) there: the switch applies again
                    self.model.handle(ev)
                    if isinstance(ev, InterfacesRemoved) and IF_DEVICE in ev.interfaces:
                        self._unconfirmed.discard(ev.path)
                        self._to_remove.discard(ev.path)
                        self._removing.discard(device_id({}, ev.path))
                    elif ((isinstance(ev, InterfacesAdded) and IF_DEVICE in ev.interfaces)
                          or (isinstance(ev, PropertiesChanged) and ev.interface == IF_DEVICE
                              and {"Connected", "Paired", "Blocked"} & set(ev.changed))):
                        self._enforce_devices()
                    if new_bond:
                        self._new_bond(ev.path)
                except Exception as e:                      # never kill the bus reader thread
                    self.errors.append(f"{type(e).__name__}: {e}")
                    self.log(f"event error: {type(e).__name__}: {e}")

    def _apply_pairable(self, on: bool) -> None:
        self.timeline.note("pairable", None, on=bool(on))
        try:
            self.bus.set_property(self.adapter_path, IF_ADAPTER, "Pairable", "b", on)
            self.bus.set_property(self.adapter_path, IF_ADAPTER, "Discoverable", "b", on)
            if on:
                self.bus.set_property(self.adapter_path, IF_ADAPTER, "PairableTimeout", "u", 0)       # the bridge owns the 5 min window
                self.bus.set_property(self.adapter_path, IF_ADAPTER, "DiscoverableTimeout", "u", 0)
        except BusError as e:
            self.errors.append(str(e))
            self.log(f"adapter property error: {e}")
            raise

    def _trust(self, device_path: str) -> None:
        try:
            self.bus.set_property(device_path, "org.bluez.Device1", "Trusted", "b", True)
        except BusError as e:
            self.log(f"could not mark device trusted: {e}")

    def _agent(self, method: str, device_path: str, args: tuple):
        """The decision is recorded (method and verdict only: the arguments may hold a pairing number)."""
        who = device_id({}, device_path) if device_path else None
        try:
            out = self._agent_decide(method, device_path, args)
        except Rejected:
            self.timeline.note("agent", who, method=method, decision="rejected")
            raise
        if method not in ("Cancel", "Release"):
            self.timeline.note("agent", who, method=method, decision="accepted")
        return out

    def _agent_decide(self, method: str, device_path: str, args: tuple):
        """BlueZ Agent1. "open" (NoInputNoOutput = Just Works): authorise only while the pairing window is open or for an already
        known/connected device. "confirm" (DisplayYesNo): see ``_agent_strict``."""
        if method == "Cancel" or method == "Release":
            self.approvals.cancel("cancelled")
            return None
        if self.locked:
            raise Rejected(f"{method} while old bonds are being removed")
        if device_path and device_id({}, device_path) in self.disabled:
            raise Rejected(f"{method} from a device the owner switched off")
        if self.pairing_mode == "confirm":
            return self._agent_strict(method, device_path, args)
        known = self.model is not None and device_path in self.model.devices and self.model.devices[device_path].get("Paired")
        if method in ("RequestAuthorization", "AuthorizeService", "RequestConfirmation"):
            if self.pairable or known:
                if method in ("RequestAuthorization", "RequestConfirmation") and self.pairable:
                    self._trust(device_path)                 # newly paired phones may reconnect later without the window
                return None
            raise Rejected(f"{method} outside the pairing window")
        raise Rejected(method)

    def _agent_strict(self, method: str, device_path: str, args: tuple):
        """Only a numeric comparison the owner confirms makes a new bond. Existing bonds reconnect without a prompt. Every other
        association model (Just Works arrives as RequestAuthorization; PIN and passkey entry) is refused."""
        if method == "AuthorizeService":
            if self._bond_accepted(device_path) or self._approved.get(device_path, 0) >= time.monotonic():
                return None
            raise Rejected("AuthorizeService for a device without a confirmed pairing")
        if method != "RequestConfirmation":
            self.pairing_refusal = "unconfirmable"
            self.log(f"pairing refused: {method} is not a numeric comparison (strict pairing mode)")
            raise Rejected(method)
        if not self.pairable:
            raise Rejected(f"{method} outside the pairing window")
        if len(args) < 2 or not isinstance(args[1], int) or not 0 <= args[1] <= 999999:
            raise Rejected("RequestConfirmation without a passkey")
        props = (self.model.devices.get(device_path) if self.model is not None else None) or {}
        name = str(props.get("Alias") or props.get("Name") or props.get("Address") or "")[:64]
        pending = self.approvals.open(device_path, name, args[1])
        if pending is None:
            self.log("pairing refused: another pairing is waiting for the owner")
            raise Rejected("another pairing is waiting for confirmation")
        self.log("pairing request: waiting for the owner to compare the number")

        def wait() -> None:
            allowed, why = self.approvals.wait(pending)
            self.log(f"pairing request {why}")
            if not allowed:
                self.pairing_refusal = why if why in ("denied", "timeout") else ""
                raise Rejected(why)
        return wait
