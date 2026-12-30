"""ocr-expect: does the OCR fit the act it claims to be?

A screened OCR pass is worth reading only if it looks like the act it was taken from. An entry that should name
one person, carry one year and hold the formula of the act ("hija de", "viudo de") either holds them or it does
not, and an OCR that fits none of them is not a poor reading of that act: it is a reading of something else, or
of a page half in shadow.

The check is done on words, not on the whole text, and it tells three things apart. A name or a formula the pass
holds word for word is `found`. One it holds with the damage OCR does, a letter for another within the tolerance
of its length, is `broken`: the shape is there and the word is not, so the pass cannot be cited for it. One it
does not hold at all is `missing`. A year is only ever `found` when its four digits are there; a year one digit
away is `broken`, never a near enough year.

Nothing here reads the ink, and a page whose OCR fits the act is a screen that deserves the reading, not a
reading: the caution is printed with every result.
"""
from __future__ import annotations

import csv
import io
import json
import sys
from pathlib import Path

from .names import fold

CAUTION = ("a screen, never a reading: an OCR that fits the act deserves the ink read, it does not replace it")
COLUMNS = ["what", "expected", "verdict", "read"]
EXIT_MATCHES, EXIT_DOUBT = 0, 1


def words(tsv: str) -> list[dict]:
    """The word rows of a Tesseract table, in the order the engine read them, without the engine's own page,
    block and line rows, which hold no word."""
    out = []
    for row in csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE):
        text = (row.get("text") or "").strip()
        if text:  # the engine's own page, block and line rows hold no word at all
            try:
                out.append({"text": text, "top": int(row["top"]), "left": int(row["left"])})
            except (KeyError, TypeError, ValueError):
                raise ValueError("not a Tesseract word table: a row has no box or text") from None
    return out


def distance(a: str, b: str, limit: int) -> int:
    """Levenshtein distance of two folded words, given up on past the limit: what matters is whether two words
    are within the damage OCR does, not how far apart they are."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    previous = list(range(len(b) + 1))
    for i, left in enumerate(a, 1):
        current = [i]
        for j, right in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (left != right)))
        if min(current) > limit:
            return limit + 1
        previous = current
    return previous[-1]


def near(wanted: str, found: str) -> str:
    """"exact", "near" or "" for a word read on the page: one edit per six letters is the damage OCR does, so a
    four letter name may lose one letter and a nine letter one two, and no more."""
    a, b = fold(wanted).strip(".,;:!?()[]«»\"'"), fold(found).strip(".,;:·-\"'")
    if not a or not b:
        return ""
    if a == b:
        return "exact"
    allowed = max(1, len(a) // 6)
    return "near" if distance(a, b, allowed) <= allowed else ""


def _window(words: list[dict], size: int):
    """Every stretch of `size` neighbouring words, as (first index, words)."""
    for start in range(len(words) - size + 1):
        yield start, words[start:start + size]


def find_phrase(words: list[dict], wanted: str, what: str = "formula") -> dict:
    """A name or a formula on the page: found word for word, broken when every word is there with OCR damage,
    missing when the phrase is not there at all."""
    parts = wanted.split()
    if not parts:
        raise ValueError("an expected name or formula must hold at least one word")
    for _, stretch in _window(words, len(parts)):
        kinds = [near(part, word["text"]) for part, word in zip(parts, stretch)]
        if all(kinds):
            verdict = "found" if all(kind == "exact" for kind in kinds) else "broken"
            return {"what": what, "expected": wanted, "verdict": verdict,
                    "read": " ".join(word["text"] for word in stretch)}
    return {"what": what, "expected": wanted, "verdict": "missing", "read": ""}


def find_year(words: list[dict], year: int) -> dict:
    """A year on the page: its four digits found, or a four digit word one digit away from it, which is broken
    and never a near enough year."""
    wanted = str(year)
    damaged = ""
    for word in words:
        text = word["text"].strip(".,;:()[]")
        if text == wanted:
            return {"what": "year", "expected": wanted, "verdict": "found", "read": text}
        if not damaged and len(text) == 4 and text.isdigit() and distance(text, wanted, 1) <= 1:
            damaged = text
    if damaged:
        return {"what": "year", "expected": wanted, "verdict": "broken", "read": damaged}
    return {"what": "year", "expected": wanted, "verdict": "missing", "read": ""}


def check(words: list[dict], names=(), years=(), formulas=()) -> dict:
    """Every expectation against the page, and what the page is worth as a whole."""
    rows = []
    for name in names:
        rows.append(find_phrase(words, name, "name"))
    for year in years:
        rows.append(find_year(words, year))
    for formula in formulas:
        rows.append(find_phrase(words, formula))
    verdicts = [row["verdict"] for row in rows]
    if rows and all(verdict == "found" for verdict in verdicts):
        overall = "matches"
    elif not rows or all(verdict == "missing" for verdict in verdicts):
        overall = "nothing"
    else:
        overall = "partial"
    return {"kind": "screen", "reading": False, "verdict": overall, "rows": rows}


def run(args, _client) -> int:
    try:
        if args.tsv and args.text:
            raise ValueError("--tsv and --text are two sources of the same text; give one")
        if not args.tsv and not args.text:
            raise ValueError("give the word table (--tsv) or the text (--text) the pass produced")
        if not (args.name or args.year or args.formula):
            raise ValueError("nothing to look for: give a --name, a --year or a --formula")
        if args.tsv:
            words_ = words(Path(args.tsv).read_text(encoding="utf-8", errors="replace"))
        else:
            words_ = [{"text": word, "top": 0, "left": 0}
                      for word in Path(args.text).read_text(encoding="utf-8", errors="replace").split()]
        report = check(words_, args.name, args.year, args.formula)
    except OSError as exc:
        print(f"gwt-fetch ocr-expect: {exc}", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(f"gwt-fetch ocr-expect: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(report, ensure_ascii=False))
    else:
        print("\t".join(COLUMNS))
        for row in report["rows"]:
            print("\t".join(str(row[column]) for column in COLUMNS))
    print(f"gwt-fetch ocr-expect: {report['verdict']}: " + ", ".join(
        f"{row['what']} {row['expected']} {row['verdict']}" for row in report["rows"]), file=sys.stderr)
    print(f"gwt-fetch ocr-expect: {CAUTION}", file=sys.stderr)
    return EXIT_MATCHES if report["verdict"] == "matches" else EXIT_DOUBT
