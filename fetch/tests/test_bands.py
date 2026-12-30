"""bands: the year, the parish and the folio of a header strip, from a saved TSV or from Tesseract."""
import json
import shutil

import pytest

from gwt_fetch import bands, cli

HEAD = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"


def _tsv(rows):
    """A Tesseract TSV as the engine writes it, from (text, left, top, width, height, conf) rows."""
    body = "".join(f"5\t1\t1\t1\t1\t{n}\t{left}\t{top}\t{w}\t{h}\t{conf}\t{text}\n"
                   for n, (text, left, top, w, h, conf) in enumerate(rows, 1))
    return HEAD + body


def _saved(tmp_path, rows, name="band.tsv"):
    path = tmp_path / name
    path.write_text(_tsv(rows), encoding="utf-8")
    return path


def test_a_band_is_four_fractions_that_sit_inside_the_view():
    assert bands.parse_band("0,0,1,0.16") == (0.0, 0.0, 1.0, 0.16)
    for bad in ("0,0,1", "0,0,1,0.16,2", "0,0,1,2", "0.9,0,0.2,0.1", "a,b,c,d", "0,0,0,0.1"):
        with pytest.raises(ValueError):
            bands.parse_band(bad)


def test_the_band_becomes_pixels_inside_the_image():
    assert bands.box((0.0, 0.0, 1.0, 0.16), (1000, 800)) == (0, 0, 1000, 128)
    assert bands.box((0.0, 0.9, 1.0, 0.1), (400, 560)) == (0, 504, 400, 56)
    with pytest.raises(ValueError):
        bands.box((0.0, 1.0, 1.0, 0.1), (400, 560))


def test_a_printed_header_gives_its_year_its_parish_and_its_folio(tmp_path):
    path = _saved(tmp_path, [("PARROISSE", 60, 40, 240, 40, 94.0), ("DE", 320, 40, 60, 40, 92.0),
                             ("VERNou", 400, 40, 220, 40, 88.0), ("1734", 60, 120, 160, 40, 96.0),
                             ("fol.", 700, 120, 90, 40, 90.0), ("12v", 810, 120, 70, 40, 93.0)])
    rows = {row[0]: row for row in bands.read(path.read_text(encoding="utf-8"))}
    assert rows["year"][1] == "1734" and rows["year"][3] == "96"
    assert rows["parish"][1] == "PARROISSE DE VERNou" and rows["parish"][2] == "PARROISSE"
    assert rows["folio"][1] == "12v" and rows["folio"][4] == ""


def test_two_years_in_one_band_are_reported_not_hidden(tmp_path):
    path = _saved(tmp_path, [("1734", 60, 40, 160, 40, 70.0), ("1735", 60, 120, 160, 40, 95.0)])
    year = [row for row in bands.read(path.read_text(encoding="utf-8")) if row[0] == "year"][0]
    assert year[1] == "1735"
    assert "2 different years" in year[4]


def test_a_bare_number_is_taken_only_when_it_is_the_only_one(tmp_path):
    one = _saved(tmp_path, [("Annee", 60, 40, 120, 40, 80.0), ("1734", 200, 40, 160, 40, 90.0),
                            ("14", 900, 40, 60, 40, 88.0)], "one.tsv")
    folio = [row for row in bands.read(one.read_text(encoding="utf-8")) if row[0] == "folio"][0]
    assert folio[1] == "14" and folio[4] == "unmarked number"
    two = _saved(tmp_path, [("Annee", 60, 40, 120, 40, 80.0), ("1734", 200, 40, 160, 40, 90.0),
                            ("14", 900, 40, 60, 40, 88.0), ("22", 960, 40, 60, 40, 87.0)], "two.tsv")
    folio = [row for row in bands.read(two.read_text(encoding="utf-8")) if row[0] == "folio"][0]
    assert folio[1] == ""
    assert "2 unmarked numbers" in folio[4]


