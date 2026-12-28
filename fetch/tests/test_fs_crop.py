import json

import pytest

from gwt_fetch import fs_crop
from gwt_fetch.cli import main

LAYOUT = {"viewport": [100, 50], "dpr": 2, "canvas": {"x": 10, "y": 5, "width": 60, "height": 40}, "overlays": []}


def test_box_is_the_canvas_in_device_pixels():
    assert fs_crop.box_of(LAYOUT, (200, 100)) == (20, 10, 140, 90)


@pytest.mark.parametrize("change,size", [({"overlays": ["div[role=dialog]"]}, (200, 100)), ({}, (400, 300))])
def test_refuses_overlays_and_resized_shots(change, size):
    with pytest.raises(ValueError):
        fs_crop.box_of({**LAYOUT, **change}, size)


def test_cuts_the_canvas(tmp_path):
    Image = pytest.importorskip("PIL.Image")
    Image.new("RGB", (200, 100)).save(tmp_path / "s.png")
    (tmp_path / "l.json").write_text(json.dumps(LAYOUT))
    args = ["fs-crop", str(tmp_path / "s.png"), "--layout", str(tmp_path / "l.json"), "--out", str(tmp_path / "o.png")]
    assert main(args) == 0
    assert Image.open(tmp_path / "o.png").size == (120, 80)
    assert main(args) == 1
