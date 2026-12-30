"""audit: the views of a folder that repeat one already in it."""
import json

import pytest

from PIL import Image, ImageDraw  # noqa: E402

PIL = pytest.importorskip("PIL")

from gwt_fetch import audit, cli


def _view(path, ink=b"\x00" * 64):
    """A file that looks like a view from the outside: the command reads bytes, not pictures."""
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + ink)
    return path


def test_the_same_bytes_are_a_repeat(tmp_path):
    first = _view(tmp_path / "0001_view.png")
    (tmp_path / "0002_view.png").write_bytes(first.read_bytes())
    assert audit.duplicates(tmp_path) == [("0002_view.png", "0001_view.png")]


def test_two_pages_that_differ_by_one_byte_are_not_a_repeat(tmp_path):
    _view(tmp_path / "0001_view.png", b"\x00" * 64)
    _view(tmp_path / "0002_view.png", b"\x00" * 63 + b"\x01")
    assert audit.duplicates(tmp_path) == []


def test_a_file_that_is_not_a_view_is_left_alone(tmp_path):
    _view(tmp_path / "0001_view.png")
    (tmp_path / "notes.txt").write_text("not a view")
    (tmp_path / "empty.png").write_bytes(b"")
    assert [path.name for path in audit.views(tmp_path)] == ["0001_view.png"]


def test_the_command_names_the_repeat_and_exits_1(tmp_path, capsys):
    first = _view(tmp_path / "0001_view.png")
    (tmp_path / "0002_view.png").write_bytes(first.read_bytes())
    assert cli.main(["duplicates", "--dir", str(tmp_path)]) == 1
    out = capsys.readouterr()
    assert "view\tsame_as" in out.out
    assert "0002_view.png\t0001_view.png" in out.out


