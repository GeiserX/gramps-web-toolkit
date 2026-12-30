"""folios: a handwritten folio number, read twice and voted.

A folio written by hand in a corner is the one datum a citation cannot get wrong: it places the act in the
book, and a misread digit sends the next reader to another leaf. One pass of an engine over a hand gives a
number with no way to tell whether it is the number. So the same box is read by two page-segmentation modes,
which is two models of one line, and the two readings vote:

- they agree, and the number is read;
- they differ, and the vote is only settled when one of them continues the previous folio, which is the one
  tie-break a page can offer;
- they differ and nothing settles it, and nothing is decided: a folio is not guessed.

A model that read nothing is not a vote in favour of the other one, so that number comes back as a single
reading and says so.

A run of leaves is a third thing: a reading log that says 12, 13, 15 has lost a leaf, and nothing in the three
numbers says so. `folio-run` walks the folios of a log in reading order and reports the leaf that does not follow
the one before it, because a gap in a book is a fact about the book and not about the reader.

A number is not a citation. `folio-cite` writes the one a reader can paste into a note: the leaf, the side, the
corner the number stands in, and whether the side was read on the leaf or counted from the other one, because
`12v` written on a leaf that only numbers its rectos is a deduction and a citation has to say so.
"""
from __future__ import annotations

import csv
import io
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

from .crop import parse_box
from .locate import Unreadable

MODES = (7, 13)  # Tesseract's single line, and its raw line: two models of the same number
WHITELIST = "0123456789rv"  # a folio number and, sometimes, the side letter
NUMBER = re.compile(r"(?<!\d)(\d{1,3})\s*([rv])?(?!\d)", re.IGNORECASE)
TOP = 999
COLUMNS = ("value", "how", "first", "second")
SIDES = ("r", "v")
CORNERS = ("top-left", "top-right", "bottom-left", "bottom-right")
LEAF_TOP = 9999
CITE_COLUMNS = ("cite", "side", "corner", "read_on", "note")
FOLIO = re.compile(r"\s*(\d{1,4})\s*([rvRV])?\s*")


def readings(tsv: str) -> list[str]:
    """The folio numbers one reading offers, in the order the engine gave them.

    Only digits, one to three of them, with a side letter when the engine read one: a four-digit year in the
    same box is not a folio, and a reading that offers nothing is not a reading of zero."""
    out = []
    for row in csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE):
        text = (row.get("text") or "").strip()
        for match in NUMBER.finditer(text):
            value = int(match.group(1))
            if not 1 <= value <= TOP:
                continue
            side = (match.group(2) or "").lower()
            out.append(f"{value}{side}")
    return out


def vote(a, b, previous=None):
    """(value, how, first, second) for two readings of one folio number.

    `how` is `agreed`, `continued`, `undecided`, `single` or `none`; only the first two carry a value, and a
    `continued` one is the reading that follows `previous`."""
    first = a[0] if a else None
    second = b[0] if b else None
    if first and second and first == second:
        return first, "agreed", first, second
    if first and second:
        if previous is not None:
            wanted = f"{previous + 1}"
            if first == wanted and second != wanted:
                return first, "continued", first, second
            if second == wanted and first != wanted:
                return second, "continued", first, second
        return None, "undecided", first, second
    if first or second:
        return (first or second), "single", first, second
    return None, "none", None, None


def citation(leaf: int, side: str = "r", corner=None, read_on=None, book=None):
    """(cite, side, corner, read_on, note) for one leaf of a book.

    The citation is `fol. 12`, `fol. 12v` or the same after the shelfmark; the note says where the number stands
    when a corner was declared, and says that the side was counted rather than read when the number was seen on
    the other side of the leaf. Nothing is added to the citation itself that the leaf does not say."""
    if not 1 <= leaf <= LEAF_TOP:
        raise ValueError(f"a leaf is 1 to {LEAF_TOP}, not {leaf}")
    side = (side or "r").lower()
    if side not in SIDES:
        raise ValueError("a side is r (recto) or v (verso)")
    if corner is not None and corner not in CORNERS:
        raise ValueError(f"a corner is one of {', '.join(CORNERS)}")
    if read_on is not None and read_on.lower() not in SIDES:
        raise ValueError("--read-on is r (recto) or v (verso)")
    cite = f"fol. {leaf}{'' if side == 'r' else side}"
    if book:
        cite = f"{book.strip().rstrip(',')}, {cite}"
    notes = []
    if corner:
        notes.append(f"the number stands at the {corner} corner of the leaf")
    if read_on and read_on.lower() != side:
        notes.append(f"the number was read on the {read_on.lower()} side: the {side} is counted from it")
    return cite, side, corner or "", (read_on or "").lower(), "; ".join(notes)


