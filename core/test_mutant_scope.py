"""--mutants --base: a pull request runs the rows its changes can affect. Each test uses its own throwaway git repository."""
import importlib.util
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest

spec = importlib.util.spec_from_file_location("runner", Path(__file__).resolve().parents[1] / ".github" / "scripts" / "run_tests.py")
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)

TEST = "from {0} import VALUE\n\n\ndef test_value():\n    assert VALUE == 1\n    assert VALUE < 2\n"


def git(root, *args):
    subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.org", "-c", "commit.gpgsign=false",
                    "-c", "core.hooksPath=/dev/null", *args], check=True, capture_output=True)


def commit(root, files):
    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
    git(root, "add", "-A")
    git(root, "commit", "-qm", "change")


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """Two modules in `one`, one in `two`; `two` also lists a row for a file of `one`. The checkout is on branch `pr`."""
    monkeypatch.setattr(runner, "ROOT", tmp_path)
    monkeypatch.setattr(runner, "UNTESTED", {})
    monkeypatch.setattr(runner, "PYTEST", [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"])
    git(tmp_path, "init", "-q", "-b", "main")
    files = {"README.md": "readme\n", "one/mutants.txt": "", "two/mutants.txt": ""}
    for pkg, mod in (("one", "alpha"), ("one", "beta"), ("two", "gamma")):
        files[f"{pkg}/{mod}.py"] = "VALUE = 1\n"
        files[f"{pkg}/test_{mod}.py"] = TEST.format(mod)
        files[f"{pkg}/mutants.txt"] += f"{mod}.py | VALUE = 1 | VALUE = 2 | {mod} row\n"
    files["two/test_gamma.py"] += ("\n\ndef test_beta():\n    from pathlib import Path\n"
                                   "    assert 'VALUE = 1' in (Path(__file__).parents[1] / 'one' / 'beta.py').read_text()\n")
    files["two/mutants.txt"] += "../one/beta.py | VALUE = 1 | VALUE = 3 | two reads beta\n"
    commit(tmp_path, files)
    git(tmp_path, "checkout", "-qb", "pr")
    return tmp_path


@pytest.fixture
def no_pytest(monkeypatch):
    """For the tests about which rows are chosen: every mutant counts as killed, without the seconds of a pytest run."""
    monkeypatch.setattr(runner, "_control", lambda name: SimpleNamespace(returncode=0))
    monkeypatch.setattr(runner, "_run_limited", lambda *a: SimpleNamespace(returncode=1))


def run(capsys, *args, code=0):
    """The rows a --mutants run killed or let survive, as `listing:line`."""
    assert runner.main(["--mutants", *args]) == code
    out = capsys.readouterr().out
    return sorted(line.split()[1] for line in out.splitlines() if line.startswith(("killed", "SURVIVED"))), out


def test_only_the_rows_of_a_changed_file_run_and_they_are_killed(repo, capsys):
    commit(repo, {"one/alpha.py": "VALUE = 1\nOTHER = 5\n"})
    ran, out = run(capsys, "--base", "main")
    assert ran == ["one/mutants.txt:1"] and "1 mutants, 1 killed" in out


def test_a_full_run_still_has_every_row(repo, no_pytest, capsys):
    commit(repo, {"one/alpha.py": "VALUE = 1\nOTHER = 5\n"})
    assert run(capsys)[0] == ["one/mutants.txt:1", "one/mutants.txt:2", "two/mutants.txt:1", "two/mutants.txt:2"]


def test_a_changed_file_brings_the_rows_another_package_lists_for_it(repo, no_pytest, capsys):
    commit(repo, {"one/beta.py": "VALUE = 1\nOTHER = 5\n"})
    assert run(capsys, "--base", "main")[0] == ["one/mutants.txt:2", "two/mutants.txt:2"]


def test_a_change_no_row_can_see_runs_none(repo, no_pytest, capsys):
    commit(repo, {"README.md": "new\n", "one/data.json": "{}\n", "two/test_new.py": "def test_more():\n    assert True\n",
                  "one/test_alpha.py": TEST.format("alpha") + "\n\ndef test_more():\n    assert True\n"})
    ran, out = run(capsys, "--base", "main")
    assert ran == [] and "0 mutants, 0 killed" in out


def test_a_new_or_edited_row_runs_though_its_target_did_not_change(repo, no_pytest, capsys):
    old = (repo / "one/mutants.txt").read_text()
    commit(repo, {"one/mutants.txt": "# a comment moves every line\n" + old.replace("VALUE = 2 | beta row", "VALUE = 4 | beta row"),
                  "two/mutants.d/more.txt": "gamma.py | VALUE = 1 | VALUE = 5 | new row\n"})
    assert run(capsys, "--base", "main")[0] == ["one/mutants.txt:3", "two/mutants.d/more.txt:1"]


def test_a_new_row_the_tests_do_not_catch_fails_the_run(repo, capsys):
    commit(repo, {"two/mutants.d/more.txt": "gamma.py | VALUE = 1 | VALUE = 1.0 | the tests cannot see this\n"})
    ran, out = run(capsys, "--base", "main", code=1)
    assert ran == ["two/mutants.d/more.txt:1"] and "SURVIVED" in out


def test_a_test_that_guards_less_brings_back_the_rows_it_named(repo, capsys):
    commit(repo, {"one/test_alpha.py": "from alpha import VALUE\n\n\ndef test_value():\n    assert VALUE\n"})
    ran, out = run(capsys, "--base", "main", code=1)
    assert ran == ["one/mutants.txt:1"] and "SURVIVED" in out


def test_a_moved_test_counts_as_one_that_lost_its_lines(repo, no_pytest, capsys):
    git(repo, "mv", "one/test_alpha.py", "one/test_moved.py")
    commit(repo, {})
    assert run(capsys, "--base", "main")[0] == ["one/mutants.txt:1"]


def test_commits_on_the_base_after_the_fork_are_not_part_of_the_change(repo, no_pytest, capsys):
    commit(repo, {"one/alpha.py": "VALUE = 1\nOTHER = 5\n"})
    git(repo, "checkout", "-q", "main")
    commit(repo, {"two/gamma.py": "VALUE = 1\nOTHER = 5\n"})
    git(repo, "checkout", "-q", "pr")
    assert run(capsys, "--base", "main")[0] == ["one/mutants.txt:1"]


def test_a_merge_checkout_like_the_one_ci_makes_sees_only_the_pull_request(repo, no_pytest, capsys):
    commit(repo, {"one/alpha.py": "VALUE = 1\nOTHER = 5\n"})
    git(repo, "checkout", "-q", "main")
    commit(repo, {"two/gamma.py": "VALUE = 1\nOTHER = 5\n"})
    git(repo, "checkout", "-q", "--detach")
    git(repo, "merge", "-q", "--no-ff", "-m", "merge", "pr")
    assert run(capsys, "--base", "main")[0] == ["one/mutants.txt:1"]


def test_shards_split_the_chosen_rows_and_miss_none(repo, no_pytest, capsys):
    commit(repo, {f"one/{mod}.py": "VALUE = 1\nOTHER = 5\n" for mod in ("alpha", "beta")})
    parts = [run(capsys, "--base", "main", "--shard", f"{i}/3")[0] for i in (1, 2, 3)]
    assert [len(part) for part in parts] == [1, 1, 1]
    assert sorted(sum(parts, [])) == ["one/mutants.txt:1", "one/mutants.txt:2", "two/mutants.txt:2"]


def test_the_cap_keeps_every_new_row_and_says_what_it_left_out(repo, no_pytest, monkeypatch, capsys):
    monkeypatch.setattr(runner, "CHANGED_CAP", 2)
    new = {"two/mutants.d/more.txt": "gamma.py | VALUE = 1 | VALUE = 5 | new row\n"}
    commit(repo, {**{f"one/{mod}.py": "VALUE = 1\nOTHER = 5\n" for mod in ("alpha", "beta")}, **new})
    ran, out = run(capsys, "--base", "main")
    assert len(ran) == 2 and "two/mutants.d/more.txt:1" in ran
    assert "1 new rows and 1 of 3 rows near the change; the other 2 run in the weekly run" in out
    monkeypatch.setattr(runner, "CHANGED_CAP", 0)
    assert run(capsys, "--base", "main")[0] == ["two/mutants.d/more.txt:1"]


@pytest.mark.parametrize("base", ["no-such-branch", ""])
def test_an_unreadable_base_stops_the_run_instead_of_passing(repo, base):
    with pytest.raises(subprocess.CalledProcessError):
        runner.main(["--mutants", "--base", base])


def test_base_needs_mutants(repo):
    with pytest.raises(SystemExit) as stop:
        runner.main(["--base", "main"])
    assert stop.value.code == 2
