"""quality --report: the pixels per line of a folder, and one row per folder to compare before opening any."""
import json

import pytest

from gwt_fetch import cli, quality

PIL = pytest.importorskip("PIL")
from PIL import Image, ImageDraw, ImageFilter  # noqa: E402


def _page(folder, name="0001_view.png", *, pitch=34, ink=0, paper=255, blur=0.0, size=(400, 560), lines=12):
    """An invented page of text: bars on a paper at a known distance, optionally soft."""
    folder.mkdir(parents=True, exist_ok=True)
    im = Image.new("L", size, paper)
    d = ImageDraw.Draw(im)
    for i in range(lines):
        y = 20 + i * pitch
        d.rectangle([20, y, size[0] - 20, y + max(2, pitch // 3)], fill=ink)
    if blur:
        im = im.filter(ImageFilter.GaussianBlur(blur))
    path = folder / name
    im.save(path)
    return path


def _args(folder, **kw):
    base = {"folder": folder, "blur_threshold": quality.BLUR_THRESHOLD,
            "contrast_threshold": quality.CONTRAST_THRESHOLD, "out": None, "json": False, "report": False}
    base.update(kw)
    return type("A", (), base)()


def test_pixels_per_line_is_the_distance_between_two_lines(tmp_path):
    path = _page(tmp_path / "reg", pitch=34)
    assert abs(quality.px_per_line(path) - 34) <= 1


def test_a_page_bigger_than_the_measure_reports_its_own_pixels(tmp_path):
    # la medida se toma en una copia de 900 px como mucho: el numero que se publica es el del fichero guardado
    path = _page(tmp_path / "big", pitch=60, size=(1200, 1800), lines=20)
    assert abs(quality.px_per_line(path) - 60) <= 2


def test_a_blank_page_has_no_pixels_per_line(tmp_path):
    folder = tmp_path / "blank"
    folder.mkdir()
    Image.new("L", (400, 560), 255).save(folder / "0001_view.png")
    assert quality.px_per_line(folder / "0001_view.png") == 0.0
    assert quality.rows(folder)[0]["px_per_line"] == ""  # una pagina en blanco no tiene renglon que medir


def test_a_view_that_is_not_an_image_has_no_pixels_per_line(tmp_path):
    folder = tmp_path / "refused"
    folder.mkdir()
    (folder / "0001_view.jpg").write_bytes(b"<html>403 Forbidden</html>")
    assert quality.px_per_line(folder / "0001_view.jpg") == 0.0
    assert quality.folder_row(folder)["px_per_line"] == ""


def test_three_folders_get_one_row_each(tmp_path, capsys):
    sharp, soft, refused = tmp_path / "reg-1835", tmp_path / "reg-1840", tmp_path / "reg-1844"
    _page(sharp, pitch=34)
    _page(sharp, name="0002_view.png", pitch=34)
    _page(soft, pitch=20)
    _page(soft, name="0002_view.png", pitch=20, blur=6.0)
    refused.mkdir()
    (refused / "0001_view.jpg").write_bytes(b"<html>403 Forbidden</html>")
    assert quality.run(_args([str(sharp), str(soft), str(refused)], report=True), None) == 0
    said = capsys.readouterr()
    lines = said.out.splitlines()
    assert lines[0].split("\t") == quality.REPORT_COLUMNS
    rows = [dict(zip(quality.REPORT_COLUMNS, line.split("\t"))) for line in lines[1:]]
    assert [row["folder"] for row in rows] == ["reg-1835", "reg-1840", "reg-1844"]
    assert rows[0]["views"] == "2" and rows[0]["px_per_line"] == "34.0" and rows[0]["soft"] == "0"
    assert rows[1]["soft"] == "1"  # la carpeta blanda se ve en una linea, sin abrir la vista
    assert rows[2]["views"] == "1" and rows[2]["unreadable"] == "1" and rows[2]["px_per_line"] == ""
    assert "3 folders" in said.err and "20.0 px per line, in reg-1840" in said.err


def test_the_report_answers_as_json_too(tmp_path, capsys):
    _page(tmp_path / "reg", pitch=34)
    assert quality.run(_args([str(tmp_path / "reg")], report=True, json=True), None) == 0
    data = json.loads(capsys.readouterr().out)
    assert data[0]["folder"] == "reg" and data[0]["px_per_line"] == "34.0"


def test_the_report_writes_the_same_table_to_a_file(tmp_path, capsys):
    _page(tmp_path / "reg", pitch=34)
    out = tmp_path / "folders.tsv"
    assert quality.run(_args([str(tmp_path / "reg")], report=True, out=str(out)), None) == 0
    capsys.readouterr()
    assert out.read_text().splitlines()[0].split("\t") == quality.REPORT_COLUMNS


def test_several_folders_without_report_are_refused(tmp_path, capsys):
    _page(tmp_path / "one", pitch=34)
    _page(tmp_path / "two", pitch=34)
    assert quality.run(_args([str(tmp_path / "one"), str(tmp_path / "two")]), None) == 2
    assert "--report" in capsys.readouterr().err


def test_a_folder_that_is_not_a_folder_is_refused_in_report_mode(tmp_path, capsys):
    assert quality.run(_args([str(tmp_path / "nope")], report=True), None) == 2
    assert "not a folder" in capsys.readouterr().err


def test_report_reads_no_network(tmp_path, monkeypatch):
    from gwt_fetch import net

    def boom(*a, **kw):
        raise AssertionError("quality must not build a client")

    monkeypatch.setattr(net, "Client", boom)
    _page(tmp_path / "reg", pitch=34)
    assert cli.main(["quality", "--folder", str(tmp_path / "reg"), "--report"]) == 0


def test_a_page_of_grey_paper_with_texture_measures_its_lines(tmp_path):
    # una foto de un registro: papel gris con textura y tinta que no llega a negro; cada fila lleva algo de tinta,
    # asi que el suelo no puede ser una parte de la fila mas oscura, que dejaria toda la pagina en una sola banda
    folder = tmp_path / "grey"
    folder.mkdir()
    im = Image.new("L", (400, 560), 165)
    d = ImageDraw.Draw(im)
    for x in range(0, 400, 2):
        d.line([x, 0, x, 559], fill=100)  # la textura del papel, una raya si y otra no
    for i in range(12):
        y = 20 + i * 34
        d.rectangle([20, y, 380, y + 11], fill=60)
    path = folder / "0001_view.png"
    im.save(path)
    assert abs(quality.px_per_line(path) - 34) <= 1


def test_lines_that_fill_the_width_are_still_two_lines(tmp_path):
    # renglones que ocupan casi todo el ancho: cuando la fila es casi toda tinta, el papel lo da la pagina
    folder = tmp_path / "wide"
    folder.mkdir()
    im = Image.new("L", (400, 560), 255)
    d = ImageDraw.Draw(im)
    for i in range(12):
        y = 20 + i * 34
        d.rectangle([4, y, 395, y + 11], fill=0)
    path = folder / "0001_view.png"
    im.save(path)
    assert abs(quality.px_per_line(path) - 34) <= 1


def test_a_page_photographed_on_a_dark_background_still_measures_its_lines(tmp_path):
    # el papel es negro y la tinta clara: la pagina se mide igual, porque la tinta es lo que sobresale del papel
    folder = tmp_path / "dark"
    folder.mkdir()
    im = Image.new("L", (400, 560), 20)
    d = ImageDraw.Draw(im)
    for i in range(12):
        y = 20 + i * 34
        d.rectangle([20, y, 380, y + 11], fill=235)
    path = folder / "0001_view.png"
    im.save(path)
    assert abs(quality.px_per_line(path) - 34) <= 1


def test_vertical_rules_do_not_hide_the_lines(tmp_path):
    # un registro con dos rayas verticales: la raya suma lo mismo a todas las filas y aun asi se ven los renglones
    folder = tmp_path / "ruled"
    folder.mkdir()
    im = Image.new("L", (400, 560), 255)
    d = ImageDraw.Draw(im)
    for x in (60, 340):
        d.rectangle([x, 0, x + 1, 560], fill=0)
    for i in range(12):
        y = 20 + i * 34
        d.rectangle([70, y, 330, y + 11], fill=0)
    path = folder / "0001_view.png"
    im.save(path)
    assert abs(quality.px_per_line(path) - 34) <= 1
