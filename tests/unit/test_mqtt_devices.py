"""UNIT (real service and BlueZ adapter; scripted BlueZ bus and FAKE MQTT client - SIMULATED): the paired phones and the pairing
number in Home Assistant. A real broker and a real Home Assistant are in tests/homeassistant."""
import json
import time

import pytest
from fakes_bluez import addr
from test_device_switch import BlockingBus, lms_of, make, releases
from test_pairing_confirm import agent, run_wait
from test_service import wait

from btbridge import privacy
from btbridge.mqtt import bridge as mb


class Broker:
    """Stands in for MqttClient: records publishes, keeps the retained store like a broker."""

    def __init__(self, host, port, **kw):
        self.kw, self.sent, self.retained_store, self.connected, self.retained = kw, [], {}, False, False

    def start(self):
        self.connected = True
        self.kw["on_connect"]()

    def stop(self):
        self.connected = False

    def publish(self, topic, payload, retain=False):
        if not self.connected:
            return False
        self.sent.append((topic, payload, retain))
        if retain:
            self.retained_store[topic] = payload
            if not payload:
                del self.retained_store[topic]
        return True

    def state(self):
        return {"connected": self.connected, "last_error": None}

    def deliver(self, topic, payload, retained=False):
        self.retained = retained
        self.kw["on_message"](topic, payload)


def phone_topics(client):
    return [t for t in client.retained_store if "/dev_" in t or (t.startswith("btbridge/") and "/device/" in t)]


def with_mqtt(svc, **settings):
    svc.mqtt_factory = lambda s: mb.MqttBridge(s, client_factory=Broker, telemetry_s=999)
    svc.store.update({"mqtt_enabled": True, "mqtt_host": "broker", **settings})
    return svc.mqtt


def parts(m, n):
    did = privacy.entity_id(addr(n))
    iid = m.iid
    return (did, f"homeassistant/switch/{iid}/dev_{did}/config", f"homeassistant/binary_sensor/{iid}/dev_{did}_link/config",
            f"btbridge/{iid}/device/{did}", f"btbridge/{iid}/cmd/device/{did}")


def state(m, n):
    raw = m.client.retained_store.get(parts(m, n)[3])
    return json.loads(raw) if raw else None


@pytest.fixture
def rig(tmp_path):
    bus, logs = BlockingBus(), []
    svc, ad, pcm, lmses = make(tmp_path, bus, logs=logs)
    yield type("R", (), dict(bus=bus, svc=svc, ad=ad, pcm=pcm, lmses=lmses, logs=logs, tmp=tmp_path))
    svc.stop()


def test_off_by_default_no_phone_and_no_number_reach_the_broker(rig):
    m = with_mqtt(rig.svc)
    assert m.client.kw["subscriptions"] == []
    assert not any("/dev_" in t or t.endswith("/pairing_code") for t, p, r in m.client.sent if p)
    assert m.client.retained_store.get(f"homeassistant/sensor/{m.iid}/pairing_code/config") is None


def test_every_bonded_phone_offline_ones_too_with_ids_that_hide_the_address(rig):
    rig.svc.set_device_label(addr(2), "Kitchen")
    m = with_mqtt(rig.svc, mqtt_allow_devices=True)
    for n, name in ((1, None), (2, "Kitchen")):
        did, sw, link, st, cmd = parts(m, n)
        cfg = json.loads(m.client.retained_store[sw])
        assert cfg["command_topic"] == cmd and cfg["unique_id"].endswith(did) and cfg["availability_mode"] == "all"
        assert name is None or cfg["name"] == "Kitchen enabled"
        assert state(m, n) == {"enabled": True, "connected": False} and link in m.client.retained_store
    everything = json.dumps(m.client.retained_store)
    for n in (1, 2):
        assert addr(n) not in everything and addr(n).replace(":", "_") not in everything and addr(n).replace(":", "") not in everything


