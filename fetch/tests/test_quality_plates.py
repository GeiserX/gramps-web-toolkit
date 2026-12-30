"""quality: a plate is not a page, a cover is not soft, and a pitch the page cannot support is not used."""
import pytest

from gwt_fetch import quality

PIL = pytest.importorskip("PIL")


def _page(tmp_path, name, *, lines=40, pitch=34, ink=0, size=(1240, 1754), angle=0.0, blur=0.0,
          box=(100, 120, 1140), block=None):
    from PIL import Image, ImageDraw, ImageFilter

    im = Image.new("L", size, 255)
    d = ImageDraw.Draw(im)
    if block:
        d.rectangle([60, block[0], size[0] - 60, block[1]], fill=ink)
    for i in range(lines):
        y = 120 + i * pitch
        d.rectangle([box[0], y, box[2], y + 8], fill=ink)
    if angle:
        im = im.rotate(angle, resample=Image.BICUBIC, fillcolor=255)
    if blur:
        im = im.filter(ImageFilter.GaussianBlur(blur))
    path = tmp_path / name
    im.save(path)
    return path


def _folder(tmp_path, pages, name="reg"):
    folder = tmp_path / name
    folder.mkdir(exist_ok=True)
    for page in pages:
        (folder / page.name).write_bytes(page.read_bytes())
    return folder


def test_a_plate_with_no_ink_is_blank_and_is_not_soft_or_faint(tmp_path):
    plate = _page(tmp_path, "0001.jpg", lines=0)
    folder = _folder(tmp_path, [plate])
    row = quality.rows(folder)[0]
    assert row["flag"] == "blank"
    assert row["px_per_line"] == ""
    summary = quality.folder_row(folder)
    assert (summary["blank"], summary["soft"], summary["faint"]) == ("1", "0", "0")
    # una lamina no entra en las medianas: la nitidez de la carpeta es la de la pagina, no la suya
    both = _folder(tmp_path, [_page(tmp_path, "0002.jpg", lines=0), _page(tmp_path, "0003.jpg")], "dos")
    assert float(quality.folder_row(both)["sharpness"]) > 3000


def test_a_cover_with_a_crisp_title_is_neither_blank_nor_soft(tmp_path):
    # una linea corta: la pagina entera mide 115 de nitidez (por debajo del umbral) y el titulo 4077
    cover = _page(tmp_path, "crisp.jpg", lines=1, box=(450, 120, 790))
    flag = quality.rows(_folder(tmp_path, [cover]))[0]["flag"]
    assert flag != "blank" and "soft" not in flag


def test_a_page_off_level_does_not_give_a_pitch_to_trust(tmp_path):
    folder = _folder(tmp_path, [_page(tmp_path, "0002.jpg", angle=1.0)])
    row = quality.rows(folder)[0]
    assert "pitch?" in row["flag"]
    assert quality.folder_row(folder)["pitch_unreliable"] == "1"


def test_a_page_that_gives_no_pitch_says_so_instead_of_leaving_the_cell_empty(tmp_path):
    folder = _folder(tmp_path, [_page(tmp_path, "0003.jpg", lines=0, block=(300, 700))])
    row = quality.rows(folder)[0]
    assert row["px_per_line"] == "" and "pitch?" in row["flag"]


def test_the_folder_pitch_is_taken_from_the_pages_that_can_support_one(tmp_path):
    folder = _folder(tmp_path, [_page(tmp_path, "0001.jpg"), _page(tmp_path, "0002.jpg"),
                                _page(tmp_path, "0003.jpg", angle=1.0)])
    summary = quality.folder_row(folder)
    assert summary["px_per_line"] == "34.1"  # the level pages, not the one that reads high or empty
    assert summary["pitch_unreliable"] == "1"
    assert summary["views"] == "3"
