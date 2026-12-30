"""bands: read the strip at the top of a view, where the year, the parish and the folio stand.

A register writes the three things that place an act in a header strip: the year, the parish and the folio.
Reading the whole view to get them spends the engine on the act, and on a long scan the strip is a small
part of it. This cuts the band and asks Tesseract for that strip alone, then picks the three fields out of
the words it returned, each one with the word it came from.

Tesseract is made for print. On a printed header, or a clear hand, the band is the cheapest way to place a
view; on a running hand it returns little, and a field it does not return stays empty. An empty field is not
a page without a year, and a number read here is a screen, never a certified reading.
"""
from __future__ import annotations

import csv
import io
import json
import re
import sys
import unicodedata
from pathlib import Path

from .locate import Unreadable, ocr

HEADER = "0,0,1,0.16"  # x,y,w,h as fractions of the view: the top sixth, where a header strip sits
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


def words(tsv: str):
    """(text, left, top, width, height, conf) for every word Tesseract returned, in the order it gave them."""
    for row in csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE):
        text = (row.get("text") or "").strip()
        if not text:
            continue
        try:
            conf = float(row.get("conf") or -1)
        except ValueError:
            conf = -1.0
        yield (text, int(row.get("left") or 0), int(row.get("top") or 0),
               int(row.get("width") or 0), int(row.get("height") or 0), conf)


def is_name_word(text: str) -> bool:
    """A word a place name can be made of: letters, an apostrophe or a hyphen, and no digit."""
    return any(c.isalpha() for c in text) and not any(c.isdigit() for c in text)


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


def run(args) -> int:
    try:
        band = parse_band(args.band)
        if args.tsv:
            tsv = Path(args.tsv).read_text(encoding="utf-8", errors="replace")
        else:
            image = Path(args.image)
            if not image.is_file():
                raise Unreadable(f"no such file {image}")
            tsv = ocr(image, args.lang, box(band, size_of(image)))
    except (Unreadable, ValueError, OSError) as e:
        print(f"gwt-fetch band: {e}", file=sys.stderr)
        return 2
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
