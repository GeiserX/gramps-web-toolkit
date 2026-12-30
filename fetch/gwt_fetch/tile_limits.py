"""tile_limits: a region too big for what the server allows, cut into regions that fit.

An info.json may cap the area one request may cover (`maxArea`), or one of its sides (`maxWidth`, `maxHeight`).
Ask for more and the server either refuses or answers a smaller image without saying so, and the reader keeps a
page at half resolution believing it is the page: the ink is thinner than it is, and every later measurement of
pixels per line comes out wrong. This cuts the region into the fewest pieces that fit, and the pieces add up to the
region exactly, so the caller can count the pixels and see nothing was dropped.
"""
from __future__ import annotations

import math

MAX_PIECES = 10_000  # a region in more pieces than this is a download, not a request


def limits(info: dict) -> tuple[int | None, int | None, int | None]:
    """(maxArea, maxWidth, maxHeight) as an info.json declares them, each None when it declares none."""
    def number(key):
        value = (info or {}).get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        return int(value) if int(value) > 0 else None

    return number("maxArea"), number("maxWidth"), number("maxHeight")


def _box(box) -> tuple[int, int, int, int]:
    try:
        x, y, w, h = (int(value) for value in box)
    except (TypeError, ValueError):
        raise ValueError(f"a box is x,y,w,h in whole pixels, not {box!r}") from None
    if x < 0 or y < 0 or w <= 0 or h <= 0:
        raise ValueError(f"a box starts at 0,0 or after it and has a width and a height above zero, not {box!r}")
    return x, y, w, h


def side(box, limit: int, axis: str = "width") -> list[tuple[int, int, int, int]]:
    """The box cut into strips no longer (axis `width`) or no taller (axis `height`) than the limit."""
    x, y, w, h = _box(box)
    if limit <= 0:
        raise ValueError(f"a {axis} limit is above zero, not {limit}")
    span, step = (w, limit) if axis == "width" else (h, limit)
    count = math.ceil(span / step)
    if count <= 1:
        return [(x, y, w, h)]
    return [(x + i * step, y, min(step, w - i * step), h) if axis == "width"
            else (x, y + i * step, w, min(step, h - i * step)) for i in range(count)]


def split(box, max_area: int) -> list[tuple[int, int, int, int]]:
    """The box in the fewest pieces of at most `max_area` pixels each, in reading order.

    The pieces are a grid — columns across, then rows down — each the same size except the last of a row or of a
    column, which takes the remainder. A grid is what makes the pieces add up to the box exactly, with no pixel
    counted twice and none left out."""
    x, y, w, h = _box(box)
    if max_area <= 0:
        raise ValueError(f"a maxArea is above zero, not {max_area}")
    wanted = math.ceil(w * h / max_area)
    if wanted > MAX_PIECES:
        raise ValueError(f"the region needs more than {MAX_PIECES} pieces of {max_area} px: ask for a smaller region")
    best = None
    for across in range(1, wanted + 1):
        down = math.ceil(wanted / across)
        piece_w, piece_h = math.ceil(w / across), math.ceil(h / down)
        if piece_w * piece_h > max_area:
            continue
        score = (across * down, abs(piece_w - piece_h))
        if best is None or score < best[0]:
            best = (score, across, down, piece_w, piece_h)
    if best is None:
        raise ValueError(f"no grid of {w}x{h} keeps every piece within {max_area} px; the region cannot be asked for")
    _, across, down, piece_w, piece_h = best
    return [(x + column * piece_w, y + row * piece_h, min(piece_w, w - column * piece_w),
             min(piece_h, h - row * piece_h))
            for row in range(down) for column in range(across)]


def plan(info: dict, box) -> list[tuple[int, int, int, int]]:
    """The box as the fewest requests the info.json allows: itself when it fits every limit, pieces when it does not.

    The side limits are applied first, since a piece wider than `maxWidth` is refused whatever its area; then each
    strip is cut by area."""
    area, max_width, max_height = limits(info)
    pieces = [_box(box)]
    if max_width:
        pieces = [piece for box_ in pieces for piece in side(box_, max_width, "width")]
    if max_height:
        pieces = [piece for box_ in pieces for piece in side(box_, max_height, "height")]
    if area:
        pieces = [piece for box_ in pieces for piece in split(box_, area)]
    return pieces


def pixels(pieces) -> int:
    """How many pixels a list of pieces covers: the sum has to be the region's own, or the plan lost some."""
    return sum(w * h for _, _, w, h in pieces)
