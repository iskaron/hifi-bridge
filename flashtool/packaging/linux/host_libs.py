"""Libraries the Linux package must take from the HOST, never bundle.

The application loads code from the host into its own process: GIO modules (GVFS, dconf), the GTK platform theme with its Pango, and the
graphics drivers. That code is built against the host's libraries. An older bundled copy wins over the host's (the bootloader puts the
package folder first) and the host's code then fails on a missing symbol:
  * libpangoft2: undefined symbol FcConfigSetDefaultSubstitute          (bundled fontconfig)
  * libgvfscommon.so: undefined symbol g_variant_builder_init_static    (bundled GLib/GIO, so GVFS cannot be loaded)
So the whole GLib/GTK stack and what libgio pulls in comes from the desktop system. Used by the .spec and checked on the built package.
"""
import os
import sys

# The name up to ".so" (libgtk-3 matches libgtk-3.so.0, but not a different library that merely starts with the same letters).
HOST_LIBS = frozenset((
    "libfontconfig", "libfreetype",
    "libglib-2.0", "libgio-2.0", "libgobject-2.0", "libgmodule-2.0", "libgthread-2.0",
    "libgtk-3", "libgdk-3", "libgdk_pixbuf-2.0", "libatk-1.0", "libatk-bridge-2.0", "libatspi",
    "libpango-1.0", "libpangocairo-1.0", "libpangoft2-1.0", "libcairo", "libcairo-gobject", "libpixman-1", "libepoxy",
    "libharfbuzz", "libfribidi", "libthai", "libdatrie", "libgraphite2",
    "libmount", "libblkid", "libselinux", "libpcre2-8",
    "libdbus-1", "libsystemd",       # the host's GTK accessibility bridge (libatspi) links the host's libdbus
))


def is_host_lib(path: str) -> bool:
    name = os.path.basename(path)
    return ".so" in name and name.split(".so", 1)[0] in HOST_LIBS


def bundled_host_libs(root: str) -> list[str]:
    """Every host library found anywhere inside a built package (relative paths, sorted)."""
    return sorted(os.path.relpath(os.path.join(d, f), root) for d, _, files in os.walk(root) for f in files if is_host_lib(f))


if __name__ == "__main__":          # build.sh: host_libs.py <package directory>
    found = bundled_host_libs(sys.argv[1])
    if found:
        sys.exit("host libraries must not be bundled: " + ", ".join(found))
    print("host libraries: none bundled")