def run_cite(args) -> int:
    """Print the citation of one leaf, with what the leaf says about the side and where the number stands."""
    try:
        cite, side, corner, read_on, note = citation(args.folio, args.side, args.corner, args.read_on, args.book)
    except ValueError as e:
        print(f"gwt-fetch folio-cite: {e}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps({"cite": cite, "side": side, "corner": corner, "read_on": read_on, "note": note},
                         ensure_ascii=False, indent=1))
    else:
        print("\t".join(CITE_COLUMNS))
        print("\t".join((cite, side, corner, read_on, note)))
    return 0


def order(text: str):
    """(leaf, side, whether the folio named a side) for a folio as a reader writes it: `12`, `12r`, `12v`, `12 v`."""
    found = FOLIO.fullmatch(text or "")
    if not found:
        raise ValueError(f"not a folio: {text!r}")
    leaf = int(found.group(1))
    if leaf < 1 or leaf > LEAF_TOP:
        raise ValueError(f"a leaf is 1 to {LEAF_TOP}, not {leaf}")
    return leaf, (found.group(2) or "r").lower(), bool(found.group(2))


def _page(leaf: int, side: str):
    """The order of a page: a recto comes before the verso of the same leaf."""
    return leaf, 0 if side == "r" else 1


def _between(start, stop):
    """The pages after `start` and before `stop`, in reading order."""
    leaf, side = start
    while _page(leaf, side) < _page(*stop):
        yield leaf, side
        leaf, side = (leaf, "v") if side == "r" else (leaf + 1, "r")


def sequence(rows, allow=()):
    """(view, folio, problem) for each row that does not follow the one before it, in reading order.

    A log that names leaves (`12`, `13`) is read by leaves, and a log that names a side (`12v`, `13r`) by pages,
    because a leaf is two pages and a reader who writes only leaves is not claiming the verso. A repeated leaf,
    a folio going back, a side out of order and a jump are reported, and a jump over a leaf named in `allow` is
    not, because a missing leaf can be known and declared. The first row has nothing to follow."""
    got = [(view, order(folio)) for view, folio in rows]
    by_pages = any(named for _view, (_leaf, _side, named) in got)
    problems, previous = [], None
    for view, (leaf, side, named) in got:
        if previous:
            was = _page(*previous)
            now = _page(leaf, side)
            want = (previous[0], "v") if by_pages and previous[1] == "r" else (previous[0] + 1, "r")
            if not by_pages:
                want = (previous[0] + 1, "r")
            if now == was:
                problems.append((view, f"{leaf}{side if named else ''}",
                                 f"repeated: {previous[0]}{previous[1] if by_pages else ''} comes twice"))
            elif now < was:
                problems.append((view, f"{leaf}{side if named else ''}",
                                 f"backwards: after {previous[0]}{previous[1] if by_pages else ''}"))
            elif now != _page(*want):
                if now < _page(*want):
                    problems.append((view, f"{leaf}{side if named else ''}",
                                     f"out of order: {want[0]}{want[1]} comes first"))
                else:
                    missing = [f"{n}{s if by_pages else ''}" for n, s in _between(want, (leaf, side))
                               if n not in allow]
                    if missing:
                        problems.append((view, f"{leaf}{side if named else ''}",
                                         "jump: " + ", ".join(missing) + " missing"))
        previous = (leaf, side)
    return problems


