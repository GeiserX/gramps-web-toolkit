"""enhance: a faded page measures better after the clean-up, and a good page is left alone."""
import json

import pytest

from gwt_fetch import cli, enhance

PIL = pytest.importorskip("PIL")
from PIL import Image, ImageDraw  # noqa: E402


def _page(tmp_path, name="0001.png", *, ink=90, paper=150, size=(300, 420)):
    im = Image.new("L", size, paper)
    d = ImageDraw.Draw(im)
    for i in range(10):
        y = 30 + i * 36
        d.rectangle([30, y, size[0] - 30, y + 8], fill=ink)
    path = tmp_path / name
    im.save(path)
    return path


def test_a_faded_page_measures_better_and_a_clean_one_is_left_alone(tmp_path):
    faded = _page(tmp_path, "faded.png", ink=120, paper=150)
    clean = _page(tmp_path, "clean.png", ink=10, paper=250)
    with Image.open(faded) as im:
        before = enhance.contrast(im.convert("L"))
        after = enhance.contrast(enhance.stretch(im.convert("L")))
    assert after > before
    with Image.open(clean) as im:
        good = im.convert("L")
        gain = enhance.contrast(enhance.stretch(good)) - enhance.contrast(good)
    assert gain < enhance.MARGIN or enhance.contrast(good) >= enhance.READABLE  # ya se leia: no se toca


def test_the_three_modes_all_return_an_image_of_the_same_size(tmp_path):
    path = _page(tmp_path)
    with Image.open(path) as im:
        page = im.convert("L")
    for mode in enhance.MODES:
        out = enhance.clean(page, mode)
        assert out.size == page.size and out.mode == "L"


def test_a_dry_run_writes_nothing_and_apply_writes_only_what_improved(tmp_path, capsys):
    _page(tmp_path, "0001.png", ink=120, paper=150)
    _page(tmp_path, "0002.png", ink=5, paper=250)
    args = type("A", (), {"folder": str(tmp_path), "mode": "stretch", "out": None, "apply": False, "json": False})()
    assert enhance.run(args, None) == 0
    assert not (tmp_path / "enhanced").exists()
    assert "dry run" in capsys.readouterr().err
    args.apply = True
    assert enhance.run(args, None) == 0
    made = sorted(p.name for p in (tmp_path / "enhanced").iterdir())
    assert made == ["0001_stretch.png"]  # la que ya se leía bien no se toca
    capsys.readouterr()


def test_out_pointing_at_the_folder_itself_is_refused(tmp_path, capsys):
    _page(tmp_path)
    args = type("A", (), {"folder": str(tmp_path), "mode": "stretch", "out": str(tmp_path), "apply": True,
                          "json": False})()
    assert enhance.run(args, None) == 1
    assert "land on the originals" in capsys.readouterr().err


def test_the_json_rows_carry_before_and_after(tmp_path, capsys):
    _page(tmp_path, ink=120, paper=150)
    args = type("A", (), {"folder": str(tmp_path), "mode": "threshold", "out": None, "apply": False, "json": True})()
    assert enhance.run(args, None) == 0
    rows = json.loads(capsys.readouterr().out)
    assert rows[0]["before"] and rows[0]["after"] and rows[0]["kept"] in ("yes", "no")


def test_enhance_reads_no_network(tmp_path, monkeypatch):
    from gwt_fetch import net

    monkeypatch.setattr(net, "Client", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no network")))
    _page(tmp_path)
    assert cli.main(["enhance", "--folder", str(tmp_path)]) == 0


def test_the_copy_written_keeps_every_pixel_of_the_page(tmp_path, capsys):
    """The measure may be taken on a smaller copy, but a "cleaner" copy at 900 px would read worse than the page."""
    big = _page(tmp_path, "0001.png", ink=120, paper=150, size=(2000, 1400))
    args = type("A", (), {"folder": str(tmp_path), "mode": "stretch", "out": None, "apply": True, "json": False})()
    assert enhance.run(args, None) == 0
    made = tmp_path / "enhanced" / "0001_stretch.png"
    assert made.exists()
    with Image.open(big) as original, Image.open(made) as copy:
        assert copy.size == original.size == (2000, 1400)
        assert enhance._measure_copy(original.convert("L")).size == (900, 630)  # solo la medida se reduce
    capsys.readouterr()
