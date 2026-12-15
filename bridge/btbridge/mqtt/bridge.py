"""MQTT bridge with Home Assistant MQTT discovery - optional; audio never depends on it (DECISIONS #11).

READ-ONLY BY DEFAULT (DECISIONS #36).  Control functions are enabled one by one in the settings and are OFF by default:
  mqtt_allow_pairing -> switch "Pairing window"     (else: read-only binary_sensor "Pairing window open")
  mqtt_allow_audio   -> switch "Bridge playback"    (else: read-only binary_sensor "Bridge playback allowed")
  mqtt_allow_test    -> button "Test tone"          (else: no entity)
  mqtt_allow_devices -> per paired phone: switch "<name> enabled" + binary_sensor "<name> connected"   (else: no entities)
  mqtt_expose_pairing_code -> sensor "Pairing code": the number of a PENDING strict pairing only (else: no entity)
The entity variant that is NOT active is removed from Home Assistant by publishing an empty retained discovery config, so toggling an
option never leaves stale entities. The bridge subscribes to command topics only for enabled functions and re-checks the setting for every
received command.

Topics (<base> = mqtt_base_topic, <id> = persistent instance id):
  <base>/<id>/availability   online / offline (retained; offline is also the broker's last will)
  <base>/<id>/state          JSON playback/connection state (retained; on every change)
  <base>/<id>/system         JSON telemetry (retained; every mqtt_telemetry_s, default 300 s, and on (re)connect)
  <base>/<id>/thermal        JSON {"state": ok|warning|critical|unknown, "temperature_c": ...} (retained; at once on every thermal state
                             change - independent of the telemetry cycle; the service checks the temperature every THERMAL_CHECK_S)
  <base>/<id>/cmd/<name>     commands, only for enabled functions
  <base>/<id>/devices/availability   online / offline (retained): offline while the paired phones cannot be known
  <base>/<id>/device/<did>   JSON {"enabled", "connected"} (retained)        <base>/<id>/cmd/device/<did>   ON | OFF
  <base>/<id>/pairing_code   JSON {"code": "123456" | null}, NEVER retained, never logged

A command with the RETAIN flag is a stored message replayed by the broker, not somebody acting now: it is ignored.
<did> is privacy.entity_id(address): stable for this device, not the address. Deciding on a pairing stays on the web page.
"""
from __future__ import annotations

import json
import ssl
import threading
import time

from .. import PRODUCT_NAME, __version__, privacy
from .client import MqttClient

STATE_FIELDS = ("headline", "bluetooth_connection", "bt_media_activity", "target_ownership", "lyrion_reachability", "audio_permission")
COMMANDS = {"pairing": "mqtt_allow_pairing", "audio": "mqtt_allow_audio", "test": "mqtt_allow_test"}
CODE_EXPIRE_S = 30        # Home Assistant drops the code by itself if the clearing message is lost (a pairing waits 25 s)
REMOVE_AFTER_S = 10.0     # a phone must be gone this long before its entities are deleted (bluetoothd restarting, late adapter)
POLL_S = 0.5


def device_name(d: dict, did: str) -> str:
    """Owner's label, else the Bluetooth name; never something that contains an address."""
    name = " ".join(str(d.get("label") or d.get("name") or "").split())[:40]
    return name if name and not privacy.MAC_RE.search(name) else f"Phone {did[:4]}"


