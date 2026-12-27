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
    commit(repo, {"README.md": "new\n", "one/data.json": "{}\n", "one/fixtures/page.html": "<p>\n",
                  "two/test_new.py": "def test_more():\n    assert True\n"})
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
    commit(repo, {"two/gamma.py": "VALUE = 1\nOTHER = 5\n"})  # a change listed after the move is still read
    assert run(capsys, "--base", "main")[0] == ["one/mutants.txt:1", "two/mutants.txt:1"]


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


def test_every_row_near_a_large_change_runs(repo):
    commit(repo, {"one/alpha.py": "VALUE = 1\n" + "".join(f"V{i} = 1\n" for i in range(700))})
    git(repo, "branch", "-f", "main")
    rows = "".join(f"alpha.py | V{i} = 1 | V{i} = 2 | w\n" for i in range(700))
    commit(repo, {"one/mutants.d/many.txt": rows})
    git(repo, "branch", "-f", "main")
    commit(repo, {"one/alpha.py": (repo / "one/alpha.py").read_text() + "OTHER = 5\n"})
    assert len(runner.changed_rows(["one", "two"], "main")) == 701


SKIP = "import pytest\n\npytestmark = pytest.mark.skip(reason='later')\n"


@pytest.mark.parametrize("edit", [SKIP + TEST.format("alpha"),
                                  TEST.format("alpha").replace("():\n", "():\n    return\n")], ids=["skip", "return"])
def test_added_lines_that_switch_a_test_off_bring_back_the_rows_it_named(repo, capsys, edit):
    commit(repo, {"one/test_alpha.py": edit})
    ran, out = run(capsys, "--base", "main", code=1)
    assert ran == ["one/mutants.txt:1"] and "SURVIVED" in out


HELPERS = ["one/conftest.py", "one/tests/fake_api.py", "one/helper.py", "one/fixtures/page.html", "one/sources.tsv"]


@pytest.mark.parametrize("helper", HELPERS)
def test_an_edited_or_deleted_helper_brings_every_row_of_its_package_and_no_other(repo, no_pytest, capsys, helper):
    commit(repo, {helper: "# one\n"})
    git(repo, "branch", "-f", "main")
    commit(repo, {helper: "# one\n# two\n"})
    assert run(capsys, "--base", "main")[0] == ["one/mutants.txt:1", "one/mutants.txt:2"]
    git(repo, "rm", "-q", helper)
    commit(repo, {})
    assert run(capsys, "--base", "main")[0] == ["one/mutants.txt:1", "one/mutants.txt:2"]


def test_a_new_conftest_can_switch_tests_off_so_it_brings_every_row_of_its_package(repo, capsys):
    commit(repo, {"one/conftest.py": "collect_ignore = ['test_alpha.py']\n"})
    ran, out = run(capsys, "--base", "main", code=1)
    assert ran == ["one/mutants.txt:1", "one/mutants.txt:2"] and "SURVIVED one/mutants.txt:1" in out


def test_an_edited_test_brings_the_rows_that_no_test_of_the_package_names(repo, no_pytest, capsys):
    # hidden.py is reached through a command, so no test names it: any edited test of `one` may be its guard
    commit(repo, {"one/hidden.py": "VALUE = 1\n", "one/mutants.d/hidden.txt": "hidden.py | VALUE = 1 | VALUE = 2 | w\n"})
    git(repo, "branch", "-f", "main")
    commit(repo, {"one/test_beta.py": TEST.format("beta") + "\n",
                  "one/test_hidden_too.py": "import hidden\n"})  # a new test does not say who guarded hidden.py before
    assert run(capsys, "--base", "main")[0] == ["one/mutants.d/hidden.txt:1", "one/mutants.txt:2"]


def test_an_edited_test_does_not_bring_the_rows_that_only_another_test_names(repo, no_pytest, capsys):
    commit(repo, {"one/test_beta.py": TEST.format("beta") + "\n"})
    assert run(capsys, "--base", "main")[0] == ["one/mutants.txt:2"]


