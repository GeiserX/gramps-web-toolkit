"""ocr-expect: the act the OCR claims to be, word for word, and a formula read with one letter wrong is broken."""
import json

from gwt_fetch import ocr_expect

HEADER = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"


def _tsv(words):
    rows = ["\t".join(map(str, [1, 1, 0, 0, 0, 0, 0, 0, 1200, 1600, -1, ""]))]
    for number, (text, conf) in enumerate(words, 1):
        rows.append("\t".join(map(str, [5, 1, 1, 1, 1, number, 100 + number * 40, 100, 60, 24, conf, text])))
    return HEADER + "\n" + "\n".join(rows) + "\n"


def _page(*words):
    return ocr_expect.words(_tsv([(word, 90) for word in words]))


def test_an_act_that_holds_the_name_the_year_and_the_formula_matches():
    words = _page("Bautismo", "de", "Juan", "Corbela", "hija", "de", "Pedro", "ano", "1732")
    report = ocr_expect.check(words, ["Juan Corbela"], [1732], ["hija de"])
    assert report["verdict"] == "matches"
    assert [row["verdict"] for row in report["rows"]] == ["found", "found", "found"]


def test_a_formula_read_with_one_letter_wrong_is_broken_and_never_found():
    words = _page("Bautismo", "de", "Juan", "Corbela", "hiia", "de", "Pedro", "1732")
    report = ocr_expect.check(words, ["Juan Corbela"], [1732], ["hija de"])
    formula = report["rows"][2]
    assert (formula["verdict"], formula["read"]) == ("broken", "hiia de")
    assert report["verdict"] == "partial"


def test_a_year_one_digit_away_is_broken_and_never_a_near_enough_year():
    report = ocr_expect.check(_page("ano", "1731"), [], [1732])
    assert (report["rows"][0]["verdict"], report["rows"][0]["read"]) == ("broken", "1731")


def test_a_name_the_page_does_not_hold_is_missing():
    report = ocr_expect.check(_page("Juan", "Corbela"), ["Ana Muestra"], [1732], ["hija de"])
    assert [row["verdict"] for row in report["rows"]] == ["missing", "missing", "missing"]
    assert report["verdict"] == "nothing"


def test_a_name_two_letters_off_is_not_the_name():
    report = ocr_expect.check(_page("Corvelan"), ["Corbelano"], [], [])
    assert report["rows"][0]["verdict"] == "missing"  # nine letters allow one edit, not two


def test_a_four_letter_name_may_lose_one_letter_and_is_then_broken():
    report = ocr_expect.check(_page("Jaan"), ["Juan"], [], [])
    assert (report["rows"][0]["verdict"], report["rows"][0]["read"]) == ("broken", "Jaan")


def test_the_text_may_be_given_instead_of_a_word_table(tmp_path, capsys):
    path = tmp_path / "page.txt"
    path.write_text("Bautismo de Juan Corbela hija de Pedro ano 1732\n", encoding="utf-8")
    args = type("A", (), {"tsv": None, "text": str(path), "name": ["Juan Corbela"], "year": [1732],
                          "formula": ["hija de"], "json": True})()
    assert ocr_expect.run(args, None) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["verdict"] == "matches" and report["kind"] == "screen" and report["reading"] is False


def test_a_doubt_exits_one_and_a_match_exits_zero(tmp_path, capsys):
    path = tmp_path / "page.txt"
    path.write_text("Bautismo de Juan Corbela hiia de Pedro 1732\n", encoding="utf-8")
    args = type("A", (), {"tsv": None, "text": str(path), "name": ["Juan Corbela"], "year": [1732],
                          "formula": ["hija de"], "json": False})()
    assert ocr_expect.run(args, None) == 1
    out = capsys.readouterr()
    assert "partial" in out.err and ocr_expect.CAUTION in out.err


def test_two_sources_or_no_expectation_are_refused(tmp_path, capsys):
    page = tmp_path / "page.txt"
    page.write_text("Juan\n", encoding="utf-8")
    for values in ({"tsv": str(page), "text": str(page), "name": ["Juan"], "year": [], "formula": []},
                   {"tsv": None, "text": None, "name": ["Juan"], "year": [], "formula": []},
                   {"tsv": None, "text": str(page), "name": [], "year": [], "formula": []}):
        args = type("A", (), {**values, "json": False})()
        assert ocr_expect.run(args, None) == 2
    assert "give one" in capsys.readouterr().err
