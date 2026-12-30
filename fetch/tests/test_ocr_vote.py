"""ocr-vote: two engines agree, disagree and miss different words, and the vote says which is which."""
import json


from gwt_fetch import ocr_vote

HEADER = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"


def _tsv(words, page=(1200, 1600)):
    """A Tesseract word table: its own page row, then one row per invented word."""
    rows = ["\t".join(map(str, [1, 1, 0, 0, 0, 0, 0, 0, page[0], page[1], -1, ""]))]
    for number, word in enumerate(words, 1):
        rows.append("\t".join(map(str, [5, 1, 1, 1, 1, number, word.get("left", 100), word["top"],
                                        word.get("width", 60), word.get("height", 24), word["conf"],
                                        word["text"]])))
    return HEADER + "\n" + "\n".join(rows) + "\n"


def _write(tmp_path, name, tsv):
    path = tmp_path / name
    path.write_text(tsv, encoding="utf-8")
    return str(path)


def test_the_words_the_two_engines_agree_on_are_agreed_and_the_rest_are_listed(tmp_path):
    first = ocr_vote.words(_tsv([{"text": "Juan", "top": 100, "conf": 92},
                                 {"text": "Perez", "top": 100, "left": 180, "conf": 88},
                                 {"text": "Lopez", "top": 500, "left": 400, "conf": 90}]))
    second = ocr_vote.words(_tsv([{"text": "Juan", "top": 101, "left": 102, "conf": 90},
                                  {"text": "Peres", "top": 100, "left": 181, "conf": 80},
                                  {"text": "Maria", "top": 300, "conf": 85}]))
    report = ocr_vote.vote(first, second)
    assert (report["agreed"], report["disagreed"], report["first_only"], report["second_only"]) == (1, 1, 1, 1)
    kinds = [row["kind"] for row in report["rows"]]
    assert kinds == ["agreed", "disagreed", "first-only", "second-only"]
    assert report["text"] == "Juan Perez"  # a word only one engine saw never enters the voted text


def test_a_disagreement_takes_the_higher_confidence_and_keeps_both_readings():
    first = ocr_vote.words(_tsv([{"text": "Lopez", "top": 100, "conf": 61}]))
    second = ocr_vote.words(_tsv([{"text": "L6pez", "top": 100, "conf": 77}]))
    row = ocr_vote.vote(first, second)["rows"][0]
    assert (row["kind"], row["text"], row["first"], row["second"]) == ("disagreed", "L6pez", "Lopez", "L6pez")


def test_a_tie_leaves_the_first_engines_reading_and_still_says_they_disagree():
    first = ocr_vote.words(_tsv([{"text": "Ana", "top": 100, "conf": 70}]))
    second = ocr_vote.words(_tsv([{"text": "Ama", "top": 100, "conf": 70}]))
    row = ocr_vote.vote(first, second)["rows"][0]
    assert (row["kind"], row["text"]) == ("disagreed", "Ana")


def test_an_accent_or_a_case_is_not_a_disagreement():
    first = ocr_vote.words(_tsv([{"text": "Pérez", "top": 100, "conf": 90}]))
    second = ocr_vote.words(_tsv([{"text": "PEREZ", "top": 100, "conf": 80}]))
    report = ocr_vote.vote(first, second)
    assert report["agreed"] == 1 and report["disagreed"] == 0
    assert report["rows"][0]["text"] == "Pérez"  # the reading with the higher confidence


def test_a_word_with_no_box_in_the_other_table_is_alone_and_is_not_paired_with_a_distant_one():
    first = ocr_vote.words(_tsv([{"text": "Juan", "top": 100, "conf": 90}]))
    second = ocr_vote.words(_tsv([{"text": "Maria", "top": 900, "left": 700, "conf": 90}]))
    report = ocr_vote.vote(first, second)
    assert (report["agreed"], report["first_only"], report["second_only"]) == (0, 1, 1)


def test_one_box_of_the_second_table_is_claimed_by_one_word_only():
    first = ocr_vote.words(_tsv([{"text": "Juan", "top": 100, "left": 100, "width": 90, "conf": 90},
                                 {"text": "perez", "top": 100, "left": 195, "width": 90, "conf": 90}]))
    second = ocr_vote.words(_tsv([{"text": "Juanperez", "top": 100, "left": 100, "width": 185, "conf": 90}]))
    report = ocr_vote.vote(first, second)
    assert report["first_only"] == 1 and report["second_only"] == 0
    assert sum(1 for row in report["rows"] if row["second"] == "Juanperez") == 1


def test_the_engines_own_page_row_is_not_a_word():
    first = ocr_vote.words(_tsv([{"text": "Juan", "top": 100, "conf": 90}]))
    second = ocr_vote.words(_tsv([{"text": "Juan", "top": 100, "conf": 90}]))
    assert len(first) == 1 and len(second) == 1
    assert ocr_vote.vote(first, second)["second_only"] == 0


def test_an_empty_table_is_refused_before_anything_is_voted(tmp_path, capsys):
    args = type("A", (), {"first": _write(tmp_path, "a.tsv", HEADER + "\n"),
                          "second": _write(tmp_path, "b.tsv", _tsv([{"text": "Juan", "top": 100, "conf": 90}])),
                          "json": False})()
    assert ocr_vote.run(args, None) == 2
    assert "nothing to vote on" in capsys.readouterr().err


def test_the_json_is_a_vote_and_never_a_reading(tmp_path, capsys):
    args = type("A", (), {"first": _write(tmp_path, "a.tsv", _tsv([{"text": "Juan", "top": 100, "conf": 90}])),
                          "second": _write(tmp_path, "b.tsv", _tsv([{"text": "Juan", "top": 100, "conf": 80}])),
                          "json": True})()
    assert ocr_vote.run(args, None) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["kind"] == "vote" and report["reading"] is False and report["agreed"] == 1


def test_a_file_that_is_not_a_word_table_is_refused(tmp_path, capsys):
    bad = tmp_path / "bad.tsv"
    bad.write_text("text\tconf\nJuan\t90\n", encoding="utf-8")
    args = type("A", (), {"first": str(bad), "second": str(bad), "json": False})()
    assert ocr_vote.run(args, None) == 2
    assert "not a Tesseract word table" in capsys.readouterr().err


def test_a_box_that_only_reaches_another_is_not_the_same_word():
    first = ocr_vote.words(_tsv([{"text": "Juan", "top": 100, "left": 100, "width": 60, "conf": 90}]))
    second = ocr_vote.words(_tsv([{"text": "Maria", "top": 100, "left": 140, "width": 60, "conf": 90}]))
    report = ocr_vote.vote(first, second)
    assert (report["agreed"], report["disagreed"], report["first_only"], report["second_only"]) == (0, 0, 1, 1)