def test_the_file_name_of_an_edited_test_counts_as_a_name(repo, no_pytest, capsys):
    commit(repo, {"one/cli.py": "VALUE = 1\n", "one/mutants.d/cli.txt": "cli.py | VALUE = 1 | VALUE = 2 | w\n",
                  "one/test_cli.py": "def test_run():\n    assert True\n", "one/test_alpha.py": "import alpha, cli\n"})
    git(repo, "branch", "-f", "main")
    commit(repo, {"one/test_cli.py": "def test_run():\n    return\n"})
    assert run(capsys, "--base", "main")[0] == ["one/mutants.d/cli.txt:1"]


def test_an_edited_test_that_names_no_target_brings_every_row_of_its_package(repo, no_pytest, capsys):
    commit(repo, {"one/test_flow.py": "def test_flow():\n    assert True\n"})
    git(repo, "branch", "-f", "main")
    commit(repo, {"one/test_flow.py": "def test_flow():\n    return\n", "one/test_beta.py": TEST.format("beta") + "\n"})
    assert run(capsys, "--base", "main")[0] == ["one/mutants.txt:1", "one/mutants.txt:2"]


@pytest.mark.parametrize("line", ["from alpha import VALUE as A", "import alpha", "from . import alpha", "from .alpha import VALUE",
                                  "from one.alpha import VALUE", "def f():\n    from alpha import (\n        VALUE)"])
def test_a_changed_module_brings_the_rows_of_the_modules_that_import_it(repo, no_pytest, capsys, line):
    commit(repo, {"one/beta.py": f"VALUE = 1\n{line}\n", "one/far.py": "import beta\nVALUE = 1\n",
                  "one/mutants.d/far.txt": "far.py | VALUE = 1 | VALUE = 2 | w\nwords.txt | alpha | beta | not Python\n",
                  "one/words.txt": "alpha: this does not parse\n", "one/test_far.py": "import far\nWORDS = 'words'\n",
                  "two/gamma.py": "VALUE = 1\nimport alpha\n"})
    git(repo, "branch", "-f", "main")
    commit(repo, {"one/alpha.py": "VALUE = 1\nOTHER = 5\n"})
    # one step only, inside the package: includes two/mutants.txt:2 (which also targets one/beta.py), not far.py or two/gamma.py
    assert run(capsys, "--base", "main")[0] == ["one/mutants.txt:1", "one/mutants.txt:2", "two/mutants.txt:2"]


def test_files_git_does_not_track_yet_count_as_added(repo, no_pytest, capsys):
    (repo / "two/mutants.d").mkdir()
    (repo / "two/mutants.d/more.txt").write_text("gamma.py | VALUE = 1 | VALUE = 5 | new row\n")
    (repo / "one/delta.py").write_text("VALUE = 1\n")
    (repo / "one/data.json").write_text("{}\n")
    ran, out = run(capsys, "--base", "main")
    assert ran == ["two/mutants.d/more.txt:1"] and "3 files changed since main: 1 new rows and 0 rows near the change" in out


def test_an_edit_that_is_not_committed_counts(repo, no_pytest, capsys):
    (repo / "one/alpha.py").write_text("VALUE = 1\nOTHER = 5\n")
    assert run(capsys, "--base", "main")[0] == ["one/mutants.txt:1"]


@pytest.mark.parametrize("base", ["no-such-branch", ""])
def test_an_unreadable_base_stops_the_run_instead_of_passing(repo, base):
    with pytest.raises(subprocess.CalledProcessError):
        runner.main(["--mutants", "--base", base])


def test_base_needs_mutants(repo):
    with pytest.raises(SystemExit) as stop:
        runner.main(["--base", "main"])
    assert stop.value.code == 2


@pytest.mark.parametrize("name", ["pytest.ini", ".pytest.ini", "pytest.toml", ".pytest.toml", "tox.ini", "setup.cfg", "pyproject.toml"])
def test_a_new_pytest_config_brings_every_row_of_its_package(repo, no_pytest, capsys, name):
    commit(repo, {f"one/{name}": "[pytest]\naddopts = -k beta\n"})
    assert run(capsys, "--base", "main")[0] == ["one/mutants.txt:1", "one/mutants.txt:2"]


