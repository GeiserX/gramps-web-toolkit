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
import math
import re
import sys
from pathlib import Path

FRAME_DARK = 60  # a scanner frame is near black; paper is not
FOLD_BRIGHT = 0.75  # the gutter is at least this much of the page's paper level
FOLD_WINDOW = (0.35, 0.65)  # the fold is looked for around the middle, never at the edges
FOLD_MARGIN = 20  # grey levels the fold must stand above the window's middle column to count as one
DEWARP_BANDS = 24  # columns are measured in bands this wide, then joined smoothly
DEWARP_LIMIT = 40  # how far a column may have sunk into the fold, in pixels
COLUMNS = ["file", "angle", "frame", "fold", "dewarp", "out"]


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


ROW_STEP = 2  # rows are compared every this many pixels: a page is 3000 rows tall and every shift costs a pass
SHIFT_PENALTY = 2.0  # score a band pays for moving two pixels more than its neighbour: the gutter is a smooth curve


def _profile(grey, x0: int, x1: int) -> list[float]:
    """Ink per row in the columns x0..x1: a line of text is a tall row here, paper a short one."""
    data = grey.load()
    step_x = max(1, (x1 - x0) // 40)
    return [sum(255 - data[x, y] for x in range(x0, x1, step_x)) for y in range(0, grey.size[1], ROW_STEP)]


def _score(reference: list[float], profile: list[float], shift: int) -> float:
    """How badly the band's rows match the reference's when the band is moved by `shift` rows of the profile."""
    if shift >= 0:
        pairs = list(zip(reference, profile[shift:]))
    else:
        pairs = list(zip(reference[-shift:], profile))
    if not pairs:
        return float("inf")
    return sum(abs(a - b) for a, b in pairs) / len(pairs)


def _band_shift(reference: list[float], profile: list[float], limit: int) -> int:
    """How far this band sank, in pixels, choosing the shift that lines its rows of ink up with the reference.

    The lines of a register repeat every few rows, so a shift of a whole period scores as well as the true one;
    that is settled between the bands, by the smoothness of the curve, in `column_shifts`."""
    scores = {shift: _score(reference, profile, shift // ROW_STEP) for shift in range(-limit, limit + 1, ROW_STEP)}
    return min(scores, key=lambda s: (scores[s], abs(s)))


def column_shifts(grey, bands: int = DEWARP_BANDS, limit: int = DEWARP_LIMIT) -> list[int]:
    """How far every column of the page has sunk, in pixels, as one shift per column.

    An open book sinks into the gutter: the text near the fold sits lower than the text at the edges, so a line of
    ink that is straight at the edge bends towards the middle. Each band of columns is compared with the sharpest
    band, and the shifts are chosen together so the curve stays smooth: the rows repeat every few pixels, and one
    band alone cannot tell a real shift from a whole period. A band with no ink, or one where no shift beats
    standing still, stays where it is, so a straight page comes back unchanged."""
    width = grey.size[0]
    if width < bands or grey.size[1] < 8:
        return [0] * width
    edges = [width * b // bands for b in range(bands + 1)]
    profiles = [_profile(grey, edges[b], edges[b + 1]) for b in range(bands)]
    spreads = [max(p) - min(p) if p else 0.0 for p in profiles]
    top = max(spreads)
    if not top:
        return [0] * width
    reference = profiles[spreads.index(top)]  # the sharpest band is the one that sank least
    shifts = list(range(-limit, limit + 1, ROW_STEP))
    costs = [{shift: _score(reference, profile, shift // ROW_STEP) for shift in shifts} for profile in profiles]
    total = {shift: costs[0][shift] for shift in shifts}
    back = []
    for index in range(1, len(costs)):
        step = {}
        previous = {}
        for shift in shifts:
            best, best_from = None, None
            for was in shifts:
                value = total[was] + penalty_for(was, shift)
                if best is None or value < best:
                    best, best_from = value, was
            step[shift] = best + costs[index][shift]
            previous[shift] = best_from
        total, back = step, back + [previous]
    shift = min(shifts, key=lambda s: (total[s], abs(s)))
    path = [shift]
    for previous in reversed(back):
        shift = previous[shift]
        path.append(shift)
    path.reverse()
    return [path[min(bands - 1, x * bands // max(1, width))] for x in range(width)]


def penalty_for(was: int, now: int) -> float:
    """What a band pays for sitting this far from its neighbour: the gutter bends, so a big jump needs evidence."""
    return SHIFT_PENALTY * abs(now - was) / ROW_STEP


def dewarp(im, limit: int = DEWARP_LIMIT, bands: int = DEWARP_BANDS):
    """The page with its fold curvature taken out, and the shift of each column it was taken out with."""
    from PIL import Image
    shifts = column_shifts(im.convert("L"), bands, limit)
    if not any(shifts):  # a straight page is the page itself, not a copy of it: nothing is resampled
        return im, shifts
    padded = Image.new("RGB", (im.width, im.height + 2 * limit), "white")
    padded.paste(im, (0, limit))
    mesh = []
    for x in range(im.width):
        top = limit + shifts[x]
        # el cuadrilatero va en el orden de Pillow: arriba-izquierda, abajo-izquierda, abajo-derecha, arriba-derecha
        mesh.append(((x, 0, x + 1, im.height),
                     (x, top, x, top + im.height, x + 1, top + im.height, x + 1, top)))
    return padded.transform((im.width, im.height), Image.MESH, mesh), shifts


def straighten(im, angle: float):
    """The page turned level: a rotation about the centre, filling with paper, never cropping the page."""
    if not angle:
        return im
    return im.rotate(angle, resample=2, fillcolor=(255, 255, 255), expand=True)


def parse_corners(text: str, size) -> list[tuple[int, int]]:
    """The four corners of the page in the photo, in the order a reader names them: top-left, top-right,
    bottom-right, bottom-left."""
    parts = [part.strip() for part in (text or "").split(",")]
    if len(parts) != 8 or not all(re.fullmatch(r"\d+", part) for part in parts):
        raise SystemExit("gwt-fetch square: --corners wants x,y four times, in the order top-left, top-right, "
                         "bottom-right, bottom-left (e.g. 12,40,860,20,900,1180,20,1200)")
    points = [(int(parts[index]), int(parts[index + 1])) for index in range(0, 8, 2)]
    width, height = size
    outside = [p for p in points if not (0 <= p[0] < width and 0 <= p[1] < height)]
    if outside:
        raise SystemExit(f"gwt-fetch square: the corner {outside[0][0]},{outside[0][1]} is outside the "
                         f"{width}x{height} photo")
    turns = []
    for index in range(4):
        (ax, ay), (bx, by), (cx, cy) = points[index], points[(index + 1) % 4], points[(index + 2) % 4]
        turns.append((bx - ax) * (cy - by) - (by - ay) * (cx - bx))
    if not (all(turn > 0 for turn in turns) or all(turn < 0 for turn in turns)):
        raise SystemExit("gwt-fetch square: the four corners do not go round the page in one direction; "
                         "check the order (top-left, top-right, bottom-right, bottom-left)")
    return points


def quad_size(points) -> tuple[int, int]:
    """The size of the rectangle the page becomes: the longer of its two top and bottom edges, and of its sides."""
    (x0, y0), (x1, y1), (x2, y2), (x3, y3) = points
    # la media de los dos lados opuestos: en una foto en perspectiva ninguno de los dos es el lado de la pagina,
    # pero el error de uno se compensa con el del otro
    width = round((math.hypot(x1 - x0, y1 - y0) + math.hypot(x2 - x3, y2 - y3)) / 2)
    height = round((math.hypot(x3 - x0, y3 - y0) + math.hypot(x2 - x1, y2 - y1)) / 2)
    return width, height


def square(args) -> int:
    """A photo of a page, squared to the rectangle the page is: the four corners go to the four corners."""
    from PIL import Image
    path = Path(args.image)
    try:
        with Image.open(path) as opened:
            im = opened.convert("RGB")
    except OSError as exc:
        raise SystemExit(f"gwt-fetch square: {path}: {exc}") from None
    points = parse_corners(args.corners, im.size)
    width, height = quad_size(points)
    if min(width, height) < 8:
        raise SystemExit(f"gwt-fetch square: the corners are {width}x{height} px apart; that is not a page")
    if args.width:
        height, width = round(height * args.width / width), args.width
    (x0, y0), (x1, y1), (x2, y2), (x3, y3) = points
    # Pillow's QUAD takes the source quad as upper-left, lower-left, lower-right, upper-right
    out = im.transform((width, height), Image.QUAD, data=(x0, y0, x3, y3, x2, y2, x1, y1), resample=Image.BICUBIC)
    target = Path(args.out) if args.out else path.parent / f"{path.stem}_square.png"
    if target.exists():
        raise SystemExit(f"gwt-fetch square: {target} exists; not overwritten")
    target.parent.mkdir(parents=True, exist_ok=True)
    out.save(target, "PNG")
    print(target)
    print(f"{width}x{height}")
    return 0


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
    refused = []
    for p in _files(folder):
        try:
            with Image.open(p) as probe:
                probe.verify()  # se comprueba antes de medir: un fichero que no es una imagen se niega aqui
        except OSError:  # y no tumba el resto de la carpeta
            refused.append(p.name)
            continue
        angle = measure_skew(p) if not args.no_deskew else 0.0
        with Image.open(p) as opened:
            im = opened.convert("RGB")
            box = (0, 0, im.width, im.height) if args.no_frame else frame_box(im)
            page = im.crop(box)
            sunk = 0
            if getattr(args, "dewarp", False):
                page, shifts = dewarp(page)
                sunk = max(abs(s) for s in shifts)
            fold = fold_column(page) if not args.no_split else None
            turned = straighten(page, angle)
            name = f"{p.stem}.png"
            row = {"file": p.name, "angle": f"{angle:.1f}",
                   "frame": "none" if box == (0, 0, im.width, im.height) else ",".join(map(str, box)),
                   "fold": "" if fold is None else str(fold), "dewarp": str(sunk), "out": name}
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
    sunk = sum(1 for row in rows if row["dewarp"] not in ("0", ""))
    where = str(out_dir) if args.apply else "dry run, nothing written"
    print(f"gwt-fetch straighten: {len(rows)} views, {turned} off level, {frames} with a frame, {folds} double "
          f"pages, {sunk} with a curved fold; {where}", file=sys.stderr)
    if refused:
        print(f"gwt-fetch straighten: {len(refused)} unreadable, left out: {', '.join(refused)}", file=sys.stderr)
    return 0
