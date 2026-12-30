"""ocr-years: the year written in the band of a view, read as a screen of the series it belongs to.

A register is a series of views in an order nobody wrote down, and the only thing on most of them that says where
a view belongs is the year in the band at the top or the bottom of the page. Reading that band is cheap and
reading the act is not, so the band is read first and the views are put in order before anybody opens one.

What comes back is a screen: the year as the OCR read it, with the words it was read on. A view with no year in
its band is not a view of another year, it is a view whose band was not read, and it says so with its own exit
code instead of being dropped into the order. A year read twice in one band is counted twice, because a band that
repeats its year is one of the ways a series says it is a title page.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

FIRST_YEAR, LAST_YEAR = 1500, 2100  # the years a parish or notary series can carry
SHARE = 0.15  # the part of the page height a band takes
CAUTION = "a screen, never a reading: a year read from a band puts views in order, it does not date an act"
COLUMNS = ["year", "count", "read"]


def band_box(size: tuple[int, int], where: str = "top", share: float = SHARE) -> tuple[int, int, int, int]:
    """The band of a page as (x, y, width, height) in pixels: the top or the bottom `share` of its height."""
    width, height = size
    if where not in ("top", "bottom"):
        raise ValueError("the band is the top or the bottom of the page")
    if not 0 < share <= 1:
        raise ValueError("the share of the page a band takes must be above 0 and at most 1")
    taken = max(1, int(round(height * share)))
    return (0, 0 if where == "top" else height - taken, width, taken)


def years(words) -> list[dict]:
    """The years in a band, each with the words it was read on and how many times, in the order read."""
    found = {}
    for word in words:
        text = word.strip(".,;:()[]«»\"'-")
        if len(text) == 4 and text.isdigit() and FIRST_YEAR <= int(text) <= LAST_YEAR:
            found.setdefault(text, {"year": text, "count": 0, "read": word})
            found[text]["count"] += 1
    return list(found.values())


def read_band(image: Path, box: tuple[int, int, int, int], lang: str) -> list[str]:
    """The words of a band of an image, through the same Tesseract call `locate` makes on a box."""
    from .locate import ocr

    return ocr(image, lang, box).split()


def run(args, _client) -> int:
    from .locate import Unreadable

    image = Path(args.image)
    try:
        if not image.is_file():
            raise Unreadable(f"no such file {image}")
        from PIL import Image

        with Image.open(image) as opened:
            box = band_box((opened.width, opened.height), args.where, args.share)
        found = years(read_band(image, box, args.lang))
    except (Unreadable, OSError) as exc:
        print(f"gwt-fetch ocr-years: {exc}", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(f"gwt-fetch ocr-years: {exc}", file=sys.stderr)
        return 2
    report = {"kind": "screen", "reading": False, "view": image.name, "where": args.where,
              "box": list(box), "years": found}
    if args.json:
        print(json.dumps(report, ensure_ascii=False))
    else:
        print("\t".join(COLUMNS))
        for row in found:
            print("\t".join(str(row[column]) for column in COLUMNS))
    print(f"gwt-fetch ocr-years: {image.name}, the {args.where} band of {box[3]} px, "
          f"{len(found)} year(s) read" if found else
          f"gwt-fetch ocr-years: {image.name}: no year in the {args.where} band, which is a band not read and "
          f"not a view of another year", file=sys.stderr)
    print(f"gwt-fetch ocr-years: {CAUTION}", file=sys.stderr)
    return 0 if found else 1
