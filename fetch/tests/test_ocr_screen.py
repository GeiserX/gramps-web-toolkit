"""ocr-screen: a good band is kept, a bad one is a doubt, and the words under the threshold are dropped."""
import json

from gwt_fetch import ocr_screen

HEADER = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"


def _tsv(words, page=(1000, 1400)):
    """A Tesseract word table: its own page row, then one row per invented word."""
    rows = ["\t".join(map(str, [1, 1, 0, 0, 0, 0, 0, 0, page[0], page[1], -1, ""]))]
    for number, word in enumerate(words, 1):
        rows.append("\t".join(map(str, [5, 1, 1, 1, 1, number, word.get("left", 100), word["top"],
                                        word.get("width", 60), word.get("height", 20), word["conf"],
                                        word["text"]])))
    return HEADER + "\n" + "\n".join(rows) + "\n"


def _args(tmp_path, tsv, **kw):
    path = tmp_path / "page.tsv"
    path.write_text(tsv, encoding="utf-8")
    values = {"tsv": str(path), "bands": ocr_screen.BANDS, "min_conf": ocr_screen.MIN_CONF,
              "band_conf": ocr_screen.BAND_CONF, "json": False}
    values.update(kw)
    return type("A", (), values)()


def test_a_good_band_is_read_and_a_bad_band_is_a_doubt(tmp_path):
    tsv = _tsv([{"text": "Juan", "top": 100, "conf": 92}, {"text": "Perez", "top": 100, "left": 180, "conf": 88},
                {"text": "hijo", "top": 700, "conf": 34}, {"text": "de", "top": 700, "left": 180, "conf": 21}])
    report = ocr_screen.screen(ocr_screen.rows(tsv), size=ocr_screen.page(tsv))
    assert [band["verdict"] for band in report["bands"]] == ["read", "empty", "doubt", "empty"]
    assert report["bands"][0]["lines"] == ["Juan Perez"]
    assert [word["text"] for word in report["bands"][2]["dropped"]] == ["hijo", "de"]
    assert report["kept"] == 2 and report["dropped"] == 2


def test_a_word_at_the_threshold_is_kept_and_one_below_is_dropped():
    words = ocr_screen.rows(_tsv([{"text": "Ana", "top": 100, "conf": 60},
                                  {"text": "Maria", "top": 100, "left": 180, "conf": 59}]))
    report = ocr_screen.screen(words, min_conf=60, band_conf=0, count=1)
    assert report["bands"][0]["lines"] == ["Ana"]
    assert [word["text"] for word in report["bands"][0]["dropped"]] == ["Maria"]


def test_the_engines_own_rows_are_not_words():
    report = ocr_screen.screen(ocr_screen.rows(_tsv([{"text": "Lopez", "top": 100, "conf": 90}])))
    assert report["words"] == 1  # the page row holds no text and a confidence of -1


def test_a_band_with_every_word_under_the_threshold_is_a_doubt_not_a_read():
    report = ocr_screen.screen(ocr_screen.rows(_tsv([{"text": "borroso", "top": 100, "conf": 12}])), count=1)
    assert report["bands"][0]["verdict"] == "doubt"
    assert report["bands"][0]["lines"] == []
    assert report["kept"] == 0


def test_two_columns_are_not_run_together_into_one_sentence():
    words = ocr_screen.rows(_tsv([{"text": "izquierda", "top": 100, "conf": 90},
                                  {"text": "derecha", "top": 300, "left": 600, "conf": 90}]))
    assert ocr_screen.screen(words, count=1)["bands"][0]["lines"] == ["izquierda", "derecha"]


def test_a_page_with_no_words_reads_nothing_and_says_so(tmp_path, capsys):
    args = _args(tmp_path, HEADER + "\n")
    assert ocr_screen.run(args, None) == 0
    out = capsys.readouterr()
    assert "0 words" in out.err and ocr_screen.CAUTION in out.err
    assert all(band["verdict"] == "empty" for band in ocr_screen.screen([])["bands"])


def test_the_json_is_a_screen_and_never_a_reading(tmp_path, capsys):
    args = _args(tmp_path, _tsv([{"text": "Juan", "top": 100, "conf": 92}]), json=True)
    assert ocr_screen.run(args, None) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["kind"] == "screen" and report["reading"] is False
    assert report["bands"][0]["lines"] == ["Juan"]


def test_a_band_count_or_a_confidence_outside_its_range_is_refused(tmp_path, capsys):
    tsv = _tsv([{"text": "Juan", "top": 100, "conf": 92}])
    for values, why in (({"bands": 0}, "must be 1 to"), ({"bands": ocr_screen.MAX_BANDS + 1}, "must be 1 to"),
                        ({"min_conf": 101}, "must be 0 to 100"), ({"band_conf": -1}, "must be 0 to 100")):
        assert ocr_screen.run(_args(tmp_path, tsv, **values), None) == 2
        assert why in capsys.readouterr().err


def test_a_table_that_is_not_a_word_table_is_refused(tmp_path, capsys):
    path = tmp_path / "page.tsv"
    path.write_text("text\tconf\nJuan\t90\n", encoding="utf-8")
    args = type("A", (), {"tsv": str(path), "bands": 4, "min_conf": 60, "band_conf": 70, "json": False})()
    assert ocr_screen.run(args, None) == 2
    assert "not a Tesseract word table" in capsys.readouterr().err


def test_a_band_whose_kept_words_average_below_the_band_threshold_is_a_doubt():
    words = ocr_screen.rows(_tsv([{"text": "tenue", "top": 100, "conf": 65},
                                  {"text": "tinta", "top": 100, "left": 180, "conf": 65}]))
    report = ocr_screen.screen(words, min_conf=60, band_conf=70, count=1)
    assert report["bands"][0]["kept"] == 2 and report["bands"][0]["verdict"] == "doubt"