def test_a_band_with_nothing_it_can_name_says_so_field_by_field(tmp_path):
    path = _saved(tmp_path, [("bapteme", 60, 40, 160, 40, 80.0), ("de", 240, 40, 60, 40, 80.0),
                             ("Pierre", 320, 40, 160, 40, 80.0)])
    rows = {row[0]: row for row in bands.read(path.read_text(encoding="utf-8"))}
    assert rows["year"][1] == "" and rows["year"][4] == ""
    assert rows["parish"][1] == "" and "no word naming a parish" in rows["parish"][4]
    assert rows["folio"][1] == ""


def test_a_four_digit_number_outside_the_register_years_is_not_a_year(tmp_path):
    path = _saved(tmp_path, [("0044", 60, 40, 160, 40, 91.0), ("1234", 300, 40, 160, 40, 90.0)])
    rows = {row[0]: row for row in bands.read(path.read_text(encoding="utf-8"))}
    assert rows["year"][1] == ""


def test_a_band_with_nothing_it_can_read_exits_1(tmp_path, capsys):
    path = _saved(tmp_path, [("bapteme", 60, 40, 160, 40, 80.0), ("de", 240, 40, 60, 40, 80.0),
                             ("Pierre", 320, 40, 160, 40, 80.0)])
    assert cli.main(["band", str(tmp_path / "x.png"), "--tsv", str(path)]) == 1
    assert "nothing read in the band" in capsys.readouterr().err


def test_a_saved_tsv_is_read_without_running_tesseract(tmp_path, monkeypatch, capsys):
    path = _saved(tmp_path, [("PAROISSE", 60, 40, 240, 40, 94.0), ("1734", 60, 120, 160, 40, 96.0)])
    monkeypatch.setattr(bands, "ocr", lambda *a, **k: pytest.fail("tesseract must not run with --tsv"))
    assert cli.main(["band", str(tmp_path / "missing.png"), "--tsv", str(path)]) == 0
    out = capsys.readouterr().out
    assert "year\t1734\t1734\t96" in out


def test_without_tesseract_and_without_a_tsv_it_refuses(tmp_path, monkeypatch, capsys):
    image_mod = pytest.importorskip("PIL.Image")
    image = tmp_path / "view.png"
    image_mod.new("L", (400, 300), 255).save(image)
    monkeypatch.setattr(shutil, "which", lambda name: None)
    assert cli.main(["band", str(image)]) == 2
    assert "tesseract is not installed" in capsys.readouterr().err


def test_json_carries_the_band_and_the_three_fields(tmp_path, capsys):
    path = _saved(tmp_path, [("1734", 60, 40, 160, 40, 96.0), ("fol.", 700, 40, 90, 40, 90.0),
                             ("12", 810, 40, 70, 40, 93.0)])
    assert cli.main(["band", str(tmp_path / "x.png"), "--tsv", str(path), "--band", "0,0,1,0.1",
                     "--json"]) == 0
    got = json.loads(capsys.readouterr().out)
    assert got["band"] == [0.0, 0.0, 1.0, 0.1]
    assert got["fields"]["year"]["value"] == "1734"
    assert got["fields"]["folio"]["value"] == "12"


@pytest.mark.skipif(shutil.which("tesseract") is None, reason="needs tesseract")
def test_a_synthetic_printed_band_is_read_from_the_strip(tmp_path, capsys):
    image_mod = pytest.importorskip("PIL.Image")
    draw_mod = pytest.importorskip("PIL.ImageDraw")
    font_mod = pytest.importorskip("PIL.ImageFont")
    im = image_mod.new("L", (1600, 1000), 255)
    draw = draw_mod.Draw(im)
    font = font_mod.load_default(size=64)
    draw.text((60, 60), "PARROISSE DE VERNou 1734 fol. 12", fill=0, font=font)
    for y in range(400, 900, 40):  # the act below the band, which the strip must not read
        draw.rectangle([60, y, 1540, y + 12], fill=0)
    path = tmp_path / "view.png"
    im.save(path)
    assert cli.main(["band", str(path), "--lang", "eng"]) == 0
    out = capsys.readouterr().out
    assert "1734" in out
