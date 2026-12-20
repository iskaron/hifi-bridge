"""Optional generic UPnP/DLNA MediaRenderer backend (docs/DLNA_BACKEND.md). Off by default; nothing here runs unless the owner
selected it. Standard AVTransport only: no vendor extensions, no transcoding, no sync of its own."""

# The renderer search (ssdp.py) sends its M-SEARCH from this ONE fixed local port. Renderers answer by unicast to it - from any source
# port (the Yamaha RX-V575 answers from 3911, not 1900) - and such an answer matches no conntrack entry of the multicast request, so the
# device firewall (net/netrender.nftables) accepts UDP to exactly this port, from local IPv4 networks only. Kept here, import-light,
# because the network agent renders the firewall without loading the DLNA code. Searches run one at a time (the port is bound once).
SSDP_REPLY_PORT = 1902
SSDP_REPLY_SOURCES = ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "169.254.0.0/16")
