"""ocr-unsure: the three words worth a reader's turn, each with its box and its reason."""
import json

from gwt_fetch import ocr_unsure

HEADER = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"


def _tsv(words):
    rows = ["\t".join(map(str, [1, 1, 0, 0, 0, 0, 0, 0, 1200, 1600, -1, ""]))]
    for number, (text, conf) in enumerate(words, 1):
        rows.append("\t".join(map(str, [5, 1, 1, 1, 1, number, 100 + number * 40, 200, 60, 24, conf, text])))
    return HEADER + "\n" + "\n".join(rows) + "\n"


def _args(tmp_path, words, json_out=False, min_conf=70):
    path = tmp_path / "page.tsv"
    path.write_text(_tsv(words), encoding="utf-8")
    return type("A", (), {"tsv": str(path), "json": json_out, "min_conf": min_conf})()


def test_three_doubts_are_listed_with_their_reason_and_a_good_word_is_not(tmp_path, capsys):
    args = _args(tmp_path, [("Juan", 92), ("Corbela", 45), ("l73", 90), ("bnmz", 88)], json_out=True)
    assert ocr_unsure.run(args, None) == 0
    rows = json.loads(capsys.readouterr().out)["rows"]
    assert [(row["word"], row["reason"]) for row in rows] == [
        ("Corbela", "faint"), ("bnmz", "odd"), ("l73", "mixed")]


def test_the_words_come_with_the_box_to_cut_them_out(tmp_path, capsys):
    args = _args(tmp_path, [("Corbela", 45)], json_out=True)
    assert ocr_unsure.run(args, None) == 0
    row = json.loads(capsys.readouterr().out)["rows"][0]
    assert (row["x"], row["y"], row["width"], row["height"]) == (140, 200, 60, 24)


def test_a_word_can_be_unsure_for_two_reasons_at_once(tmp_path, capsys):
    args = _args(tmp_path, [("l73", 40)], json_out=True)
    assert ocr_unsure.run(args, None) == 0
    assert json.loads(capsys.readouterr().out)["rows"][0]["reason"] == "faint+mixed"


def test_the_least_sure_comes_first(tmp_path, capsys):
    args = _args(tmp_path, [("zumo", 60), ("dos", 12), ("arte", 45)], json_out=True)
    assert ocr_unsure.run(args, None) == 0
    assert [row["word"] for row in json.loads(capsys.readouterr().out)["rows"]] == ["dos", "arte", "zumo"]


def test_a_confidence_outside_its_range_is_refused_and_the_caution_is_printed(tmp_path, capsys):
    assert ocr_unsure.run(_args(tmp_path, [("Juan", 90)], min_conf=101), None) == 2
    assert "must be 0 to 100" in capsys.readouterr().err
    assert ocr_unsure.run(_args(tmp_path, [("Juan", 90)]), None) == 0
    out = capsys.readouterr()
    assert "0 word(s) to look at" in out.err and ocr_unsure.CAUTION in out.err
