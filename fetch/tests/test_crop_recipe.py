"""gwt-fetch crop: both halves, a unit's recipe, turned pages and the magnification. Offline, invented images."""
import json

import pytest

from gwt_fetch import cli, crop
from test_fetch import rows

Image = pytest.importorskip("PIL.Image")


def run(*argv):
    return cli.main(["crop", *map(str, argv)])


@pytest.fixture
def pages(tmp_path):
    """Two 400x200 grey pages with a black mark at the top left."""
    out = []
    for n in (1, 2):
        im = Image.new("L", (400, 200), 120)
        im.paste(0, (0, 0, 40, 20))
        p = tmp_path / f"DEMO-{n}.png"
        im.save(p)
        out.append(p)
    return out


def pixel(path, xy=(10, 10)):
    with Image.open(path) as im:
        return im.convert("L").getpixel(xy)


def test_halves_cuts_both_sides_of_every_image_in_one_call(pages, tmp_path):
    assert run(*pages, "--halves", "--max", "100", "--contrast", "1.5") == 0
    made = sorted(p.name for p in tmp_path.glob("*.jpg"))
    assert [m.split("_c")[0] for m in made] == ["DEMO-1_left", "DEMO-1_right", "DEMO-2_left", "DEMO-2_right"]


def test_a_recipe_is_saved_and_applied_again(pages, tmp_path):
    recipe = tmp_path / "unit.json"
    assert run(pages[0], "--half", "left", "--levels", "1,99", "--scale", "2", "--save-recipe", recipe) == 0
    assert json.loads(recipe.read_text()) == {"levels": "1,99", "scale": 2.0}
    out = tmp_path / "again"
    assert run(pages[1], "--half", "left", "--recipe", recipe, "--out", out) == 0
    made = next(out.glob("*.jpg"))
    with Image.open(made) as im:
        assert im.size == (400, 400)
    assert pixel(made, (300, 300)) > 200  # the grey paper is stretched to white


def test_flatten_turns_even_paper_white(pages, tmp_path):
    assert run(pages[0], "--half", "right", "--flatten", "5") == 0
    assert pixel(next(tmp_path.glob("*right*.jpg")), (100, 100)) > 240


def test_a_turned_page_is_read_upright_and_the_row_keeps_the_saved_files_box(pages, tmp_path):
    assert run(pages[0], "--box", "360,180,40,20", "--rotate", "180") == 0
    made = next(tmp_path.glob("*box*.jpg"))
    assert pixel(made, (20, 10)) < 30
    assert next(r for r in rows(tmp_path / "manifest.tsv") if r["file"] == made.name)["image_url"].endswith("#xywh=0,0,40,20")


def test_the_magnification_is_said_and_a_floor_refuses(pages, tmp_path, capsys):
    assert run(pages[0], "--box", "0,0,130,50") == 0
    assert "aumento 10.0x" in capsys.readouterr().err
    with pytest.raises(SystemExit, match="below --min-zoom"):
        run(pages[0], "--box", "0,0,200,50", "--min-zoom", "8")
    assert not list(tmp_path.glob("*box-0-0-200*"))


def test_an_unknown_recipe_key_is_refused(pages, tmp_path):
    bad = tmp_path / "r.json"
    bad.write_text('{"sharpen": 2}')
    with pytest.raises(SystemExit, match="a recipe holds only"):
        run(pages[0], "--half", "left", "--recipe", bad)
