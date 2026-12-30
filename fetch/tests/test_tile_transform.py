"""gwt-fetch tile_transform: a page that arrives turned or mirrored, put upright from invented fixtures."""
import pytest

from gwt_fetch import tile_transform

Image = pytest.importorskip("PIL.Image")


def page():
    """A 120x80 page with a black mark in one corner: which corner it is in says how the page is turned."""
    image = Image.new("RGB", (120, 80), "white")
    image.paste("black", (0, 0, 30, 20))
    return image


def test_a_page_filmed_on_its_side_is_turned_back():
    upright = page()
    filmed = upright.rotate(-90, expand=True)  # the server sends the page turned 90 degrees clockwise
    assert filmed.size == (80, 120)
    assert tile_transform.upright(filmed, 90).tobytes() == upright.tobytes()


def test_a_page_filmed_the_other_way_is_turned_back():
    upright = page()
    filmed = upright.rotate(90, expand=True)
    assert tile_transform.upright(filmed, 270).tobytes() == upright.tobytes()


def test_a_page_filmed_upside_down_is_turned_back():
    upright = page()
    assert tile_transform.upright(upright.rotate(180, expand=True), 180).tobytes() == upright.tobytes()


def test_a_mirrored_page_is_flipped_back():
    upright = page()
    filmed = upright.transpose(Image.FLIP_LEFT_RIGHT)
    assert tile_transform.upright(filmed, 0, True).tobytes() == upright.tobytes()


def test_a_descriptor_writes_the_turn_and_the_mirror_in_its_own_words():
    assert tile_transform.declared({"Rotation": "90", "Mirror": "true"}) == (90, True)
    assert tile_transform.declared({"rotation": 180, "mirrored": 0}) == (180, False)
    assert tile_transform.declared({}) == (0, False)
    assert tile_transform.declared(None) == (0, False)


def test_the_record_says_what_was_done_and_says_nothing_when_nothing_was():
    upright = page()
    turned, record = tile_transform.apply(upright.rotate(-90, expand=True), {"rotation": 90})
    assert turned.tobytes() == upright.tobytes()
    assert record == {"rotation": 90, "mirror": False}
    same, nothing = tile_transform.apply(upright, {})
    assert same is upright and nothing == {}


def test_a_turn_that_is_not_a_quarter_of_a_circle_is_refused():
    with pytest.raises(ValueError, match="not 45"):
        tile_transform.upright(page(), 45)
    with pytest.raises(ValueError, match="degrees"):
        tile_transform.declared({"rotation": "sideways"})


def test_a_mirror_that_is_neither_yes_nor_no_is_refused():
    with pytest.raises(ValueError, match="quiz"):
        tile_transform.declared({"mirror": "quizá"})
