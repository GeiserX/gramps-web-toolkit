"""gwt-fetch mosaic and stitch: invented tiles and screenshots, offline."""
import pytest

from gwt_fetch import cli, mosaic

Image = pytest.importorskip("PIL.Image")

XML = '<Image TileSize="100" Overlap="1" Format="png"><Size Width="300" Height="200"/></Image>'


def run(*argv):
    return cli.main([*map(str, argv)])


@pytest.fixture
def deep(tmp_path):
    """A 300x200 noise image, its descriptor and its level 9 tiles with 1 px overlap."""
    full = Image.effect_noise((300, 200), 60).convert("RGB")
    (tmp_path / "image.xml").write_text(XML)
    (tmp_path / "t" / "9").mkdir(parents=True)
    for c in range(3):
        for r in range(2):
            box = (max(0, c * 100 - 1), max(0, r * 100 - 1), min(300, c * 100 + 101), min(200, r * 100 + 101))
            full.crop(box).save(tmp_path / "t" / "9" / f"{c}_{r}.png")
    return tmp_path, full


def test_the_native_level_comes_from_the_descriptor(deep, capsys):
    d, _ = deep
    assert run("mosaic", d / "image.xml", "--region", "150,50,100,100") == 0
    out = capsys.readouterr().out.splitlines()
    assert out == ["native level 9; level 9: 4 tiles", "9/1_0.png", "9/2_0.png", "9/1_1.png", "9/2_1.png"]
    with pytest.raises(SystemExit, match="there is no level 10"):
        run("mosaic", d / "image.xml", "--region", "0,0,10,10", "--level", "10")


def test_the_mosaic_is_the_region_pixel_for_pixel(deep):
    d, full = deep
    assert run("mosaic", d / "image.xml", "--region", "50,60,200,120", "--tiles", d / "t", "--out", d / "m.png") == 0
    with Image.open(d / "m.png") as got:
        assert got.tobytes() == full.crop((50, 60, 250, 180)).tobytes()


def test_a_missing_tile_is_named(deep):
    d, _ = deep
    (d / "t" / "9" / "1_0.png").unlink()
    with pytest.raises(SystemExit, match="9/1_0.png"):
        run("mosaic", d / "image.xml", "--region", "150,50,10,10", "--tiles", d / "t", "--out", d / "m.png")


def test_stitch_finds_the_offset_and_names_the_file_by_ark(tmp_path):
    page = Image.effect_noise((200, 500), 60).convert("RGB")
    page.crop((0, 0, 200, 300)).save(tmp_path / "a.png")
    page.crop((0, 180, 200, 480)).save(tmp_path / "b.png")
    assert run("stitch", tmp_path / "a.png", tmp_path / "b.png", "--ark", "ark:/61903/3:1:DEMO-AB1") == 0
    with Image.open(tmp_path / "stitch_3-1-DEMO-AB1.png") as got:
        assert got.tobytes() == page.crop((0, 0, 200, 480)).tobytes()


def test_screenshots_that_do_not_overlap_are_not_joined(tmp_path):
    for name in ("a.png", "b.png"):
        Image.effect_noise((200, 300), 60).save(tmp_path / name)
    with pytest.raises(SystemExit, match="give --offset"):
        run("stitch", tmp_path / "a.png", tmp_path / "b.png", "--ark", "DEMO")
    assert run("stitch", tmp_path / "a.png", tmp_path / "b.png", "--ark", "DEMO", "--offset", "300") == 0
    with Image.open(tmp_path / "stitch_DEMO.png") as got:
        assert got.size == (200, 600)


def test_blank_paper_is_not_an_overlap():
    blank = Image.new("L", (100, 200), 255)
    with pytest.raises(SystemExit):
        mosaic.find_offset(blank, blank)


def test_a_blank_margin_does_not_mislead_the_offset():
    page = Image.effect_noise((200, 500), 60).convert("L")
    page.paste(255, (0, 180, 200, 210))
    page.paste(255, (0, 270, 200, 300))
    assert mosaic.find_offset(page.crop((0, 0, 200, 300)), page.crop((0, 180, 200, 480))) == 180
