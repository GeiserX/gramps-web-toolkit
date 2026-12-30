"""folios: two readings of one handwritten folio number, and the vote between them."""
import json
import shutil

import pytest

from gwt_fetch import cli, folios

HEAD = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"


def _tsv(tmp_path, text, name="read.tsv", conf=88.0):
    path = tmp_path / name
    path.write_text(HEAD + f"5\t1\t1\t1\t1\t1\t10\t10\t40\t20\t{conf}\t{text}\n", encoding="utf-8")
    return path


def test_a_reading_offers_only_folio_numbers(tmp_path):
    assert folios.readings(_tsv(tmp_path, "12v").read_text(encoding="utf-8")) == ["12v"]
    assert folios.readings(_tsv(tmp_path, "12").read_text(encoding="utf-8")) == ["12"]
    assert folios.readings(_tsv(tmp_path, "1734").read_text(encoding="utf-8")) == []  # a year is not a folio
    assert folios.readings(_tsv(tmp_path, "0").read_text(encoding="utf-8")) == []
    assert folios.readings(_tsv(tmp_path, "--").read_text(encoding="utf-8")) == []


def test_two_readings_that_agree_carry_the_number():
    assert folios.vote(["12"], ["12"]) == ("12", "agreed", "12", "12")


def test_two_readings_that_differ_are_settled_only_by_the_next_leaf():
    assert folios.vote(["12"], ["17"]) == (None, "undecided", "12", "17")
    assert folios.vote(["12"], ["17"], 11) == ("12", "continued", "12", "17")
    assert folios.vote(["17"], ["12"], 11) == ("12", "continued", "17", "12")
    assert folios.vote(["12"], ["17"], 20) == (None, "undecided", "12", "17")


def test_one_model_alone_is_a_single_reading_and_not_a_vote():
    assert folios.vote(["12"], []) == ("12", "single", "12", None)
    assert folios.vote([], []) == (None, "none", None, None)


def test_the_command_prints_the_vote_and_exits_0(tmp_path, capsys):
    a = _tsv(tmp_path, "12", "a.tsv")
    b = _tsv(tmp_path, "12", "b.tsv")
    assert cli.main(["folio-number", str(tmp_path / "x.png"), "--tsv-a", str(a), "--tsv-b", str(b)]) == 0
    out = capsys.readouterr().out
    assert "value\thow\tfirst\tsecond" in out and "12\tagreed\t12\t12" in out


def test_a_disagreement_with_no_tie_break_exits_1_and_keeps_both_readings(tmp_path, capsys):
    a = _tsv(tmp_path, "12", "a.tsv")
    b = _tsv(tmp_path, "17", "b.tsv")
    assert cli.main(["folio-number", str(tmp_path / "x.png"), "--tsv-a", str(a), "--tsv-b", str(b),
                     "--json"]) == 1
    got = capsys.readouterr()
    assert json.loads(got.out)["value"] is None
    assert (json.loads(got.out)["first"], json.loads(got.out)["second"]) == ("12", "17")
    assert "not guessed" in got.err


def test_a_previous_folio_settles_the_two_readings(tmp_path, capsys):
    a = _tsv(tmp_path, "12", "a.tsv")
    b = _tsv(tmp_path, "17", "b.tsv")
    assert cli.main(["folio-number", str(tmp_path / "x.png"), "--tsv-a", str(a), "--tsv-b", str(b),
                     "--previous", "11"]) == 0
    assert "12\tcontinued" in capsys.readouterr().out


def test_one_tsv_alone_is_refused(tmp_path, capsys):
    a = _tsv(tmp_path, "12", "a.tsv")
    assert cli.main(["folio-number", str(tmp_path / "x.png"), "--tsv-a", str(a)]) == 2
    assert "or neither" in capsys.readouterr().err


def test_a_box_is_required_to_read_a_view(tmp_path, capsys):
    image_mod = pytest.importorskip("PIL.Image")
    image = tmp_path / "view.png"
    image_mod.new("L", (300, 200), 255).save(image)
    assert cli.main(["folio-number", str(image)]) == 2
    assert "--box" in capsys.readouterr().err


