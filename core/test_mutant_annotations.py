"""On GitHub, a mutant that survives or a row that cannot run also shows as an error on the checks page."""
import pytest

from test_mutant_control import runner, setup_repo

KILLS = "from value import VALUE\ndef test_value():\n    assert VALUE == 1\n"


def errors(capsys):
    return [line for line in capsys.readouterr().out.splitlines() if line.startswith("::")]


@pytest.mark.parametrize("value", [None, "", "false"])
def test_nothing_is_annotated_outside_github(value, monkeypatch, capsys):
    if value is None:
        monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    else:
        monkeypatch.setenv("GITHUB_ACTIONS", value)
    runner._annotate("SURVIVED here")
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize("text,line", [
    ("SURVIVED here: why", "::error::SURVIVED here: why"),
    ("two\nlines\r\n  and\ttabs\n", "::error::two lines and tabs"),
    ("100% of %0A", "::error::100%25 of %250A"),
])
def test_an_annotation_is_one_escaped_line(text, line, monkeypatch, capsys):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    runner._annotate(text)
    assert capsys.readouterr() == (line + "\n", "")


def test_a_survivor_is_annotated(tmp_path, monkeypatch, capsys):
    setup_repo(tmp_path, monkeypatch, KILLS)  # its one row changes nothing
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert runner.run_mutants(["probe"]) == 1
    assert errors(capsys) == ["::error::SURVIVED probe/mutants.txt:1 (value.py): no-op control"]


def test_a_killed_mutant_is_not_annotated(tmp_path, monkeypatch, capsys):
    pkg = setup_repo(tmp_path, monkeypatch, KILLS)
    (pkg / "mutants.txt").write_text("value.py | VALUE = 1 | VALUE = 2 | wrong value\n")
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert runner.run_mutants(["probe"]) == 0
    assert errors(capsys) == []


def test_a_row_that_cannot_apply_is_annotated(tmp_path, monkeypatch, capsys):
    pkg = setup_repo(tmp_path, monkeypatch, KILLS)
    (pkg / "mutants.txt").write_text("gone.py | 100% | y | file was renamed\n")
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert runner.run_mutants(["probe"]) == 1
    [line] = errors(capsys)
    assert line.startswith("::error::FAIL probe/mutants.txt:1 (gone.py)") and line.endswith(": 100%25")


def test_a_package_that_fails_unmutated_is_annotated_on_one_line(tmp_path, monkeypatch, capsys):
    setup_repo(tmp_path, monkeypatch, "def test_value():\n    assert False\n")
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert runner.run_mutants(["probe"]) == 1
    [line] = errors(capsys)
    assert line.startswith("::error::FAIL probe: the tests fail on an unmutated copy") and "1 failed" in line
