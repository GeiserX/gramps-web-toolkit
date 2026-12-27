"""Run with pytest; fixtures are disposable repositories, not real genealogy data."""
import importlib.util
from pathlib import Path
import sys

spec = importlib.util.spec_from_file_location("runner", Path(__file__).resolve().parents[1] / ".github" / "scripts" / "run_tests.py")
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


def setup_repo(tmp_path, monkeypatch, test):
    pkg = tmp_path / "probe"
    pkg.mkdir()
    (pkg / "value.py").write_text("VALUE = 1\n")
    (pkg / "test_value.py").write_text(test)
    (pkg / "mutants.txt").write_text("value.py | VALUE = 1 | VALUE = 1 | no-op control\n")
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


def test_changed_files_keep_only_the_rows_the_change_can_affect(tmp_path, monkeypatch, capsys):
    setup_repo(tmp_path, monkeypatch, "from value import VALUE\ndef test_value():\n    assert VALUE == 1\n")
    assert runner.run_mutants(["probe"], changed={"other/x.py"}) == 0  # nothing changed in this package
    assert "0 mutants, 0 killed" in capsys.readouterr().out
    assert runner.run_mutants(["probe"], changed={"probe/value.py"}) == 1  # the no-op row survives
    assert "1 mutants, 0 killed" in capsys.readouterr().out
    assert runner.run_mutants(["probe"], changed={"probe/helper.py"}) == 1  # a file no row changes runs them all
    assert "1 mutants, 0 killed" in capsys.readouterr().out


def test_budget_stops_new_mutants_without_failing(tmp_path, monkeypatch, capsys):
    setup_repo(tmp_path, monkeypatch, "from value import VALUE\ndef test_value():\n    assert VALUE == 1\n")
    assert runner.run_mutants(["probe"], budget=-1) == 0
    out = capsys.readouterr().out
    assert "budget of -1s reached" in out and "1 skipped for time" in out


def test_a_row_that_cannot_apply_fails_before_any_mutant_runs(tmp_path, monkeypatch, capsys):
    pkg = setup_repo(tmp_path, monkeypatch, "from value import VALUE\ndef test_value():\n    assert VALUE == 1\n")
    (pkg / "value.py").write_text("VALUE = 1\nOTHER = VALUE = 1\n")  # the row text now occurs twice
    (pkg / "mutants.d").mkdir()
    (pkg / "mutants.d" / "more.txt").write_text("value.py | VALUE = 1 | VALUE = 2 | late row\n")
    assert runner.run_mutants(["probe"], changed={"probe/other.py"}, budget=-1) == 2  # both rows, though none would run
    out = capsys.readouterr().out
    assert out.count("occurs 2 times") == 2 and "no mutant was run" in out and "killed" not in out


def test_a_row_for_a_missing_file_is_named(tmp_path, monkeypatch, capsys):
    pkg = setup_repo(tmp_path, monkeypatch, "def test_value():\n    assert True\n")
    (pkg / "mutants.txt").write_text("gone.py | x | y | file was renamed\n")
    assert runner.run_mutants(["probe"]) == 1
    assert "occurs 0 times in gone.py" in capsys.readouterr().out


def test_an_old_python_is_refused_with_a_clear_line(monkeypatch, capsys):
    monkeypatch.setattr(runner.sys, "version_info", (3, 10, 12, "final", 0))

    def scan_must_not_run():  # without the refusal main() would run the tests, this test among them, without end
        raise AssertionError("the runner went on past the Python check")

    monkeypatch.setattr(runner, "scan", scan_must_not_run)
    assert runner.main(["--only", "core"]) == 1
    out = capsys.readouterr().out
    assert "Python 3.11 or newer is needed (this is 3.10)" in out


def test_a_mutant_that_keeps_the_tests_running_is_stopped_and_named(tmp_path, monkeypatch, capsys):
    pkg = setup_repo(tmp_path, monkeypatch, "import subprocess, sys, time\nfrom value import VALUE\ndef test_value():\n    if VALUE == 2:\n        subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)'])  # holds the output pipes\n        time.sleep(30)\n    assert VALUE == 1\n")
    (pkg / "mutants.txt").write_text("value.py | VALUE = 1 | VALUE = 2 | the tests never end on this one\n")
    monkeypatch.setattr(runner, "MUTANT_TIMEOUT", 2)
    monkeypatch.setattr(runner, "PYTEST", runner.PYTEST + ["-s"])  # no capture: the child below keeps the real output pipes
    started = runner.time.monotonic()
    assert runner.run_mutants(["probe"]) == 1  # one problem, and the hung mutant is not counted as a run
    assert runner.time.monotonic() - started < 20
    out = capsys.readouterr().out
    assert "ran longer than 2s on this mutant" in out and "the tests never end on this one" in out and "0 mutants, 0 killed" in out


def test_rows_flag_checks_every_row_and_runs_no_test(tmp_path, monkeypatch, capsys):
    pkg = setup_repo(tmp_path, monkeypatch, "def test_value():\n    assert False\n")  # a failing test must not matter here
    monkeypatch.setattr(runner, "scan", lambda: (["probe"], []))
    assert runner.main(["--rows"]) == 0
    assert "all mutants rows apply" in capsys.readouterr().out
    (pkg / "value.py").write_text("VALUE = 1\nOTHER = VALUE = 1\n")  # the row text now occurs twice
    assert runner.main(["--rows", "--only", "probe"]) == 1
    out = capsys.readouterr().out
    assert "occurs 2 times" in out and "1 mutants rows cannot apply" in out
    assert runner.main(["--rows", "--only", "other"]) == 0  # a package that is not named is not checked
    assert "all mutants rows apply" in capsys.readouterr().out


def test_cyclic_only_family_mutant_changes_only_the_cycle_operand(tmp_path, monkeypatch):
    repo = runner.ROOT
    listing = repo / "check" / "mutants.d" / "documents.txt"
    reason = "a family whose only links are cyclic still counts once as indeterminate"
    row, = [line for line in listing.read_text().splitlines() if line.endswith(reason)]
    pkg = tmp_path / "check"
    target = Path("gwt_check") / "documents.py"
    (pkg / target.parent).mkdir(parents=True)
    source = (repo / "check" / target).read_text()
    (pkg / target).write_text(source)
    (pkg / "mutants.txt").write_text(row + "\n")
    (pkg / "test_control.py").write_text("def test_control():\n    assert True\n")
    monkeypatch.setattr(runner, "ROOT", tmp_path)
    calls = []

    def check_applied(cmd, cwd, env, limit):
        old = "unclear_couples = (found & uncertain_families) | cyclic_families"
        new = "unclear_couples = (found & uncertain_families) | set()"
        assert source.count(old) == 1
        assert (cwd / target).read_text() == source.replace(old, new)
        calls.append(cwd)
        return runner.subprocess.CompletedProcess(cmd, 0, "", "")  # no domain suite in this fixture

    monkeypatch.setattr(runner, "_run_limited", check_applied)
    assert runner.run_mutants(["check"]) == 1  # the fixture reports a surviving mutation
    assert len(calls) == 1
