"""UNIT (fake root file system): every module the bridge imports must exist in the image's own interpreter.

Regression for 0.3.13-dev: the DLNA backend imported `xml.etree`/`xml.sax`, the image had no `xml` package (BR2_PACKAGE_PYTHON3_PYEXPAT
was not set), the service could not start and the update rolled back. The check reads the BUILT rootfs, never the build host's Python."""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "os", "tools"))
import image_check  # noqa: E402

STDLIB = ("os.pyc", "re.pyc", "socket.pyc", "_collections_abc.pyc", "collections/__init__.pyc", "urllib/__init__.pyc",
          "urllib/request.pyc", "site-packages/jeepney/__init__.pyc", "site-packages/jeepney/io/__init__.pyc",
          "site-packages/jeepney/io/threading.pyc")
XML = ("xml/__init__.pyc", "xml/etree/__init__.pyc", "xml/etree/ElementTree.pyc", "xml/sax/__init__.pyc", "xml/sax/saxutils.pyc")


def make_root(tmp_path, stdlib, bridge, builtins=(b"time",), dynload=("select",)):
    lib = tmp_path / "usr/lib/python3.14"
    for rel in stdlib:
        (lib / rel).parent.mkdir(parents=True, exist_ok=True)
        (lib / rel).write_bytes(b"")
    (lib / "lib-dynload").mkdir(parents=True, exist_ok=True)
    for so in dynload:
        (lib / "lib-dynload" / f"{so}.cpython-314-aarch64-linux-gnu.so").write_bytes(b"")
    (tmp_path / "usr/lib/libpython3.14.so.1.0").write_bytes(b"\x00".join(b"PyInit_" + b for b in builtins) + b"\x00")
    pkg = tmp_path / "usr/lib/hifi-bridge/btbridge"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text('__version__ = "0"\n')
    for name, src in bridge.items():
        (pkg / name).parent.mkdir(parents=True, exist_ok=True)
        (pkg / name).write_text(src)
    return str(tmp_path)


def run(root):
    report = image_check.Report()                     # the real one
    image_check.check_bridge_imports(report, root)
    return {c["id"]: c for c in report.checks}


DLNA = {"dlna/netpolicy.py": "import re\nimport urllib.request\nimport xml.etree.ElementTree as ET\n",
        "dlna/backend.py": "from xml.sax.saxutils import escape\nfrom . import netpolicy\nfrom ..core import x\n",
        "service.py": "import os, socket\nimport time\nfrom collections.abc import Callable\nfrom .dlna.backend import escape\n"}


def test_missing_xml_fails_and_names_the_module_and_file(tmp_path):
    r = run(make_root(tmp_path, STDLIB, DLNA))
    c = r["bridge.stdlib-imports"]
    assert c["status"] == "FAIL"
    assert "xml.etree.ElementTree (dlna/netpolicy.py)" in c["detail"] and "xml.sax.saxutils (dlna/backend.py)" in c["detail"]


def test_with_xml_in_the_image_it_passes(tmp_path):
    r = run(make_root(tmp_path, STDLIB + XML, DLNA))
    assert r["bridge.target-python"]["status"] == "PASS"
    assert r["bridge.stdlib-imports"]["status"] == "PASS", r["bridge.stdlib-imports"]["detail"]


def test_a_lazy_import_inside_a_function_counts(tmp_path):
    r = run(make_root(tmp_path, STDLIB, {"a.py": "def f():\n    import sqlite3\n    return sqlite3\n"}))
    assert r["bridge.stdlib-imports"]["status"] == "FAIL" and "sqlite3 (a.py)" in r["bridge.stdlib-imports"]["detail"]


def test_an_optional_import_still_must_be_in_the_image(tmp_path):
    src = "try:\n    from jeepney.io.blocking import open_dbus_connection\nexcept ImportError:\n    pass\n"
    r = run(make_root(tmp_path, STDLIB, {"bus.py": src}))
    assert r["bridge.stdlib-imports"]["status"] == "FAIL" and "jeepney.io.blocking" in r["bridge.stdlib-imports"]["detail"]
    r = run(make_root(tmp_path / "ok", STDLIB, {"bus.py": src.replace("blocking", "threading")}))
    assert r["bridge.stdlib-imports"]["status"] == "PASS"


def test_builtin_and_extension_modules_of_the_target_interpreter_count(tmp_path):
    src = "import time\nimport select\nimport sys\n"
    assert run(make_root(tmp_path, STDLIB, {"a.py": src}))["bridge.stdlib-imports"]["status"] == "PASS"
    r = run(make_root(tmp_path / "no", STDLIB, {"a.py": src}, builtins=(), dynload=()))
    assert r["bridge.stdlib-imports"]["status"] == "FAIL" and "time" in r["bridge.stdlib-imports"]["detail"]


def test_only_the_named_lab_kit_and_alias_are_exempt(tmp_path):
    src = "def sim():\n    from btkit.sim_a2dp import S\nimport os.path\nfrom collections.abc import Callable\n"
    assert run(make_root(tmp_path, STDLIB, {"a.py": src}))["bridge.stdlib-imports"]["status"] == "PASS"
    no_alias = tuple(x for x in STDLIB if x != "_collections_abc.pyc")
    r = run(make_root(tmp_path / "b", no_alias, {"a.py": src}))
    assert r["bridge.stdlib-imports"]["status"] == "FAIL" and "collections.abc" in r["bridge.stdlib-imports"]["detail"]


def test_no_interpreter_in_the_image_fails(tmp_path):
    (tmp_path / "usr/lib/hifi-bridge/btbridge").mkdir(parents=True)
    assert run(str(tmp_path))["bridge.target-python"]["status"] == "FAIL"
