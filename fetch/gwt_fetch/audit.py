"""audit: what a folder of downloaded views holds, before a reader spends a night in it.

A sweep of a register leaves a folder of images, and the questions that come before reading are not about any one
of them: is this page the one two files back, is there a view that belongs to another book, how many are too soft
to read. Each answer is cheap when it is taken over the whole folder and expensive when the reader finds it out
one view at a time.

A repeat here is the same bytes and nothing else. Comparing layout was tried and dropped: a page reduced to a grid
of grey values does not separate two leaves of one register from one leaf photographed twice, because the leaves
share their ruling, their margins and their hand, and the drift of a second scan is as large as the difference
between two pages. Two files with the same sha256 are the same page; two files that only look alike are for the
reader to judge.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

from .locate import Unreadable

VIEW = (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp")

NUMBERED = re.compile(r"^(\d{4,})_")
REPORT_COLUMNS = ("what", "count", "detail")
DIFF_COLUMNS = ("what", "view", "detail")
CATALOGUE_COLUMNS = ("shelfmark", "declared", "found", "missing", "outside")
SIGNATURE_SIDE = 128  # the square a view is measured on: its shape, its share of ink and its lines
LOG_COLUMNS = ("view", "state", "detail")
OPENED = ("si", "sí", "s", "yes", "y", "1", "abierta", "abierto", "opened")
CLOSED = ("no", "n", "0", "cerrada", "cerrado", "closed", "saltada", "skipped")
SIZE_SHARE = 0.2  # a view whose sides differ from the book's median by more than this is not of the book
INK_RATIO = 2.5  # the same, for the share of ink: a cover carries far less than a page of acts
LINE_RATIO = 2.0  # and for the number of lines of writing


def sha(path: Path) -> str:
    """The sha256 of a file, read in one pass: two files with the same sha are the same bytes."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def views(folder: Path):
    """The image files of a folder, by name, in order."""
    if not folder.is_dir():
        raise Unreadable(f"no such folder {folder}")
    return [path for path in sorted(folder.iterdir())
            if path.is_file() and path.suffix.lower() in VIEW and path.stat().st_size > 0]


def duplicates(folder: Path):
    """(view, same_as) for each view whose bytes are those of one already in the folder, in name order."""
    found, seen = [], {}
    for path in views(folder):
        digest = sha(path)
        if digest in seen:
            found.append((path.name, seen[digest]))
            continue
        seen[digest] = path.name
    return found



def skips(numbers):
    """(first, last) for each stretch of view numbers a folder skips, between the first and the last it holds."""
    ordered = sorted(numbers)
    return [(one + 1, two - 1) for one, two in zip(ordered, ordered[1:]) if two - one > 1]


def folder_report(folder: Path):
    """(what, count, detail) for a folder of views, before a reader spends a night in it.

    Five questions, one row each: how many views there are, how many files cannot be opened as an image, which
    view numbers the folder skips, how many pages it repeats, and how many views are too soft or too faint to
    read. A refusal saved as a `.jpg` is a refusal and not a view: it is counted as one that cannot be opened."""
    try:
        from PIL import Image
    except ImportError:
        raise Unreadable("reporting a folder needs Pillow: pip install 'gramps-web-toolkit[crop]'") from None
    from . import quality
    got = views(folder)
    numbers, unreadable = [], []
    for path in got:
        number = NUMBERED.match(path.name)
        if number:
            numbers.append(int(number.group(1)))
        try:
            with Image.open(path) as im:
                im.verify()
        except Exception:  # a saved refusal page, an HTML body, a truncated download
            unreadable.append(path.name)
    others = [path.name for path in sorted(folder.iterdir())
              if path.is_file() and path.suffix.lower() not in VIEW and path.stat().st_size > 0]
    holes = skips(numbers)
    repeats = duplicates(folder)
    flagged = [row["file"] for row in quality.rows(folder)
               if row["flag"] and row["file"] not in unreadable]  # a refusal is not a legibility problem
    rows = [("views", len(got), ""),
            ("refusals", len(unreadable) + len(others), ", ".join(unreadable + others)),
            ("holes", len(holes), ", ".join(f"{first}-{last}" for first, last in holes)),
            ("duplicates", len(repeats), ", ".join(f"{view} = {same_as}" for view, same_as in repeats)),
            ("flagged", len(flagged), ", ".join(flagged))]
    return rows