def test_the_switch_uses_the_web_pages_path_and_leaves_other_music_and_phones_alone(rig):
    assert rig.bus.phone_connects(1)
    rig.bus.phone_plays(1)
    assert wait(lambda: rig.svc.runtime.controller.ownership == "owned")
    m = with_mqtt(rig.svc, mqtt_allow_devices=True)
    m.client.deliver(parts(m, 2)[4], b"OFF")                       # the OTHER phone
    assert state(m, 2) == {"enabled": False, "connected": False} and state(m, 1) == {"enabled": True, "connected": True}
    assert rig.svc.store.get("device_policy") == {addr(2): "off"} and rig.bus.props_of(2)["Blocked"] is True
    assert releases(lms_of(rig.lmses)) == [] and rig.bus.props_of(1)["Connected"]
    m.client.deliver(parts(m, 1)[4], b"OFF")
    assert state(m, 1) == {"enabled": False, "connected": False}
    assert wait(lambda: len(releases(lms_of(rig.lmses))) == 1)     # our own item only
    m.client.deliver(parts(m, 1)[4], b"ON")
    assert state(m, 1) == {"enabled": True, "connected": False}    # nothing connects by itself
    assert not [c for c in rig.bus.calls if c[2] == "Connect"]


def test_a_stored_command_never_switches_anything_on(rig):
    rig.svc.set_device_enabled(addr(1), False)
    m = with_mqtt(rig.svc, mqtt_allow_devices=True, mqtt_allow_pairing=True)
    m.client.deliver(parts(m, 1)[4], b"ON", retained=True)         # replayed by the broker after a reconnect
    m.client.deliver(f"btbridge/{m.iid}/cmd/pairing", b"ON", retained=True)
    assert rig.svc.store.get("device_policy") == {addr(1): "off"} and not rig.svc.runtime.pairing.is_open()
    m.client.deliver(f"btbridge/{m.iid}/cmd/pairing", b"ON")
    assert rig.svc.runtime.pairing.is_open()
    m.client.deliver(f"btbridge/{m.iid}/cmd/pairing", b"OFF")
    assert not rig.svc.runtime.pairing.is_open()


def test_unknown_ids_bad_values_and_a_switched_off_feature_change_nothing(rig):
    m = with_mqtt(rig.svc, mqtt_allow_devices=True)
    m.client.deliver(f"btbridge/{m.iid}/cmd/device/000000000000", b"OFF")
    m.client.deliver(parts(m, 1)[4], b"TOGGLE")
    assert rig.svc.store.get("device_policy") == {}
    cmd = parts(m, 1)[4]
    rig.svc.store._settings["mqtt_allow_devices"] = False          # switched off, bridge not yet restarted
    m.client.deliver(cmd, b"OFF")
    assert rig.svc.store.get("device_policy") == {}


def test_rename_keeps_the_entity_and_forget_removes_it_after_a_grace_time(rig):
    m = with_mqtt(rig.svc, mqtt_allow_devices=True)
    did, sw, link, st, cmd = parts(m, 1)
    unique = json.loads(m.client.retained_store[sw])["unique_id"]
    rig.svc.set_device_label(addr(1), "Olli")
    assert json.loads(m.client.retained_store[sw])["name"] == "Olli enabled"
    assert json.loads(m.client.retained_store[sw])["unique_id"] == unique
    now = [1000.0]
    m.clock = lambda: now[0]
    assert rig.svc.remove_device(addr(1))
    m.sync_devices()
    assert sw in m.client.retained_store                           # not yet: it could be bluetoothd restarting
    now[0] += mb.REMOVE_AFTER_S
    m.sync_devices()
    assert not {sw, link, st} & set(m.client.retained_store) and parts(m, 2)[1] in m.client.retained_store


def test_an_unavailable_adapter_marks_the_phones_unavailable_and_deletes_nothing(rig):
    m = with_mqtt(rig.svc, mqtt_allow_devices=True)
    now = [1000.0]
    m.clock = lambda: now[0]
    rig.ad.ready = False
    m.sync_devices()
    now[0] += 10 * mb.REMOVE_AFTER_S
    m.sync_devices()
    assert m.client.retained_store[f"btbridge/{m.iid}/devices/availability"] == "offline"
    assert parts(m, 1)[1] in m.client.retained_store and state(m, 1) is not None