def test_a_new_pytest_ini_actually_catches_a_surviving_mutant(repo, capsys):
    commit(repo, {"one/pytest.ini": "[pytest]\naddopts = -k beta\n"})
    ran, out = run(capsys, "--base", "main", code=1)
    assert ran == ["one/mutants.txt:1", "one/mutants.txt:2"] and "SURVIVED one/mutants.txt:1" in out


@pytest.mark.skipif(pytest.version_tuple < (9, 0), reason="pytest.toml needs pytest 9.0")
def test_a_new_pytest_toml_actually_catches_a_surviving_mutant(repo, capsys):
    commit(repo, {"one/pytest.toml": '[pytest]\naddopts = ["-k", "beta"]\n'})
    ran, out = run(capsys, "--base", "main", code=1)
    assert ran == ["one/mutants.txt:1", "one/mutants.txt:2"] and "SURVIVED one/mutants.txt:1" in out


@pytest.mark.parametrize("name, body", [
    ("conftest.py", "collect_ignore = ['test_alpha.py']\n"),
    ("pytest.toml", '[pytest]\naddopts = ["-k", "beta"]\n'),
    (".pytest.toml", '[pytest]\naddopts = ["-k", "beta"]\n'),
    (".pytest.ini", "[pytest]\naddopts = -k beta\n"),
    ("pyproject.toml", '[tool.pytest.ini_options]\naddopts = "-k beta"\n'),
])
def test_a_root_pytest_config_brings_every_row_of_every_package(repo, no_pytest, capsys, name, body):
    commit(repo, {name: body})
    assert run(capsys, "--base", "main")[0] == ["one/mutants.txt:1", "one/mutants.txt:2", "two/mutants.txt:1", "two/mutants.txt:2"]


def test_root_pyproject_project_metadata_edit_does_not_select_unrelated_rows(repo, no_pytest, capsys):
    commit(repo, {"pyproject.toml": '[project]\nname = "demo"\nversion = "1.0.0"\n'})
    git(repo, "branch", "-f", "main")
    commit(repo, {"pyproject.toml": '[project]\nname = "demo"\nversion = "1.0.1"\n'})
    assert run(capsys, "--base", "main")[0] == []


@pytest.mark.parametrize("client, line", [
    ("one/client.py", "import lib"),
    ("one/client.py", "from lib import VALUE"),
    ("one/client.py", "import lib.sub"),
    ("one/client.py", "from lib.sub import FLAG"),
    ("one/lib/client.py", "from . import VALUE"),
    ("one/lib/sub/client.py", "from .. import VALUE"),
])
def test_a_changed_package_init_brings_the_rows_of_its_importers(repo, no_pytest, capsys, client, line):
    rel_client = client.removeprefix("one/")
    commit(repo, {
        "one/lib/__init__.py": "VALUE = 1\n",
        "one/lib/sub/__init__.py": "FLAG = 1\n",
        client: f"{line}\nCLIENT = 1\n",
        "one/mutants.d/pkg.txt": f"lib/__init__.py | VALUE = 1 | VALUE = 2 | w\n{rel_client} | CLIENT = 1 | CLIENT = 2 | w\n",
    })
    git(repo, "branch", "-f", "main")
    commit(repo, {"one/lib/__init__.py": "VALUE = 1\nOTHER = 2\n"})
    assert run(capsys, "--base", "main")[0] == ["one/mutants.d/pkg.txt:1", "one/mutants.d/pkg.txt:2"]


def test_a_pytest_config_that_has_its_own_mutant_still_brings_every_row_of_its_package(repo, capsys):
    commit(repo, {
        "one/conftest.py": "KEEP = 1\n",
        "one/mutants.d/cfg.txt": "conftest.py | KEEP = 1 | KEEP = 2 | w\n",
        "one/test_cfg.py": "import conftest\ndef test_cfg():\n    assert conftest.KEEP == 1\n",
    })
    git(repo, "branch", "-f", "main")
    commit(repo, {"one/conftest.py": "KEEP = 1\ncollect_ignore = ['test_alpha.py']\n"})
    ran, out = run(capsys, "--base", "main", code=1)
    assert ran == ["one/mutants.d/cfg.txt:1", "one/mutants.txt:1", "one/mutants.txt:2"] and "SURVIVED one/mutants.txt:1" in out