def run_report(args) -> int:
    """Print the five rows of a folder and exit 1 when the folder has anything a reader would trip over."""
    try:
        rows = folder_report(Path(args.dir))
    except (Unreadable, OSError) as e:
        print(f"gwt-fetch folder-report: {e}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps({"report": {what: {"count": count, "detail": detail} for what, count, detail in rows}},
                         ensure_ascii=False, indent=1))
    else:
        print("\t".join(REPORT_COLUMNS))
        for row in rows:
            print("\t".join((row[0], str(row[1]), row[2])))
    wrong = [(what, count) for what, count, _detail in rows if what != "views" and count]
    if wrong:
        print("gwt-fetch folder-report: " + "; ".join(f"{count} {what}" for what, count in wrong)
              + ". Each one is a fact about the folder and not about the book", file=sys.stderr)
        return 1
    return 0


def numbered(folder: Path) -> dict:
    """{number: path} for the views of a folder, by the number their name starts with."""
    found = {}
    for path in views(folder):
        got = NUMBERED.match(path.name)
        if got:
            found[int(got.group(1))] = path
    return found


def compare(first: Path, second: Path):
    """(what, view, detail) for what changed between two sweeps of one register.

    `removed` is a view the first pass had and the second does not, `added` the other way round, and `changed`
    a view both hold with different bytes: a second download that came back different is the one thing a
    comparison of names alone never shows."""
    one, two = numbered(first), numbered(second)
    found = []
    for number in sorted(set(one) - set(two)):
        found.append(("removed", one[number].name, "the second pass does not have it"))
    for number in sorted(set(two) - set(one)):
        found.append(("added", two[number].name, "the first pass did not have it"))
    for number in sorted(set(one) & set(two)):
        if sha(one[number]) != sha(two[number]):
            found.append(("changed", two[number].name, f"the bytes differ from the first pass's {one[number].name}"))
    return found


def run_diff(args) -> int:
    """Compare two sweeps of one register and say what changed between them."""
    try:
        changes = compare(Path(args.first), Path(args.second))
    except (Unreadable, OSError) as e:
        print(f"gwt-fetch folder-diff: {e}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps({"changes": [{"what": w, "view": v, "detail": d} for w, v, d in changes]},
                         ensure_ascii=False, indent=1))
    else:
        print("\t".join(DIFF_COLUMNS))
        for row in changes:
            print("\t".join(row))
    if changes:
        print(f"gwt-fetch folder-diff: {len(changes)} change(s) between the two passes; a view that came back "
              "different is worth opening, a view that only one pass has is worth fetching", file=sys.stderr)
        return 1
    return 0


def catalogue(text) -> list:
    """[(shelfmark, first, last)] for the units a catalogue declares, in the order it gives them.

    The shape is the one a roll needs: the shelfmark of each unit and the views it occupies, as `views: [first,
    last]` with both ends included. A unit with no views, a range that runs backwards and two units that overlap
    are refused: a catalogue that cannot say where a unit starts cannot be compared with a folder."""
    try:
        got = json.loads(text)
    except json.JSONDecodeError as e:
        raise ValueError(f"the catalogue is not JSON: {e}") from None
    units = got.get("units") if isinstance(got, dict) else None
    if not isinstance(units, list) or not units:
        raise ValueError("the catalogue carries no units")
    out = []
    for unit in units:
        shelfmark = str(unit.get("shelfmark") or "").strip()
        views = unit.get("views")
        if not shelfmark or not isinstance(views, list) or len(views) != 2:
            raise ValueError(f"a unit is a shelfmark and a views range of two ends: {unit!r}")
        first, last = int(views[0]), int(views[1])
        if first < 1 or last < first:
            raise ValueError(f"{shelfmark}: the views range runs from a first view to a last one, not {views!r}")
        if out and first <= out[-1][2]:
            raise ValueError(f"{shelfmark}: its views start inside the unit before it")
        out.append((shelfmark, first, last))
    return out


