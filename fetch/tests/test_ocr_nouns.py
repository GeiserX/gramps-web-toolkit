"""ocr-nouns: the proper nouns a pass read, and which of them the surname table already holds."""
import json

from gwt_fetch import ocr_nouns

HEADER = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"


def _tsv(words):
    rows = ["\t".join(map(str, [1, 1, 0, 0, 0, 0, 0, 0, 1200, 1600, -1, ""]))]
    for number, word in enumerate(words, 1):
        rows.append("\t".join(map(str, [5, 1, 1, 1, 1, number, 100 + number * 40, 100, 60, 24, 90, word])))
    return HEADER + "\n" + "\n".join(rows) + "\n"


def _args(tmp_path, text, variants=None, json_out=False):
    page = tmp_path / "page.txt"
    page.write_text(text, encoding="utf-8")
    path = None
    if variants is not None:
        table = tmp_path / "variants.json"
        table.write_text(json.dumps(variants), encoding="utf-8")
        path = str(table)
    return type("A", (), {"tsv": None, "text": str(page), "variants": path, "json": json_out})()


def test_a_surname_the_table_holds_a_spelling_of_and_a_new_name(tmp_path, capsys):
    args = _args(tmp_path, "Bautismo de Juan Corbela Corvelan\n", {"Corbela": ["Corvelan"]}, json_out=True)
    assert ocr_nouns.run(args, None) == 0
    report = json.loads(capsys.readouterr().out)
    links = {row["noun"]: (row["link"], row["surname"]) for row in report["rows"]}
    assert links == {"Juan": ("new", ""), "Corbela": ("known", "Corbela"), "Corvelan": ("variant", "Corbela")}
    assert (report["known"], report["variant"], report["new"]) == (1, 1, 1)
    assert report["kind"] == "screen" and report["reading"] is False


def test_the_words_an_act_capitalises_for_its_own_reasons_are_not_names(tmp_path, capsys):
    args = _args(tmp_path, "En la villa de Madrid Item Testigo Ano 1732\n", {}, json_out=True)
    assert ocr_nouns.run(args, None) == 0
    nouns = [row["noun"] for row in json.loads(capsys.readouterr().out)["rows"]]
    assert nouns == ["Madrid"]


def test_a_name_written_in_lower_case_is_not_seen_and_the_caution_says_so(tmp_path, capsys):
    args = _args(tmp_path, "juan corbela\n", {})
    assert ocr_nouns.run(args, None) == 0
    out = capsys.readouterr()
    assert "0 nouns" in out.err and ocr_nouns.CAUTION in out.err


def test_accents_are_folded_against_the_table(tmp_path, capsys):
    args = _args(tmp_path, "Pérez\n", {"Perez": []}, json_out=True)
    assert ocr_nouns.run(args, None) == 0
    assert json.loads(capsys.readouterr().out)["rows"][0]["link"] == "known"


def test_a_noun_read_twice_is_listed_once_with_its_count_and_the_first_spelling(tmp_path, capsys):
    args = _args(tmp_path, "Zoe Zoe Ana CORBELA Corbela\n", {}, json_out=True)
    assert ocr_nouns.run(args, None) == 0
    rows = json.loads(capsys.readouterr().out)["rows"]
    assert [(row["noun"], row["count"]) for row in rows] == [("CORBELA", 2), ("Zoe", 2), ("Ana", 1)]


def test_a_word_table_is_read_as_well_as_a_text(tmp_path, capsys):
    page = tmp_path / "page.tsv"
    page.write_text(_tsv(["Corbela", "de", "Pedro"]), encoding="utf-8")
    args = type("A", (), {"tsv": str(page), "text": None, "variants": None, "json": True})()
    assert ocr_nouns.run(args, None) == 0
    nouns = [row["noun"] for row in json.loads(capsys.readouterr().out)["rows"]]
    assert nouns == ["Corbela", "Pedro"]  # without a table every noun is new


def test_two_sources_or_no_source_are_refused(tmp_path, capsys):
    page = tmp_path / "page.txt"
    page.write_text("Juan\n", encoding="utf-8")
    for values in ({"tsv": str(page), "text": str(page), "variants": None},
                   {"tsv": None, "text": None, "variants": None}):
        args = type("A", (), {**values, "json": False})()
        assert ocr_nouns.run(args, None) == 2
    assert "give one" in capsys.readouterr().err
