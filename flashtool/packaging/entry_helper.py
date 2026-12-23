"""PyInstaller entry of the privileged write helper ``hififlash-helper`` (no Qt; started elevated by the GUI only for the write job)."""
from hififlash.frozen import restore_library_path
from hififlash.helper.__main__ import run_and_exit

restore_library_path()                 # before anything is started (hififlash/frozen.py)
run_and_exit()
