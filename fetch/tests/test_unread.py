import pytest

from gwt_fetch import unread
from gwt_fetch.cli import main

VIEW = b"\x00\xff" * 500  # 1000 bytes, no text a reader would take for a page
REFUSAL = b"<html><body>403 Forbidden</body></html>"


def folder(tmp_path, sizes: dict[str, bytes]) -> str:
    for name, body in sizes.items():
        (tmp_path / name).write_bytes(body)
    return str(tmp_path)


def sweep(tmp_path):
    """Three reasons in one folder: one view read, two never opened, one blank, one refused."""
    return folder(tmp_path, {
        "0001_a.jpg": VIEW,
        "0002_a.jpg": VIEW,
        "0003_a.jpg": VIEW,
        "0004_blank.jpg": VIEW[:100],  # a tenth of the median: below the blank threshold
        "0005_refused.jpg": REFUSAL,
    })


def test_the_three_reasons_are_counted_apart(tmp_path):
    held = unread.present(sweep(tmp_path), 0.55)
    got = unread.classify(None, held, {1})
    assert got == {"refused": [5], "blank": [4], "not opened": [2, 3]}


def test_a_refused_view_is_never_counted_as_blank(tmp_path):
    # a refusal is small, so the size alone would call it blank: nothing was served, so its size says nothing
    held = unread.present(folder(tmp_path, {"0001_a.jpg": VIEW, "0002_a.jpg": VIEW,
                                           "0003_refused.jpg": REFUSAL}), 0.55)
    assert held[3] == "refused"
    got = unread.classify(None, held, set())
    assert got["refused"] == [3] and "blank" not in got


def test_a_view_declared_and_never_downloaded_is_absent_only_when_the_total_is_known(tmp_path):
    held = unread.present(folder(tmp_path, {"0001_a.jpg": VIEW, "0002_a.jpg": VIEW}), 0.55)
    assert "absent" not in unread.classify(None, held, {1, 2})
    got = unread.classify(4, held, {1, 2})
    assert got == {"absent": [3, 4]}


def test_a_view_the_log_names_is_read_whatever_the_folder_holds(tmp_path):
    held = unread.present(folder(tmp_path, {"0001_a.jpg": VIEW[:50], "0002_a.jpg": VIEW}), 0.55)
    assert held[1] == "suspect_blank"
    assert unread.classify(3, held, {1, 2, 3}) == {}  # 1 looks blank but was read; 3 was never downloaded
    assert unread.classify(3, held, {1}) == {"not opened": [2], "absent": [3]}


def test_the_report_names_each_reason_with_its_ranges(tmp_path):
    held = unread.present(sweep(tmp_path), 0.55)
    lines, ok = unread.report(6, unread.classify(6, held, {1}))
    assert not ok
    assert lines[0] == "5 of 6 views left unread"
    assert "refused" in lines[1] and "5" in lines[1]
    assert "absent" in lines[2] and "6" in lines[2]
    assert "not opened" in lines[4] and "2-3" in lines[4]


def test_a_complete_read_says_so(tmp_path):
    held = unread.present(folder(tmp_path, {"0001_a.jpg": VIEW}), 0.55)
    assert unread.report(1, unread.classify(1, held, {1})) == (["every view was read"], True)


@pytest.mark.parametrize("expr,want", [("1-3,5", {1, 2, 3, 5}), ("4", {4}), (" 2 , 2-3 ", {2, 3})])
def test_views_are_read_without_a_total(expr, want):
    assert unread.parse_read(expr, None) == want


@pytest.mark.parametrize("expr", ["3-", "-3", "1-a", "5-2"])
def test_an_open_or_backwards_range_without_a_total_is_refused(expr):
    with pytest.raises(ValueError):
        unread.parse_read(expr, None)


def test_a_total_lets_an_open_range_reach_the_end():
    assert unread.parse_read("4-", 6) == {4, 5, 6}


@pytest.mark.parametrize("value,want", [("0012", 12), ("12", 12), ("0012_p3.jpg", 12), ("v0007", 7),
                                        ("", None), ("pagina", None), ("12a", 12)])
def test_a_log_value_names_its_view(value, want):
    assert unread.view_number(value) == want


@pytest.mark.parametrize("column", ["vista", "view", "imagen", "image", "file", "fichero", "VISTA"])
def test_a_log_is_read_by_any_of_its_view_columns(tmp_path, column):
    log = tmp_path / "log.tsv"
    log.write_text(f"libro\t{column}\nA\t0002\nA\t0003_p3.jpg\n", encoding="utf-8")
    assert unread.log_views(str(log)) == {2, 3}


def test_a_log_with_no_view_column_is_an_error(tmp_path):
    log = tmp_path / "log.tsv"
    log.write_text("libro\tnota\nA\tleida\n", encoding="utf-8")
    with pytest.raises(ValueError, match="no view column"):
        unread.log_views(str(log))


def test_the_command_exits_zero_when_every_view_was_read(tmp_path):
    d = folder(tmp_path, {"0001_a.jpg": VIEW, "0002_a.jpg": VIEW})
    assert main(["unread", "--dir", d, "--read", "1-2"]) == 0


def test_the_command_exits_one_and_names_what_it_left_unread(tmp_path, capsys):
    d = sweep(tmp_path)
    assert main(["unread", "--dir", d, "--read", "1"]) == 1
    out = capsys.readouterr().out
    assert "views left unread" in out and "refused" in out and "blank" in out and "not opened" in out


def test_the_command_reads_a_reading_log(tmp_path):
    d = sweep(tmp_path)
    log = tmp_path / "log.tsv"
    log.write_text("libro\tvista\nA\t0001\nA\t0002\nA\t0003\n", encoding="utf-8")
    assert main(["unread", "--dir", d, "--log", str(log)]) == 1


def test_a_missing_folder_or_an_empty_one_exits_two(tmp_path):
    assert main(["unread", "--dir", str(tmp_path / "nope")]) == 2
    assert main(["unread", "--dir", str(tmp_path)]) == 2


def test_a_total_below_one_exits_two(tmp_path):
    d = folder(tmp_path, {"0001_a.jpg": VIEW})
    assert main(["unread", "--dir", d, "--total", "0"]) == 2
