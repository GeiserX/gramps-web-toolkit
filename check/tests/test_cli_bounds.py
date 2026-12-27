"""gwt-check: what an empty diff prints, a negative --limit, and a --json file that cannot be written."""
import json
import os
import re
import stat

import pytest

from gwt_check import cli, selftest
from gwt_check.cli import main


def _write(path, tree):
    path.write_text(json.dumps({"tree": "t", "objects": tree}), encoding="utf-8")
    return str(path)


@pytest.fixture
def dump(tmp_path):
    return _write(tmp_path / "tree.json", selftest.clean_tree())


def _diff_lines(out):
    return [line for line in out.splitlines() if line.startswith(("changed:", "new:"))]


def test_an_empty_diff_says_none(dump, capsys):
    assert main(["check", dump, "--since", dump]) == 0
    assert _diff_lines(capsys.readouterr().out) == ["changed: none", "new: none"]


def test_a_diff_that_is_not_empty_still_says_how_many(tmp_path, dump, capsys):
    tree = selftest.clean_tree()
    tree["notes"][0]["change"] += 1
    later = _write(tmp_path / "later.json", tree)
    assert main(["check", later, "--since", dump]) == 0
    assert _diff_lines(capsys.readouterr().out) == ["changed: 1 notes", "new: none"]


LIMITED = [["check", "x"], ["repos", "x"], ["find", "Example", "x"], ["fill-places", "x"], ["links", "x"],
           ["component-evidence", "x"], ["act", "a", "x"], ["act-media", "x", "--person", "I0001"], ["cite-gaps", "x"],
           ["insight", "x"], ["public", "x", "y"], ["server", "history"], ["server", "search", "word"],
           ["server", "living", "x"], ["timeline", "h"]]


def test_the_list_of_limited_commands_is_complete():
    with open(cli.__file__, encoding="utf-8") as fh:
        assert len(re.findall(r'add_argument\("--limit"', fh.read())) == len(LIMITED)


@pytest.mark.parametrize("args", LIMITED, ids=lambda a: " ".join(a[:2]) if a[0] == "server" else a[0])
@pytest.mark.parametrize("value", ["-1", "-30", "1.5", "many"])
def test_a_limit_that_is_not_zero_or_more_exits_2_before_anything_is_read(args, value, capsys, monkeypatch):
    def reads(*_args, **_kw):
        raise AssertionError("nothing is read")
    monkeypatch.setattr(cli, "load", reads)
    monkeypatch.setattr(cli, "_client", reads)
    with pytest.raises(SystemExit) as stop:
        main([*args, "--limit", value])
    assert stop.value.code == 2
    out = capsys.readouterr()
    assert out.out == "" and f"argument --limit: must be a whole number, 0 or more, not '{value}'" in out.err


def test_a_zero_limit_prints_the_counts_and_no_finding(tmp_path, capsys):
    tree = selftest.clean_tree()
    selftest.p_orphan_note(tree)
    planted = _write(tmp_path / "planted.json", tree)
    assert main(["check", planted, "--limit", "0"]) == 1
    out = capsys.readouterr().out
    assert "... 1 more (--limit, or --json for all)" in out and "\n  N0099" not in out
    assert main(["check", planted, "--limit", "1"]) == 1
    assert "\n  N0099" in capsys.readouterr().out


@pytest.mark.parametrize("where", ["folder", "missing/report.json", "tree.json/report.json"])
def test_a_json_file_that_cannot_be_opened_exits_2_and_never_says_ok(tmp_path, dump, capsys, where):
    (tmp_path / "folder").mkdir()
    path = str(tmp_path / where)
    assert main(["check", dump, "--json", path]) == 2
    out = capsys.readouterr()
    assert out.out == "" and f"gwt-check: --json {path}: " in out.err


def test_a_json_file_that_fails_halfway_exits_2_and_never_says_ok(tmp_path, dump, capsys, monkeypatch):
    def full(*_args, **_kw):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(cli.json, "dump", full)
    assert main(["check", dump, "--json", str(tmp_path / "report.json")]) == 2
    out = capsys.readouterr()
    assert out.out == "" and "No space left on device" in out.err


def test_a_json_file_that_can_be_written_comes_with_the_summary(tmp_path, dump, capsys):
    report = tmp_path / "report.json"
    assert main(["check", dump, "--json", str(report)]) == 0
    assert "\nOK: 0 new finding(s)" in capsys.readouterr().out
    assert json.loads(report.read_text(encoding="utf-8"))["new"] == []


@pytest.mark.skipif(os.name != "posix", reason="POSIX modes")
def test_the_json_file_keeps_its_permission_guards(tmp_path, dump, capsys, monkeypatch):
    report, shared, link = tmp_path / "report.json", tmp_path / "shared.json", tmp_path / "link.json"
    report.write_text("the earlier report")
    report.chmod(0o644)
    shared.write_text("x" * 100_000)
    shared.chmod(0o664)
    link.symlink_to(shared)
    assert main(["check", dump, "--json", str(link)]) == 0
    assert stat.S_IMODE(shared.stat().st_mode) == 0o664 and json.loads(shared.read_text())["new"] == []

    def refused(*_args):
        raise PermissionError(1, "Operation not permitted")
    with monkeypatch.context() as m:
        m.setattr(os, "fchmod", refused)
        capsys.readouterr()
        assert main(["check", dump, "--json", str(report)]) == 2
    assert capsys.readouterr().out == "" and report.read_text() == "the earlier report"
    assert main(["check", dump, "--json", str(report)]) == 0
    assert stat.S_IMODE(report.stat().st_mode) == 0o600
