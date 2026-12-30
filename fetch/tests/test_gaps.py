"""gaps: the views a source declares against the files a folder holds."""
import json

import pytest

from gwt_fetch import cli, gaps
from gwt_fetch.locate import Unreadable


def _folder(tmp_path, numbers, name="reg"):
    folder = tmp_path / name
    folder.mkdir()
    for number in numbers:
        (folder / f"{number:04d}_view.jpg").write_bytes(b"invented")
    return folder


def test_the_declared_count_is_a_number_or_a_saved_answer(tmp_path):
    assert gaps.declared("17") == 17
    both = tmp_path / "unit.json"
    both.write_text(json.dumps({"counts": {"media": 17}}), encoding="utf-8")
    assert gaps.declared(str(both)) == 17
    bare = tmp_path / "bare.json"
    bare.write_text(json.dumps({"media": 9}), encoding="utf-8")
    assert gaps.declared(str(bare)) == 9
    for bad in ("abc", str(tmp_path / "gone.json")):
        with pytest.raises(Unreadable):
            gaps.declared(bad)


def test_a_part_file_and_an_empty_file_are_not_views(tmp_path):
    folder = _folder(tmp_path, [1, 2])
    (folder / "0003_view.jpg.part").write_bytes(b"half")
    (folder / "0004_view.jpg").write_bytes(b"")
    (folder / "cover.jpg").write_bytes(b"not numbered")
    assert sorted(gaps.views(folder)) == [1, 2]


def test_the_views_between_are_named(tmp_path):
    folder = _folder(tmp_path, [n for n in range(1, 18) if n not in (3, 9)])
    missing, extra, downloaded = gaps.reconcile(17, folder)
    assert missing == [3, 9] and extra == [] and downloaded == 15


def test_a_view_past_the_count_is_extra(tmp_path):
    folder = _folder(tmp_path, list(range(1, 19)))
    missing, extra, _downloaded = gaps.reconcile(17, folder)
    assert missing == [] and extra == [18]


def test_the_command_names_the_gaps_and_exits_1(tmp_path, capsys):
    folder = _folder(tmp_path, [n for n in range(1, 18) if n not in (3, 9)])
    assert cli.main(["reconcile", "17", "--dir", str(folder)]) == 1
    got = capsys.readouterr()
    assert "17\t15\t3, 9\t-" in got.out and "2 of 17 views" in got.err


def test_a_complete_folder_exits_0(tmp_path, capsys):
    folder = _folder(tmp_path, range(1, 18))
    assert cli.main(["reconcile", "17", "--dir", str(folder), "--json"]) == 0
    got = json.loads(capsys.readouterr().out)
    assert got == {"declared": 17, "downloaded": 17, "missing": [], "extra": []}


def test_a_count_of_no_views_is_refused(tmp_path, capsys):
    folder = _folder(tmp_path, [1])
    assert cli.main(["reconcile", "0", "--dir", str(folder)]) == 2
    assert "one or more views" in capsys.readouterr().err


def test_the_last_view_of_the_unit_is_reported_too(tmp_path):
    folder = _folder(tmp_path, range(1, 17))
    missing, extra, downloaded = gaps.reconcile(17, folder)
    assert missing == [17] and extra == [] and downloaded == 16