def test_without_tesseract_it_refuses(tmp_path, monkeypatch, capsys):
    image_mod = pytest.importorskip("PIL.Image")
    image = tmp_path / "view.png"
    image_mod.new("L", (300, 200), 255).save(image)
    monkeypatch.setattr(shutil, "which", lambda name: None)
    assert cli.main(["folio-number", str(image), "--box", "0,0,100,40"]) == 2
    assert "tesseract is not installed" in capsys.readouterr().err


def test_the_citation_of_a_verso_is_fol_12v(capsys):
    assert cli.main(["folio-cite", "--folio", "12", "--side", "v"]) == 0
    out = capsys.readouterr().out
    assert "fol. 12v\tv" in out


def test_the_corner_and_the_shelfmark_are_carried_by_the_citation(capsys):
    assert cli.main(["folio-cite", "--folio", "12", "--corner", "top-right", "--book", "E-dépôt 209/3",
                     "--json"]) == 0
    got = json.loads(capsys.readouterr().out)
    assert got["cite"] == "E-dépôt 209/3, fol. 12"
    assert "top-right corner" in got["note"]


def test_a_side_counted_from_the_other_one_says_so(capsys):
    assert cli.main(["folio-cite", "--folio", "12", "--side", "v", "--read-on", "r", "--json"]) == 0
    got = json.loads(capsys.readouterr().out)
    assert "read on the r side" in got["note"]


def test_a_leaf_of_zero_or_a_side_that_is_neither_is_refused(capsys):
    assert cli.main(["folio-cite", "--folio", "0"]) == 2
    assert "1 to 9999" in capsys.readouterr().err


def _log(tmp_path, folios, name="log.tsv"):
    path = tmp_path / name
    path.write_text("".join(f"v{i}\t{f}\n" for i, f in enumerate(folios, 1)), encoding="utf-8")
    return path


def test_a_leaf_that_does_not_follow_the_one_before_is_named(tmp_path, capsys):
    assert cli.main(["folio-run", str(_log(tmp_path, ["12", "13", "15"]))]) == 1
    out = capsys.readouterr().out
    assert "14 missing" in out and out.count("\n") == 2


def test_two_sides_of_one_leaf_and_the_next_leaf_follow_in_order(tmp_path, capsys):
    assert cli.main(["folio-run", str(_log(tmp_path, ["12r", "12v", "13r", "13v"]))]) == 0
    assert "problem" in capsys.readouterr().out


def test_a_leaf_going_back_and_a_side_out_of_order_are_reported(tmp_path, capsys):
    assert cli.main(["folio-run", str(_log(tmp_path, ["12v", "12r", "11"]))]) == 1
    out = capsys.readouterr().out
    assert "backwards" in out or "out of order" in out


def test_a_declared_gap_is_not_reported(tmp_path, capsys):
    path = _log(tmp_path, ["12", "15"])
    assert cli.main(["folio-run", str(path), "--allow", "13", "--allow", "14"]) == 0
    assert cli.main(["folio-run", str(path)]) == 1


def test_a_row_that_is_not_a_folio_is_an_error(tmp_path, capsys):
    path = tmp_path / "bad.tsv"
    path.write_text("v1\t12\nv2\tfolded\n", encoding="utf-8")
    assert cli.main(["folio-run", str(path)]) == 2
    assert "not a folio" in capsys.readouterr().err


def test_a_leaf_that_comes_twice_is_reported(tmp_path, capsys):
    assert cli.main(["folio-run", str(_log(tmp_path, ["12", "13", "13"]))]) == 1
    assert "repeated" in capsys.readouterr().out


def test_a_folio_that_goes_back_is_reported(tmp_path, capsys):
    assert cli.main(["folio-run", str(_log(tmp_path, ["13", "12"]))]) == 1
    assert "backwards" in capsys.readouterr().out


def test_a_log_of_pages_is_read_by_pages_and_names_the_page_it_skips(tmp_path, capsys):
    assert cli.main(["folio-run", str(_log(tmp_path, ["12r", "12v", "14r"]))]) == 1
    assert "13r, 13v missing" in capsys.readouterr().out