def catalogue_check(units, folder: Path):
    """(shelfmark, declared, found, missing, outside) for each unit the catalogue declares.

    `found` counts the views of the unit that are on disk, `missing` names the ones inside its range that are
    not, and `outside` counts the files whose number falls in no unit at all, which is how a wrong roll or a
    wrong catalogue gets noticed."""
    numbers = set(numbered(folder))
    rows, covered = [], set()
    for shelfmark, first, last in units:
        inside = set(range(first, last + 1))
        covered |= inside
        on_disk = numbers & inside
        missing = sorted(inside - numbers)
        rows.append((shelfmark, len(inside), len(on_disk), missing))
    outside = sorted(numbers - covered)
    return [(shelfmark, declared, found, ", ".join(map(str, missing[:20])) + ("..." if len(missing) > 20 else ""),
             len(outside) if index == len(rows) - 1 else 0)
            for index, (shelfmark, declared, found, missing) in enumerate(rows)]


def run_catalogue(args) -> int:
    """Put what the catalogue says a roll holds beside what the folder really has."""
    try:
        path = Path(args.catalogue)
        if not path.is_file():
            raise Unreadable(f"no such catalogue {path}")
        units = catalogue(path.read_text(encoding="utf-8", errors="replace"))
        rows = catalogue_check(units, Path(args.dir))
    except (Unreadable, ValueError, OSError) as e:
        print(f"gwt-fetch catalogue-check: {e}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps({"units": [{"shelfmark": s, "declared": d, "found": f, "missing": m, "outside": o}
                                    for s, d, f, m, o in rows]}, ensure_ascii=False, indent=1))
    else:
        print("\t".join(CATALOGUE_COLUMNS))
        for row in rows:
            print("\t".join((row[0], str(row[1]), str(row[2]), row[3] or "-", str(row[4]))))
    short = [(s, d - f) for s, d, f, _m, _o in rows if f < d]
    outside = rows[-1][4] if rows else 0
    if short or outside:
        for shelfmark, count in short:
            print(f"gwt-fetch catalogue-check: {shelfmark}: {count} view(s) the catalogue declares are not in the "
                  "folder", file=sys.stderr)
        if outside:
            print(f"gwt-fetch catalogue-check: {outside} file(s) fall in no unit of the catalogue: another roll, "
                  "or a catalogue that is wrong", file=sys.stderr)
        return 1
    return 0


def signature(im):
    """(width, height, ink share, lines) for a view: what the pages of one book have in common."""
    grey = im.convert("L").resize((SIGNATURE_SIDE, SIGNATURE_SIDE))
    width, height = im.size
    data = grey.load()
    side = SIGNATURE_SIDE
    dark = sum(1 for y in range(side) for x in range(side) if data[x, y] < 128)
    ink = dark / (side * side)
    rows = [sum(1 for x in range(side) if data[x, y] < 128) / side for y in range(side)]
    # a line of writing is a run of inked rows: counting runs and not rows keeps a thick hand and a thin one on
    # the same footing, and leaves the share of ink to say how much the page carries
    lines = sum(1 for before, now in zip([0.0] + rows, rows) if before <= 0.05 < now)
    return width, height, ink, lines


def _median(values):
    ordered = sorted(values)
    middle = len(ordered) // 2
    return ordered[middle] if len(ordered) % 2 else (ordered[middle - 1] + ordered[middle]) / 2


def intruders(folder: Path):
    """(view, why) for each view that is not of the book the rest of the folder belongs to.

    A book is consistent: its pages come back at the same size, with a like share of ink and a like number of
    lines of writing. A view whose sides, ink or lines sit far from the folder's median is one to look at before
    reading it: a cover of another register, a leaf of another hand, a page bound in by mistake. Nothing here
    decides that a view is foreign, only that it does not look like the rest."""
    try:
        from PIL import Image
    except ImportError:
        raise Unreadable("looking for intruders needs Pillow: pip install 'gramps-web-toolkit[crop]'") from None
    got = []
    for path in views(folder):
        try:
            with Image.open(path) as im:
                got.append((path, signature(im)))
        except Exception:  # a refusal is the report's business, not a page to compare
            continue
    if len(got) < 3:
        raise ValueError("a book is three views or more: with fewer there is no median to be far from")
    width = _median([signature[0] for _path, signature in got])
    height = _median([signature[1] for _path, signature in got])
    ink = _median([signature[2] for _path, signature in got])
    lines = _median([signature[3] for _path, signature in got])
    found = []
    for path, (w, h, got_ink, got_lines) in got:
        why = []
        if abs(w - width) > width * SIZE_SHARE or abs(h - height) > height * SIZE_SHARE:
            why.append(f"{w}x{h} against a book of {width:.0f}x{height:.0f}")
        if ink and (got_ink > ink * INK_RATIO or got_ink < ink / INK_RATIO):
            why.append(f"{got_ink:.3f} ink against a book of {ink:.3f}")
        if lines and (got_lines > lines * LINE_RATIO or got_lines < lines / LINE_RATIO):
            why.append(f"{got_lines} lines against a book of {lines:.0f}")
        if why:
            found.append((path.name, "; ".join(why)))
    return found


