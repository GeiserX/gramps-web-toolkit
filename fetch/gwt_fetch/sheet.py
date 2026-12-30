"""sheet: many views on one page, to triage before reading.

Twenty views of a register are twenty files to open and close before a reader knows which ones are worth reading. A
contact sheet puts them on one PNG in the order they were given, each scaled to the same width, and prints the rows it
laid them out in, so a reader can say "the fourth of the second row" and go straight to it. Nothing is measured here
and nothing is read: it is a page to look at, and the one thing it must not do is pretend to be more.
"""
from __future__ import annotations

import math
from pathlib import Path

COLS = 6  # views across, the width that still shows a header band at a glance
WIDTH = 300  # pixels each view is scaled to
GAP = 6  # white between two views, so a cut is not read as part of the page
TOP = 0.0  # share of each view kept from the top: the whole view, unless a register's header is what tells views apart


def grid(paths, cols: int = COLS, width: int = WIDTH, gap: int = GAP, top: float = TOP):
    """(the sheet, the rows of views it holds) for `paths`, in the order given.

    Every view is scaled to the same width, so the sheet reads as a grid of pages rather than of sizes, and each cell
    is as tall as the tallest view in it: a short view leaves white under it instead of pulling the row up."""
    from PIL import Image

    paths = list(paths)
    if not paths:
        raise ValueError("a contact sheet needs at least one view")
    if cols < 1 or width < 1:
        raise ValueError(f"a sheet is at least one view across and one pixel wide, not {cols} by {width}")
    if not 0 <= top <= 1:
        raise ValueError(f"the share of a view to keep is from 0 to 1, not {top}")
    tiles = []
    for path in paths:
        with Image.open(path) as image:
            view = image.convert("RGB")
            if top:
                view = view.crop((0, 0, view.width, max(1, round(view.height * top))))
            height = max(1, round(view.height * width / view.width))
            tiles.append(view.resize((width, height), Image.LANCZOS))
    rows = math.ceil(len(tiles) / cols)
    cell = max(tile.height for tile in tiles)
    sheet = Image.new("RGB", (cols * width + (cols + 1) * gap, rows * cell + (rows + 1) * gap), "white")
    for index, tile in enumerate(tiles):
        column, row = index % cols, index // cols
        sheet.paste(tile, (gap + column * (width + gap), gap + row * (cell + gap)))
    return sheet, rows


def names_rows(paths, cols: int = COLS) -> list[str]:
    """One line per row of the sheet, naming the views in it: which view is where is the whole point of the sheet."""
    names = [Path(path).name for path in paths]
    return [f"row {number}: " + " ".join(names[start:start + cols])
            for number, start in enumerate(range(0, len(names), cols), 1)]


def run(args, client=None) -> int:
    """`gwt-fetch sheet`: a contact sheet of the views in a folder, or of the files named."""
    try:
        from PIL import Image  # noqa: F401  (the import that says whether this can run at all)
    except ImportError:
        print("gwt-fetch sheet needs Pillow: pip install 'gramps-web-toolkit[crop]' (or pip install Pillow)")
        return 2
    given = [Path(name) for name in args.images]
    folder = given[0] if len(given) == 1 and given[0].is_dir() else given[0].parent
    out = Path(args.out) if args.out else folder / "sheet.png"
    if out.exists():  # before any work: a sheet that cannot be written is not worth building
        raise SystemExit(f"gwt-fetch sheet: {out} exists; name another with --out")
    if len(given) == 1 and given[0].is_dir():
        views = sorted(path for path in folder.iterdir()
                       if path.suffix.lower() in (".jpg", ".jpeg", ".png", ".tif", ".tiff")
                       and path.resolve() != out.resolve())
        if not views:
            raise SystemExit(f"gwt-fetch sheet: no images in {folder}")
    else:
        views = given
    missing = [str(path) for path in views if not path.is_file()]
    if missing:
        raise SystemExit("gwt-fetch sheet: no such file: " + " ".join(missing))
    sheet, rows = grid(views, cols=args.cols, width=args.width, gap=args.gap, top=args.top)
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, "PNG")
    for line in names_rows(views, args.cols):
        print(line)
    print(f"{len(views)} view(s), {rows} row(s) of {args.cols}; {sheet.width}x{sheet.height} px")
    print(out)
    return 0


COMMANDS = ("sheet",)


def register(sub) -> tuple[str, ...]:
    """Add this command's subparser and answer the names it registered."""
    s = sub.add_parser("sheet", help="a contact sheet of many views on one PNG, to triage before reading "
                                     "(needs Pillow)")
    s.add_argument("images", nargs="+", metavar="IMG",
                   help="a folder of views, or the views themselves, in the order they go on the sheet")
    s.add_argument("--out", help="the PNG to write (default: sheet.png in the folder of the views)")
    s.add_argument("--cols", type=int, default=COLS, help=f"views across (default {COLS})")
    s.add_argument("--width", type=int, default=WIDTH,
                   help=f"pixels each view is scaled to (default {WIDTH})")
    s.add_argument("--gap", type=int, default=GAP, help=f"white between two views (default {GAP} px)")
    s.add_argument("--top", type=float, default=TOP,
                   help="share of each view kept from the top, e.g. 0.2 for a register's header band (default: all)")
    return COMMANDS
