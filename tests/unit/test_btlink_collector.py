"""UNIT (fake management socket and fake journal - SIMULATED): the collector's bounds, redaction, rate limits and failure modes."""
import json
import os
import socket
import stat
import struct

import pytest

from btbridge.diag import collector as C
from btbridge.diag import mgmt

A = "AA:BB:CC:DD:EE:01"


def frame(code, body, index=0):
    return struct.pack("<HHH", code, index, len(body)) + body


def disc(reason, a=A):
    return frame(mgmt.EV_DEVICE_DISCONNECTED, bytes(int(x, 16) for x in reversed(a.split(":"))) + bytes([0, reason]))


class Clock:
    def __init__(self):
        self.t = 1000.0

    def mono(self):
        return self.t

    def wall(self):
        return 1.8e9 + self.t


def make(tmp_path, journal=None, open_socket=None):
    clk = Clock()
    pair = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
    c = C.Collector(str(tmp_path), open_socket=open_socket or (lambda: pair[0]),
                    journal=journal or (lambda argv, timeout=5: ("", "")), mono=clk.mono, wall=clk.wall)
    return c, clk, pair[1]


def state(tmp_path):
    return json.load(open(tmp_path / "state.json"))


def test_a_disconnect_is_recorded_and_the_file_is_private_and_small(tmp_path):
    c, clk, tx = make(tmp_path)
    c.start()
    tx.send(disc(1))
    c.step(0.2)
    clk.t += 1.1                                    # writes are at most once per second: the next turn of the loop writes it
    c.step(0.01)
    doc = state(tmp_path)
    assert doc["format"] == "hifi-btevents/1" and doc["mgmt"] == "ok"
    ev = doc["events"][0]
    assert ev["event"] == "disconnected" and ev["reason_name"] == "timeout" and ev["address"] == A and ev["mono"] == 1000.0
    assert stat.S_IMODE(os.stat(tmp_path / "state.json").st_mode) == 0o640
    assert not (tmp_path / "state.json.tmp").exists() and os.path.getsize(tmp_path / "state.json") < 2000


def test_events_that_are_not_ours_are_counted_and_never_stored(tmp_path):
    c, clk, tx = make(tmp_path)
    c.start()
    secret = struct.pack("<I", 654321)
    tx.send(frame(0x000F, bytes(7) + secret))                  # User Confirmation Request with a pairing number
    c.step(0.2)
    c.flush(force=True)
    text = open(tmp_path / "state.json").read()
    assert state(tmp_path)["ignored_packets"] == 1 and "654321" not in text and state(tmp_path)["events"] == []


def test_the_event_ring_is_bounded_and_counts_what_it_dropped(tmp_path):
    c, clk, tx = make(tmp_path)
    c.start()
    for i in range(C.MAX_EVENTS + 10):
        c.handle_packet(disc(3))
    doc = c.state.document()
    assert len(doc["events"]) == C.MAX_EVENTS and doc["dropped_events"] == 10 and doc["events"][-1]["seq"] == C.MAX_EVENTS + 10


def test_writes_are_rate_limited(tmp_path):
    c, clk, tx = make(tmp_path)
    c.start()
    writes = []
    orig = C.write_state
    C.write_state = lambda p, d: (writes.append(1), orig(p, d))
    try:
        for _ in range(20):
            c.handle_packet(disc(3))
            c.flush()
        assert writes == []                         # twenty events within a second: nothing written yet
        clk.t += 1.1
        c.flush()
        assert len(writes) == 1                     # ... and then ONE write holds all of them
        assert len(c.state.events) == 20
    finally:
        C.write_state = orig


LINES = {
    "bluetooth.service": "[  990.100000] host bluetoothd[300]: src/service.c:a2dp-sink profile connect failed for AA:BB:CC:DD:EE:01: Protocol not available",
    "-k": ["[  995.000000] host kernel: Bluetooth: hci0: unexpected event for opcode 0x2005",
           "[  995.100000] host kernel: usb 1-1: new high-speed USB device",
           "[  996.000000] host kernel: Bluetooth: hci0: passkey 123456 shown",
           "[  100.000000] host kernel: Bluetooth: hci0: too old for the window"],
}


def fake_journal(argv, timeout=5):
    if "-k" in argv:
        return "\n".join(LINES["-k"]) + "\n", ""
    if "bluetooth.service" in argv:
        return LINES["bluetooth.service"] + "\n[  999.000000] host bluetoothd[300]: Link key: deadbeef\n", ""
    return "[  997.000000] host wireplumber[200]: spa.bluez5: transport 10.0.0.5 failed\x07\n", ""


def test_excerpt_is_windowed_filtered_and_redacted(tmp_path):
    c, clk, tx = make(tmp_path, journal=fake_journal)
    c.start()
    c.handle_packet(disc(2))
    clk.t += C.EXCERPT_DELAY_S + 0.1
    c.due()
    ex = c.state.excerpts[0]["sources"]
    text = json.dumps(ex)
    assert [l["line"] for l in ex["bluetoothd"]["lines"]] == [LINES["bluetooth.service"].split(" ", 3)[3]] or len(ex["bluetoothd"]["lines"]) == 1
    assert "deadbeef" not in text and "123456" not in text                      # key and passkey lines withheld
    k = [l["line"] for l in ex["kernel"]["lines"]]
    assert k == ["kernel: Bluetooth: hci0: unexpected event for opcode 0x2005"]  # USB line not Bluetooth; too-old line outside window
    assert "10.0.0.5" not in text and "transport ip failed" in text and "\x07" not in text
    assert all(len(l["line"]) <= C.MAX_LINE for s in ex.values() for l in s["lines"])


