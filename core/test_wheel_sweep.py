"""The installed-wheel check cannot discover a tool omitted from project.scripts."""
import importlib.util
from pathlib import Path
import subprocess
import sys

spec = importlib.util.spec_from_file_location("sweep", Path(__file__).resolve().parents[1] / ".github/scripts/check_wheel_sweep.py")
wheel = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wheel)


def test_missing_tools_including_siblings_of_packaged_modules(tmp_path, monkeypatch):
    (tmp_path / "pyproject.toml").write_text("""
[project.scripts]
gwt-ok = "gwt_ok:main"
[tool.hatch.build.targets.wheel]
packages = ["demo/gwt_ok"]
dev-mode-dirs = ["demo"]
""")
    demo = tmp_path / "demo"
    demo.mkdir()
    (demo / "gwt-ok").touch()
    (demo / "gwt_ok").mkdir()
    (demo / "gwt_ok/__init__.py").touch()
    assert wheel.sweep(tmp_path) == []
    (demo / "gwt_other.py").touch()
    (demo / "gwt-other").touch()
    (tmp_path / "new/gwt_lib").mkdir(parents=True)
    (tmp_path / "new/gwt_lib/__init__.py").touch()
    assert wheel.sweep(tmp_path) == [
        "demo/gwt-other: missing from project.scripts",
        "demo/gwt_other.py: missing from wheel packages or force-include",
        "new/gwt_lib: missing from wheel packages or force-include",
        "new: missing from dev-mode-dirs",
    ]
    monkeypatch.setitem(wheel.EXEMPT, "new", " ")
    assert "new: exemption needs a reason" in wheel.sweep(tmp_path)


def test_the_script_exits_1_on_a_gap_and_0_without_one(tmp_path):
    (tmp_path / "pyproject.toml").write_text("[project.scripts]\n[tool.hatch.build.targets.wheel]\npackages = []\n")

    def sweep():
        return subprocess.run([sys.executable, wheel.__file__, str(tmp_path)], capture_output=True, text=True)
    assert sweep().returncode == 0
    (tmp_path / "demo").mkdir()
    (tmp_path / "demo" / "gwt-new").touch(mode=0o755)
    done = sweep()
    assert done.returncode == 1
    assert "GAP  demo/gwt-new: missing from project.scripts" in done.stdout
