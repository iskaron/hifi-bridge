"""Bluetooth link diagnostics: why and by whom a phone's link ended. Observation only; nothing here acts on a device.

  mgmt.py      parser for the kernel's BlueZ management events (Device Connected/Disconnected, Connect Failed, Authentication Failed)
  collector.py the small separate service that listens to them and keeps bounded journal excerpts (docs/BT_LINK_DIAGNOSTICS.md)
  timeline.py  the bridge's own bounded timeline, reading the collector's file, and the correlation shown in the diagnostics export
"""
