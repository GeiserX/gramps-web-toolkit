"""page_map: where the parts of a page are, so each reader looks at its own.

A register page is not one thing: a header that names the year and the parish, a body that carries the act, a
margin where a note or an amendment is written, and sometimes a stamp of the archive. A reader that knows
which box is which cuts the header for the year, reads the body for the act and the margin for the note,
instead of guessing a fraction of the sheet for each one.

A padrón, an index or a census is a page ruled into columns: the name, the age, the estado, the house number.
Read as prose they are a blur, and a crop taken by eye lands on the wrong one. This finds the columns as the
vertical corridors where the page carries no ink, and says how wide each one is and how much ink it holds.

Nothing here reads a letter: a box is a place on the page, and which datum sits in it is the reader's to say.
A page with no corridor wide enough comes back as one column, which is the honest answer for a page of prose,
a page whose ruling lines sit inside the corridors keeps them at the edge of a column, and a part the page does
not carry comes back as none rather than as a box over nothing.
"""
from __future__ import annotations

import csv
import io
import json
import re
import sys
from pathlib import Path

from .locate import Unreadable, ocr

INK = 128  # grey level under which a pixel counts as ink
EMPTY = 0.01  # a column with less ink than this share of its pixels is a corridor between columns
GAP = 8  # pixels: a corridor narrower than this is a space between words, not a column boundary
NARROW = 2  # a stretch of ink narrower than this many pixels is a speck or a scan line, not a column
COLUMNS = ("left", "right", "width", "ink")
ORDER_COLUMNS = ("order", "columns", "direction", "aligned", "why")
ALIGNED = 0.6  # share of one column's rows of ink that the next column carries too, for the page to be a table
MERGE_ROWS = 12  # rows of paper closer than this keep two lines in one block; a wider corridor separates parts
MERGE_COLS = 16  # the same, across: a gap between two words does not make two columns
HEADER_SHARE = 0.35  # the header ends in the top third, or the block is the body
MARGIN_SHARE = 0.22  # a margin is narrower than this share of the width
STAMP_DENSE = 0.35  # ink share of a cell that puts it in a stamp
STAMP_SHARE = 0.2  # a stamp is smaller than this share of the page, both ways
CELLS = 16  # the grid a stamp is looked for in
BOXES = ("box", "left", "top", "right", "bottom")
LEADER = re.compile(r"^[.\u00b7\u2026_\-]{3,}$")  # the dots that carry the eye from a name to its number
NUMBERED = re.compile(r"\d{1,4}[.,]?$")
TITLE_LINES = 8  # a title page is a few lines, and an act is many
TITLE_WORDS = 30
ACT_LINES = 10
LEADERS_INDEX = 3  # dotted leaders that make a page a list of entries
NUMBERED_INDEX = 2


def parse_rows(text: str) -> tuple[float, float]:
    """The band of the page to look at, as two fractions of its height (top, bottom), refused unless they sit
    inside the page and the band has a height."""
    parts = str(text).split(",")
    if len(parts) != 2:
        raise ValueError(f"a band is two fractions of the height, top and bottom, not {text!r}")
    try:
        top, bottom = (float(p) for p in parts)
    except ValueError:
        raise ValueError(f"a band is two fractions of the height, top and bottom, not {text!r}") from None
    if not (0 <= top < bottom <= 1):
        raise ValueError("a band is top,bottom as fractions of the height, inside the page: 0.1,0.9 skips the edges")
    return top, bottom


