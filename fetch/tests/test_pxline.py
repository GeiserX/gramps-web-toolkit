"""pxline: how many pixels a line of writing gets, measured from the ink itself."""
import json

import pytest

from gwt_fetch import cli, pxline

PIL = pytest.importorskip("PIL")
from PIL import Image, ImageDraw  # noqa: E402


def _page(tmp_path, name="0001.png", *, lines=6, band=12, pitch=60, width=400):
    height = pitch * lines
    im = Image.new("L", (width, height), 240)
    d = ImageDraw.Draw(im)
    for i in range(lines):
        y = i * pitch + (pitch - band) // 2
        d.rectangle([20, y, width - 20, y + band], fill=20)
    path = tmp_path / name
    im.save(path)
    return path


def test_it_counts_the_lines_and_their_pixels(tmp_path):
    path = _page(tmp_path)
    with Image.open(path) as im:
        measured = pxline.measure(im.convert("L"))
    assert measured["lines"] == 6
    assert measured["band"] == pytest.approx(12, abs=1)
    assert measured["pitch"] == pytest.approx(60, abs=1)


def test_a_tight_page_is_called_tight_and_a_roomy_one_reads(tmp_path):
    tight = _page(tmp_path, "tight.png", band=9)
    roomy = _page(tmp_path, "roomy.png", band=20)
    with Image.open(tight) as im:
        assert pxline.verdict(pxline.measure(im.convert("L"))) == "tight"
    with Image.open(roomy) as im:
        assert pxline.verdict(pxline.measure(im.convert("L"))) == "reads"


def test_a_blank_page_has_no_lines(tmp_path):
    path = tmp_path / "blank.png"
    Image.new("L", (300, 300), 255).save(path)
    with Image.open(path) as im:
        measured = pxline.measure(im.convert("L"))
    assert measured["lines"] == 0
    assert pxline.verdict(measured) == "no lines"


def test_a_speck_is_not_a_line(tmp_path):
    path = tmp_path / "speck.png"
    im = Image.new("L", (300, 300), 255)
    ImageDraw.Draw(im).rectangle([10, 100, 290, 100], fill=0)  # una sola fila de tinta
    im.save(path)
    with Image.open(path) as im:
        assert pxline.measure(im.convert("L"))["lines"] == 0


def test_the_rows_carry_the_verdict_and_an_unreadable_file_is_named(tmp_path, capsys):
    _page(tmp_path, band=20)
    (tmp_path / "0002.png").write_bytes(b"<html>403</html>")
    args = type("A", (), {"folder": str(tmp_path), "min_x": 15.0, "json": True})()
    assert pxline.run(args, None) == 0
    rows = json.loads(capsys.readouterr().out)
    by_file = {row["file"]: row for row in rows}
    assert by_file["0001.png"]["verdict"] == "reads"
    assert by_file["0002.png"]["verdict"] == "unreadable"


def test_the_min_x_lets_a_series_set_its_own_line(tmp_path, capsys):
    _page(tmp_path, band=12)
    args = type("A", (), {"folder": str(tmp_path), "min_x": 10.0, "json": True})()
    assert pxline.run(args, None) == 0
    assert json.loads(capsys.readouterr().out)[0]["verdict"] == "reads"


def test_pxline_reads_no_network(tmp_path, monkeypatch):
    from gwt_fetch import net

    monkeypatch.setattr(net, "Client", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no network")))
    _page(tmp_path)
    assert cli.main(["pxline", "--folder", str(tmp_path)]) == 0
