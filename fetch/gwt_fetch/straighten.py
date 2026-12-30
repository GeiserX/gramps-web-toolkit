"""straighten: turn a saved page level, cut a scanner's black frame, and split a double page at its fold.

Three things make a readable page read badly, and all three are geometry, not ink:

- a page a degree or two off level, which the eye corrects and a reader's crop does not;
- the black frame a flatbed leaves around the page, which makes every contrast measure wrong;
- two pages in one image, with the fold somewhere near the middle and the text running into it.

`quality` already measures the skew of a folder. This command uses that number to write a straightened copy, cuts
the frame, and finds the fold by looking for the column where the paper is brightest and the ink thinnest: the
gutter, not the middle. Nothing is overwritten: the copies go to a subfolder and each keeps the name of its
original.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

FRAME_DARK = 60  # a scanner frame is near black; paper is not
FOLD_BRIGHT = 0.75  # the gutter is at least this much of the page's paper level
FOLD_WINDOW = (0.35, 0.65)  # the fold is looked for around the middle, never at the edges
FOLD_MARGIN = 20  # grey levels the fold must stand above the window's middle column to count as one
COLUMNS = ["file", "angle", "frame", "fold", "out"]


def frame_box(im) -> tuple[int, int, int, int]:
    """The page inside a scanner's black frame: (left, top, right, bottom) in pixels, or the whole image."""
    grey = im.convert("L")
    width, height = grey.size
    data = grey.load()

    step_x, step_y = max(1, width // 64), max(1, height // 64)

    def row_dark(y: int) -> bool:
        """A frame row is dark all the way across; a line of text is not, because paper shows between letters."""
        samples = [data[x, y] for x in range(0, width, step_x)]
        return sum(1 for v in samples if v < FRAME_DARK) >= len(samples) * 0.95

    def col_dark(x: int) -> bool:
        samples = [data[x, y] for y in range(0, height, step_y)]
        return sum(1 for v in samples if v < FRAME_DARK) >= len(samples) * 0.95

    top = 0
    while top < height - 1 and row_dark(top):
        top += 1
    bottom = height
    while bottom > top + 1 and row_dark(bottom - 1):
        bottom -= 1
    left = 0
    while left < width - 1 and col_dark(left):
        left += 1
    right = width
    while right > left + 1 and col_dark(right - 1):
        right -= 1
    return (left, top, right, bottom)


def fold_column(im) -> int | None:
    """The x of the fold of a double page: the brightest, emptiest column near the middle, or None.

    A single page has no such column: paper is not brighter at its middle than anywhere else, so the run says
    "no fold" instead of cutting a page in two."""
    grey = im.convert("L")
    width, height = grey.size
    data = grey.load()
    paper = max(sum(data[x, y] for y in range(0, height, max(1, height // 40)))
                for x in range(0, width, max(1, width // 40))) / max(1, len(range(0, height, max(1, height // 40))))
    if not paper:
        return None
    start, end = int(width * FOLD_WINDOW[0]), int(width * FOLD_WINDOW[1])
    step_y = max(1, height // 60)
    levels = {}
    for x in range(start, end):
        column = [data[x, y] for y in range(0, height, step_y)]
        levels[x] = sum(column) / len(column)
    if not levels:
        return None
    ordered = sorted(levels.values())
    middle = ordered[len(ordered) // 2]
    best_x = max(levels, key=lambda x: levels[x])
    # una sola pagina no tiene pliegue: todas sus columnas son igual de claras, asi que no hay nada que destaque
    if levels[best_x] < paper * FOLD_BRIGHT or levels[best_x] - middle < FOLD_MARGIN:
        return None
    return best_x


def straighten(im, angle: float):
    """The page turned level: a rotation about the centre, filling with paper, never cropping the page."""
    if not angle:
        return im
    return im.rotate(angle, resample=2, fillcolor=(255, 255, 255), expand=True)


def run(args, _client) -> int:
    from PIL import Image
    folder = Path(args.folder)
    if not folder.is_dir():
        print(f"gwt-fetch straighten: not a folder: {folder}", file=sys.stderr)
        return 2
    from .viewmap import _files
    from .quality import skew as measure_skew
    out_dir = Path(args.out) if args.out else folder / "straight"
    if out_dir.resolve() == folder.resolve():
        print(f"gwt-fetch straighten: --out is the folder itself: the copies would land on the originals, and a "
              f"straightened page cannot replace the view it came from", file=sys.stderr)
        return 1
    rows = []
    for p in _files(folder):
        angle = measure_skew(p) if not args.no_deskew else 0.0
        with Image.open(p) as opened:
            im = opened.convert("RGB")
            box = (0, 0, im.width, im.height) if args.no_frame else frame_box(im)
            page = im.crop(box)
            fold = fold_column(page) if not args.no_split else None
            turned = straighten(page, angle)
            name = f"{p.stem}.png"
            row = {"file": p.name, "angle": f"{angle:.1f}",
                   "frame": "none" if box == (0, 0, im.width, im.height) else ",".join(map(str, box)),
                   "fold": "" if fold is None else str(fold), "out": name}
            rows.append(row)
            if args.apply:
                wanted = [out_dir / name]
                if fold is not None:
                    wanted += [out_dir / f"{p.stem}_left.png", out_dir / f"{p.stem}_right.png"]
                taken = [t for t in wanted if t.exists()]  # nunca se escribe encima de un fichero que ya esta
                if taken:
                    print(f"gwt-fetch straighten: {taken[0]} exists; nothing was written over it", file=sys.stderr)
                    return 1
                out_dir.mkdir(parents=True, exist_ok=True)
                turned.save(out_dir / name)
                if fold is not None:
                    turned.crop((0, 0, fold, turned.height)).save(out_dir / f"{p.stem}_left.png")
                    turned.crop((fold, 0, turned.width, turned.height)).save(out_dir / f"{p.stem}_right.png")
    if args.json:
        print(json.dumps(rows, ensure_ascii=False))
    else:
        print("\t".join(COLUMNS))
        for row in rows:
            print("\t".join(row[c] for c in COLUMNS))
    turned = sum(1 for row in rows if row["angle"] not in ("0.0", "-0.0"))
    frames = sum(1 for row in rows if row["frame"] != "none")
    folds = sum(1 for row in rows if row["fold"])
    where = str(out_dir) if args.apply else "dry run, nothing written"
    print(f"gwt-fetch straighten: {len(rows)} views, {turned} off level, {frames} with a frame, {folds} double "
          f"pages; {where}", file=sys.stderr)
    return 0
