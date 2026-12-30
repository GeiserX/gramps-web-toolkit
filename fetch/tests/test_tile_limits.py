"""gwt-fetch tile_limits: a region cut to what an info.json allows, with invented sizes."""
import pytest

from gwt_fetch import tile_limits


def covered(pieces, box):
    """How many times each pixel of the box is covered by the pieces: one everywhere is a clean cut."""
    x, y, w, h = box
    counts = [[0] * w for _ in range(h)]
    for px, py, pw, ph in pieces:
        for row in range(py, py + ph):
            for column in range(px, px + pw):
                counts[row - y][column - x] += 1
    return counts


def test_a_region_that_fits_is_asked_for_as_it_is():
    assert tile_limits.plan({"maxArea": 1_000_000}, (10, 20, 500, 400)) == [(10, 20, 500, 400)]
    assert tile_limits.plan({}, (0, 0, 4000, 3000)) == [(0, 0, 4000, 3000)]


def test_a_region_over_max_area_is_cut_into_pieces_that_add_up():
    box = (0, 0, 4000, 3000)
    pieces = tile_limits.plan({"maxArea": 1_000_000}, box)
    assert len(pieces) >= 12
    assert tile_limits.pixels(pieces) == 4000 * 3000
    for _, _, w, h in pieces:
        assert w * h <= 1_000_000


def test_every_pixel_of_the_region_is_covered_exactly_once():
    box = (5, 7, 40, 30)
    pieces = tile_limits.split(box, 100)
    counts = covered(pieces, box)
    assert {value for row in counts for value in row} == {1}
    assert len(pieces) >= 12
    assert pieces[0][:2] == (5, 7)  # reading order: the top-left piece first, then across the row
    assert pieces[1][1] == pieces[0][1]


def test_a_width_limit_cuts_the_region_into_strips():
    pieces = tile_limits.plan({"maxWidth": 1000}, (0, 0, 4000, 3000))
    assert pieces == [(0, 0, 1000, 3000), (1000, 0, 1000, 3000), (2000, 0, 1000, 3000), (3000, 0, 1000, 3000)]
    assert tile_limits.plan({"maxHeight": 1000}, (0, 0, 500, 3000)) == [(0, 0, 500, 1000), (0, 1000, 500, 1000),
                                                                     (0, 2000, 500, 1000)]
    assert tile_limits.plan({"maxWidth": 1000}, (0, 0, 2500, 100)) == [(0, 0, 1000, 100), (1000, 0, 1000, 100),
                                                                     (2000, 0, 500, 100)]


def test_a_side_limit_and_an_area_limit_hold_together():
    pieces = tile_limits.plan({"maxArea": 1_000_000, "maxWidth": 2000}, (0, 0, 4000, 3000))
    for _, _, w, h in pieces:
        assert w <= 2000 and w * h <= 1_000_000
    assert tile_limits.pixels(pieces) == 4000 * 3000


def test_a_limit_the_region_cannot_meet_is_refused_not_silently_kept():
    with pytest.raises(ValueError, match="above zero"):
        tile_limits.split((0, 0, 10, 10), 0)
    with pytest.raises(ValueError, match="smaller region"):
        tile_limits.split((0, 0, 1000, 1000), 1)


def test_a_limit_declared_as_something_else_is_no_limit():
    assert tile_limits.limits({"maxArea": "big", "maxWidth": True, "maxHeight": -5}) == (None, None, None)
    assert tile_limits.limits({"maxArea": 500, "maxWidth": 100, "maxHeight": 200}) == (500, 100, 200)