def test_a_clean_folder_exits_0(tmp_path, capsys):
    _view(tmp_path / "0001_view.png")
    assert cli.main(["duplicates", "--dir", str(tmp_path), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["duplicates"] == []


def test_a_missing_folder_is_an_error(tmp_path, capsys):
    assert cli.main(["duplicates", "--dir", str(tmp_path / "nope")]) == 2
    assert "no such folder" in capsys.readouterr().err


def _page(path, lines=12, dot=None):
    """A page of invented lines, so a folder can be built with soft, faint and clean views."""
    from PIL import Image, ImageDraw
    im = Image.new("L", (300, 400), 255)
    draw = ImageDraw.Draw(im)
    for i in range(lines):
        y = 30 + i * 28
        draw.rectangle([30, y, 270, y + 8], fill=0)
    if dot is not None:
        draw.rectangle([dot, dot, dot + 20, dot + 20], fill=0)
    im.save(path)


def _folder_with_problems(tmp_path):
    folder = tmp_path / "reg"
    folder.mkdir()
    for number, lines in ((1, 4), (2, 9), (3, 15), (5, 6)):
        _page(folder / f"{number:04d}_view.png", lines=lines, dot=40 + number)
    (folder / "0005b_view.png").write_bytes((folder / "0005_view.png").read_bytes())  # the same bytes
    (folder / "0006_view.jpg").write_bytes(b"<html>refused</html>")  # a refusal saved as an image
    (folder / "refusal.html").write_bytes(b"<html>blocked</html>")  # a refusal saved beside the views
    return folder


def test_a_folder_is_summed_up_in_five_rows(tmp_path, capsys):
    folder = _folder_with_problems(tmp_path)
    assert cli.main(["folder-report", "--dir", str(folder), "--json"]) == 1
    got = json.loads(capsys.readouterr().out)["report"]
    assert got["views"]["count"] == 6
    assert got["refusals"]["count"] == 2
    assert "0006_view.jpg" in got["refusals"]["detail"] and "refusal.html" in got["refusals"]["detail"]
    assert got["holes"]["count"] == 1 and got["holes"]["detail"] == "4-4"
    assert got["duplicates"]["count"] == 1
    assert got["flagged"]["count"] == 0


def test_a_clean_folder_report_exits_0(tmp_path, capsys):
    folder = tmp_path / "clean"
    folder.mkdir()
    for number, lines in ((1, 4), (2, 9), (3, 15)):
        _page(folder / f"{number:04d}_view.png", lines=lines, dot=40 + number)
    assert cli.main(["folder-report", "--dir", str(folder)]) == 0
    assert "views\t3" in capsys.readouterr().out


def _sweep(tmp_path, name, pages):
    folder = tmp_path / name
    folder.mkdir()
    for number, lines in pages.items():
        _page(folder / f"{number:04d}_view.png", lines=lines, dot=40 + number)
    return folder


def test_two_sweeps_are_compared_by_number_and_by_bytes(tmp_path, capsys):
    first = _sweep(tmp_path, "first", {1: 4, 2: 9, 3: 15})
    second = _sweep(tmp_path, "second", {2: 4, 3: 15, 4: 7})  # 1 dropped, 4 added, 2 downloaded again differently
    assert cli.main(["folder-diff", str(first), str(second)]) == 1
    out = capsys.readouterr().out
    assert "removed\t0001_view.png" in out
    assert "added\t0004_view.png" in out
    assert "changed\t0002_view.png" in out and "0003_view.png" not in out


def test_two_identical_sweeps_exit_0(tmp_path, capsys):
    first = _sweep(tmp_path, "first", {1: 4, 2: 9})
    second = _sweep(tmp_path, "second", {1: 4, 2: 9})
    assert cli.main(["folder-diff", str(first), str(second), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["changes"] == []


def test_a_folder_that_is_not_there_is_an_error(tmp_path, capsys):
    first = _sweep(tmp_path, "first", {1: 4})
    assert cli.main(["folder-diff", str(first), str(tmp_path / "gone")]) == 2
    assert "no such folder" in capsys.readouterr().err


def _catalogue(tmp_path, units, name="catalogue.json"):
    path = tmp_path / name
    path.write_text(json.dumps({"roll": "DEMO-1", "units": units}), encoding="utf-8")
    return path


def test_the_catalogue_is_read_unit_by_unit(tmp_path):
    path = _catalogue(tmp_path, [{"shelfmark": "GG 12", "views": [1, 4]},
                                 {"shelfmark": "GG 13", "views": [5, 8]}])
    assert audit.catalogue(path.read_text(encoding="utf-8")) == [("GG 12", 1, 4), ("GG 13", 5, 8)]
    for bad in ({"units": []}, {"units": [{"shelfmark": "GG 12", "views": [4, 1]}]},
                {"units": [{"shelfmark": "GG 12", "views": [1, 5]}, {"shelfmark": "GG 13", "views": [5, 9]}]},
                {"units": [{"shelfmark": "", "views": [1, 5]}]}):
        with pytest.raises(ValueError):
            audit.catalogue(json.dumps(bad))


def test_each_unit_is_measured_against_the_folder(tmp_path, capsys):
    folder = tmp_path / "roll"
    folder.mkdir()
    for number in (1, 2, 4, 5, 6, 9):  # 3 missing from GG 12, 7 and 8 missing from GG 13, 9 outside
        _page(folder / f"{number:04d}_view.png", lines=4 + number, dot=40 + number)
    path = _catalogue(tmp_path, [{"shelfmark": "GG 12", "views": [1, 4]},
                                 {"shelfmark": "GG 13", "views": [5, 8]}])
    assert cli.main(["catalogue-check", "--catalogue", str(path), "--dir", str(folder)]) == 1
    got = capsys.readouterr()
    assert "GG 12\t4\t3\t3\t0" in got.out
    assert "GG 13\t4\t2\t7, 8\t1" in got.out
    assert "GG 12: 1 view(s)" in got.err and "1 file(s) fall in no unit" in got.err


def test_a_complete_roll_exits_0(tmp_path, capsys):
    folder = tmp_path / "roll"
    folder.mkdir()
    for number in range(1, 5):
        _page(folder / f"{number:04d}_view.png", lines=4 + number, dot=40 + number)
    path = _catalogue(tmp_path, [{"shelfmark": "GG 12", "views": [1, 4]}])
    assert cli.main(["catalogue-check", "--catalogue", str(path), "--dir", str(folder), "--json"]) == 0
    got = json.loads(capsys.readouterr().out)["units"]
    assert got[0]["missing"] == "" and got[0]["outside"] == 0


def _book(tmp_path, extra=None, name="book"):
    folder = tmp_path / name
    folder.mkdir()
    for number in range(1, 5):
        _page(folder / f"{number:04d}_view.png", lines=12, dot=60 + number)
    if extra is not None:
        extra(folder)
    return folder


def test_a_view_that_is_not_of_the_book_is_named(tmp_path, capsys):
    def cover(folder):  # another size and another share of ink: the cover of another register
        im = Image.new("L", (600, 200), 255)
        ImageDraw.Draw(im).rectangle([40, 60, 560, 90], fill=0)
        im.save(folder / "0005_view.png")

    folder = _book(tmp_path, cover)
    assert cli.main(["intruders", "--dir", str(folder)]) == 1
    got = capsys.readouterr()
    assert "0005_view.png" in got.out and "600x200" in got.out
    assert "0001_view.png" not in got.out


def test_a_book_of_like_pages_has_no_intruder(tmp_path, capsys):
    folder = _book(tmp_path)
    assert cli.main(["intruders", "--dir", str(folder), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["intruders"] == []


def test_fewer_than_three_views_have_no_median(tmp_path, capsys):
    folder = tmp_path / "small"
    folder.mkdir()
    _page(folder / "0001_view.png", lines=12)
    _page(folder / "0002_view.png", lines=12)
    assert cli.main(["intruders", "--dir", str(folder)]) == 2
    assert "three views or more" in capsys.readouterr().err


def test_a_page_of_the_same_size_with_another_hand_is_named(tmp_path, capsys):
    def thin(folder):  # the same canvas, but two lines where the book has twelve
        _page(folder / "0005_view.png", lines=2)

    folder = _book(tmp_path, thin, "thin")
    assert cli.main(["intruders", "--dir", str(folder)]) == 1
    got = capsys.readouterr()
    assert "0005_view.png" in got.out and "lines against a book of" in got.out


def test_a_page_of_the_same_size_and_lines_with_more_ink_is_named(tmp_path, capsys):
    def heavy(folder):  # twelve lines again, but each one three times as thick
        im = Image.new("L", (300, 400), 255)
        draw = ImageDraw.Draw(im)
        for i in range(12):
            y = 30 + i * 28
            draw.rectangle([30, y, 270, y + 24], fill=0)
        im.save(folder / "0005_view.png")

    folder = _book(tmp_path, heavy, "heavy")
    assert cli.main(["intruders", "--dir", str(folder)]) == 1
    got = capsys.readouterr()
    assert "0005_view.png" in got.out and "ink against a book of" in got.out


def _logged(tmp_path, rows, name="log.tsv"):
    path = tmp_path / name
    path.write_text("".join(row + "\n" for row in rows), encoding="utf-8")
    return path


def _three(tmp_path):
    folder = tmp_path / "reg"
    folder.mkdir()
    for number, lines in ((1, 4), (2, 9), (3, 15)):
        _page(folder / f"{number:04d}_view.png", lines=lines, dot=40 + number)
    return folder


def test_every_view_is_settled_by_the_log(tmp_path, capsys):
    folder = _three(tmp_path)
    log = _logged(tmp_path, ["0001_view.png\tsi", "0002_view.png\tno\tsalio borrosa", "0003_view.png\tsi"])
    assert cli.main(["reading-log", "--dir", str(folder), "--log", str(log)]) == 0
    out = capsys.readouterr().out
    assert "0002_view.png\tnot opened\tsalio borrosa" in out


def test_a_view_the_log_never_names_is_a_hole(tmp_path, capsys):
    folder = _three(tmp_path)
    log = _logged(tmp_path, ["0001_view.png\tsi", "0002_view.png\tsi"])
    assert cli.main(["reading-log", "--dir", str(folder), "--log", str(log), "--json"]) == 1
    got = json.loads(capsys.readouterr().out)["views"]
    assert {"view": "0003_view.png", "state": "unrecorded", "detail": "the log does not name it"} in got


def test_a_view_not_opened_without_a_reason_is_not_settled(tmp_path, capsys):
    folder = _three(tmp_path)
    log = _logged(tmp_path, ["0001_view.png\tsi", "0002_view.png\tno", "0003_view.png\tsi"])
    assert cli.main(["reading-log", "--dir", str(folder), "--log", str(log)]) == 1
    assert "no reason given" in capsys.readouterr().out


def test_a_view_the_folder_does_not_have_is_named(tmp_path, capsys):
    folder = _three(tmp_path)
    log = _logged(tmp_path, ["0001_view.png\tsi", "0002_view.png\tsi", "0003_view.png\tsi", "0009_view.png\tsi"])
    assert cli.main(["reading-log", "--dir", str(folder), "--log", str(log)]) == 1
    assert "not in the folder" in capsys.readouterr().out


def test_a_header_line_is_not_a_view(tmp_path, capsys):
    folder = _three(tmp_path)
    log = tmp_path / "log.tsv"
    log.write_text("vista\testado\tmotivo\n0001_view.png\tsi\t\n0002_view.png\tsi\t\n0003_view.png\tsi\t\n")
    assert cli.main(["reading-log", "--dir", str(folder), "--log", str(log)]) == 0
    out = capsys.readouterr().out
    assert "vista" not in out and "not in the folder" not in out
