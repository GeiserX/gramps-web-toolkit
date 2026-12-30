"""gwt-fetch --dry-run across the image chain: it says what it would write and writes nothing. Offline, invented."""
import json

import pytest

from gwt_fetch import cli

Image = pytest.importorskip("PIL.Image")

LAYOUT = {"viewport": [100, 50], "dpr": 2, "canvas": {"x": 10, "y": 5, "width": 60, "height": 40}, "overlays": []}
XML = '<Image TileSize="100" Overlap="1" Format="png"><Size Width="300" Height="200"/></Image>'


def run(*argv):
    return cli.main([*map(str, argv)])


def page(tmp_path, name="DEMO-1.png", size=(400, 200)):
    im = Image.new("L", size, 120)
    im.paste(0, (0, 0, 40, 20))
    im.save(tmp_path / name)
    return tmp_path / name


def listing(tmp_path):
    return sorted(p.name for p in tmp_path.iterdir())


def test_crop_says_what_it_would_write_and_writes_nothing(tmp_path, capsys):
    src = page(tmp_path)
    before = listing(tmp_path)
    assert run("crop", src, "--box", "10,20,100,50", "--contrast", "1.5", "--dry-run") == 0
    out = capsys.readouterr()
    assert "would write" in out.out
    assert "DEMO-1_box-10-20-100-50" in out.out and "100x50 px" in out.out
    assert "nothing written" in out.err
    assert listing(tmp_path) == before  # no piece, and no manifest.tsv either


def test_crop_dry_run_does_not_create_the_output_folder(tmp_path):
    src = page(tmp_path)
    out = tmp_path / "pieces"
    assert run("crop", src, "--box", "10,20,100,50", "--out", out, "--dry-run") == 0
    assert not out.exists()  # a dry run creates nothing, not even the folder the pieces would go in


def test_crop_dry_run_does_not_write_the_recipe(tmp_path):
    src = page(tmp_path)
    recipe = tmp_path / "recipe.json"
    assert run("crop", src, "--box", "10,20,100,50", "--contrast", "1.5", "--save-recipe", recipe, "--dry-run") == 0
    assert not recipe.exists()


def test_crop_without_dry_run_still_writes(tmp_path):
    src = page(tmp_path)
    assert run("crop", src, "--box", "10,20,100,50") == 0
    assert (tmp_path / "DEMO-1_box-10-20-100-50.jpg").is_file()
    assert (tmp_path / "manifest.tsv").is_file()


def test_crop_dry_run_says_the_size_the_piece_would_have(tmp_path, capsys):
    src = page(tmp_path)
    assert run("crop", src, "--box", "0,0,200,100", "--scale", "2", "--max", "300", "--dry-run") == 0
    assert "300x150 px" in capsys.readouterr().out  # scaled to 400x200, then shrunk to the 300 px side


def test_spread_says_what_it_would_write_and_writes_nothing(tmp_path, capsys):
    page(tmp_path, "left.png", (200, 100))
    page(tmp_path, "right.png", (200, 100))
    before = listing(tmp_path)
    assert run("spread", tmp_path / "left.png", tmp_path / "right.png", "--fold", "0", "--dry-run") == 0
    assert "would write" in capsys.readouterr().out
    assert listing(tmp_path) == before


def test_stitch_says_what_it_would_write_and_writes_nothing(tmp_path, capsys):
    page(tmp_path, "one.png", (200, 100))
    page(tmp_path, "two.png", (200, 100))
    before = listing(tmp_path)
    assert run("stitch", tmp_path / "one.png", tmp_path / "two.png", "--ark", "DEMO1", "--offset", "50",
               "--dry-run") == 0
    out = capsys.readouterr().out
    assert "would write" in out and "stitch_DEMO1" in out
    assert listing(tmp_path) == before


def test_mosaic_says_what_it_would_write_and_writes_nothing(tmp_path, capsys):
    (tmp_path / "image.xml").write_text(XML)
    (tmp_path / "t" / "9").mkdir(parents=True)
    for c in range(3):
        for r in range(2):
            Image.new("RGB", (102, 102), 100).save(tmp_path / "t" / "9" / f"{c}_{r}.png")
    out = tmp_path / "region.png"
    assert run("mosaic", tmp_path / "image.xml", "--region", "0,0,200,100", "--tiles", tmp_path / "t",
               "--out", out, "--dry-run") == 0
    assert "would write" in capsys.readouterr().out
    assert not out.exists()


def test_fs_crop_says_what_it_would_write_and_writes_nothing(tmp_path, capsys):
    Image.new("RGB", (200, 100)).save(tmp_path / "s.png")
    (tmp_path / "l.json").write_text(json.dumps(LAYOUT))
    out = tmp_path / "o.png"
    assert run("fs-crop", tmp_path / "s.png", "--layout", tmp_path / "l.json", "--out", out, "--dry-run") == 0
    assert "would write" in capsys.readouterr().out
    assert not out.exists()


@pytest.mark.parametrize("cmd", ["crop", "mosaic", "stitch", "spread", "fs-crop"])
def test_every_command_of_the_chain_takes_the_flag(cmd):
    p = cli.parser()
    argv = {"crop": ["a.jpg", "--box", "1,2,3,4"], "mosaic": ["d.xml", "--region", "1,2,3,4"],
            "stitch": ["a", "b", "--ark", "x"], "spread": ["a", "b"], "fs-crop": ["a"]}[cmd]
    assert p.parse_args([cmd, *argv]).dry_run is False
    assert p.parse_args([cmd, *argv, "--dry-run"]).dry_run is True