def entities(base: str, iid: str, allow: dict[str, bool]) -> list[tuple[str, str, dict | None]]:
    """(component, object_id, config or None). None = publish an empty config (remove the entity from Home Assistant)."""
    st, sy, th, av = (f"{base}/{iid}/{x}" for x in ("state", "system", "thermal", "availability"))
    E: list[tuple[str, str, dict | None]] = []

    def add(component, obj, name, enabled=True, **kw):
        cfg = {"name": name, "unique_id": f"hifibridge_{iid}_{obj}", "object_id": f"hifibridge_{iid}_{obj}",
               "availability_topic": av, "payload_available": "online", "payload_not_available": "offline", **kw}
        E.append((component, obj, cfg if enabled else None))

    # --- status (always) ---
    add("sensor", "playback", "Playback", state_topic=st, value_template="{{ value_json.headline }}", icon="mdi:speaker-wireless")
    add("binary_sensor", "bluetooth", "Bluetooth connected", state_topic=st, device_class="connectivity",
        value_template="{{ 'ON' if value_json.bluetooth_connection == 'connected' else 'OFF' }}")
    add("sensor", "device", "Connected phone", state_topic=st, value_template="{{ value_json.device or 'none' }}", icon="mdi:cellphone")
    add("sensor", "now_playing", "Now playing", state_topic=st, value_template="{{ value_json.now_playing or '' }}", icon="mdi:music")
    # --- pairing / playback: switch when allowed, otherwise read-only binary sensor ---
    add("switch", "pairing", "Pairing window", allow["pairing"], state_topic=st, command_topic=f"{base}/{iid}/cmd/pairing",
        value_template="{{ 'ON' if value_json.pairing_open else 'OFF' }}", icon="mdi:bluetooth-connect")
    add("binary_sensor", "pairing_state", "Pairing window open", not allow["pairing"], state_topic=st,
        value_template="{{ 'ON' if value_json.pairing_open else 'OFF' }}", icon="mdi:bluetooth-connect")
    add("switch", "audio", "Bridge playback", allow["audio"], state_topic=st, command_topic=f"{base}/{iid}/cmd/audio",
        value_template="{{ 'ON' if value_json.audio_permission == 'allowed' else 'OFF' }}", icon="mdi:volume-high")
    add("binary_sensor", "audio_state", "Bridge playback allowed", not allow["audio"], state_topic=st,
        value_template="{{ 'ON' if value_json.audio_permission == 'allowed' else 'OFF' }}", icon="mdi:volume-high")
    add("binary_sensor", "pairing_request", "Pairing confirmation waiting", allow.get("code", False), state_topic=st, icon="mdi:shield-key",
        value_template="{{ 'ON' if value_json.pairing_request else 'OFF' }}")
    add("sensor", "pairing_code", "Pairing code", allow.get("code", False), state_topic=f"{base}/{iid}/pairing_code",
        value_template="{{ value_json.code or 'none' }}", expire_after=CODE_EXPIRE_S, icon="mdi:numeric")
    add("button", "test", "Test tone", allow["test"], command_topic=f"{base}/{iid}/cmd/test", payload_press="PRESS", icon="mdi:music-note")
    # --- diagnostics ---
    add("sensor", "lyrion", "Lyrion", state_topic=st, value_template="{{ value_json.lyrion_reachability }}", icon="mdi:server-network",
        entity_category="diagnostic")
    add("binary_sensor", "overheating", "Overheating", state_topic=th, device_class="heat",
        value_template="{{ 'ON' if value_json.state == 'critical' else 'OFF' }}", entity_category="diagnostic")
    add("sensor", "thermal", "Thermal state", state_topic=th, value_template="{{ value_json.state }}", icon="mdi:thermometer-alert",
        entity_category="diagnostic")
    # --- system telemetry ---
    add("sensor", "temperature", "CPU temperature", state_topic=sy, unit_of_measurement="°C", device_class="temperature",
        state_class="measurement", value_template="{{ value_json.temperature_c }}", entity_category="diagnostic")
    add("sensor", "cpu", "CPU load", state_topic=sy, unit_of_measurement="%", state_class="measurement",
        value_template="{{ value_json.cpu_percent }}", icon="mdi:cpu-64-bit", entity_category="diagnostic")
    add("sensor", "memory", "Memory used", state_topic=sy, unit_of_measurement="%", state_class="measurement",
        value_template="{{ value_json.memory_used_percent }}", icon="mdi:memory", entity_category="diagnostic")
    add("sensor", "storage", "Storage used", state_topic=sy, unit_of_measurement="%", state_class="measurement",
        value_template="{{ value_json.storage_used_percent }}", icon="mdi:harddisk", entity_category="diagnostic")
    add("sensor", "uptime", "Uptime", state_topic=sy, unit_of_measurement="s", device_class="duration", state_class="measurement",
        value_template="{{ value_json.uptime_s }}", entity_category="diagnostic")
    return E


