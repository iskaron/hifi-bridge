"""UNIT: the port helper of the entry-point tests (a release-then-rebind race failed CI on 2026-12-14)."""
from btkit.ports import free_port


def test_ports_lie_outside_the_range_the_kernel_hands_out():
    with open("/proc/sys/net/ipv4/ip_local_port_range") as fh:
        low, high = map(int, fh.read().split())
    for _ in range(50):
        p = free_port()
        assert not low <= p <= high
