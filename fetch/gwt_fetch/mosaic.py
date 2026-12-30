"""mosaic: a region of a deep-zoom image from its image.xml and saved tiles; stitch: two screenshots into one.

Both are offline: they read files the reader saved and write one PNG. Nothing is requested from any site.
"""
import hashlib
import json
import math
import re
import sys
import time
from pathlib import Path

MAX_TILES = 400  # a region, never a whole film, unless --tiles-budget says otherwise
TILES_BUDGET = 1200  # what --tiles-budget may raise the cap to
MIN_OVERLAP = 20  # rows two screenshots must share for the offset to be found
MAX_DIFF = 4.0  # mean grey difference above which two screenshots do not overlap
MAX_ZOOM = 2.0  # how far two screenshots of one act may be from the same zoom
RESCALED_DIFF = 10.0  # mean grey difference allowed when one screenshot had to be rescaled: resampling blurs it
FOLD_SEARCH = 40  # columns searched for the fold of two halves, at most


def descriptor(text: str) -> dict:
    """width, height, tile, overlap and format of a deep-zoom image.xml, and its native (deepest) level."""
    def attr(name, pattern=r"\d+"):
        m = re.search(rf'\b{name}\s*=\s*"({pattern})"', text)
        if not m:
            raise SystemExit(f"gwt-fetch mosaic: the descriptor has no {name}: is it the image.xml?")
        return m.group(1)

    d = {"width": int(attr("Width")), "height": int(attr("Height")), "tile": int(attr("TileSize")),
         "overlap": int(attr("Overlap")), "format": attr("Format", "[A-Za-z]+")}
    if not (d["width"] and d["height"] and d["tile"]):
        raise SystemExit("gwt-fetch mosaic: the descriptor has a zero size")
    d["level"] = math.ceil(math.log2(max(d["width"], d["height"])))
    return d