def device_entities(base: str, iid: str, did: str, name: str) -> list[tuple[str, str, dict]]:
    """The two entities of one paired phone. They are available only while the bridge is online AND the phones are known."""
    state = f"{base}/{iid}/device/{did}"
    av = [{"topic": f"{base}/{iid}/availability"}, {"topic": f"{base}/{iid}/devices/availability"}]
    out = []
    for component, obj, title, extra in (
            ("switch", f"dev_{did}", f"{name} enabled", {"command_topic": f"{base}/{iid}/cmd/device/{did}", "icon": "mdi:cellphone-check",
                                                         "value_template": "{{ 'ON' if value_json.enabled else 'OFF' }}"}),
            ("binary_sensor", f"dev_{did}_link", f"{name} connected", {"device_class": "connectivity",
                                                                       "value_template": "{{ 'ON' if value_json.connected else 'OFF' }}"})):
        out.append((component, obj, {"name": title, "unique_id": f"hifibridge_{iid}_{obj}", "object_id": f"hifibridge_{iid}_{obj}",
                                     "availability": av, "availability_mode": "all", "payload_available": "online",
                                     "payload_not_available": "offline", "state_topic": state, **extra}))
    return out


def tls_context(ca_pem: str) -> ssl.SSLContext:
    """Broker verification is never disabled: system CAs, or the owner's CA certificate (PEM) when given."""
    ctx = ssl.create_default_context(cadata=ca_pem) if ca_pem else ssl.create_default_context()
    ctx.check_hostname, ctx.verify_mode = True, ssl.CERT_REQUIRED
    return ctx


