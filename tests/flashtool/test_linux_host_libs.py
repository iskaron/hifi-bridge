"""The Linux package leaves the GLib/GTK stack to the host: a bundled, older GLib broke the host's GVFS module
("undefined symbol g_variant_builder_init_static")."""
import os
import pathlib
import subprocess
import sys

import pytest

LINUX = pathlib.Path(__file__).resolve().parents[2] / "flashtool" / "packaging" / "linux"
sys.path.insert(0, str(LINUX))
import host_libs  # noqa: E402


@pytest.mark.parametrize("name", ["libglib-2.0.so.0", "libgio-2.0.so.0", "libgobject-2.0.so.0", "libgmodule-2.0.so.0", "libgthread-2.0.so.0",
                                  "libgtk-3.so.0", "libcairo.so.2", "libmount.so.1", "libfontconfig.so.1", "libfreetype.so.6",
                                  "PySide6/Qt/lib/libglib-2.0.so.0"])
def test_host_libraries_are_recognised(name):
    assert host_libs.is_host_lib(name)


@pytest.mark.parametrize("name", ["libQt6Core.so.6", "libpython3.13.so.1.0", "libcrypto.so.3", "libxkbcommon.so.0", "libglibmm.so.1",
                                  "PySide6/Qt/plugins/platformthemes/libqgtk3.so", "libglib-2.0.txt"])
def test_qt_python_and_crypto_stay_bundled(name):
    assert not host_libs.is_host_lib(name)


def test_check_of_a_built_package(tmp_path):
    (tmp_path / "_internal").mkdir()
    (tmp_path / "_internal" / "libQt6Core.so.6").touch()
    run = lambda: subprocess.run([sys.executable, str(LINUX / "host_libs.py"), str(tmp_path)], capture_output=True, text=True)
    assert run().returncode == 0
    (tmp_path / "_internal" / "libgio-2.0.so.0").touch()
    r = run()
    assert r.returncode == 1 and os.path.join("_internal", "libgio-2.0.so.0") in r.stderr


def test_spec_and_build_script_use_the_list():
    assert "is_host_lib" in (LINUX.parent / "hifi-bridge-flash.spec").read_text(encoding="utf-8")
    assert "host_libs.py" in (LINUX / "build.sh").read_text(encoding="utf-8")