def plan(d: dict, region: str, level=None, budget: int = MAX_TILES):
    """(level, box in that level's pixels, [(column, row)]) for a region given in full-size pixels."""
    m = re.fullmatch(r"\s*(\d+),(\d+),(\d+),(\d+)\s*", region or "")
    if not m:
        raise SystemExit("gwt-fetch mosaic: --region wants x,y,w,h in pixels of the full image")
    x, y, w, h = map(int, m.groups())
    if not (w and h and x + w <= d["width"] and y + h <= d["height"]):
        raise SystemExit(f"gwt-fetch mosaic: the region is not inside the {d['width']}x{d['height']} image")
    level = d["level"] if level is None else level
    if not 0 <= level <= d["level"]:
        raise SystemExit(f"gwt-fetch mosaic: the native level is {d['level']}; there is no level {level}")
    scale = 2 ** (d["level"] - level)
    x0, y0, x1, y1 = x // scale, y // scale, math.ceil((x + w) / scale), math.ceil((y + h) / scale)
    cols = range(x0 // d["tile"], (x1 - 1) // d["tile"] + 1)
    rows = range(y0 // d["tile"], (y1 - 1) // d["tile"] + 1)
    if len(cols) * len(rows) > budget:
        raise SystemExit(f"gwt-fetch mosaic: {len(cols) * len(rows)} tiles; narrow the region or raise "
                         f"--tiles-budget (at most {budget})")
    return level, (x0, y0, x1, y1), [(c, r) for r in rows for c in cols]


def blend_into(canvas, body, dest, ramp_x: int = 0, ramp_y: int = 0) -> None:
    """Paste `body` at `dest`, cross-fading its first `ramp_x` columns and `ramp_y` rows into what is already there.

    A tile carries the overlap the server wrote on it, so the strip it shares with its neighbour holds the same
    paper twice, once from each side of the seam. Cutting there leaves a line where the two copies meet; a ramp
    from the old copy to the new one spreads the join over the strip and the eye does not find it."""
    dx, dy = dest
    width, height = body.size
    if ramp_x <= 0 and ramp_y <= 0:
        canvas.paste(body, dest)
        return
    old = canvas.crop((dx, dy, dx + width, dy + height)).load()
    src = body.load()
    out = canvas.crop((dx, dy, dx + width, dy + height))
    dst = out.load()
    for y in range(height):
        alpha_y = 1.0 if ramp_y <= 0 or y >= ramp_y else (y + 1) / (ramp_y + 1)
        for x in range(width):
            alpha = alpha_y if ramp_x <= 0 or x >= ramp_x else min(alpha_y, (x + 1) / (ramp_x + 1))
            if alpha >= 1.0:
                dst[x, y] = src[x, y]
            else:
                dst[x, y] = tuple(round(alpha * a + (1 - alpha) * b) for a, b in zip(src[x, y], old[x, y]))
    canvas.paste(out, dest)


def detect_overlap(left_tile, right_tile, declared: int, search: int = 4) -> int:
    """The overlap two neighbouring tiles really share, looked for around the declared one.

    Servers round the tile grid differently at the edges, and fixed arithmetic then pastes a strip that does not
    belong there: the seam lands a few pixels off and the page reads doubled. The declared overlap is used unless
    another one, within `search` pixels, matches the shared columns better."""
    from PIL import ImageChops, ImageStat
    a = left_tile.convert("L")
    b = right_tile.convert("L")
    height = min(a.height, b.height)

    def score(overlap: int) -> float:
        if overlap <= 0 or overlap > min(a.width, b.width):
            return float("inf")
        strip_a = a.crop((a.width - overlap, 0, a.width, height))
        strip_b = b.crop((0, 0, overlap, height))
        if ImageStat.Stat(strip_a).stddev[0] < 5:  # blank paper matches anywhere
            return float("inf")
        return ImageStat.Stat(ImageChops.difference(strip_a, strip_b)).mean[0]

    best_overlap, best_score = declared, score(declared)
    for candidate in range(max(1, declared - search), declared + search + 1):
        candidate_score = score(candidate)
        if candidate_score < best_score:
            best_overlap, best_score = candidate, candidate_score
    return best_overlap


def cost_line(pieces: int, byte_count: int, seconds: float) -> str:
    """What a join cost: how many pieces it read, how many bytes and how long it took, in one line at the end.

    A page assembled from pieces costs the archive a request and the reader a wait, and a region that took four
    hundred tiles and two minutes is worth knowing before the next one is asked for."""
    return f"cost: {pieces} piece(s), {byte_count / 1e6:.1f} MB, {seconds:.1f} s"


def _bytes(paths) -> int:
    """The bytes a join read: the size on disk of every piece it opened."""
    total = 0
    for path in paths:
        try:
            total += Path(path).stat().st_size
        except OSError:  # a piece that vanished is the join's failure to report, not this line's
            continue
    return total


def _save(image, path: Path, dry: bool = False):
    if path.exists():
        raise SystemExit(f"gwt-fetch: {path} exists; not overwritten")
    if dry:
        print(f"would write {path}  {image.width}x{image.height} px")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, "PNG")
    print(path)


def wants_meta(args) -> bool:
    """Whether this run leaves the record of its join beside the PNG; `--no-meta` says no."""
    return not getattr(args, "no_meta", False)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def join_meta(out: Path, size: tuple[int, int], meta: dict) -> Path:
    """The record of a join, beside the file it made: what went in, in what order, and the sha of what came out.

    A page assembled from tiles or from two halves is evidence only if it can be produced again from the same
    pieces: this says which pieces, in which order, with which overlap, and the checksum of the result."""
    path = out.with_suffix(".json")
    body = {"output": {"file": out.name, "width": size[0], "height": size[1], "sha256": _sha256(out)}, **meta}
    with open(path, "x", encoding="utf-8") as fh:
        json.dump(body, fh, indent=2, sort_keys=True)
        fh.write("\n")
    print(f"meta {path}")
    return path


def mosaic(args) -> int:
    try:
        d = descriptor(Path(args.descriptor).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        raise SystemExit(f"gwt-fetch mosaic: {args.descriptor}: {exc}") from None
    budget = min(max(MAX_TILES, getattr(args, "tiles_budget", MAX_TILES)), TILES_BUDGET)
    started = time.monotonic()
    level, (x0, y0, x1, y1), tiles = plan(d, args.region, args.level, budget)
    names = {(c, r): f"{c}_{r}.{d['format']}" for c, r in tiles}
    if not args.tiles:
        print(f"native level {d['level']}; level {level}: {len(tiles)} tiles")
        for c, r in tiles:
            print(f"{level}/{names[(c, r)]}")
        return 0
    if not args.out:
        raise SystemExit("gwt-fetch mosaic: --tiles needs --out FILE.png")
    from PIL import Image
    paths = {key: Path(args.tiles) / str(level) / name for key, name in names.items()}
    missing = [f"{level}/{p.name}" for p in paths.values() if not p.is_file()]
    if missing:
        raise SystemExit("gwt-fetch mosaic: missing tiles: " + " ".join(missing))
    canvas = Image.new("RGB", (x1 - x0, y1 - y0), "black")
    ts, ov = d["tile"], d["overlap"]
    overlap = ov
    if getattr(args, "detect_overlap", False):
        for (c, r), path in sorted(paths.items()):
            neighbour = paths.get((c - 1, r)) if c else None
            if neighbour is None or not neighbour.is_file():
                continue
            with Image.open(neighbour) as a, Image.open(path) as b:
                overlap = detect_overlap(a, b, ov)
            if overlap != ov:
                print(f"gwt-fetch mosaic: the tiles share {overlap} px, not the {ov} the descriptor declares",
                      file=sys.stderr)
            break
    for (c, r), path in paths.items():
        with Image.open(path) as im:
            if getattr(args, "blend", False):
                # la tesela entera, colocada donde de verdad empieza: su banda de solape cae sobre la vecina. En la
                # primera columna o fila esa banda queda fuera del lienzo, y se recorta en vez de salirse.
                dx = c * ts - (overlap if c else 0) - x0  # la primera de cada fila o columna trae el borde entero
                dy = r * ts - (overlap if r else 0) - y0
                cut_x, cut_y = max(0, -dx), max(0, -dy)
                body = im.crop((cut_x, cut_y, min(im.width, cut_x + ts), min(im.height, cut_y + ts)))
                blend_into(canvas, body, (max(0, dx), max(0, dy)),
                           overlap if c else 0, overlap if r else 0)
                continue
            left, top = overlap if c else 0, overlap if r else 0
            body = im.crop((left, top, min(im.width, left + ts), min(im.height, top + ts)))
            canvas.paste(body, (c * ts - x0, r * ts - y0))
    out = Path(args.out)
    _save(canvas, out, getattr(args, "dry_run", False))
    if wants_meta(args) and not getattr(args, "dry_run", False):
        join_meta(out, canvas.size, {"tool": "gwt-fetch mosaic", "level": level, "box": [x0, y0, x1, y1], "tile_size": ts,
                        "overlap": overlap,
                        "tiles": [{"col": c, "row": r, "file": f"{level}/{names[(c, r)]}",
                                   "sha256": _sha256(paths[(c, r)])} for c, r in tiles]})
    if not getattr(args, "dry_run", False):
        print(cost_line(len(tiles), _bytes(paths.values()), time.monotonic() - started))
    return 0


def find_offset(first, second, tolerance: float = MAX_DIFF) -> int:
    """The row of `first` where `second` begins: the one place where the shared rows match, or an error saying why not."""

    from PIL import Image, ImageChops, ImageStat
    width = min(first.width, 300)
    a = first.convert("L").resize((width, first.height), Image.BILINEAR)
    b = second.convert("L").resize((width, second.height), Image.BILINEAR)
    if min(a.height, b.height) < MIN_OVERLAP:
        raise SystemExit(f"gwt-fetch stitch: the screenshots are {a.height} and {b.height} rows tall, and a join "
                         f"needs {MIN_OVERLAP} shared rows; give --offset N (the row of the first screenshot where "
                         f"the second begins)")
    scores = []
    blank = 0
    for off in range(max(0, a.height - b.height), a.height - MIN_OVERLAP + 1):
        shared = a.height - off
        top, bottom = a.crop((0, off, width, a.height)), b.crop((0, 0, width, shared))
        if ImageStat.Stat(top).stddev[0] < 5:  # blank paper matches anywhere
            blank += 1
            continue
        scores.append((ImageStat.Stat(ImageChops.difference(top, bottom)).mean[0], off))
    if not scores:
        raise SystemExit(f"gwt-fetch stitch: every band the two screenshots can share is blank paper, which matches "
                         f"anywhere ({blank} rows tried); give --offset N (the row of the first screenshot where the "
                         f"second begins)")
    best, offset = min(scores)
    rivals = [score for score, row in scores if abs(row - offset) > 2]
    # el margen que se aplica: 4.0 para dos capturas a un solo zoom, 10.0 cuando una se ha remuestreado, porque el
    # remuestreo la difumina; el emparejamiento tiene que seguir siendo unico en los dos casos
    if best <= tolerance and (not rivals or min(rivals) > best * 1.5 + 1):
        return offset
    if best > tolerance:
        raise SystemExit(f"gwt-fetch stitch: the best shared band differs by {best:.1f} grey levels, over the "
                         f"{tolerance:.1f} a join allows, so these are not two views of one act; give --offset N (the "
                         f"row of the first screenshot where the second begins)")
    rival = min(rivals)
    row = [r for score, r in scores if score == rival and abs(r - offset) > 2][0]
    raise SystemExit(f"gwt-fetch stitch: two bands match about as well ({best:.1f} at row {offset}, {rival:.1f} "
                     f"at row {row}), so the join is not unique; give --offset N (the row of the first screenshot "
                     f"where the second begins)")


def stitch(args) -> int:
    started = time.monotonic()
    from PIL import Image
    ark = re.sub(r"^.*?ark:/\d+/", "", args.ark.strip())
    ark = re.sub(r"[^A-Za-z0-9.-]+", "-", ark).strip("-.")
    if not ark:
        raise SystemExit("gwt-fetch stitch: --ark is empty")
    try:
        with Image.open(args.first) as one, Image.open(args.second) as two:
            first, second = one.convert("RGB"), two.convert("RGB")
    except OSError as exc:
        raise SystemExit(f"gwt-fetch stitch: {exc}") from None
    rescaled = False
    if first.width != second.width:
        rescaled = True
        ratio = first.width / second.width
        if not 1 / MAX_ZOOM <= ratio <= MAX_ZOOM:
            raise SystemExit(f"gwt-fetch stitch: the screenshots are {first.width} and {second.width} px wide, "
                             f"more than {MAX_ZOOM:g} times apart: these are not two views of one act at one zoom")
        height = max(1, round(second.height * ratio))
        print(f"gwt-fetch stitch: the second screenshot is {second.width} px wide, not {first.width}: "
              f"rescaled to {first.width}x{height}", file=sys.stderr)
        second = second.resize((first.width, height), Image.LANCZOS)
    offset = find_offset(first, second, RESCALED_DIFF if rescaled else MAX_DIFF) if args.offset is None else args.offset
    if not 0 < offset <= first.height:
        raise SystemExit(f"gwt-fetch stitch: --offset is between 1 and {first.height}")
    out = Image.new("RGB", (first.width, max(first.height, offset + second.height)), "white")
    out.paste(first, (0, 0))
    out.paste(second, (0, offset))
    target = Path(args.out or Path(args.first).parent) / f"stitch_{ark}.png"
    _save(out, target, getattr(args, "dry_run", False))
    if wants_meta(args) and not getattr(args, "dry_run", False):
        join_meta(target, out.size, {"tool": "gwt-fetch stitch", "offset": offset,
                           "inputs": [{"file": Path(name).name, "sha256": _sha256(Path(name))}
                                      for name in (args.first, args.second)]})
    print(f"offset {offset}")
    if not getattr(args, "dry_run", False):
        print(cost_line(2, _bytes((args.first, args.second)), time.monotonic() - started))
    return 0


def detect_fold(left, right, search: int = FOLD_SEARCH) -> int:
    """How many columns the two halves of one opening share at the fold, or 0 when they share none.

    Two halves cut for reading butt together at the fold and share nothing. Two halves that kept the gutter
    carry the same strip of paper twice, once from each side; pasted one over the other that strip reads as a
    band of doubled letters, so it is found here and cross-faded instead of stacked."""
    from PIL import ImageChops, ImageStat
    a = left.convert("L")
    b = right.convert("L")
    height = min(a.height, b.height)
    best, best_score = 0, float("inf")
    for overlap in range(1, min(search, a.width, b.width) + 1):
        strip_a = a.crop((a.width - overlap, 0, a.width, height))
        strip_b = b.crop((0, 0, overlap, height))
        if ImageStat.Stat(strip_a).stddev[0] < 5:  # blank paper matches anywhere
            continue
        score = ImageStat.Stat(ImageChops.difference(strip_a, strip_b)).mean[0]
        if score < best_score:
            best, best_score = overlap, score
    return best if best_score <= MAX_DIFF else 0


def spread(args) -> int:
    """The two halves of one opening, joined at the fold: an open book read as the spread it is."""
    from PIL import Image
    left_path, right_path = Path(args.left), Path(args.right)
    try:
        with Image.open(left_path) as one, Image.open(right_path) as two:
            left, right = one.convert("RGB"), two.convert("RGB")
    except OSError as exc:
        raise SystemExit(f"gwt-fetch spread: {exc}") from None
    if left.height != right.height:
        raise SystemExit(f"gwt-fetch spread: the halves are {left.height} and {right.height} px tall; "
                         f"one opening is cut at one height")
    fold = detect_fold(left, right) if args.fold is None else args.fold
    if not 0 <= fold < min(left.width, right.width):
        raise SystemExit(f"gwt-fetch spread: --fold is from 0 to {min(left.width, right.width) - 1} px")
    out = Path(args.out) if args.out else left_path.parent / f"spread_{left_path.stem}_{right_path.stem}.png"
    canvas = Image.new("RGB", (left.width + right.width - fold, left.height), "white")
    canvas.paste(left, (0, 0))
    blend_into(canvas, right, (left.width - fold, 0), ramp_x=fold)
    _save(canvas, out, getattr(args, "dry_run", False))
    print(f"fold {fold} px; {canvas.width}x{canvas.height}")
    return 0


def run(args, client=None) -> int:
    if args.cmd == "spread":
        return spread(args)
    return mosaic(args) if args.cmd == "mosaic" else stitch(args)
