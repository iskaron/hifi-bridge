"""The kernel's BlueZ management (mgmt) event stream: the only place that says WHY a link ended.

Source of truth: BlueZ ``doc/mgmt.rst`` (Mgmt API). An event is ``u16 code, u16 controller index, u16 parameter length`` (little
endian) followed by the parameters. Only four events are read, and only the fields below; everything else (in particular the events
that carry a pairing number or a key: PIN Code Request, User Confirmation Request, User Passkey Request/Notify, New Link Key,
New Long Term Key, ...) is counted and thrown away without looking at its parameters.

``reason`` of Device Disconnected is the kernel's classification, not the raw HCI error: 0 unspecified, 1 connection timeout (link
lost), 2 terminated by the local host, 3 terminated by the remote host, 4 authentication failure, 5 local host suspend. The raw HCI
code is only available in a Connect Failed event (its ``status``).

EVIDENCE LABEL: parsing is UNIT-tested with hand-built frames written from the document above. A real controller has not been
observed yet (hardware-pending, docs/BT_LINK_DIAGNOSTICS.md).
"""
from __future__ import annotations

import socket
import struct

AF_BLUETOOTH, BTPROTO_HCI, HCI_DEV_NONE, HCI_CHANNEL_CONTROL = 31, 1, 0xFFFF, 3   # linux/bluetooth.h, hci.h

EV_DEVICE_CONNECTED, EV_DEVICE_DISCONNECTED, EV_CONNECT_FAILED, EV_AUTH_FAILED = 0x000B, 0x000C, 0x000D, 0x0011
HEADER = struct.Struct("<HHH")
MAX_PACKET = 1024

ADDRESS_TYPES = {0: "bredr", 1: "le_public", 2: "le_random"}
REASONS = {0: "unspecified", 1: "timeout", 2: "local_host", 3: "remote_host", 4: "auth_failure", 5: "local_suspend"}
# who ended it, as far as the kernel's classification says (a verdict about the bridge needs the bridge's own timeline)
REASON_MEANING = {
    "timeout": "link lost: nothing was received from the other side until the supervision timeout",
    "local_host": "ended by this host (kernel/BlueZ/a local program), not by the other device",
    "remote_host": "ended by the remote device",
    "auth_failure": "ended because authentication failed",
    "local_suspend": "ended by this host because it suspends",
    "unspecified": "the kernel gave no reason",
}
# HCI status codes that matter for a failed connection attempt (Bluetooth Core, Vol 1 Part F); others are shown as hex
HCI_STATUS = {0x04: "page timeout", 0x05: "authentication failure", 0x06: "PIN or key missing", 0x08: "connection timeout",
              0x0D: "rejected, limited resources", 0x0E: "rejected, security reasons", 0x0F: "rejected, unacceptable address",
              0x10: "connection accept timeout", 0x13: "remote user terminated", 0x14: "remote low resources",
              0x15: "remote powering off", 0x16: "local host terminated", 0x3E: "connection failed to be established"}


def _address(raw: bytes) -> str:
    return ":".join(f"{b:02X}" for b in reversed(raw))          # the wire order is little endian


def parse_packet(packet: bytes) -> dict | None:
    """One management packet -> a small record, or None for everything that is not one of the four events (or is malformed)."""
    if len(packet) < HEADER.size:
        return None
    code, index, length = HEADER.unpack_from(packet)
    body = packet[HEADER.size:HEADER.size + length]
    if len(body) != length or code not in (EV_DEVICE_CONNECTED, EV_DEVICE_DISCONNECTED, EV_CONNECT_FAILED, EV_AUTH_FAILED):
        return None
    if len(body) < 7:
        return None
    rec = {"controller": index, "address": _address(body[:6]), "address_type": ADDRESS_TYPES.get(body[6], f"type{body[6]}")}
    if code == EV_DEVICE_CONNECTED:
        rec["event"] = "connected"                 # flags and the EIR data are not read
    elif code == EV_DEVICE_DISCONNECTED:
        if len(body) < 8:
            return None
        rec.update(event="disconnected", reason=body[7], reason_name=REASONS.get(body[7], f"unknown({body[7]})"))
    else:
        if len(body) < 8:
            return None
        rec.update(event="connect_failed" if code == EV_CONNECT_FAILED else "auth_failed", status=body[7],
                   status_name=HCI_STATUS.get(body[7], f"0x{body[7]:02X}"))
    return rec


def open_mgmt(sock_factory=socket.socket, bind=None):
    """A passive listener on the management channel. Needs CAP_NET_ADMIN (the kernel delivers these events to trusted sockets only).
    NOTHING is ever sent on it: no command, so it cannot change the adapter. ``bind`` is replaceable for tests."""
    s = sock_factory(AF_BLUETOOTH, socket.SOCK_RAW | getattr(socket, "SOCK_CLOEXEC", 0), BTPROTO_HCI)
    try:
        (bind or _bind_control)(s)
    except BaseException:
        s.close()
        raise
    return s


def _bind_control(s) -> None:
    """Python's bind() cannot name the channel, so the C call is made directly (struct sockaddr_hci: family, dev, channel)."""
    import ctypes
    libc = ctypes.CDLL(None, use_errno=True)
    addr = struct.pack("<HHH", AF_BLUETOOTH, HCI_DEV_NONE, HCI_CHANNEL_CONTROL)
    buf = ctypes.create_string_buffer(addr, len(addr))
    if libc.bind(s.fileno(), buf, len(addr)) != 0:
        e = ctypes.get_errno()
        raise OSError(e, f"bind(HCI_CHANNEL_CONTROL): errno {e}")
