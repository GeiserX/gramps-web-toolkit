"""Run with pytest; fixtures are disposable repositories, not real genealogy data."""
import importlib.util
from pathlib import Path
import sys
import os
import time
import tomllib
from types import SimpleNamespace

import pytest

spec = importlib.util.spec_from_file_location("runner", Path(__file__).resolve().parents[1] / ".github" / "scripts" / "run_tests.py")
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


def setup_repo(tmp_path, monkeypatch, test):
    pkg = tmp_path / "probe"
    pkg.mkdir()
    (pkg / "value.py").write_text("VALUE = 1\n")
    (pkg / "test_value.py").write_text(test)
    (pkg / "mutants.txt").write_text("value.py | VALUE = 1 | VALUE = 1 | no-op control\n")
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.setattr(runner, "ROOT", tmp_path)
    monkeypatch.setattr(runner, "PYTEST", [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"])
    return pkg


def test_noop_survives_when_test_imports_sibling(tmp_path, monkeypatch, capsys):
    setup_repo(tmp_path, monkeypatch, "import sys\nfrom pathlib import Path\nsys.path.insert(0, str(Path(__file__).parents[1] / 'sibling'))\nfrom value import VALUE\nfrom helper import EXPECTED\ndef test_value():\n    assert VALUE == EXPECTED\n")
    sibling = tmp_path / "sibling"
    sibling.mkdir()
    (sibling / "helper.py").write_text("EXPECTED = 1\n")
    assert runner.run_mutants(["probe"]) == 1
    out = capsys.readouterr().out
    assert "SURVIVED" in out and "1 mutants, 0 killed" in out


def test_broken_unmutated_suite_never_counts_kill(tmp_path, monkeypatch, capsys):
    setup_repo(tmp_path, monkeypatch, "def test_value():\n    assert False\n")
    assert runner.run_mutants(["probe"]) == 1
    out = capsys.readouterr().out
    assert "unmutated copy" in out and "0 mutants, 0 killed" in out


def test_real_mutation_is_killed_after_control(tmp_path, monkeypatch, capsys):
    pkg = setup_repo(tmp_path, monkeypatch, "from value import VALUE\ndef test_value():\n    assert VALUE == 1\n")
    (pkg / "mutants.txt").write_text("value.py | VALUE = 1 | VALUE = 2 | wrong value\n")
    assert runner.run_mutants(["probe"]) == 0
    assert "1 mutants, 1 killed" in capsys.readouterr().out


def test_a_row_that_cannot_apply_fails_before_any_mutant_runs(tmp_path, monkeypatch, capsys):
    pkg = setup_repo(tmp_path, monkeypatch, "from value import VALUE\ndef test_value():\n    assert VALUE == 1\n")
    (pkg / "value.py").write_text("VALUE = 1\nOTHER = VALUE = 1\n")  # the row text now occurs twice
    (pkg / "mutants.d").mkdir()
    (pkg / "mutants.d" / "more.txt").write_text("value.py | VALUE = 1 | VALUE = 2 | late row\n")
    assert runner.run_mutants(["probe"]) == 2
    out = capsys.readouterr().out
    assert out.count("occurs 2 times") == 2 and "no mutant was run" in out and "killed" not in out


def test_a_row_for_a_missing_file_is_named(tmp_path, monkeypatch, capsys):
    pkg = setup_repo(tmp_path, monkeypatch, "def test_value():\n    assert True\n")
    (pkg / "mutants.txt").write_text("gone.py | x | y | file was renamed\n")
    assert runner.run_mutants(["probe"]) == 1
    assert "occurs 0 times in gone.py" in capsys.readouterr().out


def test_an_old_python_is_refused_with_a_clear_line(monkeypatch, capsys):
    monkeypatch.setattr(runner, "sys", SimpleNamespace(version_info=(3, 10, 12, "final", 0)))

    def scan_must_not_run():  # without the refusal main() would run the tests, this test among them, without end
        raise AssertionError("the runner went on past the Python check")

    monkeypatch.setattr(runner, "scan", scan_must_not_run)
    assert runner.main(["--only", "core"]) == 1
    out = capsys.readouterr().out
    assert "Python 3.11 or newer is needed (this is 3.10)" in out


@pytest.mark.skipif(os.name != "posix", reason="checks POSIX process groups")
def test_a_mutant_that_keeps_the_tests_running_is_stopped_and_named(tmp_path, monkeypatch, capsys):
    pkg = setup_repo(tmp_path, monkeypatch, "import subprocess, sys, time\nfrom value import VALUE\ndef test_value():\n    if VALUE == 2:\n        subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])  # holds the output pipes\n        time.sleep(30)\n    assert VALUE == 1\n")
    (pkg / "mutants.txt").write_text("value.py | VALUE = 1 | VALUE = 2 | the tests never end on this one\n")
    monkeypatch.setattr(runner, "MUTANT_TIMEOUT", 2)
    monkeypatch.setattr(runner, "PYTEST", runner.PYTEST + ["-s"])  # no capture: the child below keeps the real output pipes
    started = time.monotonic()
    assert runner.run_mutants(["probe"]) == 1  # one problem, and the hung mutant is not counted as a run
    assert time.monotonic() - started < 20
    out = capsys.readouterr().out
    assert "ran longer than 2s on this mutant" in out and "the tests never end on this one" in out and "0 mutants, 0 killed" in out


def test_rows_flag_checks_every_row_and_runs_no_test(tmp_path, monkeypatch, capsys):
    pkg = setup_repo(tmp_path, monkeypatch, "def test_value():\n    assert False\n")  # a failing test must not matter here
    monkeypatch.setattr(runner, "scan", lambda: (["probe"], []))
    assert runner.main(["--rows"]) == 0
    assert "all mutation rows apply" in capsys.readouterr().out
    (pkg / "value.py").write_text("VALUE = 1\nOTHER = VALUE = 1\n")  # the row text now occurs twice
    assert runner.main(["--rows", "--only", "probe"]) == 1
    out = capsys.readouterr().out
    assert "occurs 2 times" in out and "1 invalid mutation rows" in out
    assert runner.main(["--rows", "--only", "other"]) == 1
    assert "no tested package named other" in capsys.readouterr().out
    monkeypatch.setattr(runner, "scan", lambda: (["probe", "other"], []))
    assert runner.main(["--rows", "--only", "other"]) == 0
    assert "all mutation rows apply" in capsys.readouterr().out


def test_mutation_cannot_modify_files_outside_the_copy(tmp_path, monkeypatch):
    pkg = setup_repo(tmp_path, monkeypatch, "def test_value(): pass")
    for name in ["../../outside.py", str(pkg / "value.py")]:
        (pkg / "mutants.txt").write_text(f"{name} | VALUE = 1 | VALUE = 2 | wrong scope\n")
        assert "target outside the repository" in runner.row_problems(["probe"])[0]


def test_runner_matches_package_minimum():
    with (runner.ROOT / "pyproject.toml").open("rb") as config:
        required = tomllib.load(config)["project"]["requires-python"]
    assert required == ">=" + ".".join(map(str, runner.MIN_PYTHON))


def test_shards_run_every_row_exactly_once(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(runner, "ROOT", tmp_path)
    monkeypatch.setattr(runner, "_control", lambda name: SimpleNamespace(returncode=0))
    monkeypatch.setattr(runner, "_run_limited", lambda *a: SimpleNamespace(returncode=1))
    monkeypatch.setattr(runner, "scan", lambda: (["a", "b", "c"], []))
    rows = {"a": 1, "b": 1, "c": 5}
    for name, count in rows.items():
        (tmp_path / name).mkdir()
        (tmp_path / name / "v.py").write_text("".join(f"V{i} = 1\n" for i in range(count)))
        (tmp_path / name / "mutants.txt").write_text("".join(f"v.py | V{i} = 1 | V{i} = 2 | w\n" for i in range(count)))
    ran = []
    for part in ("1/3", "2/3", "3/3"):
        assert runner.main(["--mutants", "--shard", part]) == 0
        killed = [line for line in capsys.readouterr().out.splitlines() if line.startswith("killed")]
        assert 2 <= len(killed) <= 3  # 7 rows over 3 shards
        ran += killed
    assert len(ran) == len(set(ran)) == sum(rows.values())


@pytest.mark.parametrize("args", [["--mutants", "--shard", bad] for bad in ("0/4", "5/4", "1", "x/4")] + [["--shard", "1/4"]])
def test_a_wrong_shard_is_refused(monkeypatch, args):
    monkeypatch.setattr(runner, "scan", lambda: ([], []))
    with pytest.raises(SystemExit) as stop:
        runner.main(args)
    assert stop.value.code == 2


# ---------- a red package reaches the exit code, so CI goes red with it ----------
GREEN = "def test_value():\n    assert True\n"
RED = "def test_value():\n    assert False\n"


@pytest.mark.parametrize("test, extra, code, says", [
    (GREEN, None, 0, "ok   probe"),
    (RED, None, 1, "FAIL probe"),
    (GREEN, "exit 0", 0, "ci-extra.sh ok"),
    (GREEN, "echo planted; exit 3", 1, "ci-extra.sh exit 3"),
])
def test_main_exits_1_when_a_package_fails(tmp_path, monkeypatch, capsys, test, extra, code, says):
    pkg = setup_repo(tmp_path, monkeypatch, test)
    monkeypatch.setattr(runner, "UNTESTED", {})
    if extra:
        (pkg / "ci-extra.sh").write_text(extra + "\n")
    assert runner.main([]) == code
    assert says in capsys.readouterr().out


def test_main_exits_1_when_a_tool_has_no_tests(tmp_path, monkeypatch, capsys):
    setup_repo(tmp_path, monkeypatch, GREEN)
    monkeypatch.setattr(runner, "UNTESTED", {})
    (tmp_path / "newtool").mkdir()
    (tmp_path / "newtool" / "gwt-newtool").touch()
    assert runner.main([]) == 1
    assert "FAIL newtool: ships a tool but has no tests" in capsys.readouterr().out
    monkeypatch.setattr(runner, "UNTESTED", {"newtool": "run by hand"})
    assert runner.main([]) == 0


def test_main_exits_1_when_the_scan_finds_nothing(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(runner, "ROOT", tmp_path)
    monkeypatch.setattr(runner, "UNTESTED", {})
    assert runner.main([]) == 1
    assert "found no tested packages" in capsys.readouterr().out


def test_a_pytest_crash_is_not_a_killed_mutant(tmp_path, monkeypatch, capsys):
    pkg = setup_repo(tmp_path, monkeypatch, "import os\nfrom value import VALUE\ndef test_value():\n    if VALUE == 2:\n        os._exit(3)\n")
    (pkg / "mutants.txt").write_text("value.py | VALUE = 1 | VALUE = 2 | stops pytest itself\n")
    assert runner.run_mutants(["probe"]) == 2  # one problem, and a mutant that was not killed
    out = capsys.readouterr().out
    assert "pytest exit 3, not a test failure" in out and "1 mutants, 0 killed" in out
