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



def test_a_folder_that_skips_a_number_in_the_middle(tmp_path):
    folder = _folder(tmp_path, [1, 2, 3, 4, 5, 8, 9, 10])
    assert gaps.numbering(gaps.views(folder)) == [(6, 7)]


def test_nothing_is_claimed_before_the_first_view_or_after_the_last(tmp_path):
    folder = _folder(tmp_path, [12, 13, 15])
    assert gaps.numbering(gaps.views(folder)) == [(14, 14)]


def test_a_log_of_dates_that_jumps_two_years(tmp_path):
    rows = [("v1", "1750-01-05"), ("v2", "1750-02-10"), ("v3", "1752-06-01")]
    assert gaps.date_holes(rows) == [("1750-02-10", "1752-06-01", 28)]
    assert gaps.date_holes(rows, 40) == []


def test_the_command_reports_both_kinds_of_hole(tmp_path, capsys):
    folder = _folder(tmp_path, [1, 2, 4])
    log = tmp_path / "acts.tsv"
    log.write_text("v1\t1750-01-05\nv2\t1750-02-10\nv3\t1751-01-02\n", encoding="utf-8")
    assert cli.main(["holes", "--dir", str(folder), "--dates", str(log)]) == 1
    out = capsys.readouterr().out
    assert "numbering\t3\t3\t1 view(s) skipped" in out
    assert "dates\t1750-02-10\t1751-01-02\t11 months" in out


def test_a_clean_folder_and_a_clean_log_exit_0(tmp_path, capsys):
    folder = _folder(tmp_path, [1, 2, 3])
    log = tmp_path / "acts.tsv"
    log.write_text("v1\t1750-01-05\nv2\t1750-02-10\n", encoding="utf-8")
    assert cli.main(["holes", "--dir", str(folder), "--dates", str(log)]) == 0


def test_neither_a_folder_nor_a_log_is_an_error(tmp_path, capsys):
    assert cli.main(["holes"]) == 2
    assert "--dir" in capsys.readouterr().err


def test_a_book_bound_out_of_order_is_named(tmp_path, capsys):
    log = tmp_path / "bound.tsv"
    log.write_text("v1\t1750-01-05\nv2\t1749-12-20\nv3\t1750-02-10\n", encoding="utf-8")
    assert cli.main(["view-order", str(log)]) == 1
    out = capsys.readouterr().out
    assert "v1\t1750-01-05" in out and "comes after 2 in the calendar" in out


def test_a_book_in_order_exits_0(tmp_path, capsys):
    log = tmp_path / "ok.tsv"
    log.write_text("v1\t1750-01-05\nv2\t1750-02-10\nv3\t1750-03-01\n", encoding="utf-8")
    assert cli.main(["view-order", str(log), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["problems"] == []


def test_a_row_without_a_date_is_an_error(tmp_path, capsys):
    log = tmp_path / "bad.tsv"
    log.write_text("v1\t1750-01-05\nv2\tfolded\n", encoding="utf-8")
    assert cli.main(["view-order", str(log)]) == 2
    assert "not a date" in capsys.readouterr().err


def test_a_series_is_two_years_or_one():
    assert gaps.parse_years("1835-1844") == (1835, 1844)
    assert gaps.parse_years("1835") == (1835, 1835)
    for bad in ("1844-1835", "1835-", "a-b", "1835-1844-1850"):
        with pytest.raises(ValueError):
            gaps.parse_years(bad)


def test_every_year_of_the_series_is_listed_with_its_acts(tmp_path, capsys):
    log = tmp_path / "acts.tsv"
    log.write_text("".join(f"v{n}\t{year}-06-01\n" for n, year in enumerate([1835, 1835, 1836, 1839, 1844], 1)),
                   encoding="utf-8")
    assert cli.main(["series", "--years", "1835-1844", "--dates", str(log)]) == 1
    got = capsys.readouterr()
    assert "1835\t2" in got.out and "1836\t1" in got.out and "1837\t0" in got.out
    assert "1837, 1838, 1840, 1841, 1842, 1843" in got.err


def test_a_series_with_every_year_read_exits_0(tmp_path, capsys):
    log = tmp_path / "acts.tsv"
    log.write_text("".join(f"v{n}\t{year}-01-02\n" for n, year in enumerate(range(1835, 1845), 1)),
                   encoding="utf-8")
    assert cli.main(["series", "--years", "1835-1844", "--dates", str(log), "--json"]) == 0
    got = json.loads(capsys.readouterr().out)
    assert got["missing"] == [] and len(got["years"]) == 10 and got["years"][-1]["year"] == 1844
