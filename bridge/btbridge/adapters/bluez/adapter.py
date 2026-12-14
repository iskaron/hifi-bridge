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
from typing import Callable

from .bus import IF_ADAPTER, IF_DEVICE, BlueZBus, BusError, Rejected, ServiceAppeared
from .model import BluezModel
from .pcm import PcmCapture

AGENT_PATH = "/org/btbridge/agent"
ADAPTER_PATH_DEFAULT = "/org/bluez/hci0"


class BluezAdapter:
    def __init__(self, bus: BlueZBus, pcm: PcmCapture, adapter_path: str = ADAPTER_PATH_DEFAULT,
                 log: Callable[[str], None] = lambda m: None):
        self.bus, self.pcm, self.adapter_path, self.log = bus, pcm, adapter_path, log
        self.cb = None
        self.model: BluezModel | None = None
        self.pairable = False
        self.locked = False                                 # True while bonds are being removed: no phone, no pairing
        self.active_address: str | None = None
        self.errors: list[str] = []
        self._lock = threading.RLock()
        self._started = False
        self._capturing_for: str | None = None             # address the one capture worker runs for (None = no worker)
        self._transport_state: str | None = None

    # ---- AudioSourceAdapter ------------------------------------------------------------------------------
    def attach(self, cb) -> None:
        self.cb = cb
        adapter = self

        class Wrapped:                                      # same callbacks, plus PCM lifecycle
            @staticmethod
            def on_connect(dev):
                if adapter.locked:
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

    def start(self) -> None:
        if self.model is None:
            raise RuntimeError("attach() first")
        with self._lock:
            self.bus.subscribe(self._on_event)              # subscribe first, snapshot second: no missed event window
            self.bus.register_agent(AGENT_PATH, "NoInputNoOutput", self._agent)
            self.model.load(self.bus.managed_objects())
            self._started = True
            self._apply_pairable(False)                     # always start closed; the pairing window opens explicitly

    def stop(self) -> None:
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
        self._apply_pairable(self.pairable)

    def disconnect_device(self, device_id: str) -> None:
        m = self.model
        if m is None:
            return
        for path, props in m.devices.items():
            if str(props.get("Address", "")).upper() == device_id.upper() and props.get("Connected"):
                self.bus.call(path, "org.bluez.Device1", "Disconnect")

    # ---- device management (DeviceManagement) ---------------------------------------------------------------
    def paired_devices(self) -> list[dict]:
        m = self.model
        if m is None:
            return []
        with self._lock:
            return sorted(({"address": str(p.get("Address", "")).upper(), "name": str(p.get("Alias") or p.get("Name") or ""),
                            "connected": bool(p.get("Connected")), "trusted": bool(p.get("Trusted"))}
                           for p in m.devices.values() if p.get("Paired")), key=lambda d: d["name"].lower())

    def remove_device(self, address: str) -> bool:
        """``Adapter1.RemoveDevice(path)``: BlueZ disconnects and forgets the device."""
        m = self.model
        if m is None:
            return False
        path = next((p for p, props in m.devices.items() if str(props.get("Address", "")).upper() == address.upper()), None)
        if path is None:
            return False
        self.bus.call(self.adapter_path, IF_ADAPTER, "RemoveDevice", "o", (path,))
        return True

    def remove_all_bonds(self) -> int:
        """Factory reset: ``Adapter1.RemoveDevice`` for every bonded or trusted device of every adapter, then ask BlueZ again.
        Returns the number of bonds removed; raises ``BusError`` unless BlueZ confirms that none is left."""
        def bonded() -> list[tuple[str, str]]:
            objects = self.bus.managed_objects()            # a fresh snapshot, never the event model
            if not any(IF_ADAPTER in ifaces for ifaces in objects.values()):
                raise BusError("no Bluetooth adapter present: stored bonds cannot be checked")
            out = []
            for path, ifaces in objects.items():
                d = ifaces.get(IF_DEVICE)
                if d is not None and (d.get("Paired") or d.get("Bonded") or d.get("Trusted")):
                    out.append((str(d.get("Adapter") or path.rsplit("/", 1)[0]), path))
            return out

        found = bonded()
        errors = []
        for adapter_path, path in found:
            try:
                self.bus.call(adapter_path, IF_ADAPTER, "RemoveDevice", "o", (path,))
            except BusError as e:
                errors.append(str(e))                       # go on: remove as many as possible, the check below decides
        left = bonded()
        if left:
            raise BusError(f"{len(left)} of {len(found)} bond(s) still present" + (f": {errors[0]}" if errors else ""))
        return len(found)

    def set_alias(self, name: str) -> None:
        self.bus.set_property(self.adapter_path, IF_ADAPTER, "Alias", "s", name)

    def capture_status(self) -> dict:
        """Diagnostics of the audio plane (no secrets): transport state and the capture worker's state, if it reports one."""
        st = getattr(self.pcm, "status", None)
        return {"transport": self._transport_state, "capturing_for": self._capturing_for, **(st() if callable(st) else {})}

    # ---- internals -----------------------------------------------------------------------------------------
    def _on_transport_state(self, state: str) -> None:
        """One capture worker per streaming phone: start on pending/active (once, however often BlueZ repeats the state or the
        model replays it), stop on idle. Every transition is logged once (G1: the event path must be visible on hardware)."""
        addr = self.active_address
        if state != self._transport_state:
            self._transport_state = state
            self.log(f"transport {state} ({addr or 'no active phone'})")
        if state in ("pending", "active") and addr:
            if self._capturing_for != addr:
                self._capture_stop()
                self.pcm.start(addr, self.cb.on_pcm)
                self._capturing_for = addr
        elif state == "idle":
            self._capture_stop()

    def _capture_stop(self) -> None:
        if self._capturing_for is not None:
            self._capturing_for = None
            self.pcm.stop()

    def _on_event(self, ev) -> None:
        with self._lock:
            if self.model is not None:
                try:
                    if isinstance(ev, ServiceAppeared):          # bluetoothd (re)started: redo agent, snapshot and pairing state
                        self.bus.reregister_agent()
                        self._apply_pairable(self.pairable)
                        self.model.load(self.bus.managed_objects())
                        return
                    self.model.handle(ev)
                except Exception as e:                      # never kill the bus reader thread
                    self.errors.append(f"{type(e).__name__}: {e}")
                    self.log(f"event error: {type(e).__name__}: {e}")

    def _apply_pairable(self, on: bool) -> None:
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

    def _agent(self, method: str, device_path: str, args: tuple) -> None:
        """BlueZ Agent1 (capability NoInputNoOutput = 'Just Works'): authorise only while the pairing window is open
        or for an already known/connected device."""
        if self.locked:
            raise Rejected(f"{method} while old bonds are being removed")
        known = self.model is not None and device_path in self.model.devices and self.model.devices[device_path].get("Paired")
        if method in ("RequestAuthorization", "AuthorizeService", "RequestConfirmation"):
            if self.pairable or known:
                if method in ("RequestAuthorization", "RequestConfirmation") and self.pairable:
                    self._trust(device_path)                 # newly paired phones may reconnect later without the window
                return
            raise Rejected(f"{method} outside the pairing window")
        raise Rejected(method)