def run_sequence(args) -> int:
    """Walk the folios of a log and say which one does not follow the one before it."""
    try:
        path = Path(args.file)
        if not path.is_file():
            raise Unreadable(f"no such file {path}")
        rows = []
        for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if not line.strip():
                continue
            cells = [cell.strip() for cell in line.split("\t")]
            folio = cells[-1]
            if not FOLIO.fullmatch(folio):
                raise ValueError(f"line {number}: the last column is not a folio: {folio!r}")
            rows.append((cells[0] if len(cells) > 1 else str(number), folio))
        allow = {int(n) for n in args.allow or ()}
        problems = sequence(rows, allow)
    except (Unreadable, ValueError, OSError) as e:
        print(f"gwt-fetch folio-run: {e}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps({"rows": len(rows), "problems": [{"view": v, "folio": f, "problem": p}
                                                          for v, f, p in problems]},
                         ensure_ascii=False, indent=1))
    else:
        print("\t".join(("view", "folio", "problem")))
        for view, folio, problem in problems:
            print("\t".join((view, folio, problem)))
    if problems:
        print(f"gwt-fetch folio-run: {len(problems)} folio(s) do not follow the one before; a gap in a book is a "
              "fact about the book, and a declared gap is silenced with --allow", file=sys.stderr)
        return 1
    return 0


def ocr_line(image: Path, lang: str, box, psm: int) -> str:
    """Tesseract on one box of a view, with a page-segmentation mode of its own and digits only."""
    exe = shutil.which("tesseract")
    if not exe:
        raise Unreadable("tesseract is not installed (apt install tesseract-ocr tesseract-ocr-fra)")
    try:
        from PIL import Image
    except ImportError:
        raise Unreadable("reading a folio number needs Pillow: pip install 'gramps-web-toolkit[crop]'") from None
    x, y, w, h = box
    with Image.open(image) as im:
        if x + w > im.width or y + h > im.height:
            raise Unreadable(f"box reaches past the {im.width}x{im.height} image")
        buf = io.BytesIO()
        im.crop((x, y, x + w, y + h)).save(buf, "PNG")
    done = subprocess.run([exe, "stdin", "stdout", "-l", lang, "--psm", str(psm),
                           "-c", f"tessedit_char_whitelist={WHITELIST}", "tsv"],
                          input=buf.getvalue(), capture_output=True, timeout=300)
    if done.returncode:
        raise Unreadable(done.stderr.decode(errors="replace").strip() or "tesseract failed")
    return done.stdout.decode("utf-8", errors="replace")


def run(args) -> int:
    try:
        if args.tsv_a or args.tsv_b:
            if not (args.tsv_a and args.tsv_b):
                raise ValueError("two readings are two TSVs: give --tsv-a and --tsv-b, or neither")
            first = readings(Path(args.tsv_a).read_text(encoding="utf-8", errors="replace"))
            second = readings(Path(args.tsv_b).read_text(encoding="utf-8", errors="replace"))
        else:
            image = Path(args.image)
            if not image.is_file():
                raise Unreadable(f"no such file {image}")
            if not args.box:
                raise ValueError("--box x,y,w,h says where the number stands on the view")
            box = parse_box(args.box)
            first = readings(ocr_line(image, args.lang, box, MODES[0]))
            second = readings(ocr_line(image, args.lang, box, MODES[1]))
    except (Unreadable, ValueError, OSError) as e:
        print(f"gwt-fetch folio-number: {e}", file=sys.stderr)
        return 2
    value, how, a, b = vote(first, second, args.previous)
    if args.json:
        print(json.dumps({"value": value, "how": how, "first": a, "second": b,
                          "previous": args.previous}, ensure_ascii=False, indent=1))
    else:
        print("\t".join(COLUMNS))
        print("\t".join((value or "", how, a or "", b or "")))
    if how == "undecided":
        print(f"gwt-fetch folio-number: the two models read {a} and {b}: no tie-break, and a folio number is "
              "not guessed", file=sys.stderr)
        return 1
    if how == "single":
        print(f"gwt-fetch folio-number: only one model read a number ({a or b}): a single reading, not a vote",
              file=sys.stderr)
    if how == "none":
        print("gwt-fetch folio-number: neither model read a folio number in the box; that is not proof the "
              "leaf carries none", file=sys.stderr)
        return 1
    return 0
