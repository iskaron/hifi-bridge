"""The appliance's service user against a SYSTEM-style PipeWire: daemon under another user, socket ``pipewire:pipewire`` 0660.

Users, groups, unit environment and socket mode come from the repository's own files (and, for the PipeWire package's part, from
the values Buildroot 2026.02 installs, verified in the built image). Needs root in the container; PipeWire 1.x + WirePlumber 0.5
(the image ships 1.2.8). INTEGRATION real PipeWire tools; SIMULATED source node (null source), no BlueZ, no Pi.
Hardware finding 2026-12-14: without the ``pipewire`` group ``pw-dump`` exits 255 and no audio is ever captured."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

import pytest
from conftest import _pipewire_major

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
PW_UID, PW_GID, AUDIO_GID, BT_GID, BRIDGE = 102, 103, 29, 112, 990
BTLOG_GID = 993                           # hifi-btlog: reads the Bluetooth link diagnostics of hifi-btevents (os/.../hifi-bridge.mk)
SOCKET_MODE = 0o660                       # Buildroot 2026.02 pipewire.socket: SocketUser/Group=pipewire, SocketMode=0660
NODE = "bluez_input.11_22_33_44_55_66"
pytestmark = pytest.mark.skipif(os.geteuid() != 0 or _pipewire_major() < 1, reason="needs root and PipeWire 1.x (as on the image)")


def read(path):
    with open(os.path.join(ROOT, path)) as fh:
        return fh.read()


def unit(key):
    return re.findall(rf"^{key}=(.*)$", read("packaging/systemd/hifi-bridge.service"), re.M)


def service_env() -> dict:
    env = dict(kv.split("=", 1) for line in unit("Environment") for kv in line.split())
    return {**env, "PATH": os.environ["PATH"], "PYTHONPATH": os.path.join(ROOT, "bridge")}


def service_groups() -> list[int]:
    gids = {"pipewire": PW_GID, "audio": AUDIO_GID, "bluetooth": BT_GID, "hifi-btlog": BTLOG_GID}
    return [gids[g] for line in unit("SupplementaryGroups") for g in line.split()]


def test_image_user_and_unit_name_the_same_groups():
    users = re.search(r"^\thifi-bridge 990 hifi-bridge 990 \S+ \S+ - (\S+) ", read("os/br2-external/package/hifi-bridge/hifi-bridge.mk"), re.M)
    in_unit = " ".join(unit("SupplementaryGroups")).split()
    assert sorted(users.group(1).split(",")) == sorted(in_unit) and "pipewire" in in_unit


@pytest.fixture(scope="module")
def system_pipewire():
    run = "/run/pipewire"                                        # the image's real path (PIPEWIRE_RUNTIME_DIR)
    if os.path.exists(run):
        pytest.skip(f"{run} exists: this is not a disposable container")
    base = tempfile.mkdtemp(prefix="syspw-")
    os.chmod(base, 0o755)
    conf = os.path.join(base, "config")
    os.makedirs(os.path.join(conf, "pipewire", "pipewire.conf.d"))
    os.mkdir(run)
    with open(os.path.join(conf, "pipewire", "pipewire.conf.d", "50-source.conf"), "w") as fh:
        fh.write('context.objects = [ { factory = adapter args = { factory.name = support.null-audio-sink node.name = "%s" '
                 'media.class = Audio/Source/Virtual audio.position = [ FL FR ] object.linger = true } } ]\n' % NODE)
    os.chown(run, PW_UID, PW_GID)
    env = {"PATH": os.environ["PATH"], "HOME": run, "PIPEWIRE_RUNTIME_DIR": run, "XDG_CONFIG_HOME": conf, "XDG_STATE_HOME": run}
    who = {"user": PW_UID, "group": PW_GID, "extra_groups": [AUDIO_GID]}
    procs = []

    def start(argv, extra=None):
        log = open(os.path.join(base, os.path.basename(argv[0]) + ".log"), "wb")
        procs.append(subprocess.Popen(argv, env={**env, **(extra or {})}, stdin=subprocess.DEVNULL, stdout=log, stderr=log, **who))
        log.close()

    try:
        bus = "unix:path=" + os.path.join(run, "bus")            # WirePlumber wants a system bus; no BlueZ on it
        start(["dbus-daemon", "--session", "--nofork", "--address=" + bus])
        start(["pipewire"])
        socket = os.path.join(run, "pipewire-0")
        end = time.monotonic() + 15
        while not os.path.exists(socket):
            assert time.monotonic() < end, "pipewire did not create its socket"
            time.sleep(0.1)
        os.chmod(socket, SOCKET_MODE)                             # what systemd socket activation does on the image
        start(["wireplumber", "-p", "main-systemwide"], {"DBUS_SYSTEM_BUS_ADDRESS": bus, "DBUS_SESSION_BUS_ADDRESS": bus})
        yield run
    finally:
        for p in reversed(procs):
            p.terminate()
        for p in procs:
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait(5)
        shutil.rmtree(base, ignore_errors=True)
        shutil.rmtree(run, ignore_errors=True)


PROBE = """
import json, sys, time
from btbridge.adapters.bluez.pcm import PipeWireCapture, choose_capture, probe_audio_stack
end = time.monotonic() + 15
ok, why = probe_audio_stack()
while not ok and time.monotonic() < end and "Permission denied" not in why:
    time.sleep(0.5); ok, why = probe_audio_stack()
name, argv_for = choose_capture()
got = []
cap = PipeWireCapture(lambda a: argv_for(sys.argv[1]), retry_s=0.3)
cap.start("x", got.append)
time.sleep(4.0)
status = cap.status()
cap.stop()
print(json.dumps({"ok": ok, "why": why, "tool": name, "bytes": sum(map(len, got)), "status": status}))
"""


def as_service(groups: list[int]) -> dict:
    r = subprocess.run([sys.executable, "-c", PROBE, NODE], env=service_env(), user=BRIDGE, group=BRIDGE, extra_groups=groups,
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout.strip().splitlines()[-1])


def test_without_the_pipewire_group_the_hardware_failure_is_reproduced_and_reported(system_pipewire):
    res = as_service([g for g in service_groups() if g != PW_GID])
    assert not res["ok"] and "exit status 255" in res["why"] and "Permission denied" in res["why"], res
    assert res["bytes"] == 0, res


def test_the_service_user_as_configured_reaches_pipewire_and_captures(system_pipewire):
    res = as_service(service_groups())
    assert res["ok"], res
    assert res["bytes"] > 44100 * 4, res                          # more than a second of (silent) PCM from the source node
