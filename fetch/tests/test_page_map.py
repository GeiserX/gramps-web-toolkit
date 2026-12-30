"""page_map: the columns of a tabulated page, found as the corridors between the stretches of ink."""
import json

import pytest

from gwt_fetch import cli, page_map

PIL = pytest.importorskip("PIL")
from PIL import Image, ImageDraw  # noqa: E402


def _page(tmp_path, name="page.png", size=(600, 400), ink=((40, 160), (220, 340), (400, 560)),
          rows=(40, 360)):
    """A page with one block of ink per column asked for, and paper everywhere else."""
    im = Image.new("L", size, 255)
    draw = ImageDraw.Draw(im)
    for left, right in ink:
        for y in range(rows[0], rows[1], 20):
            draw.rectangle([left, y, right, y + 8], fill=0)
    path = tmp_path / name
    im.save(path)
    return path


def test_a_band_is_two_fractions_of_the_height():
    assert page_map.parse_rows("0.1,0.9") == (0.1, 0.9)
    for bad in ("0.1", "0.9,0.1", "-0.1,0.9", "0,1.1", "a,b"):
        with pytest.raises(ValueError):
            page_map.parse_rows(bad)


def test_three_columns_of_a_tabulated_page(tmp_path):
    found = page_map.columns(Image.open(_page(tmp_path)))
    assert len(found) == 3
    assert [left for left, _right, _ink in found] == [40, 220, 400]
    assert all(ink > 0.2 for _left, _right, ink in found)


def test_a_corridor_narrower_than_the_gap_is_a_space_between_words(tmp_path):
    path = _page(tmp_path, ink=((40, 160), (164, 340)))  # 4 px of paper inside one column
    assert len(page_map.columns(Image.open(path))) == 1
    assert len(page_map.columns(Image.open(path), gap=2)) == 2


def test_a_page_of_prose_is_one_column_and_says_so(tmp_path, capsys):
    path = _page(tmp_path, ink=((40, 560),), rows=(40, 360))
    assert cli.main(["columns", str(path)]) == 1
    assert "one column" in capsys.readouterr().err


def test_the_band_keeps_the_columns_of_the_top_half(tmp_path):
    im = Image.new("L", (600, 400), 255)
    draw = ImageDraw.Draw(im)
    for left in (40, 220, 400):
        for y in range(40, 180, 20):
            draw.rectangle([left, y, left + 120, y + 8], fill=0)
    for y in range(220, 380, 20):
        draw.rectangle([40, y, 560, y + 8], fill=0)
    path = tmp_path / "half.png"
    im.save(path)
    assert len(page_map.columns(Image.open(path))) == 1
    assert len(page_map.columns(Image.open(path), page_map.parse_rows("0,0.5"))) == 3


def test_json_carries_every_box_and_its_ink(tmp_path, capsys):
    path = _page(tmp_path)
    assert cli.main(["columns", str(path), "--json"]) == 0
    got = json.loads(capsys.readouterr().out)
    assert got["size"] == [600, 400]
    assert [c["left"] for c in got["columns"]] == [40, 220, 400]
    assert got["columns"][0]["width"] == 121  # PIL draws the right edge inclusive


def test_a_missing_file_is_an_error_and_not_an_empty_page(tmp_path, capsys):
    assert cli.main(["columns", str(tmp_path / "gone.png")]) == 2
    assert "no such file" in capsys.readouterr().err


def test_a_gap_of_no_pixels_is_refused(tmp_path, capsys):
    assert cli.main(["columns", str(_page(tmp_path)), "--gap", "0"]) == 2
    assert "--gap" in capsys.readouterr().err


def _register_page(tmp_path, name="page.png", stamp=True, margin=True, header=True):
    """A page with the four parts a register page has, each one where the map should find it."""
    im = Image.new("L", (600, 800), 255)
    draw = ImageDraw.Draw(im)
    if header:
        draw.rectangle([40, 30, 560, 50], fill=0)
    for y in range(120, 700, 20):
        draw.rectangle([120, y, 500, y + 8], fill=0)
    if margin:
        for y in range(160, 600, 80):
            draw.rectangle([40, y, 90, y + 10], fill=0)
    if stamp:
        draw.rectangle([520, 720, 570, 770], fill=0)
    path = tmp_path / name
    im.save(path)
    return path