def test_entities_left_at_the_broker_from_before_are_cleared(rig):
    m = with_mqtt(rig.svc, mqtt_allow_devices=True)
    now = [1000.0]
    m.clock = lambda: now[0]
    stale = f"homeassistant/switch/{m.iid}/dev_abcabcabcabc/config"
    m.client.retained_store[stale] = "{}"
    m.client.deliver(stale, b"{}", retained=True)                  # what the broker replays on subscribing
    m.sync_devices()
    now[0] += mb.REMOVE_AFTER_S
    m.sync_devices()
    assert stale not in m.client.retained_store and parts(m, 1)[1] in m.client.retained_store


@pytest.mark.parametrize("change", [{"mqtt_allow_devices": False}, {"mqtt_enabled": False}])
def test_switching_the_feature_off_deletes_the_phone_entities_a_restart_keeps_them(rig, change):
    old = with_mqtt(rig.svc, mqtt_allow_devices=True)
    broker = old.client
    old.stop()                                                     # a plain restart
    assert parts(old, 1)[1] in broker.retained_store and state(old, 1) == {"enabled": True, "connected": False}
    m = with_mqtt(rig.svc, mqtt_telemetry_s=301)
    client = m.client
    rig.svc.store.update(change)
    assert phone_topics(client) == []


def test_a_factory_reset_takes_the_phone_entities_with_it(rig):
    m = with_mqtt(rig.svc, mqtt_allow_devices=True)
    rig.svc.restart_requested.set()
    m.stop()
    assert phone_topics(m.client) == []


def test_the_pairing_number_only_while_waiting_never_retained_logged_or_stored(rig):
    rig.svc.store.update({"pairing_mode": "confirm"})
    m = with_mqtt(rig.svc, mqtt_expose_pairing_code=True)
    topic = f"btbridge/{m.iid}/pairing_code"
    codes = lambda: [json.loads(p)["code"] for t, p, r in m.client.sent if t == topic]
    assert codes() == [None]
    cfg = json.loads(m.client.retained_store[f"homeassistant/sensor/{m.iid}/pairing_code/config"])
    assert cfg["expire_after"] == mb.CODE_EXPIRE_S
    rig.svc.open_pairing()
    asking, _ = run_wait(agent(rig.bus, "RequestConfirmation", 7, 4711))
    assert wait(lambda: "004711" in codes())
    assert wait(lambda: json.loads(m.client.retained_store[f"btbridge/{m.iid}/state"])["pairing_request"] is True)
    assert all(r is False for t, p, r in m.client.sent if t == topic)
    assert not any("004711" in str(p) for t, p, r in m.client.sent if t != topic)
    assert "004711" not in json.dumps(rig.svc.diagnostics_bundle()) and "004711" not in json.dumps(rig.svc.store.all())
    assert rig.svc.decide_pairing(rig.svc.pairing_request()["id"], False)       # the owner decides on the web page
    asking.join(3)
    assert wait(lambda: codes()[-1] is None)
    assert not any("004711" in line for line in rig.logs) and not any("004711" in x for _, x in rig.svc.logs.recent(500))
    assert not any(t.startswith(f"btbridge/{m.iid}/cmd/") and "code" in t for t in m.client.kw["subscriptions"])


def test_the_number_is_cleared_on_reconnect_and_not_sent_without_the_opt_in(rig):
    rig.svc.store.update({"pairing_mode": "confirm"})
    m = with_mqtt(rig.svc)
    rig.svc.open_pairing()
    asking, _ = run_wait(agent(rig.bus, "RequestConfirmation", 7, 4711))
    assert wait(lambda: rig.svc.pairing_request() is not None)
    time.sleep(1.2)
    assert not any("004711" in str(p) for t, p, r in m.client.sent)
    m2 = with_mqtt(rig.svc, mqtt_expose_pairing_code=True)
    assert wait(lambda: any("004711" in str(p) for t, p, r in m2.client.sent))
    rig.svc.decide_pairing(rig.svc.pairing_request()["id"], False)
    asking.join(3)
    m2._on_connect()
    last = [p for t, p, r in m2.client.sent if t.endswith("/pairing_code")][-1]
    assert json.loads(last)["code"] is None
