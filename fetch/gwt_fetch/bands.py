"""bands: read the strip at the top of a view, where the year, the parish and the folio stand, and tell when two
views carry the same one.

A register writes the three things that place an act in a header strip: the year, the parish and the folio.
Reading the whole view to get them spends the engine on the act, and on a long scan the strip is a small
part of it. This cuts the band and asks Tesseract for that strip alone, then picks the three fields out of
the words it returned, each one with the word it came from.

Tesseract is made for print. On a printed header, or a clear hand, the band is the cheapest way to place a
view; on a running hand it returns little, and a field it does not return stays empty. An empty field is not
a page without a year, and a number read here is a screen, never a certified reading.

A cover or a spine carries the shelfmark of the whole unit, and that is what a citation needs before any act in
it can be cited; `shelfmark` reads it and takes the series, the number and the piece out of the line.

Consecutive views of one register repeat the same printed header, and a sweep that reads it on every view pays
for the same words a hundred times. `band-align` compares the strip of two views, allows for the few pixels a
scanner drifts between them, and says whether it is the same header, so the header is read once.
"""
from __future__ import annotations

import csv
import io
import itertools
import json
import re
import sys
import unicodedata
from pathlib import Path

from .locate import Unreadable, ocr

HEADER = "0,0,1,0.16"  # x,y,w,h as fractions of the view: the top sixth, where a header strip sits
FOOTER = "0,0.84,1,0.16"  # the bottom sixth, where a marginal note or an amendment is written
NOTE_MIN_CONF = 40.0  # Tesseract's own confidence, below which a word of a note is left out and counted
ALIGN_SHIFT = 12  # pixels a scan can drift between two consecutive views
SAME = 0.06  # mean grey difference, over 255, under which two strips are the same header
SPACED = re.compile(
    r"(?i)\b(?P<series>\d{1,2}\s*[A-Z]{1,2}|[A-Z]{1,2}[- ]?d[eé]p[oô]t|[A-Z]{2})"
    r"\s*\.?\s+(?P<number>\d{1,4})(?:\s*/\s*(?P<piece>\d{1,4}))?(?:\s*R\s*(?P<roll>\d{1,3}))?\b")
COMPACT = re.compile(
    r"(?i)\b(?P<series>\d\s*NUM\s*\d)\s*/\s*(?P<number>\d{1,4})(?:\s*/\s*(?P<piece>\d{1,4}))?\b")
YEAR = re.compile(r"(?<!\d)(\d{4})(?!\d)")
NUMBER = re.compile(r"(?<!\d)(\d{1,3})(?!\d)")
SIDE = re.compile(r"^([rv])\b", re.IGNORECASE)
FIRST_YEAR, LAST_YEAR = 1400, 2099  # a register's own years; a phone number or a shelfmark is not one
FOLIO_TOP = 999
FOLIO_MARKS = ("fol", "f", "fo", "folio", "folha")  # folded: fol., fº, Fol and Fº all land here
PARISH_MARKS = ("parroquia", "parroisse", "paroisse", "parroquial", "iglesia", "eglise", "parish",
                "villa", "lugar", "concejo", "concello", "feligresia")
COLUMNS = ("field", "value", "word", "conf", "note")


def fold(text: str) -> str:
    """A word with its accents, its case and its trailing punctuation set aside, for the markers only."""
    bare = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return bare.lower().strip(".,;:()[]«»\"'ºª° ")


def parse_band(text: str) -> tuple[float, float, float, float]:
    """x, y, width and height as fractions of the view, refused unless the band sits inside the image."""
    parts = str(text).split(",")
    if len(parts) != 4:
        raise ValueError(f"a band is four fractions x,y,w,h, not {text!r}")
    try:
        x, y, w, h = (float(p) for p in parts)
    except ValueError:
        raise ValueError(f"a band is four fractions x,y,w,h, not {text!r}") from None
    inside = 0 <= x < 1 and 0 <= y < 1 and 0 < w <= 1 and 0 < h <= 1
    if not inside or x + w > 1 + 1e-9 or y + h > 1 + 1e-9:
        raise ValueError("a band is x,y,w,h as fractions of the view, inside it: 0,0,1,0.16 is the top sixth")
    return x, y, w, h


def box(band, size) -> tuple[int, int, int, int]:
    """The band in pixels: (x, y, width, height), kept inside the image so a rounded edge cannot reach past it."""
    width, height = size
    x, y = int(round(band[0] * width)), int(round(band[1] * height))
    if x >= width or y >= height:
        raise ValueError("the band starts outside the image")
    w = max(1, min(int(round(band[2] * width)), width - x))
    h = max(1, min(int(round(band[3] * height)), height - y))
    return x, y, w, h


