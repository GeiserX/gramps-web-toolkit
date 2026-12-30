"""ocr-twice: two passes over the same page, and the words they do not read the same.

Where a series has a view twice, or a page was read once by hand and once by a machine, the two passes over the
same page are the cheapest check an OCR has: a word both passes read is a word to trust a little more, and a word
they read differently is a word to look at on the ink, named with what each pass made of it.

The comparison is on folded words, so an accent or a capital letter is not a difference: two passes of one page
disagree on letters, not on spelling. Everything that is not a run of words both passes share is listed, whether
one word was read for another, one pass read a word the other did not, or one pass read words the other missed.
The share of words the passes agree on is printed with the list, so a page that reads the same twice is told from
a page that does not.

Nothing here is a reading: a disagreement is a place to look, and an agreement is two guesses that happened to
land on the same word.
"""
from __future__ import annotations

import difflib
import json
import sys
from pathlib import Path

from .names import fold

CAUTION = ("a screen, never a reading: two passes that agree are two guesses on the same word, and the ink is "
           "still the ink")
COLUMNS = ["kind", "first", "second"]


def passes(path: Path) -> list[str]:
    """The words of one pass, in the order it read them."""
    return path.read_text(encoding="utf-8", errors="replace").split()


def compare(first: list[str], second: list[str]) -> dict:
    """What the two passes do not read the same, and the share of words they do."""
    left = [fold(word).strip(".,;:!?()[]«»\"'-") for word in first]
    right = [fold(word).strip(".,;:!?()[]«»\"'-") for word in second]
    matcher = difflib.SequenceMatcher(a=left, b=right, autojunk=False)
    rows = []
    for kind, i1, i2, j1, j2 in matcher.get_opcodes():
        if kind == "equal":
            continue
        rows.append({"kind": kind, "first": " ".join(first[i1:i2]), "second": " ".join(second[j1:j2])})
    same = sum(block.size for block in matcher.get_matching_blocks())
    total = len(first) + len(second)
    return {"kind": "screen", "reading": False, "first": len(first), "second": len(second),
            "agree": round(2 * same / total, 3) if total else 0.0, "rows": rows}


def run(args, _client) -> int:
    try:
        first = passes(Path(args.first))
        second = passes(Path(args.second))
    except OSError as exc:
        print(f"gwt-fetch ocr-twice: {exc}", file=sys.stderr)
        return 2
    if not first or not second:
        empty = args.first if not first else args.second
        print(f"gwt-fetch ocr-twice: no words in {empty}: there is nothing to compare", file=sys.stderr)
        return 2
    report = compare(first, second)
    if args.json:
        print(json.dumps(report, ensure_ascii=False))
    else:
        print("\t".join(COLUMNS))
        for row in report["rows"]:
            print("\t".join(str(row[column]) for column in COLUMNS))
    print(f"gwt-fetch ocr-twice: {report['first']} and {report['second']} words, {len(report['rows'])} places "
          f"they differ, {report['agree']:.3f} of the words read the same", file=sys.stderr)
    print(f"gwt-fetch ocr-twice: {CAUTION}", file=sys.stderr)
    return 0 if not report["rows"] else 1