def run_intruders(args) -> int:
    """Name the views that do not look like the rest of the book."""
    try:
        apart = intruders(Path(args.dir))
    except (Unreadable, ValueError, OSError) as e:
        print(f"gwt-fetch intruders: {e}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps({"intruders": [{"view": v, "why": w} for v, w in apart]}, ensure_ascii=False, indent=1))
    else:
        print("\t".join(("view", "why")))
        for row in apart:
            print("\t".join(row))
    if apart:
        print(f"gwt-fetch intruders: {len(apart)} view(s) do not look like the rest of the book; open them before "
              "reading them, and a foreign leaf is a fact to write down, not to read", file=sys.stderr)
        return 1
    return 0


def reading_log(folder: Path, rows):
    """(view, state, detail) for every view of a folder: `opened`, `not opened` or `unrecorded`.

    The log is one row per view, the state in the second column and the reason in the third. A view the log does
    not name is `unrecorded`, which is a hole in the audit and not a view that was read; a view the log marks as
    not opened without a reason is a decision nobody can check afterwards."""
    recorded, seen = {}, False
    for line in rows:
        cells = [cell.strip() for cell in line.split("\t")]
        if not cells or not cells[0] or cells[0].startswith("#"):
            continue
        state = (cells[1] if len(cells) > 1 else "").lower()
        reason = cells[2] if len(cells) > 2 else ""
        if not seen and state not in OPENED and state not in CLOSED:
            seen = True
            continue  # a header line: the column names of the log, not a view of the folder
        seen = True
        if state in OPENED:
            recorded[cells[0]] = ("opened", "")
        elif state in CLOSED:
            recorded[cells[0]] = ("not opened", reason if reason else "no reason given")
        else:
            recorded[cells[0]] = ("unrecorded", f"state {cells[1]!r} is neither opened nor not opened")
    out = []
    for path in views(folder):
        state, detail = recorded.pop(path.name, ("unrecorded", "the log does not name it"))
        out.append((path.name, state, detail))
    for name in sorted(recorded):
        out.append((name, "not in the folder", "the log names a view the folder does not have"))
    return out


def run_reading_log(args) -> int:
    """Say which views of a folder were opened, which were not and why, and which the log never mentions."""
    try:
        folder = Path(args.dir)
        if not folder.is_dir():
            raise Unreadable(f"no such folder {folder}")
        path = Path(args.log)
        if not path.is_file():
            raise Unreadable(f"no such log {path}")
        rows = reading_log(folder, path.read_text(encoding="utf-8", errors="replace").splitlines())
    except (Unreadable, OSError) as e:
        print(f"gwt-fetch reading-log: {e}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps({"views": [{"view": v, "state": s, "detail": d} for v, s, d in rows]},
                         ensure_ascii=False, indent=1))
    else:
        print("\t".join(LOG_COLUMNS))
        for row in rows:
            print("\t".join(row))
    unsettled = [(v, s, d) for v, s, d in rows
                 if s != "opened" and (s != "not opened" or not d or d == "no reason given")]
    if unsettled:
        print(f"gwt-fetch reading-log: {len(unsettled)} view(s) the log does not settle: a view that was not opened "
              "needs its reason, and a view the log never names is a hole in the audit", file=sys.stderr)
        return 1
    return 0


def run(args) -> int:
    try:
        found = duplicates(Path(args.dir))
    except (Unreadable, OSError) as e:
        print(f"gwt-fetch duplicates: {e}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps({"duplicates": [{"view": v, "same_as": s} for v, s in found]},
                         ensure_ascii=False, indent=1))
    else:
        print("\t".join(("view", "same_as")))
        for view, same_as in found:
            print("\t".join((view, same_as)))
    if found:
        print(f"gwt-fetch duplicates: {len(found)} view(s) repeat one already in the folder; reading them again "
              "is reading the same page twice", file=sys.stderr)
        return 1
    return 0
