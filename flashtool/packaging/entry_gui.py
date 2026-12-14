"""PyInstaller entry of the GUI executable ``hifi-bridge-flash`` (unprivileged)."""
import sys

from hififlash.frozen import restore_library_path
from hififlash.gui.app import main

restore_library_path()                 # before anything is started (hififlash/frozen.py)

sys.exit(main())
