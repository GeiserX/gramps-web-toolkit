"""gwt-fetch replay: the same box cut again gives the same bytes, and what differs is named. Offline, invented."""
import pytest

from gwt_fetch import cli, replay

Image = pytest.importorskip("PIL.Image")


def source(tmp_path, name="DEMO-1.png", shade=120):
    im = Image.new("L", (400, 200), shade)
    im.paste(0, (0, 0, 40, 20))
    p = tmp_path / name
    im.save(p)
    return p


def cut(tmp_path, *argv):
    return cli.main(["crop", *map(str, argv)])


def test_a_piece_is_reproduced_byte_for_byte(tmp_path):
    src = source(tmp_path)
    assert cut(tmp_path, src, "--box", "10,20,100,50", "--contrast", "1.5") == 0
    got = replay.replay(str(tmp_path))
    assert [row["status"] for row in got] == ["same bytes"]
    assert cli.main(["replay", "--dir", str(tmp_path)]) == 0


def test_two_runs_of_the_same_crop_give_the_same_bytes(tmp_path):
    src = source(tmp_path)
    first, second = tmp_path / "one", tmp_path / "two"
    first.mkdir()
    second.mkdir()
    assert cut(first, src, "--box", "10,20,100,50", "--out", first) == 0
    assert cut(second, src, "--box", "10,20,100,50", "--out", second) == 0
    one = next(first.glob("DEMO-1_box-10-20-100-50.jpg"))
    two = next(second.glob("DEMO-1_box-10-20-100-50.jpg"))
    assert replay.sha256_file(one) == replay.sha256_file(two)


def test_a_piece_that_is_not_the_one_recorded_is_named(tmp_path):
    src = source(tmp_path)
    assert cut(tmp_path, src, "--box", "10,20,100,50") == 0
    piece = next(tmp_path.glob("DEMO-1_box-10-20-100-50.jpg"))
    piece.write_bytes(piece.read_bytes() + b"x")
    assert cli.main(["replay", "--dir", str(tmp_path)]) == 1
    assert replay.replay(str(tmp_path))[0]["status"] == "piece changed"


def test_a_source_that_no_longer_holds_its_pixels_is_named(tmp_path):
    src = source(tmp_path)
    assert cut(tmp_path, src, "--box", "10,20,100,50") == 0
    source(tmp_path, shade=200)  # same name, another picture
    assert replay.replay(str(tmp_path))[0]["status"] == "source changed"


def test_a_missing_source_is_named(tmp_path):
    src = source(tmp_path)
    assert cut(tmp_path, src, "--box", "10,20,100,50") == 0
    src.unlink()
    assert replay.replay(str(tmp_path))[0]["status"] == "no source"


def test_a_piece_cut_from_a_piece_is_not_replayed(tmp_path):
    src = source(tmp_path)
    assert cut(tmp_path, src, "--box", "0,0,200,100") == 0
    piece = next(tmp_path.glob("DEMO-1_box-0-0-200-100.jpg"))
    assert cut(tmp_path, piece, "--box", "10,10,50,20") == 0
    got = {row["file"]: row["status"] for row in replay.replay(str(tmp_path))}
    assert got["DEMO-1_box-0-0-200-100.jpg"] == "same bytes"
    assert got["DEMO-1_box-0-0-200-100_box-10-10-50-20.jpg"] == "not replayable"
    assert cli.main(["replay", "--dir", str(tmp_path)]) == 0


def test_a_folder_with_no_piece_exits_two(tmp_path):
    source(tmp_path)
    assert cli.main(["replay", "--dir", str(tmp_path)]) == 2
    assert cli.main(["replay", "--dir", str(tmp_path / "nope")]) == 2


@pytest.mark.parametrize("tag,want", [
    ("", {}),
    ("_c1.5", {"contrast": 1.5}),
    ("_f2", {"flatten": 2.0}),
    ("_l10-90", {"levels": "10,90"}),
    ("_s2_r180", {"scale": 2.0, "rotate": 180}),
])
def test_the_recipe_is_read_from_the_piece_name(tag, want):
    assert replay.recipe_from_tag(tag) == want


@pytest.mark.parametrize("tag", ["_x2", "_c"])
def test_a_name_that_is_not_a_recipe_value_is_refused(tag):
    with pytest.raises(ValueError):
        replay.recipe_from_tag(tag)
