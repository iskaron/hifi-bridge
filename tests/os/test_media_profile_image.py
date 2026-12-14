"""UNIT (fake root file system): the image must start the appliance MP3-only and carry the encoder (DECISIONS #155)."""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "os", "tools"))
import image_check  # noqa: E402


def results(tmp_path, exec_args, lame):
    unit = tmp_path / "usr/lib/systemd/system/hifi-bridge.service"
    unit.parent.mkdir(parents=True)
    unit.write_text(f"[Service]\nExecStart=/usr/bin/python3 -m btbridge.appliance {exec_args}\n")
    if lame:
        (tmp_path / "usr/bin").mkdir()
        (tmp_path / "usr/bin/lame").write_text("")
        (tmp_path / "usr/bin/lame").chmod(0o755)
    report = image_check.Report()                     # the real one: a stand-in once hid a wrong method name
    image_check.check_media_profile(report, str(tmp_path))
    return {c["id"]: c["status"] == "PASS" for c in report.checks}

@pytest.mark.parametrize("args,lame,expected", [
    ("--data /d --mp3-only --updates rauc", True, (True, True)),
    ("--data /d --updates rauc", True, (False, True)),
    ("--data /d --mp3-only --updates rauc", False, (True, False)),
])
def test_media_profile_check(tmp_path, args, lame, expected):
    r = results(tmp_path, args, lame)
    assert (r["media.mp3-only"], r["media.mp3-encoder"]) == expected