def test_the_four_parts_of_a_register_page(tmp_path):
    header, body, margin, stamp = page_map.page_map(Image.open(_register_page(tmp_path)))
    assert header is not None and header[0] == 0 and header[1] == 30 and 50 <= header[3] <= 51
    assert body is not None and body[0] == 120 and 500 <= body[2] <= 501 and body[1] < 140 and body[3] >= 689
    assert margin is not None and margin[0] == 40 and 90 <= margin[2] <= 91
    assert stamp is not None and stamp[0] >= 500 and stamp[1] >= 700


def test_a_page_without_a_margin_or_a_stamp_says_none(tmp_path):
    header, body, margin, stamp = page_map.page_map(Image.open(_register_page(tmp_path, "plain.png",
                                                                          stamp=False, margin=False)))
    assert header is not None and body is not None
    assert margin is None and stamp is None


def test_the_command_prints_the_four_boxes(tmp_path, capsys):
    path = _register_page(tmp_path)
    assert cli.main(["page-map", str(path)]) == 0
    out = capsys.readouterr().out
    assert out.splitlines()[0] == "box\tleft\ttop\tright\tbottom"
    assert out.count("\n") == 5


def test_a_page_with_no_body_exits_1(tmp_path, capsys):
    image_mod = pytest.importorskip("PIL.Image")
    blank = tmp_path / "blank.png"
    image_mod.new("L", (600, 800), 255).save(blank)
    assert cli.main(["page-map", str(blank)]) == 1
    assert "no body" in capsys.readouterr().err


def test_the_map_json_names_every_box(tmp_path, capsys):
    path = _register_page(tmp_path)
    assert cli.main(["page-map", str(path), "--json"]) == 0
    got = json.loads(capsys.readouterr().out)
    assert got["size"] == [600, 800]
    assert got["boxes"]["header"]["top"] == 30
    assert got["boxes"]["body"]["left"] == 120
    assert got["boxes"]["stamp"]["right"] > got["boxes"]["stamp"]["left"]


def test_a_page_drenched_in_ink_has_no_stamp(tmp_path):
    image_mod = pytest.importorskip("PIL.Image")
    im = image_mod.new("L", (600, 800), 255)
    ImageDraw.Draw(im).rectangle([0, 400, 599, 799], fill=0)
    path = tmp_path / "dark.png"
    im.save(path)
    header, body, margin, stamp = page_map.page_map(Image.open(path))
    assert header is None and body is not None and stamp is None


HEAD = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"


def _reading(rows):
    """A Tesseract TSV from (line, [words]) rows, which is the shape a page's text comes back in."""
    body, n = "", 1
    for line, words in enumerate(rows, 1):
        for word in words:
            body += f"5\t1\t1\t1\t{line}\t{n}\t10\t10\t40\t20\t88\t{word}\n"
            n += 1
    return HEAD + body


def test_a_page_of_dotted_leaders_and_numbers_is_an_index(tmp_path, capsys):
    path = tmp_path / "index.tsv"
    path.write_text(_reading([["Almarzo", "Juan", "......", "12"], ["Quirell", "Ana", "....", "18"],
                              ["Villazul", "Luis", ".....", "31"]]), encoding="utf-8")
    assert cli.main(["page-kind", str(tmp_path / "x.png"), "--tsv", str(path)]) == 0
    assert "index" in capsys.readouterr().out


