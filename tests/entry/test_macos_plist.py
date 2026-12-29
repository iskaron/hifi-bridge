"""The macOS bundle must be a foreground app (beta.1 shipped LSBackgroundOnly=true: no menu bar, no Cmd-Tab, no Cmd-Q)."""
import importlib.util
import pathlib
import plistlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
MACOS = ROOT / "flashtool/packaging/macos"
spec = importlib.util.spec_from_file_location("check_plist", MACOS / "check_plist.py")
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)

GOOD = {"CFBundleExecutable": "hifi-bridge-flash", "LSBackgroundOnly": False, "LSUIElement": False}


def plist(tmp_path, value):
    path = tmp_path / "Info.plist"
    path.write_bytes(plistlib.dumps(value))
    return str(path)


def test_a_foreground_bundle_passes(tmp_path):
    assert tool.check(plist(tmp_path, GOOD)) == []


@pytest.mark.parametrize("key,value", [("LSBackgroundOnly", True), ("LSUIElement", True), ("LSBackgroundOnly", None),
                                       ("LSUIElement", "0"), ("CFBundleExecutable", "hififlash-helper")])
def test_anything_else_fails(tmp_path, key, value):
    info = {**GOOD, key: value}
    if value is None:
        del info[key]
    assert [line.split()[0] for line in tool.check(plist(tmp_path, info))] == [key]


def test_the_spec_overrides_pyinstaller_and_keeps_the_helper_a_console_program():
    text = (ROOT / "flashtool/packaging/hifi-bridge-flash.spec").read_text()
    assert '"LSBackgroundOnly": False' in text and '"LSUIElement": False' in text
    assert 'name="hififlash-helper", console=True' in text and 'name="hifi-bridge-flash", console=False' in text


def test_the_build_script_checks_the_finished_plist():
    assert 'check_plist.py" "$APP/Contents/Info.plist"' in (MACOS / "build.sh").read_text()
