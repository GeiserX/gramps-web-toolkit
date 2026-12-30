"""ocr-unsure: the words a reader should look at on the ink, named with where they are.

A pass over a page of a register is 400 words, and a reader who goes through them one by one spends the afternoon
on the words the machine read well. The words worth the reader's turn are few: the ones the engine was not sure
of, the ones it read as a letter and a digit at once (an `l` for a `1`, an `o` for a `0`), and the ones no word of
a Spanish act looks like, a run of the same letter or a word with no vowel at all.

Each is listed with its box, so a reader can cut it and look at it (`crop --box`) instead of hunting the page, and
with the reason it is listed: a word can be unsure for more than one reason and the reasons are not ranked. A
word that is not listed is not a word that was read well: it is a word this screen has no reason to doubt.
"""
from __future__ import annotations

import csv
import io
import json
import sys
from pathlib import Path

from .names import fold

MIN_CONF = 70  # a word read below this is one the engine was not sure of
CAUTION = ("a screen, never a reading: a word not listed here is a word with no reason to doubt, not a word read "
           "right")
COLUMNS = ["word", "conf", "reason", "x", "y", "width", "height"]


def words(tsv: str) -> list[dict]:
    """The word rows of a Tesseract table, without the engine's own page, block and line rows."""
    out = []
    for row in csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE):
        text = (row.get("text") or "").strip()
        if text:  # the engine's own page, block and line rows hold no word at all
            try:
                out.append({"text": text, "conf": float(row.get("conf") or -1), "left": int(row["left"]),
                            "top": int(row["top"]), "width": int(row["width"]), "height": int(row["height"])})
            except (KeyError, TypeError, ValueError):
                raise ValueError("not a Tesseract word table: a row has no box, confidence or text") from None
    return out


def reasons(word: dict, min_conf: float = MIN_CONF) -> list[str]:
    """Why a reader should look at this word: the engine was unsure, it read a letter and a digit together, or it
    read something no word of an act looks like."""
    out = []
    if word["conf"] < min_conf:
        out.append("faint")
    letters = [c for c in word["text"] if c.isalpha()]
    if letters and any(c.isdigit() for c in word["text"]):
        out.append("mixed")
    folded = fold(word["text"]).strip(".,;:!?()[]«»\"'-")
    if len(folded) >= 4 and not any(c in "aeiou" for c in folded):
        out.append("odd")
    if any(folded[at:at + 3] == folded[at] * 3 for at in range(len(folded) - 2)):
        out.append("odd")
    return list(dict.fromkeys(out))


def unsure(read: list[dict], min_conf: float = MIN_CONF) -> list[dict]:
    """The words worth a reader's turn, the least sure first, each with its box and its reasons."""
    rows = []
    for word in read:
        why = reasons(word, min_conf)
        if why:
            rows.append({"word": word["text"], "conf": f"{word['conf']:g}", "reason": "+".join(why),
                         "x": word["left"], "y": word["top"], "width": word["width"], "height": word["height"]})
    rows.sort(key=lambda row: (float(row["conf"]), row["word"]))
    return rows


def run(args, _client) -> int:
    try:
        if not 0 <= args.min_conf <= 100:
            raise ValueError("--min-conf must be 0 to 100")
        rows = unsure(words(Path(args.tsv).read_text(encoding="utf-8", errors="replace")), args.min_conf)
    except OSError as exc:
        print(f"gwt-fetch ocr-unsure: {exc}", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(f"gwt-fetch ocr-unsure: {exc}", file=sys.stderr)
        return 2
    report = {"kind": "screen", "reading": False, "unsure": len(rows), "rows": rows}
    if args.json:
        print(json.dumps(report, ensure_ascii=False))
    else:
        print("\t".join(COLUMNS))
        for row in rows:
            print("\t".join(str(row[column]) for column in COLUMNS))
    print(f"gwt-fetch ocr-unsure: {len(rows)} word(s) to look at, under {args.min_conf:g} or read as no word "
          f"of an act looks", file=sys.stderr)
    print(f"gwt-fetch ocr-unsure: {CAUTION}", file=sys.stderr)
    return 0