def test_a_page_of_a_few_lines_is_a_title_page(tmp_path, capsys):
    path = tmp_path / "title.tsv"
    path.write_text(_reading([["REGISTRE"], ["PAROISSIAL"], ["VERNou"]]), encoding="utf-8")
    assert cli.main(["page-kind", str(tmp_path / "x.png"), "--tsv", str(path), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["verdict"] == "title"


def test_a_page_of_running_text_is_an_act(tmp_path, capsys):
    path = tmp_path / "act.tsv"
    path.write_text(_reading([[f"mot{i}", "de", "lacte"] for i in range(14)]), encoding="utf-8")
    assert cli.main(["page-kind", str(tmp_path / "x.png"), "--tsv", str(path)]) == 0
    assert "act" in capsys.readouterr().out


def test_a_list_without_numbers_is_undecided_and_says_why(tmp_path, capsys):
    path = tmp_path / "list.tsv"
    path.write_text(_reading([["Almarzo", "...."], ["Quirell", "...."], ["Villazul", "...."]]), encoding="utf-8")
    assert cli.main(["page-kind", str(tmp_path / "x.png"), "--tsv", str(path)]) == 1
    got = capsys.readouterr()
    assert "undecided" in got.out and "not necessarily an index" in got.err


def test_a_short_page_of_many_words_is_not_a_title_page_and_not_an_act(tmp_path, capsys):
    path = tmp_path / "short.tsv"
    path.write_text(_reading([[f"palabra{n}" for n in range(15)] for _line in range(3)]), encoding="utf-8")
    assert cli.main(["page-kind", str(tmp_path / "x.png"), "--tsv", str(path)]) == 1
    assert "undecided" in capsys.readouterr().out


def _table(tmp_path, name="tabla.png"):
    """Una tabla: las filas de tinta caen a la misma altura en las tres columnas."""
    im = Image.new("L", (420, 300), 255)
    d = ImageDraw.Draw(im)
    for i in range(7):
        y = 30 + i * 34
        for left in (30, 160, 300):
            d.rectangle([left, y, left + 80, y + 8], fill=0)
    path = tmp_path / name
    im.save(path)
    return path


def _two_columns_of_prose(tmp_path, name="prosa.png"):
    """Dos columnas de prosa: cada una lleva su propio ritmo de renglones."""
    im = Image.new("L", (420, 300), 255)
    d = ImageDraw.Draw(im)
    for i in range(6):
        y = 20 + i * 26
        d.rectangle([30, y, 190, y + 6], fill=0)
    for i in range(5):
        y = 45 + i * 31
        d.rectangle([220, y, 380, y + 6], fill=0)
    path = tmp_path / name
    im.save(path)
    return path


def test_a_tabulated_page_is_read_row_by_row_across(tmp_path):
    """Un padron es una tabla: una fila de tinta por registro, y se lee cruzando."""
    with Image.open(_table(tmp_path)) as im:
        order = page_map.reading_order(im.convert("L"))
    assert order["order"] == "row" and order["columns"] == 3
    assert order["aligned"] >= page_map.ALIGNED


def test_a_page_set_in_two_columns_is_read_one_column_down_then_the_next(tmp_path):
    with Image.open(_two_columns_of_prose(tmp_path)) as im:
        order = page_map.reading_order(im.convert("L"))
    assert order["order"] == "column" and order["columns"] == 2
    assert order["aligned"] < page_map.ALIGNED


def test_a_page_with_one_column_says_column_and_says_why(tmp_path):
    with Image.open(_page(tmp_path, ink=((40, 560),))) as im:
        order = page_map.reading_order(im.convert("L"))
    assert order["order"] == "column" and order["columns"] == 1
    assert "no other column" in order["why"]


def test_the_direction_is_the_readers_to_say_and_does_not_change_the_order(tmp_path):
    """El sentido lo dice el lector: la tinta no lleva flechas, y decir rtl no convierte una tabla en prosa."""
    with Image.open(_table(tmp_path)) as im:
        left_to_right = page_map.reading_order(im.convert("L"))
        right_to_left = page_map.reading_order(im.convert("L"), direction="rtl")
    assert left_to_right["order"] == right_to_left["order"] == "row"
    assert right_to_left["direction"] == "rtl" and left_to_right["direction"] == "ltr"


def test_the_reading_order_reaches_the_table_and_the_json(tmp_path, capsys):
    path = _table(tmp_path)
    assert cli.main(["columns", str(path), "--order"]) == 0
    out = capsys.readouterr().out
    assert "row by row" in out and "ltr" in out
    assert cli.main(["columns", str(path), "--order", "--json"]) == 0
    got = json.loads(capsys.readouterr().out)
    assert got["reading_order"]["order"] == "row" and got["reading_order"]["columns"] == 3