class MqttBridge:
    def __init__(self, service, client_factory=MqttClient, telemetry_s: float | None = None):
        self.svc = service
        st = service.store
        self.telemetry_s = telemetry_s or st.get("mqtt_telemetry_s")
        self.base, self.prefix, self.iid = st.get("mqtt_base_topic"), st.get("mqtt_discovery_prefix"), service.instance_id()
        self.allow = {name: bool(st.get(key)) for name, key in COMMANDS.items()}
        self.allow_devices, self.allow_code = bool(st.get("mqtt_allow_devices")), bool(st.get("mqtt_expose_pairing_code"))
        self.topic = lambda leaf: f"{self.base}/{self.iid}/{leaf}"
        subs = [self.topic(f"cmd/{name}") for name, on in self.allow.items() if on]
        if self.allow_devices:                  # the second one only finds entities of phones that are gone (stored by the broker)
            subs += [self.topic("cmd/device/+"), f"{self.prefix}/+/{self.iid}/+/config"]
        self._dlock = threading.RLock()
        self._published: dict[str, tuple] = {}          # did -> (name, enabled, connected) last published
        self._gone: dict[str, float] = {}               # did -> since when it is missing
        self._stored: set[str] = set()                  # dids that have entities stored at the broker
        self._devices_online: bool | None = None
        self._code_id = ""
        self.clock = time.monotonic
        self.client = client_factory(
            st.get("mqtt_host"), st.get("mqtt_port"), client_id=f"hifibridge-{self.iid}", username=st.get("mqtt_username") or None,
            password=st.secret("mqtt_password") or None, tls=st.get("mqtt_tls"),
            tls_context=tls_context(st.get("mqtt_ca_pem")) if st.get("mqtt_tls") else None,
            will=(self.topic("availability"), b"offline", True), subscriptions=subs,
            on_message=self._on_message, on_connect=self._on_connect, log=service.logs)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        from ..core.bounded import BoundedList
        self.commands: list[tuple[str, str, bool]] = BoundedList(200)   # (command, value, executed)
        service.on_event(self._on_event)

    # ---- lifecycle ----
    def start(self) -> None:
        self.client.start()
        self._thread = threading.Thread(target=self._telemetry_loop, daemon=True, name="mqtt-telemetry")
        self._thread.start()
        if self.allow_devices or self.allow_code:
            self._poller = threading.Thread(target=self._poll_loop, daemon=True, name="mqtt-devices")
            self._poller.start()

    def stop(self) -> None:
        self._stop.set()
        off = getattr(self.svc, "off_event", None)
        if off is not None:
            off(self._on_event)                          # a restarted bridge must not leave its listener behind (review L1)
        if self.client.connected:
            # the retained state must not keep the last phone and title (DECISIONS #124); a crash leaves them, but the broker's last
            # will marks every entity unavailable and the next start publishes the real state
            try:
                st = self.state_payload()
            except Exception:                            # a half-stopped service must not prevent the goodbye
                st = {}
            st.update(device=None, now_playing=None, bluetooth_connection="disconnected", bt_media_activity="idle")
            if "pairing_request" in st:
                st["pairing_request"] = False
            self.client.publish(self.topic("state"), json.dumps(st), retain=True)
            if self.allow_code:
                self._publish_code(None)
            self._say_goodbye_to_devices()
            self.client.publish(self.topic("availability"), "offline", retain=True)
        self.client.stop()

    def state(self) -> dict:
        s = self.client.state()
        return {"enabled": True, "connected": s["connected"], "last_error": s["last_error"],
                "broker": f"{self.svc.store.get('mqtt_host')}:{self.svc.store.get('mqtt_port')}",
                "commands": [name for name, on in self.allow.items() if on] + (["devices"] if self.allow_devices else [])}

    # ---- publishing ----
    def device(self) -> dict:
        return {"identifiers": [f"hifibridge_{self.iid}"], "name": self.svc.store.get("device_name"), "manufacturer": "Hi-Fi Bridge project",
                "model": PRODUCT_NAME, "sw_version": __version__}

    def discovery(self) -> list[tuple[str, dict | None]]:
        out = []
        for component, obj, cfg in entities(self.base, self.iid, {**self.allow, "code": self.allow_code}):
            out.append((f"{self.prefix}/{component}/{self.iid}/{obj}/config", dict(cfg, device=self.device()) if cfg else None))
        return out

    def publish_discovery(self) -> None:
        for topic, cfg in self.discovery():
            self.client.publish(topic, json.dumps(cfg) if cfg else "", retain=True)     # "" removes a stale/disabled entity

    def state_payload(self, st: dict | None = None) -> dict:
        st = st or self.svc.status()
        b = st["bridge"]
        dev = st["bluetooth"]["connected_device"]
        return {"headline": st["headline"], **{k: b[k] for k in STATE_FIELDS[1:]}, "device": dev["name"] if dev else None,
                "now_playing": st["now_playing"], "pairing_open": st["bluetooth"]["pairing_open"],
                "pairing_remaining_s": st["bluetooth"]["pairing_remaining_s"], "degraded": st["degraded"],
                "pairing_request": bool(st["bluetooth"].get("pairing_request"))}     # whether one waits, never the number

    def system_payload(self, sysd: dict | None = None) -> dict:
        s = sysd or self.svc.last_system or {}
        return {"cpu_percent": s.get("cpu_percent"), "temperature_c": s.get("temperature_c"), "thermal_state": s.get("thermal_state"),
                "memory_used_percent": (s.get("memory") or {}).get("used_percent"),
                "storage_used_percent": (s.get("storage") or {}).get("used_percent"), "uptime_s": s.get("uptime_s"),
                "load": s.get("load")}

    def thermal_payload(self, th: dict | None = None) -> dict:
        th = th or self.svc.thermal()
        return {"state": th.get("state", "unknown"), "temperature_c": th.get("temperature_c")}

    def publish_state(self, st=None) -> None:
        self.client.publish(self.topic("state"), json.dumps(self.state_payload(st)), retain=True)

    def publish_system(self, sysd=None) -> None:
        self.client.publish(self.topic("system"), json.dumps(self.system_payload(sysd)), retain=True)

    def publish_thermal(self, th=None) -> None:
        self.client.publish(self.topic("thermal"), json.dumps(self.thermal_payload(th)), retain=True)

    def _on_connect(self) -> None:
        self.publish_discovery()
        self.client.publish(self.topic("availability"), "online", retain=True)
        self.publish_state()
        self.publish_thermal()
        self.publish_system()                 # initial report after every (re)connect
        with self._dlock:                     # the broker may have lost everything: publish the phones again, clear any code
            self._published.clear()
            self._devices_online, self._code_id = None, ""
        if self.allow_code:
            self._publish_code(None)
            self.sync_code()
        if self.allow_devices:
            self.sync_devices()

    def _on_event(self, kind: str, data: dict) -> None:
        if kind == "settings_changed" and "device_name" in data.get("keys", ()):
            self.publish_discovery()           # HA device name follows the device name
        if kind == "status_changed":
            self.publish_state(data)
        if kind in ("status_changed", "settings_changed") and self.allow_devices:
            self.sync_devices()
        if kind == "thermal":                  # immediate - NOT tied to the telemetry cycle
            self.publish_thermal(data)
            self.publish_state()

    # ---- paired phones ----
    def _discovery_topic(self, component: str, obj: str) -> str:
        return f"{self.prefix}/{component}/{self.iid}/{obj}/config"

    def _remove_device_entities(self, did: str) -> None:
        for component, obj, _ in device_entities(self.base, self.iid, did, ""):
            self.client.publish(self._discovery_topic(component, obj), "", retain=True)
        self.client.publish(self.topic(f"device/{did}"), "", retain=True)
        self._published.pop(did, None)
        self._gone.pop(did, None)
        self._stored.discard(did)

    def sync_devices(self) -> None:
        """Make the broker match the paired phones. Publishes only changes; deletes only what has been gone for a while."""
        with self._dlock:
            if self._stop.is_set() or not self.client.connected or not self.svc.store.get("mqtt_allow_devices"):
                return
            devs = self.svc.known_devices()
            online = devs is not None
            if online != self._devices_online:
                self._devices_online = online
                self.client.publish(self.topic("devices/availability"), "online" if online else "offline", retain=True)
            if not online:
                self._gone.clear()
                return
            current = {}
            for d in devs:
                did = privacy.entity_id(d["address"])
                enabled = bool(d.get("enabled", True)) and not d.get("blocked")
                current[did] = (device_name(d, did), enabled, bool(d.get("connected")))
            for did, (name, enabled, connected) in current.items():
                self._gone.pop(did, None)
                old = self._published.get(did)
                if old is None or old[0] != name:            # new or renamed: same unique_id, new name
                    for component, obj, cfg in device_entities(self.base, self.iid, did, name):
                        self.client.publish(self._discovery_topic(component, obj), json.dumps(dict(cfg, device=self.device())), retain=True)
                    self._stored.add(did)
                if old is None or old[1:] != (enabled, connected):
                    self.client.publish(self.topic(f"device/{did}"), json.dumps({"enabled": enabled, "connected": connected}), retain=True)
                self._published[did] = (name, enabled, connected)
            now = self.clock()
            for did in (self._stored | set(self._published)) - set(current):
                if now - self._gone.setdefault(did, now) >= REMOVE_AFTER_S:
                    self._remove_device_entities(did)

    def _say_goodbye_to_devices(self) -> None:
        """Called on a clean stop. A factory reset, or switching the feature or MQTT off, deletes the entities (they carry phone
        names); a plain restart keeps them and marks the phones disconnected."""
        if not self.allow_devices:
            return
        with self._dlock:
            reset = getattr(self.svc, "restart_requested", None)
            drop = (reset is not None and reset.is_set()) or \
                not (self.svc.store.get("mqtt_enabled") and self.svc.store.get("mqtt_allow_devices"))
            for did in list(self._stored | set(self._published)):
                if drop:
                    self._remove_device_entities(did)
                elif did in self._published:
                    self.client.publish(self.topic(f"device/{did}"),
                                        json.dumps({"enabled": self._published[did][1], "connected": False}), retain=True)

    # ---- pairing number (sensitive: never retained, never logged, only while a request is pending) ----
    def _publish_code(self, code: str | None) -> None:
        self.client.publish(self.topic("pairing_code"), json.dumps({"code": code}), retain=False)

    def sync_code(self) -> None:
        with self._dlock:
            if self._stop.is_set() or not self.client.connected:
                self._code_id = ""
                return
            p = self.svc.pairing_request() if self.svc.store.get("mqtt_expose_pairing_code") else None
            rid = p["id"] if p else ""
            if rid == self._code_id:
                return
            self._code_id = rid
            self._publish_code(p["code"] if p else None)
            self.publish_state()

    def _poll_loop(self) -> None:
        n = 0
        while not self._stop.wait(POLL_S):
            n += 1
            try:
                if self.allow_code:
                    self.sync_code()
                if self.allow_devices and n % 2 == 0:
                    self.sync_devices()
            except Exception as e:                       # MQTT never affects audio; say what failed, without any payload
                self.svc.logs(f"mqtt: sync failed: {type(e).__name__}")

    def _telemetry_loop(self) -> None:
        while not self._stop.wait(self.telemetry_s):
            self.publish_system()

    # ---- commands (only for explicitly enabled functions) ----
    def _on_message(self, topic: str, payload: bytes) -> None:
        retained = bool(getattr(self.client, "retained", False))
        if topic.startswith(self.prefix + "/"):           # our own discovery topics, stored at the broker
            obj = topic.split("/")[-2]
            if payload and obj.startswith("dev_"):
                with self._dlock:
                    self._stored.add(obj[4:].removesuffix("_link"))
            return
        cmd = topic.rsplit("/", 1)[-1]
        val = payload.decode("utf-8", "replace").strip().upper()
        if retained:
            self.commands.append((cmd, val[:20], False))
            self.svc.logs("mqtt: stored (retained) command ignored")
            return
        if topic.startswith(self.topic("cmd/device/")):
            self._on_device_command(cmd, val)
            return
        key = COMMANDS.get(cmd)
        if key is None or not self.svc.store.get(key):
            self.commands.append((cmd, val[:20], False))
            self.svc.logs(f"mqtt: command {cmd!r} ignored (not enabled)")
            return
        ok = True
        if cmd == "pairing" and val in ("ON", "OFF"):
            (self.svc.open_pairing if val == "ON" else self.svc.close_pairing)()
        elif cmd == "audio" and val in ("ON", "OFF"):
            self.svc.set_audio_allowed(val == "ON")
        elif cmd == "test" and val == "PRESS":
            self.svc.diagnostic_test()
        else:
            ok = False
            self.svc.logs(f"mqtt: invalid value for {cmd}: {val[:20]}")
        self.commands.append((cmd, val[:20], ok))
        if ok:
            self.publish_state()

    def _on_device_command(self, did: str, val: str) -> None:
        ok = False
        if self.allow_devices and self.svc.store.get("mqtt_allow_devices") and val in ("ON", "OFF"):
            d = next((d for d in self.svc.known_devices() or [] if privacy.entity_id(d["address"]) == did), None)
            if d is not None:
                ok = self.svc.set_device_enabled(d["address"], val == "ON") != "unknown"     # same path as the web page
        self.commands.append(("device", val[:20], ok))
        if not ok:
            self.svc.logs("mqtt: paired-device command ignored (not enabled, unknown device or invalid value)")
            return
        with self._dlock:
            self._published.pop(did, None)       # Home Assistant gets the real state back, whatever it assumed
        self.sync_devices()
