"""ocr-formulas: four formulas of one act, what follows each, and a formula read with a letter wrong."""
import json

from gwt_fetch import ocr_formulas


def _scan(text):
    return ocr_formulas.scan(text.split())


def test_four_formulas_of_one_act_are_found_with_what_follows_each():
    report = _scan("Bautismo de Juan Corbela hijo de Pedro Corbela y de Ana Gil viudo de Maria Sanz "
                   "hijo legitimo de los dichos fueron testigos Pedro Gil y Ana Sanz vecinos")
    assert [(row["kind"], row["formula"], row["verdict"]) for row in report["rows"]] == [
        ("filiation", "hijo de", "found"), ("marital", "viudo de", "found"),
        ("legitimacy", "hijo legitimo", "found"), ("witness", "fueron testigos", "found")]
    assert report["rows"][0]["after"] == "Pedro Corbela y de"
    assert report["found"] == 4 and report["kind"] == "screen" and report["reading"] is False


def test_a_formula_read_with_one_letter_wrong_is_broken_and_never_found():
    report = _scan("Dice hiia de Pedro Corbela")
    assert [(row["formula"], row["verdict"], row["read"]) for row in report["rows"]] == [
        ("hija de", "broken", "hiia de")]


def test_a_formula_the_page_does_not_hold_is_not_listed():
    kinds = [row["kind"] for row in _scan("Bautismo de Juan Corbela")["rows"]]
    assert kinds == []


def test_a_formula_read_twice_is_listed_once_with_its_count():
    report = _scan("hija de Pedro y hija de Ana")
    assert len(report["rows"]) == 1 and report["rows"][0]["count"] == 2


def test_case_accents_and_punctuation_are_folded():
    report = _scan("Hija, de Pedro. HIJA DE Ana")
    assert report["rows"][0]["formula"] == "hija de" and report["rows"][0]["count"] == 2


def test_the_text_may_be_a_word_table_or_a_text_and_the_json_is_a_screen(tmp_path, capsys):
    page = tmp_path / "page.txt"
    page.write_text("hijo de Pedro Corbela\n", encoding="utf-8")
    args = type("A", (), {"tsv": None, "text": str(page), "json": True})()
    assert ocr_formulas.run(args, None) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["rows"][0]["formula"] == "hijo de" and report["reading"] is False


def test_two_sources_or_no_source_are_refused(tmp_path, capsys):
    page = tmp_path / "page.txt"
    page.write_text("hijo de Pedro\n", encoding="utf-8")
    for values in ({"tsv": str(page), "text": str(page)}, {"tsv": None, "text": None}):
        args = type("A", (), {**values, "json": False})()
        assert ocr_formulas.run(args, None) == 2
    assert "give one" in capsys.readouterr().err
