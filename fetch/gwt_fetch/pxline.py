"""pxline: how many pixels a line of writing gets, before anyone tries to read it.

A page can be perfectly sharp and still unreadable, because the scan was made for the page and not for the hand:
at twenty pixels to a line the strokes are two or three pixels wide and a reader guesses at them. This measures
the lines the page really has, from the ink itself, and says how many pixels each one gets, so a lane can decide
whether the image was made for reading before it spends a turn on it.

The measure is the page's own: `quality` already groups the rows of ink into bands and reports the distance from
one line to the next, so this command reuses that and adds the one number it does not give, the height of a line of
ink, plus the verdict a reader needs. No assumption is made about how many lines a page should have, so a
half-empty page and a dense one are both measured as they are.

Every number is in the pixels the file was saved in, not in the 900 px copy the measurement is taken on: a
2000-pixel-wide scan gets its lines counted on a copy, and the answers are scaled back, because "pixels per line"
is a question about the page a reader gets, not about the copy. The verdict is a comparison against `--min-x`, the height below which a reader starts guessing; it is a
default, not a law, and a series with a known hand can set its own.

The command reads local files and nothing else.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

COLUMNS = ["file", "lines", "pitch", "band", "verdict"]
MIN_BAND = 2  # a band of one or two rows is a speck or a rule, not a line of writing
MIN_X = 15.0  # below this many pixels to a line, a reader guesses at the strokes


def _cut(rows: list[int]) -> float:
    """The ink level that separates a row of writing from a row of paper, taken from the page itself.

    Otsu's split over the row profile: the page says where its own paper is, so a dense page of running hand and
    a page with three lines and a lot of margin are both cut where their own two populations meet."""
    total = sum(rows)
    if not total:
        return 0.0
    lowest, highest = min(rows), max(rows)
    if highest <= lowest:
        return float(highest)
    bins = [0] * 256
    for value in rows:
        bins[(value - lowest) * 255 // (highest - lowest)] += 1
    count = len(rows)
    sum_all = sum(i * b for i, b in enumerate(bins))
    weight_below = 0
    sum_below = 0.0
    best, best_value = -1.0, float(lowest)
    for i, b in enumerate(bins):
        weight_below += b
        if not weight_below:
            continue
        weight_above = count - weight_below
        if not weight_above:
            break
        sum_below += i * b
        mean_below = sum_below / weight_below
        mean_above = (sum_all - sum_below) / weight_above
        between = weight_below * weight_above * (mean_below - mean_above) ** 2
        if between > best:
            best = between
            best_value = lowest + (i + 0.5) * (highest - lowest) / 255
    return best_value


def bands(im) -> list[tuple[int, int]]:
    """The bands of ink a page has, top to bottom: each one is a line of writing or the rules of one."""
    from .quality import _ink_rows
    rows = _ink_rows(im)
    if not rows:
        return []
    if not max(rows):
        return []
    cut = _cut(rows)
    out, start = [], None
    for y, ink in enumerate(rows):
        if ink >= cut and start is None:
            start = y
        elif ink < cut and start is not None:
            if y - start >= MIN_BAND:
                out.append((start, y - 1))
            start = None
    if start is not None and len(rows) - start >= MIN_BAND:
        out.append((start, len(rows) - 1))
    return out


def measure(im) -> dict:
    """The lines of the page: how many, how tall, and how far apart. Zeroes when there is no ink to measure."""
    from .quality import line_pitch, median
    found = bands(im)
    if not found:
        return {"lines": 0, "pitch": 0.0, "band": 0.0}
    band = median([bottom - top + 1 for top, bottom in found])
    return {"lines": len(found), "pitch": line_pitch(im), "band": float(band)}


def verdict(measured: dict, min_x: float = MIN_X) -> str:
    """One word: `reads` when a line has the pixels a reader needs, `tight` when it does not."""
    if not measured["lines"]:
        return "no lines"
    return "reads" if measured["band"] >= min_x else "tight"


def rows(folder: Path, min_x: float = MIN_X) -> list[dict]:
    from .quality import _load_measured  # the same decode, the same cap and the same scale as every measure
    from .viewmap import _files
    out = []
    for p in _files(folder):
        try:
            im, scale = _load_measured(p)
        except Exception:  # a refusal body or a file that is not an image at all: nothing to measure
            out.append({"file": p.name, "lines": "", "pitch": "", "band": "", "verdict": "unreadable"})
            continue
        measured = measure(im)
        scaled = {"lines": measured["lines"], "pitch": measured["pitch"] * scale, "band": measured["band"] * scale}
        out.append({
            "file": p.name,
            "lines": str(measured["lines"]),
            "pitch": f"{scaled['pitch']:.1f}",
            "band": f"{scaled['band']:.1f}",
            "verdict": verdict(scaled, min_x),
        })
    return out


def run(args, _client) -> int:
    folder = Path(args.folder)
    if not folder.is_dir():
        print(f"gwt-fetch pxline: not a folder: {folder}", file=sys.stderr)
        return 2
    data = rows(folder, args.min_x)
    if args.json:
        print(json.dumps(data, ensure_ascii=False))
    else:
        print("\t".join(COLUMNS))
        for row in data:
            print("\t".join(row[c] for c in COLUMNS))
    tight = sum(1 for row in data if row["verdict"] == "tight")
    unreadable = sum(1 for row in data if row["verdict"] == "unreadable")
    print(f"gwt-fetch pxline: {len(data)} views, {tight} with fewer than {args.min_x:g} pixels to a line "
          f"(a reader would be guessing), {unreadable} unreadable", file=sys.stderr)
    return 0


COMMANDS = ("pxline",)


def register(sub) -> tuple[str, ...]:
    """Add this command's subparser and answer the names it registered.

    A command that registers itself is one file to touch. Two pull requests that add two commands used to meet
    in `cli.py`, in the same hundred lines, and that is where the bundle conflicts came from."""
    s = sub.add_parser("pxline", help="how many pixels a line of writing gets, before anyone reads it")
    s.add_argument("--folder", default=".", help="folder with manifest.tsv and downloaded views")
    s.add_argument("--min-x", type=float, default=MIN_X,
                   help=f"height in pixels below which a line is too small to read with confidence "
                        f"(default {MIN_X:g})")
    s.add_argument("--json", action="store_true", help="one JSON array on stdout")
    return COMMANDS