def profile(im, band=None) -> list[float]:
    """Ink ratio of each column of the page: the share of the pixels in the band that are darker than INK."""
    grey = im.convert("L")
    width, height = grey.size
    top, bottom = (0, height) if band is None else (int(band[0] * height), int(band[1] * height))
    top, bottom = max(0, top), min(height, max(top + 1, bottom))
    data = grey.load()
    step = max(1, (bottom - top) // 200)  # a sample of rows: the map does not need every line
    rows = list(range(top, bottom, step))
    return [sum(1 for y in rows if data[x, y] < INK) / len(rows) for x in range(width)]


def columns(im, band=None, gap: int = GAP, empty: float = EMPTY):
    """(left, right, ink) for each column of a tabulated page, left to right.

    Columns are the stretches of ink between corridors, and two stretches separated by a corridor narrower
    than `gap` are one column, because a gap between two words is not a column boundary."""
    width, height = im.size
    ink = profile(im, band)
    found, start = [], None
    for x, value in enumerate(ink):
        if value > empty:
            start = x if start is None else start
            continue
        if start is not None:
            if x - start >= NARROW:
                found.append([start, x])
            start = None
    if start is not None and width - start >= NARROW:
        found.append([start, width])
    merged = []
    for left, right in found:
        if merged and left - merged[-1][1] < gap:
            merged[-1][1] = right
        else:
            merged.append([left, right])
    return [(left, right, round(sum(ink[left:right]) / (right - left), 4)) for left, right in merged]


def _row_ink_within(data, left: int, right: int, height: int, step: int) -> list[float]:
    """Ink ratio of each row, inside one column: the rhythm of the lines of that column alone."""
    xs = range(left, right, step)
    count = len(xs) or 1
    return [sum(1 for x in xs if data[x, y] < INK) / count for y in range(height)]


def _rows_of_ink(profile, empty: float = EMPTY) -> set[int]:
    """The rows that carry ink, as a set: what one column's lines are, so two columns can be compared."""
    return {i for i, value in enumerate(profile) if value > empty}


def reading_order(im, band=None, gap: int = GAP, direction: str = "ltr"):
    """How a tabulated page is read, from the ink alone: row by row across, or column by column down.

    A padrón, a census and an account book are tables: the rows of ink line up across the columns, one record to
    a row, and the page reads row by row. A page of prose set in two columns is not: each column has its own
    rhythm of lines, and the page reads one column down and then the next. The two are told apart by asking, for
    each pair of neighbouring columns, what share of one column's rows of ink the other carries too, and taking
    the lowest share: a single pair that disagrees is enough to say the page is not a table.

    The direction is the reader's to say, not the ink's: a page set right to left reads the same way down each
    column, and nothing in the ink of an empty-handed page says which. `direction` is passed through and named
    in the answer so a citation can carry it."""
    boxes = columns(im, band, gap)
    grey = im.convert("L")
    width, height = grey.size
    top, bottom = (0, height) if band is None else (int(band[0] * height), int(band[1] * height))
    top, bottom = max(0, top), min(height, max(top + 1, bottom))
    if len(boxes) < 2:
        return {"order": "column", "columns": len(boxes), "direction": direction, "aligned": 0.0,
                "why": "one column: the page is read down, and there is no other column to compare it with"}
    data = grey.load()
    narrowest = min(right - left for left, right, _ink in boxes)
    step = max(1, narrowest // 20)
    row_step = max(1, (bottom - top) // 200)
    rhythms = []
    for left, right, _ink in boxes:
        rows = _rows_of_ink(_row_ink_within(data, left, right, height, step))
        rhythms.append({y for y in rows if top <= y < bottom})
    aligned = 1.0
    for first, second in zip(rhythms, rhythms[1:]):
        if not first or not second:
            continue
        share = len(first & second) / min(len(first), len(second))
        aligned = min(aligned, share)
    aligned = round(aligned, 2)
    if aligned >= ALIGNED:
        return {"order": "row", "columns": len(boxes), "direction": direction, "aligned": aligned,
                "why": "the rows of ink line up across the columns: the page reads row by row, across"}
    return {"order": "column", "columns": len(boxes), "direction": direction, "aligned": aligned,
            "why": "each column has its own rhythm of lines: the page reads one column down, then the next"}


def runs(profile, empty: float = EMPTY):
    """(start, end) for each stretch of a profile that carries ink: the blocks a page is made of."""
    found, start = [], None
    for i, value in enumerate(profile):
        if value > empty:
            start = i if start is None else start
        elif start is not None:
            found.append((start, i))
            start = None
    if start is not None:
        found.append((start, len(profile)))
    return found


def merge(blocks, gap: int):
    """The same blocks with the ones closer than `gap` joined: a line of text is not a part of the page."""
    merged = []
    for start, end in blocks:
        if merged and start - merged[-1][1] < gap:
            merged[-1] = (merged[-1][0], end)
        else:
            merged.append((start, end))
    return merged


def _row_ink(data, width, height, step):
    xs = range(0, width, step)
    count = len(xs)
    return [sum(1 for x in xs if data[x, y] < INK) / count for y in range(height)]


def _col_ink(data, width, top, bottom, step):
    ys = range(top, bottom, step)
    count = len(ys)
    return [sum(1 for y in ys if data[x, y] < INK) / count for x in range(width)]


def _stamp(grey, width, height):
    """The box of the densest small block on the page, or None.

    A stamp is a small block of ink much denser than a line of writing, so the page is cut into cells, the
    dense ones are joined into groups, and a group no bigger than STAMP_SHARE of the page, both ways, is the
    stamp. A page of text alone has no such group."""
    data = grey.load()
    cell_w, cell_h = max(1, width // CELLS), max(1, height // CELLS)
    dense = set()
    for gy in range(0, height - cell_h + 1, cell_h):
        for gx in range(0, width - cell_w + 1, cell_w):
            sampled = [(x, y) for y in range(gy, gy + cell_h, max(1, cell_h // 8))
                       for x in range(gx, gx + cell_w, max(1, cell_w // 8))]
            if sum(1 for x, y in sampled if data[x, y] < INK) / len(sampled) > STAMP_DENSE:
                dense.add((gx // cell_w, gy // cell_h))
    best = None
    while dense:
        seed = dense.pop()
        group, stack = {seed}, [seed]
        while stack:
            cx, cy = stack.pop()
            for near in ((cx - 1, cy), (cx + 1, cy), (cx, cy - 1), (cx, cy + 1)):
                if near in dense:
                    dense.discard(near)
                    group.add(near)
                    stack.append(near)
        left = min(c[0] for c in group) * cell_w
        top = min(c[1] for c in group) * cell_h
        right = min(width, (max(c[0] for c in group) + 1) * cell_w)
        bottom = min(height, (max(c[1] for c in group) + 1) * cell_h)
        if right - left > width * STAMP_SHARE or bottom - top > height * STAMP_SHARE:
            continue
        if best is None or len(group) > best[0]:
            best = (len(group), (left, top, right, bottom))
    return best[1] if best else None


def page_map(im):
    """(header, body, margin, stamp) as (left, top, right, bottom) boxes in pixels, or None for a part the page
    does not carry.

    The header is the top block of ink when it ends in the top third and a corridor of paper separates it from
    what follows; the body is the largest block below it; the margin is a narrow strip of ink beside the body
    with a corridor of paper between them; the stamp is a small dense block."""
    grey = im.convert("L")
    width, height = grey.size
    data = grey.load()
    blocks = merge(runs(_row_ink(data, width, height, max(1, width // 200))), MERGE_ROWS)
    header = body = None
    if blocks:
        first = blocks[0]
        if first[1] <= height * HEADER_SHARE and len(blocks) > 1:
            header = first
        rest = blocks[1:] if header else blocks
        if rest:
            body = max(rest, key=lambda block: block[1] - block[0])
    boxes = {"header": None, "body": None, "margin": None, "stamp": None}
    if header:
        boxes["header"] = (0, header[0], width, header[1])
    if body:
        columns = merge(runs(_col_ink(data, width, body[0], body[1], max(1, (body[1] - body[0]) // 200))),
                        MERGE_COLS)
        left, right = 0, width
        if len(columns) >= 2:
            head, tail = columns[0], columns[-1]
            if head[1] <= width * MARGIN_SHARE:
                boxes["margin"] = (head[0], body[0], head[1], body[1])
                columns = columns[1:]
            elif width - tail[0] <= width * MARGIN_SHARE:
                boxes["margin"] = (tail[0], body[0], tail[1], body[1])
                columns = columns[:-1]
            left, right = columns[0][0], columns[-1][1]
        boxes["body"] = (left, body[0], right, body[1])
    boxes["stamp"] = _stamp(grey, width, height)
    return boxes["header"], boxes["body"], boxes["margin"], boxes["stamp"]


def lines(tsv: str):
    """(line, [(text, conf), ...]) for each line of a reading, in the order it was given."""
    rows = csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE)
    key = lambda r: (r.get("block_num"), r.get("par_num"), r.get("line_num"))  # noqa: E731
    grouped = {}
    for row in rows:
        text = (row.get("text") or "").strip()
        if text:
            grouped.setdefault(key(row), []).append(text)
    return [(n, got) for n, got in enumerate(grouped.values(), 1)]


def page_kind(tsv: str):
    """(verdict, why) for a page: `index`, `title`, `act` or `undecided`.

    Ink density does not tell an index from a table: two density detectors were tried on a register whose tables
    are dotted lists, and they gave the same numbers for known tables and for known acts. So this reads the
    words instead. Dotted leaders with numbers at the end of the rows are an index; a few lines are a title page
    or a cover; many lines of running text are an act. Anything else is `undecided`, which is an answer, and a
    page that is not decided goes to a contact sheet and a reader's eye."""
    got = lines(tsv)
    words = [text for _n, line in got for text in line]
    leaders = sum(1 for text in words if LEADER.match(text))
    numbered = sum(1 for _n, line in got if line and NUMBERED.search(line[-1]))
    if leaders >= LEADERS_INDEX and numbered >= NUMBERED_INDEX:
        return "index", f"{leaders} dotted leaders and {numbered} numbered rows"
    if leaders >= LEADERS_INDEX:
        return "undecided", (f"{leaders} dotted leaders but {numbered} numbered rows: a list, not necessarily an "
                             "index of the book")
    if got and len(got) <= TITLE_LINES and len(words) <= TITLE_WORDS:
        return "title", f"{len(got)} lines and {len(words)} words"
    if len(got) >= ACT_LINES:
        return "act", f"{len(got)} lines of running text"
    return "undecided", f"{len(got)} lines and {len(words)} words: too little to say"


def run_kind(args) -> int:
    """Say which kind of page this is, and why, and exit 1 when the reading does not decide it."""
    try:
        if args.tsv:
            tsv = Path(args.tsv).read_text(encoding="utf-8", errors="replace")
        else:
            image = Path(args.image)
            if not image.is_file():
                raise Unreadable(f"no such file {image}")
            tsv = ocr(image, args.lang)
    except (Unreadable, OSError) as e:
        print(f"gwt-fetch page-kind: {e}", file=sys.stderr)
        return 2
    verdict, why = page_kind(tsv)
    if args.json:
        print(json.dumps({"verdict": verdict, "why": why}, ensure_ascii=False, indent=1))
    else:
        print("\t".join(("verdict", "why")))
        print("\t".join((verdict, why)))
    if verdict == "undecided":
        print(f"gwt-fetch page-kind: {why}; a page the reading does not decide goes to a contact sheet and an "
              "eye, not to a guess", file=sys.stderr)
        return 1
    return 0


def run_map(args) -> int:
    """Print the four boxes of a page, one row each, and exit 1 when the page carries no body at all."""
    try:
        image = Path(args.image)
        if not image.is_file():
            raise Unreadable(f"no such file {image}")
        try:
            from PIL import Image
        except ImportError:
            raise Unreadable("mapping a page needs Pillow: pip install 'gramps-web-toolkit[crop]'") from None
        with Image.open(image) as im:
            boxes = page_map(im)
            size = im.size
    except (Unreadable, OSError) as e:
        print(f"gwt-fetch page-map: {e}", file=sys.stderr)
        return 2
    parts = dict(zip(("header", "body", "margin", "stamp"), boxes))
    if args.json:
        print(json.dumps({"size": list(size), "boxes": {
            name: ({"left": box[0], "top": box[1], "right": box[2], "bottom": box[3]} if box else None)
            for name, box in parts.items()}}, ensure_ascii=False, indent=1))
    else:
        print("\t".join(BOXES))
        for name, box in parts.items():
            print("\t".join([name] + ([str(value) for value in box] if box else ["", "", "", ""])))
    if not parts["body"]:
        print("gwt-fetch page-map: no body: the page carries no block of ink a reader could read", file=sys.stderr)
        return 1
    return 0


def run(args) -> int:
    try:
        band = parse_rows(args.band) if args.band else None
        image = Path(args.image)
        if not image.is_file():
            raise Unreadable(f"no such file {image}")
        try:
            from PIL import Image
        except ImportError:
            raise Unreadable("reading columns needs Pillow: pip install 'gramps-web-toolkit[crop]'") from None
        if args.gap < 1:
            raise ValueError("--gap is pixels between columns: one or more")
        with Image.open(image) as im:
            found = columns(im, band, args.gap)
            size = im.size
            order = reading_order(im, band, args.gap, getattr(args, "direction", "ltr")) \
                if getattr(args, "order", False) else None
    except (Unreadable, ValueError, OSError) as e:
        print(f"gwt-fetch columns: {e}", file=sys.stderr)
        return 2
    if args.json:
        answer = {"size": list(size), "band": list(band) if band else None,
                  "columns": [{"left": left, "right": right, "width": right - left, "ink": ink}
                              for left, right, ink in found]}
        if order is not None:
            answer["reading_order"] = order
        print(json.dumps(answer, ensure_ascii=False, indent=1))
    else:
        print("\t".join(COLUMNS))
        for left, right, ink in found:
            print("\t".join((str(left), str(right), str(right - left), f"{ink:.3f}")))
        if order is not None:
            print()
            print("\t".join(ORDER_COLUMNS))
            print("\t".join((order["order"], str(order["columns"]), order["direction"],
                             f"{order['aligned']:.2f}", order["why"])))
    if len(found) < 2:
        print("gwt-fetch columns: one column: this page has no corridor wide enough to be a table "
              f"(gap {args.gap} px); a page of prose is not a padrón", file=sys.stderr)
        return 1
    return 0


COMMANDS = ("columns", "page-map", "page-kind")


def register(sub) -> tuple[str, ...]:
    """Add this module's subparsers and answer the names it registered."""
    s = sub.add_parser("columns", help="the columns of a tabulated page, as boxes on the page (needs Pillow)",
                       description="Find the columns of a padrón, an index or a census as the stretches of ink "
                                   "between the vertical corridors where the page carries none, and print each "
                                   "one's box and its ink. Reads no letter: which datum sits in a column is the "
                                   "reader's to say. Exit 0 two or more columns, 1 one column, 2 error.")
    s.add_argument("image", metavar="IMG")
    s.add_argument("--band", help="top,bottom as fractions of the height to look at (default the whole page)")
    s.add_argument("--gap", type=int, default=GAP, help=f"pixels a corridor needs to separate two columns (default {GAP})")
    s.add_argument("--order", action="store_true",
                   help="say how the page is read: row by row across, or one column down and then the next")
    s.add_argument("--direction", choices=("ltr", "rtl"), default="ltr",
                   help="the way the columns follow each other, which the reader says and the ink does not (default ltr)")
    s.add_argument("--json", action="store_true")
    s = sub.add_parser("page-map", help="the header, body, margin and stamp of a page, as boxes (needs Pillow)",
                       description="Say where the parts of a page are, so the header is cut for the year, the "
                                   "body for the act and the margin for the note, instead of guessing a fraction "
                                   "of the sheet for each one. A part the page does not carry comes back as none, "
                                   "and no letter is read. Exit 0 a body found, 1 no body, 2 error.")
    s.add_argument("image", metavar="IMG")
    s.add_argument("--json", action="store_true")
    s = sub.add_parser("page-kind", help="whether a page is an index, a title page or an act (needs tesseract)",
                       description="Say which kind of page this is, so an index or a title page is skipped instead "
                                   "of read: an index is dotted leaders with numbers at the end of the rows, a title "
                                   "page is a few lines, an act is many lines of running text. Anything else is "
                                   "undecided, which is an answer. Exit 0 decided, 1 undecided, 2 error.")
    s.add_argument("image", metavar="IMG")
    s.add_argument("--tsv", metavar="FILE", help="read a saved Tesseract TSV instead of running it")
    s.add_argument("--lang", default="fra", help="Tesseract language (default fra)")
    s.add_argument("--json", action="store_true")
    return COMMANDS