def _conf(value) -> float:
    """Tesseract's confidence as a number; a cell it left empty or unreadable counts as none."""
    try:
        return float(value)
    except (TypeError, ValueError):
        return -1.0


def words(tsv: str):
    """(text, left, top, width, height, conf) for every word Tesseract returned, in the order it gave them."""
    for row in csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE):
        text = (row.get("text") or "").strip()
        if not text:
            continue
        yield (text, int(row.get("left") or 0), int(row.get("top") or 0),
               int(row.get("width") or 0), int(row.get("height") or 0), _conf(row.get("conf")))


def is_name_word(text: str) -> bool:
    """A word a place name can be made of: letters, an apostrophe or a hyphen, and no digit."""
    return any(c.isalpha() for c in text) and not any(c.isdigit() for c in text)


def strip(im, band):
    """The band of an image as a grey picture, the shape two views are compared in."""
    grey = im.convert("L")
    x, y, w, h = box(band, grey.size)
    return grey.crop((x, y, x + w, y + h))


def difference(first, second, shift: int = 0) -> float:
    """Mean grey difference of two strips, with the second read `shift` rows lower on the page, over the part
    they share.

    A scanner feeds the same leaf a few pixels higher or lower, so a comparison at no shift calls two copies of
    one header different; the overlap is what is measured, never the edge that falls outside."""
    width = min(first.width, second.width)
    top, bottom = max(0, -shift), min(first.height, second.height - shift)
    if bottom <= top or width < 1:
        raise ValueError("the two strips do not overlap at that shift")
    one, two = first.load(), second.load()
    step_x = max(1, width // 200)
    step_y = max(1, (bottom - top) // 200)
    total = count = 0
    for y in range(top, bottom, step_y):
        for x in range(0, width, step_x):
            total += abs(one[x, y] - two[x, y + shift])
            count += 1
    return total / count


def align(first, second, shift_max: int = ALIGN_SHIFT):
    """(shift, difference) for how far the second strip sits below the first when the two agree best, or None."""
    best = None
    for shift in range(-shift_max, shift_max + 1):
        try:
            got = difference(first, second, shift)
        except ValueError:
            continue
        if best is None or got < best[1]:
            best = (shift, got)
    return best


def shelfmark(text: str):
    """(series, number, piece, roll, raw) for the shelfmark a line of a cover or a spine carries, or None.

    Two shapes cover the archives the toolkit reads: the spaced one (`E-dépôt 209/3`, `GG 12`, `4 E 018/2`,
    `5 Mi 225 R3`) and the compact one (`6NUM8/281/002`). Nothing is guessed from a line that carries neither,
    and a line with two candidates gives the first: a cover is read by a person when it matters."""
    for pattern in (COMPACT, SPACED):
        found = pattern.search(text)
        if found:
            return (found.group("series").strip(), found.group("number"),
                    found.groupdict().get("piece"), found.groupdict().get("roll"), found.group(0))
    return None


def read_shelfmark(tsv: str):
    """(line, series, number, piece, roll, raw) for the first line of a cover that carries a shelfmark, or None."""
    for line, got in lines(tsv):
        found = shelfmark(" ".join(text for text, _conf in got))
        if found:
            return (line,) + found
    return None


def lines(tsv: str):
    """(line, [(text, conf), ...]) for each line Tesseract returned, in the order it gave them.

    A marginal note at the foot of a page is a line or two, so the line is the unit that reads as the note."""
    rows = csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE)
    for key, group in itertools.groupby(rows, key=lambda r: (r.get("block_num"), r.get("par_num"),
                                                             r.get("line_num"))):
        got = [((r.get("text") or "").strip(), _conf(r.get("conf"))) for r in group]
        got = [word for word in got if word[0]]
        if got:
            yield key[2], got


def notes(tsv: str, min_conf: float = NOTE_MIN_CONF):
    """(line, text, words, conf, dropped) for each line of a footer band.

    The words of a line are joined into the note, and the ones the engine was unsure of are left out and
    counted instead of being read as part of it: an amendment is shown, never invented."""
    out = []
    for line, got in lines(tsv):
        kept = [word for word in got if word[1] >= min_conf]
        if not kept:
            out.append((line, "", 0, 0.0, len(got)))
            continue
        out.append((line, " ".join(text for text, _c in kept), len(kept),
                    sum(conf for _t, conf in kept) / len(kept), len(got) - len(kept)))
    return out


def year_of(words):
    """(value, word, conf, different) for the year in the band, or None.

    Only a four-digit number inside the range a register can carry counts, so a house number or a shelfmark
    in the same strip is not taken for one. `different` counts the different years found: two of them are
    reported as such, never hidden behind the one the engine was surest of."""
    found = [(int(m.group(1)), text, conf)
             for text, _left, _top, _w, _h, conf in words
             for m in YEAR.finditer(text) if FIRST_YEAR <= int(m.group(1)) <= LAST_YEAR]
    if not found:
        return None
    best = max(found, key=lambda f: f[2])
    return best[0], best[1], best[2], len({f[0] for f in found})


def parish_of(words):
    """(text, word, conf) for the parish named in the band, or None.

    A name is taken only after the word that says it is one (parroquia, parroisse, paroisse, iglesia, eglise,
    villa, lugar, concejo...), so a line of the act that happens to fall inside the band is not read as a
    parish. Without that word the band carries no parish this tool can name."""
    texts = [w[0] for w in words]
    for i, text in enumerate(texts):
        if fold(text) not in PARISH_MARKS:
            continue
        name = [text]
        for nxt in texts[i + 1:i + 7]:
            if not is_name_word(nxt):
                break
            name.append(nxt)
        return " ".join(name), text, words[i][5]
    return None


def folio_of(words, year=None):
    """((value, word, conf, marked) or None, how many unmarked numbers the band carried).

    A number the band marks as a folio (fol. 12, fº 12v) is taken as one. An unmarked number is taken only
    when it is the only one in the strip: on a header a bare number can be the year of the act below, the
    page of the volume or a shelfmark, and picking one of several would be a guess."""
    marked, plain = [], []
    for i, word in enumerate(words):
        text, conf = word[0], word[5]
        for m in NUMBER.finditer(text):
            value = int(m.group(1))
            if not 1 <= value <= FOLIO_TOP or (year is not None and value == year):
                continue
            side = SIDE.match(text[m.end():].strip(" .")) if text[m.end():].strip(" .") else None
            got = f"{value}{side.group(1).lower() if side else ''}"
            before = fold(words[i - 1][0]) if i else ""
            (marked if before in FOLIO_MARKS else plain).append((got, text, conf, before in FOLIO_MARKS))
    if marked:
        return max(marked, key=lambda f: f[2]), len(plain)
    if len(plain) == 1:
        return plain[0], 0
    return None, len(plain)


def read(tsv: str) -> list[tuple[str, str, str, str, str]]:
    """(field, value, word, conf, note) for the year, the parish and the folio of a band.

    A field the band does not carry comes out with an empty value and the reason in the note; nothing is
    guessed to fill it, and the row is printed either way so a missing field is visible, not absent."""
    got = list(words(tsv))
    rows = []
    year = year_of(got)
    note = f"{year[3]} different years in the band" if year and year[3] > 1 else ""
    rows.append(("year", str(year[0]) if year else "", year[1] if year else "",
                 f"{year[2]:.0f}" if year else "", note))
    parish = parish_of(got)
    rows.append(("parish", parish[0] if parish else "", parish[1] if parish else "",
                 f"{parish[2]:.0f}" if parish else "",
                 "" if parish else "no word naming a parish in the band"))
    folio, unmarked = folio_of(got, year[0] if year else None)
    if folio:
        note = "" if folio[3] else "unmarked number"
    elif unmarked > 1:
        note = f"{unmarked} unmarked numbers: none taken as the folio"
    else:
        note = "no folio number in the band"
    rows.append(("folio", folio[0] if folio else "", folio[1] if folio else "",
                 f"{folio[2]:.0f}" if folio else "", note))
    return rows


def size_of(image: Path) -> tuple[int, int]:
    """The pixel size of a saved view. Pillow opens it, as `crop` needs it."""
    try:
        from PIL import Image
    except ImportError:
        raise Unreadable("reading a band needs Pillow: pip install 'gramps-web-toolkit[crop]'") from None
    with Image.open(image) as im:
        return im.size


def _print_footer(tsv: str, band, args) -> int:
    """Print the note the foot of the view carries: one row per line, with the words it kept and the ones it
    left out, and exit 1 when the strip said nothing a reader could use."""
    min_conf = NOTE_MIN_CONF if args.min_conf is None else args.min_conf
    rows = notes(tsv, min_conf)
    read_rows = [row for row in rows if row[1]]
    if args.json:
        print(json.dumps({"band": list(band), "footer": True, "min_conf": min_conf,
                          "lines": [{"line": r[0], "text": r[1], "words": r[2], "conf": round(r[3], 1),
                                     "dropped": r[4]} for r in rows]}, ensure_ascii=False, indent=1))
    else:
        print("\t".join(("line", "text", "words", "conf", "dropped")))
        for line, text, count, conf, dropped in rows:
            print("\t".join((str(line), text, str(count), f"{conf:.0f}" if count else "", str(dropped))))
    if not read_rows:
        print("gwt-fetch band: nothing read in the footer; that is not proof the view carries no note "
              "(a running hand is mostly unreadable to OCR)", file=sys.stderr)
        return 1
    for row in rows:
        if row[4]:
            print(f"gwt-fetch band: line {row[0]}: {row[4]} word(s) left out below confidence {min_conf:.0f}",
                  file=sys.stderr)
    return 0


def run_align(args) -> int:
    """Say whether two consecutive views carry the same header, and how far one sits from the other."""
    try:
        band = parse_band(args.band or HEADER)
        images = []
        for path in (args.first, args.second):
            image = Path(path)
            if not image.is_file():
                raise Unreadable(f"no such file {image}")
            images.append(image)
        try:
            from PIL import Image
        except ImportError:
            raise Unreadable("comparing two bands needs Pillow: pip install 'gramps-web-toolkit[crop]'") from None
        if args.shift < 0:
            raise ValueError("--shift is pixels of drift to allow: zero or more")
        with Image.open(images[0]) as one, Image.open(images[1]) as two:
            got = align(strip(one, band), strip(two, band), args.shift)
    except (Unreadable, ValueError, OSError) as e:
        print(f"gwt-fetch band-align: {e}", file=sys.stderr)
        return 2
    if got is None:
        print("gwt-fetch band-align: the two strips do not overlap at any shift tried", file=sys.stderr)
        return 2
    shift, diff = got
    threshold = SAME if args.threshold is None else args.threshold
    verdict = "same" if diff <= threshold else "different"
    if args.json:
        print(json.dumps({"verdict": verdict, "shift": shift, "difference": round(diff, 4),
                          "threshold": threshold}, ensure_ascii=False, indent=1))
    else:
        print("\t".join(("verdict", "shift", "difference")))
        print("\t".join((verdict, str(shift), f"{diff:.3f}")))
    if verdict == "different":
        print(f"gwt-fetch band-align: the two headers differ by {diff:.1f} grey levels at the best shift: read "
              "this one", file=sys.stderr)
        return 1
    print(f"gwt-fetch band-align: the same header, {diff:.1f} grey levels apart at shift {shift}: the year, the "
          "parish and the folio are the ones already read", file=sys.stderr)
    return 0


def run_shelfmark(args) -> int:
    """Read a cover or a spine and print the shelfmark it carries, with the line it came from."""
    try:
        tsv = saved_or_read(args, psm=args.psm)
    except (Unreadable, ValueError, OSError) as e:
        print(f"gwt-fetch shelfmark: {e}", file=sys.stderr)
        return 2
    found = read_shelfmark(tsv)
    if args.json:
        print(json.dumps({} if not found else {"line": found[0], "series": found[1], "number": found[2],
                                              "piece": found[3], "roll": found[4], "raw": found[5]},
                         ensure_ascii=False, indent=1))
    else:
        print("\t".join(("line", "series", "number", "piece", "roll", "raw")))
        if found:
            print("\t".join(str(value or "") for value in found))
    if found is None:
        print("gwt-fetch shelfmark: no shelfmark in this cover; that is not proof it carries none (a hand or a "
              "label in the corner is mostly unreadable to OCR)", file=sys.stderr)
        return 1
    return 0


def saved_or_read(args, band=None, psm: int = 11) -> str:
    """The words of a strip: a TSV saved earlier, or Tesseract on the band of the image."""
    if args.tsv:
        return Path(args.tsv).read_text(encoding="utf-8", errors="replace")
    image = Path(args.image)
    if not image.is_file():
        raise Unreadable(f"no such file {image}")
    return (ocr(image, args.lang, box(band, size_of(image)), psm) if band
            else ocr(image, args.lang, psm=psm))


def run(args) -> int:
    try:
        band = parse_band(args.band or (FOOTER if args.footer else HEADER))
        tsv = saved_or_read(args, band)
    except (Unreadable, ValueError, OSError) as e:
        print(f"gwt-fetch band: {e}", file=sys.stderr)
        return 2
    if args.footer:
        return _print_footer(tsv, band, args)
    rows = read(tsv)
    if args.json:
        print(json.dumps({"band": list(band),
                          "fields": {r[0]: {"value": r[1], "word": r[2], "conf": r[3], "note": r[4]}
                                     for r in rows}}, ensure_ascii=False, indent=1))
    else:
        print("\t".join(COLUMNS))
        for row in rows:
            print("\t".join(row))
    if not any(row[1] for row in rows):
        print("gwt-fetch band: nothing read in the band; that is not proof the view carries none "
              "(a running hand is mostly unreadable to OCR)", file=sys.stderr)
        return 1
    for row in rows:
        if row[4]:
            print(f"gwt-fetch band: {row[0]}: {row[4]}", file=sys.stderr)
    return 0
