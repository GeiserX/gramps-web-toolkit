"""gwt-fetch mosaic and stitch: what a join cost, printed at the end, from invented pieces."""
import re

import pytest

from gwt_fetch import cli, mosaic

Image = pytest.importorskip("PIL.Image")

XML = '<Image TileSize="100" Overlap="1" Format="png"><Size Width="300" Height="200"/></Image>'
COST = re.compile(r"^cost: (\d+) piece\(s\), (\d+\.\d) MB, (\d+\.\d) s$")


def run(*argv):
    return cli.main([*map(str, argv)])


@pytest.fixture
def deep(tmp_path):
    """A 300x200 noise page, its descriptor and its deepest level's tiles."""
    full = Image.effect_noise((300, 200), 60).convert("RGB")
    (tmp_path / "image.xml").write_text(XML)
    (tmp_path / "t" / "9").mkdir(parents=True)
    for column in range(3):
        for row in range(2):
            box = (max(0, column * 100 - 1), max(0, row * 100 - 1),
                   min(300, column * 100 + 101), min(200, row * 100 + 101))
            full.crop(box).save(tmp_path / "t" / "9" / f"{column}_{row}.png")
    return tmp_path


def test_the_cost_line_says_the_pieces_the_bytes_and_the_seconds():
    assert mosaic.cost_line(4, 2_500_000, 1.234) == "cost: 4 piece(s), 2.5 MB, 1.2 s"
    assert mosaic.cost_line(0, 0, 0) == "cost: 0 piece(s), 0.0 MB, 0.0 s"


def test_a_mosaic_ends_by_saying_what_it_read(deep, capsys):
    assert run("mosaic", deep / "image.xml", "--region", "50,60,200,120", "--tiles", deep / "t",
               "--out", deep / "m.png") == 0
    lines = capsys.readouterr().out.splitlines()
    cost = [line for line in lines if line.startswith("cost:")]
    assert len(cost) == 1
    pieces, megabytes, seconds = COST.match(cost[0]).groups()
    assert pieces == "6"  # the 200x120 box touches two rows of three tiles
    on_disk = sum(path.stat().st_size for path in (deep / "t" / "9").iterdir())
    assert abs(float(megabytes) - on_disk / 1e6) < 0.1
    assert float(seconds) >= 0.0


def test_a_stitch_ends_by_saying_what_it_read(tmp_path, capsys):
    page = Image.effect_noise((200, 500), 60).convert("RGB")
    page.crop((0, 0, 200, 300)).save(tmp_path / "a.png")
    page.crop((0, 180, 200, 480)).save(tmp_path / "b.png")
    assert run("stitch", tmp_path / "a.png", tmp_path / "b.png", "--ark", "DEMO") == 0
    cost = [line for line in capsys.readouterr().out.splitlines() if line.startswith("cost:")]
    assert len(cost) == 1
    pieces, megabytes, _ = COST.match(cost[0]).groups()
    assert pieces == "2"
    assert float(megabytes) == pytest.approx((tmp_path / "a.png").stat().st_size / 1e6
                                             + (tmp_path / "b.png").stat().st_size / 1e6, abs=0.1)


def test_a_dry_run_reads_nothing_and_costs_nothing(deep, capsys):
    assert run("mosaic", deep / "image.xml", "--region", "50,60,200,120", "--tiles", deep / "t",
               "--out", deep / "m.png", "--dry-run") == 0
    assert not [line for line in capsys.readouterr().out.splitlines() if line.startswith("cost:")]
