"""ocr-vote: read one page with two engines and let them vote, word by word.

Two OCR engines make different mistakes: one splits a long s into an f, another loses the tail of a line, and
on the same page they rarely fail on the same word. So the words they agree on are worth more than either
engine alone, and the words they disagree on are exactly the ones a reader has to look at.

Each engine is read as a word table in the shape Tesseract writes (a row per word with its box, its confidence
0-100 and its text); another engine's output is converted to that shape first, and the conversion is the
caller's job, so nothing here has to know a second format. The two tables are aligned by position: a word of
the first table pairs with the word of the second whose box covers the same piece of page. A pair whose
readings fold to the same word is `agreed` and takes the reading with the higher confidence; a pair whose
readings differ is `disagreed`, is resolved the same way and is listed with both readings, because the higher
confidence is a better guess and not a proof. A word only one engine saw is listed as `first-only` or
`second-only` and is kept out of the voted text: one engine is not a majority, and a word it alone invented
would enter the text unopposed.

Nothing here is a reading of the page, and the voted text is a screen like any other.
"""
from __future__ import annotations

import csv
import io
import json
import sys
from pathlib import Path

from .names import fold

SAME = 0.5  # share of the smaller box two readings must share to be the same word on the page
CAUTION = ("a vote between two engines, never a reading: agreement makes a word likelier, it does not make it "
           "the ink")
COLUMNS = ["kind", "text", "first", "second", "conf_first", "conf_second", "x", "y"]


def words(tsv: str) -> list[dict]:
    """The word rows of a Tesseract table, in the order the engine read them. The engine's own page, block and
    line rows hold no word and are left out."""
    out = []
    for row in csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE):
        text = (row.get("text") or "").strip()
        if text:  # the engine's own page, block and line rows hold no word at all
            out.append(_word(row, text))
    return out


def _word(row: dict, text: str) -> dict:
    try:
        return {"text": text, "conf": float(row.get("conf") or -1), "left": int(row["left"]),
                "top": int(row["top"]), "width": int(row["width"]), "height": int(row["height"])}
    except (KeyError, TypeError, ValueError):
        raise ValueError("not a Tesseract word table: a row has no box, confidence or text") from None


def shared(first: dict, second: dict) -> float:
    """How much of the smaller of two boxes the other one covers, from 0 to 1. Two engines draw their boxes a
    little differently and split a word differently, so the question is whether they are on the same piece of
    page, not whether the boxes are equal."""
    left, top = max(first["left"], second["left"]), max(first["top"], second["top"])
    right = min(first["left"] + first["width"], second["left"] + second["width"])
    bottom = min(first["top"] + first["height"], second["top"] + second["height"])
    if right <= left or bottom <= top:
        return 0.0
    smaller = min(first["width"] * first["height"], second["width"] * second["height"])
    return (right - left) * (bottom - top) / smaller if smaller else 0.0


def pair(first: dict, second: list[dict], taken: set[int]) -> dict | None:
    """The word of the second table that covers most of a word of the first, when any covers enough of it.

    A word of the second table pairs once: where one engine read two words inside one box of the other, the
    first of them pairs and the second is listed as the first engine's alone, instead of both claiming it."""
    best, share = None, 0.0
    for other in second:
        if id(other) in taken:
            continue
        overlap = shared(first, other)
        if overlap > share:
            best, share = other, overlap
    return best if share >= SAME else None


def vote(first: list[dict], second: list[dict]) -> dict:
    """The two tables word by word: what they agree on, what they do not, and what only one of them read."""
    report = {"kind": "vote", "reading": False, "agreed": 0, "disagreed": 0, "first_only": 0, "second_only": 0,
              "rows": []}
    taken = set()
    for word in sorted(first, key=lambda w: (w["top"], w["left"])):
        other = pair(word, second, taken)
        if other is None:
            report["first_only"] += 1
            report["rows"].append(_row("first-only", word["text"], word, None))
            continue
        taken.add(id(other))
        same = fold(word["text"]) == fold(other["text"])
        kind = "agreed" if same else "disagreed"
        report[kind] += 1
        winner = word if word["conf"] >= other["conf"] else other
        report["rows"].append(_row(kind, winner["text"], word, other))
    for word in sorted(second, key=lambda w: (w["top"], w["left"])):
        if id(word) not in taken:
            report["second_only"] += 1
            report["rows"].append(_row("second-only", word["text"], None, word))
    report["text"] = " ".join(row["text"] for row in report["rows"] if row["kind"] in ("agreed", "disagreed"))
    return report


def _row(kind: str, text: str, first: dict | None, second: dict | None) -> dict:
    where = first or second
    return {"kind": kind, "text": text,
            "first": "" if first is None else first["text"], "second": "" if second is None else second["text"],
            "conf_first": "" if first is None else f"{first['conf']:g}",
            "conf_second": "" if second is None else f"{second['conf']:g}",
            "x": where["left"], "y": where["top"]}


def run(args, _client) -> int:
    try:
        first = words(Path(args.first).read_text(encoding="utf-8", errors="replace"))
        second = words(Path(args.second).read_text(encoding="utf-8", errors="replace"))
    except OSError as exc:
        print(f"gwt-fetch ocr-vote: {exc}", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(f"gwt-fetch ocr-vote: {exc}", file=sys.stderr)
        return 2
    if not first or not second:
        empty = args.first if not first else args.second
        print(f"gwt-fetch ocr-vote: no words in {empty}: there is nothing to vote on", file=sys.stderr)
        return 2
    report = vote(first, second)
    if args.json:
        print(json.dumps(report, ensure_ascii=False))
    else:
        print("\t".join(COLUMNS))
        for row in report["rows"]:
            print("\t".join(str(row[column]) for column in COLUMNS))
        print()
        print(report["text"])
    print(f"gwt-fetch ocr-vote: {report['agreed']} agreed, {report['disagreed']} disagreed, "
          f"{report['first_only']} only in the first, {report['second_only']} only in the second",
          file=sys.stderr)
    print(f"gwt-fetch ocr-vote: {CAUTION}", file=sys.stderr)
    return 0
