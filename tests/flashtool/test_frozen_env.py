"""UNIT: a packaged build must not pass its bundled library folder on to the system programs it starts (lsblk, umount, pkexec)."""
import os

import pytest

from hififlash.frozen import restore_library_path

PACKAGING = os.path.join(os.path.dirname(__file__), "..", "..", "flashtool", "packaging")


@pytest.mark.parametrize("before, after", [
    ({"LD_LIBRARY_PATH": "/app/_internal"}, {}),
    ({"LD_LIBRARY_PATH": "/app/_internal:/mine", "LD_LIBRARY_PATH_ORIG": "/mine"}, {"LD_LIBRARY_PATH": "/mine"}),
    ({}, {}),
])
def test_the_users_library_path_is_restored(before, after):
    env = dict(before)
    restore_library_path(env, frozen=True, platform="linux")
    assert env == after


def test_a_source_checkout_and_other_platforms_are_left_alone():
    for frozen, platform in ((False, "linux"), (True, "darwin")):
        env = {"LD_LIBRARY_PATH": "/x"}
        restore_library_path(env, frozen=frozen, platform=platform)
        assert env == {"LD_LIBRARY_PATH": "/x"}


@pytest.mark.parametrize("entry", ["entry_gui.py", "entry_helper.py"])
def test_both_entry_points_restore_it_before_main(entry):
    src = open(os.path.join(PACKAGING, entry), encoding="utf-8").read()
    assert 0 < src.index("\nrestore_library_path()") < src.rindex("run_and_exit()" if entry == "entry_helper.py" else "main(")
