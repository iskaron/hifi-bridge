"""The macOS build refuses binaries that need more than the declared minimum macOS (stubbed vtool; no Mac here)."""
import importlib.util
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[2]
MACOS = ROOT / "flashtool/packaging/macos"
spec = importlib.util.spec_from_file_location("check_minos", MACOS / "check_minos.py")
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)

NEW = "x:\nLoad command 8\n      cmd LC_BUILD_VERSION\n  cmdsize 32\n platform MACOS\n    minos {}\n      sdk 26.0\n  version 1200.1\n"
OLD = "x:\n      cmd LC_VERSION_MIN_MACOSX\n  cmdsize 16\n  version {}\n      sdk 14.0\n"


def app(tmp_path, *names):
    for name in names:
        (tmp_path / name).write_bytes(b"\xcf\xfa\xed\xfe....")
    (tmp_path / "Info.plist").write_text("not a binary")
    return str(tmp_path)


def test_binaries_within_the_minimum_pass_also_when_built_with_a_newer_sdk(tmp_path):
    out = {"a": NEW.format("14.4"), "b": OLD.format("10.13")}
    assert tool.check(app(tmp_path, "a", "b"), "14.4", show=lambda p: out[pathlib.Path(p).name]) == []


def test_a_binary_needing_a_newer_macos_fails_in_either_load_command(tmp_path):
    out = {"a": NEW.format("26.0"), "b": OLD.format("15.0"), "c": NEW.format("11.0") + NEW.format("14.5")}
    bad = tool.check(app(tmp_path, "a", "b", "c"), "14.4", show=lambda p: out[pathlib.Path(p).name])
    assert [line.split(": ")[1] for line in bad] == ["needs macOS 26.0", "needs macOS 15.0", "needs macOS 14.5"]


def test_nothing_readable_is_a_failure(tmp_path):
    assert "no Mach-O file" in tool.check(app(tmp_path), "14.4", show=lambda p: "")[0]
    assert "no minimum macOS" in tool.check(app(tmp_path, "a"), "14.4", show=lambda p: "")[0]


def test_the_build_script_runs_the_check_with_the_declared_minimum():
    assert 'check_minos.py" "$APP" "$HAVE"' in (MACOS / "build.sh").read_text()


def test_the_declared_minimum_is_macos_26_in_the_bundle_and_in_both_readmes():
    assert '"LSMinimumSystemVersion": "26.0"' in (ROOT / "flashtool/packaging/hifi-bridge-flash.spec").read_text()
    for name, word in (("README.md", "on"), ("README.de.md", "mit")):
        rows = [line for line in (ROOT / name).read_text(encoding="utf-8").splitlines() if line.startswith("| macOS ")]
        assert len(rows) == 2 and all(line.startswith(f"| macOS 26+ {word} ") for line in rows)