def test_removing_root_pyproject_pytest_table_brings_every_row(repo, no_pytest, capsys):
    commit(repo, {"pyproject.toml": '[project]\nname = "demo"\n[tool.pytest.ini_options]\naddopts = "-q"\n'})
    git(repo, "branch", "-f", "main")
    commit(repo, {"pyproject.toml": '[project]\nname = "demo"\n'})
    assert run(capsys, "--base", "main")[0] == ["one/mutants.txt:1", "one/mutants.txt:2", "two/mutants.txt:1", "two/mutants.txt:2"]


@pytest.mark.parametrize("raw", [b"[tool.pytest\nbroken = \n", b"\xff\xfeinvalid utf-8"])
def test_malformed_or_non_utf8_root_pyproject_fails_safe_and_brings_every_row(repo, no_pytest, capsys, raw):
    (repo / "pyproject.toml").write_bytes(raw)
    assert run(capsys, "--base", "main")[0] == ["one/mutants.txt:1", "one/mutants.txt:2", "two/mutants.txt:1", "two/mutants.txt:2"]


def test_latin1_source_and_test_files_do_not_crash_selection(repo, no_pytest, capsys):
    (repo / "one/test_note.py").write_bytes(b"# -*- coding: latin-1 -*-\n# caf\xe9\nimport beta\n")
    git(repo, "add", ".")
    git(repo, "commit", "-m", "latin1 test")
    git(repo, "branch", "-f", "main")
    commit(repo, {"one/test_alpha.py": TEST.format("alpha") + "\n"})
    assert run(capsys, "--base", "main")[0] == ["one/mutants.txt:1"]
    (repo / "one/latin.py").write_bytes(b"# -*- coding: latin-1 -*-\n# caf\xe9\nimport alpha\n")
    assert runner._importers("one", {"one/alpha.py", "one/latin.py"}, {"one/alpha.py": True}) == {"one/latin.py"}


def test_an_edited_test_that_adds_a_target_name_brings_that_targets_rows(repo, no_pytest, capsys):
    commit(repo, {"one/test_alpha.py": TEST.format("alpha") + "\nfrom beta import VALUE as B\n"})
    assert run(capsys, "--base", "main")[0] == ["one/mutants.txt:1", "one/mutants.txt:2"]


def test_repairing_non_utf8_base_pyproject_and_editing_latin1_test_do_not_crash(repo, no_pytest, capsys):
    (repo / "pyproject.toml").write_bytes(b"\xff\xfeinvalid utf-8")
    (repo / "one/test_latin.py").write_bytes(b"# -*- coding: latin-1 -*-\n# caf\xe9\nimport alpha\n")
    git(repo, "add", ".")
    git(repo, "commit", "-m", "non-utf8 base")
    git(repo, "branch", "-f", "main")
    commit(repo, {"pyproject.toml": '[project]\nname = "demo"\n'})
    assert run(capsys, "--base", "main")[0] == ["one/mutants.txt:1", "one/mutants.txt:2", "two/mutants.txt:1", "two/mutants.txt:2"]
    git(repo, "reset", "--hard", "main")
    (repo / "one/test_latin.py").write_bytes(b"# -*- coding: latin-1 -*-\n# caf\xe9 2\nimport alpha\n")
    git(repo, "add", "one/test_latin.py")
    git(repo, "commit", "-m", "edit latin1 test")
    assert run(capsys, "--base", "main")[0] == ["one/mutants.txt:1"]


def test_a_cross_package_listing_for_a_same_package_importer_runs(repo, no_pytest, capsys):
    commit(repo, {
        "one/client.py": "import alpha\nCLIENT = 1\n",
        "two/mutants.d/cross.txt": "../one/client.py | CLIENT = 1 | CLIENT = 2 | cross-pkg importer\n",
    })
    git(repo, "branch", "-f", "main")
    commit(repo, {"one/alpha.py": "VALUE = 1\nOTHER = 2\n"})
    assert run(capsys, "--base", "main")[0] == ["one/mutants.txt:1", "two/mutants.d/cross.txt:1"]
