"""UNIT: the BlueZ management event parser (frames hand-built from BlueZ doc/mgmt.rst - SIMULATED; no controller was observed)."""
import socket
import struct

import pytest

from btbridge.diag import mgmt


def frame(code, index, body):
    return struct.pack("<HHH", code, index, len(body)) + body


def addr_bytes(a):                       # the wire order is little endian
    return bytes(int(x, 16) for x in reversed(a.split(":")))


A = "AA:BB:CC:DD:EE:01"


def test_disconnected_reasons_are_named():
    for code, name in [(0, "unspecified"), (1, "timeout"), (2, "local_host"), (3, "remote_host"), (4, "auth_failure"), (5, "local_suspend")]:
        r = mgmt.parse_packet(frame(mgmt.EV_DEVICE_DISCONNECTED, 0, addr_bytes(A) + bytes([0, code])))
        assert r == {"controller": 0, "address": A, "address_type": "bredr", "event": "disconnected", "reason": code, "reason_name": name}


def test_unknown_reason_is_kept_as_unknown_not_guessed():
    r = mgmt.parse_packet(frame(mgmt.EV_DEVICE_DISCONNECTED, 1, addr_bytes(A) + bytes([1, 99])))
    assert r["reason_name"] == "unknown(99)" and r["address_type"] == "le_public" and r["controller"] == 1
    assert mgmt.REASON_MEANING.get(r["reason_name"], "") == ""


def test_connected_reads_only_the_address():
    body = addr_bytes(A) + bytes([0]) + struct.pack("<IH", 0xFFFFFFFF, 4) + b"\x03\x03\x0b\x11"
    r = mgmt.parse_packet(frame(mgmt.EV_DEVICE_CONNECTED, 0, body))
    assert r == {"controller": 0, "address": A, "address_type": "bredr", "event": "connected"}


def test_connect_failed_keeps_the_raw_hci_status():
    r = mgmt.parse_packet(frame(mgmt.EV_CONNECT_FAILED, 0, addr_bytes(A) + bytes([0, 0x08])))
    assert r["event"] == "connect_failed" and r["status"] == 8 and r["status_name"] == "connection timeout"
    r = mgmt.parse_packet(frame(mgmt.EV_AUTH_FAILED, 0, addr_bytes(A) + bytes([0, 0x77])))
    assert r["event"] == "auth_failed" and r["status_name"] == "0x77"


@pytest.mark.parametrize("code", [0x000F, 0x0010, 0x0014, 0x0015, 0x000E, 0x0009, 0x000A, 0x0001, 0x0002, 0x0018, 0x0020])
def test_every_other_event_is_dropped_unread(code):
    """User Confirmation Request / Passkey Notify / PIN Code Request / New Link Key / ... carry numbers or keys: never parsed."""
    secret = struct.pack("<I", 123456)
    assert mgmt.parse_packet(frame(code, 0, addr_bytes(A) + bytes([0]) + secret + b"\x01" * 16)) is None


@pytest.mark.parametrize("packet", [b"", b"\x0c\x00", frame(mgmt.EV_DEVICE_DISCONNECTED, 0, b"\x00" * 5),
                                    frame(mgmt.EV_DEVICE_DISCONNECTED, 0, addr_bytes(A) + bytes([0])),
                                    frame(mgmt.EV_CONNECT_FAILED, 0, addr_bytes(A) + bytes([0])),
                                    struct.pack("<HHH", mgmt.EV_DEVICE_DISCONNECTED, 0, 40) + b"\x00" * 8])
def test_malformed_packets_are_dropped_not_raised(packet):
    assert mgmt.parse_packet(packet) is None


def test_trailing_garbage_beyond_the_declared_length_is_ignored():
    r = mgmt.parse_packet(frame(mgmt.EV_DEVICE_DISCONNECTED, 0, addr_bytes(A) + bytes([0, 3])) + b"\xff" * 20)
    assert r["reason_name"] == "remote_host"


class Guarded:
    """A socket that fails the test if anything is ever SENT on it."""

    def __init__(self, *a):
        self.closed, self.bound = False, False

    def send(self, *a, **k):
        raise AssertionError("the collector must never send on the management socket")
    sendto = sendmsg = sendall = send

    def close(self):
        self.closed = True


def test_open_mgmt_binds_and_sends_nothing():
    made = []

    def factory(*a):
        s = Guarded(*a)
        made.append((a, s))
        return s
    s = mgmt.open_mgmt(sock_factory=factory, bind=lambda sock: setattr(sock, "bound", True))
    assert s.bound and made[0][0][0] == 31 and made[0][0][2] == 1       # AF_BLUETOOTH, BTPROTO_HCI


def test_open_mgmt_closes_the_socket_when_bind_is_refused():
    made = []

    def factory(*a):
        made.append(Guarded())
        return made[0]

    def refuse(sock):
        raise PermissionError(1, "Operation not permitted")
    with pytest.raises(PermissionError):
        mgmt.open_mgmt(sock_factory=factory, bind=refuse)
    assert made[0].closed


def test_the_module_source_never_sends():
    import inspect
    src = inspect.getsource(mgmt) + inspect.getsource(__import__("btbridge.diag.collector", fromlist=["x"]))
    for word in (".send(", ".sendto(", ".sendall(", ".sendmsg("):
        assert word not in src
