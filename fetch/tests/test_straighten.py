"""straighten: a page comes back level, without its scanner frame, and a double page is cut at the fold."""
import json

import pytest

from gwt_fetch import cli, straighten

PIL = pytest.importorskip("PIL")
from PIL import Image, ImageDraw  # noqa: E402


def _page(tmp_path, name="0001.png", *, angle=0.0, frame=False, fold=None, size=(400, 560)):
    im = Image.new("L", size, 255)
    d = ImageDraw.Draw(im)
    for i in range(14):  # renglones de texto inventados
        y = 40 + i * 34
        d.rectangle([40, y, size[0] - 40, y + 6], fill=0)
    if fold is not None:  # un pliegue: una banda clara y sin tinta en medio de la doble pagina
        d.rectangle([fold - 6, 0, fold + 6, size[1]], fill=255)
        for i in range(14):
            y = 40 + i * 34
            d.rectangle([40, y, fold - 20, y + 6], fill=0)
            d.rectangle([fold + 20, y, size[0] - 40, y + 6], fill=0)
    if angle:
        im = im.rotate(angle, resample=Image.BICUBIC, fillcolor=255)
    if frame:
        framed = Image.new("L", (size[0] + 40, size[1] + 40), 0)
        framed.paste(im, (20, 20))
        im = framed
    path = tmp_path / name
    im.save(path)
    return path


def _page_bytes(tmp_path, angle=0.0, size=(400, 560)):
    im = Image.new("L", size, 255)
    d = ImageDraw.Draw(im)
    for i in range(14):
        y = 40 + i * 34
        d.rectangle([40, y, size[0] - 40, y + 6], fill=0)
    if angle:
        im = im.rotate(angle, resample=Image.BICUBIC, fillcolor=255)
    return im


def test_a_scanner_frame_is_cut_and_a_page_without_one_is_left_alone(tmp_path):
    framed = _page(tmp_path, "framed.png", frame=True)
    plain = _page(tmp_path, "plain.png")
    with Image.open(framed) as im:
        left, top, right, bottom = straighten.frame_box(im.convert("RGB"))
    assert (left, top) == (20, 20) and right - left == 400 and bottom - top == 560
    with Image.open(plain) as im:
        assert straighten.frame_box(im.convert("RGB")) == (0, 0, 400, 560)


def test_a_double_page_has_a_fold_and_a_single_page_does_not(tmp_path):
    double = _page(tmp_path, "double.png", fold=210)
    single = _page(tmp_path, "single.png")
    with Image.open(double) as im:
        fold = straighten.fold_column(im.convert("RGB"))
    assert fold is not None and abs(fold - 210) <= 8
    with Image.open(single) as im:
        assert straighten.fold_column(im.convert("RGB")) is None


def test_a_dry_run_writes_nothing_and_an_apply_writes_the_copies(tmp_path, capsys):
    _page(tmp_path, "0001.png", angle=2.0, fold=210)
    args = type("A", (), {"folder": str(tmp_path), "out": str(tmp_path / "out"), "apply": False, "no_deskew": False,
                          "no_frame": False, "no_split": False, "json": False})()
    assert straighten.run(args, None) == 0
    assert not (tmp_path / "out").exists()
    assert "dry run" in capsys.readouterr().err
    args.apply = True
    assert straighten.run(args, None) == 0
    made = sorted(p.name for p in (tmp_path / "out").iterdir())
    assert "0001.png" in made and "0001_left.png" in made and "0001_right.png" in made
    capsys.readouterr()


def test_the_json_rows_say_what_was_found(tmp_path, capsys):
    _page(tmp_path, "0001.png", frame=True, fold=210)
    args = type("A", (), {"folder": str(tmp_path), "out": None, "apply": False, "no_deskew": True,
                          "no_frame": False, "no_split": False, "json": True})()
    assert straighten.run(args, None) == 0
    rows = json.loads(capsys.readouterr().out)
    assert rows[0]["frame"] != "none" and rows[0]["fold"] and rows[0]["out"] == "0001.png"


def test_straighten_reads_no_network(tmp_path, monkeypatch):
    from gwt_fetch import net

    monkeypatch.setattr(net, "Client", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no network")))
    _page(tmp_path)
    assert cli.main(["straighten", "--folder", str(tmp_path)]) == 0


def test_out_pointing_at_the_folder_itself_is_refused_and_the_originals_are_intact(tmp_path, capsys):
    """--out = carpeta de origen escribiría encima de las vistas: se rechaza y no se toca ni un byte."""
    page = _page(tmp_path, "0001.png", angle=2.0)
    before = page.read_bytes()
    args = type("A", (), {"folder": str(tmp_path), "out": str(tmp_path), "apply": True, "no_deskew": False,
                          "no_frame": False, "no_split": False, "json": False})()
    assert straighten.run(args, None) == 1
    assert "land on the originals" in capsys.readouterr().err
    assert page.read_bytes() == before


def test_a_name_that_already_exists_in_the_output_is_never_overwritten(tmp_path, capsys):
    _page(tmp_path, "0001.png")
    out = tmp_path / "out"
    out.mkdir()
    (out / "0001.png").write_bytes(b"la copia de antes")
    args = type("A", (), {"folder": str(tmp_path), "out": str(out), "apply": True, "no_deskew": False,
                          "no_frame": False, "no_split": False, "json": False})()
    assert straighten.run(args, None) == 1
    assert "exists" in capsys.readouterr().err
    assert (out / "0001.png").read_bytes() == b"la copia de antes"


def test_a_file_that_is_not_an_image_is_refused_and_the_folder_goes_on(tmp_path, capsys):
    """Un fichero vacio o de otro tipo se niega por su nombre; las demas paginas se enderezan."""
    _page(tmp_path, "0001.png", angle=2.0)
    (tmp_path / "empty.png").write_bytes(b"")
    (tmp_path / "notes.png").write_text("esto no es una imagen", encoding="utf8")
    code = cli.main(["straighten", "--folder", str(tmp_path), "--out", str(tmp_path / "straight")])
    err = capsys.readouterr().err
    assert code == 0
    assert "2 unreadable, left out: empty.png, notes.png" in err