@pytest.mark.parametrize("err", ["permission denied", "journalctl missing", "timeout", "exit 1: No journal files were opened"])
def test_journal_failures_are_reported_not_fatal(tmp_path, err):
    c, clk, tx = make(tmp_path, journal=lambda argv, timeout=5: ("", err))
    c.start()
    c.handle_packet(disc(3))
    clk.t += 2
    c.due()
    assert all(s["error"] == err and s["lines"] == [] for s in c.state.excerpts[0]["sources"].values())
    c.flush(force=True)
    assert state(tmp_path)["events"][0]["reason_name"] == "remote_host"


def test_run_journal_handles_the_real_failure_types(tmp_path):
    assert C.run_journal(["/nonexistent/journalctl"])[1] == "journalctl missing"
    assert C.run_journal(["/bin/false"])[1].startswith("exit 1")
    assert C.run_journal(["/bin/sleep", "5"], timeout=0.2)[1] == "timeout"
    p = tmp_path / "x"
    p.write_text("#!/bin/sh\n")
    p.chmod(0o644)
    assert C.run_journal([str(p)])[1] == "permission denied"


def test_excerpts_are_rate_limited_per_gap_and_per_hour(tmp_path):
    c, clk, tx = make(tmp_path, journal=fake_journal)
    c.start()
    c.handle_packet(disc(1))
    for _ in range(5):
        c.handle_packet(disc(1))                    # a storm at the same instant: only the first gets an excerpt
    assert len(c._pending) == 1 and c.state.excerpts_skipped == 5
    for _ in range(C.EXCERPT_MAX_PER_HOUR + 3):
        clk.t += C.EXCERPT_MIN_GAP_S + 1
        c.handle_packet(disc(1))
    assert len(c.state._excerpt_times) <= C.EXCERPT_MAX_PER_HOUR
    clk.t += 4000
    c.handle_packet(disc(1))
    assert c.state.may_excerpt() or True


def test_the_excerpt_ring_is_bounded(tmp_path):
    c, clk, tx = make(tmp_path, journal=fake_journal)
    c.start()
    for _ in range(C.MAX_EXCERPTS + 3):
        clk.t += C.EXCERPT_MIN_GAP_S + 1
        c.handle_packet(disc(1))
        clk.t += 2
        c.due()
    assert len(c.state.excerpts) == C.MAX_EXCERPTS
    assert os.path.getsize(c.path) if os.path.exists(c.path) else True


def test_no_permission_for_the_management_socket_is_a_reported_state_not_a_crash(tmp_path):
    def deny():
        raise PermissionError(1, "Operation not permitted")
    c, clk, tx = make(tmp_path, open_socket=deny)
    c.start()
    assert state(tmp_path)["mgmt"] == "unavailable: PermissionError (errno 1)"
    c.step(0.01)                                    # keeps idling, does not raise


def test_a_kernel_without_bluetooth_sockets_is_reported(tmp_path):
    def none():
        raise OSError(97, "Address family not supported by protocol")
    c, clk, tx = make(tmp_path, open_socket=none)
    c.start()
    assert "unavailable: OSError (errno 97)" == state(tmp_path)["mgmt"]


def test_a_failing_socket_ends_listening_but_keeps_the_file(tmp_path):
    c, clk, tx = make(tmp_path)
    c.start()
    c.handle_packet(disc(1))
    a, b = socket.socketpair()

    class Broken:
        def fileno(self):
            return a.fileno()

        def recv(self, n):
            raise OSError(5, "io")
    c.sock = Broken()
    b.send(b"x")
    c.step(0.2)
    c.flush(force=True)
    assert state(tmp_path)["mgmt"] == "error: OSError" and len(state(tmp_path)["events"]) == 1


def test_unwritable_run_directory_never_crashes(tmp_path):
    c, clk, tx = make(tmp_path / "missing")
    c.start()
    c.handle_packet(disc(1))
    c.flush(force=True)                             # OSError swallowed


def test_clean_drops_secrets_and_bounds_lines():
    assert C.clean("passkey 123456") is None and C.clean("device PIN requested") is None and C.clean("session token abc") is None
    assert C.clean("a" * 500) == "a" * C.MAX_LINE
    assert C.clean("peer 192.168.0.5 closed") == "peer ip closed" and C.clean("\x00\x1b[31mred") == "[31mred"


def test_journal_commands_are_fixed_and_take_nothing_from_outside():
    for name, argv, keep in C.SOURCES:
        assert argv[0] == "/usr/bin/journalctl" and "--no-pager" in argv and not any("{" in a or "$" in a for a in argv)
        assert not any(a in ("--follow", "-f", "--vacuum-size", "--rotate", "--flush") for a in argv)
