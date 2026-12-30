"""ocr-formulas: the notarial formulas a pass holds, and what follows each one.

An act says what it is in formulas. "hijo de" and "hija de" name a father, "viudo de" and "viuda de" say the
marital state, "hijo legitimo" and "hijo natural" say the legitimacy, "natural de" and "vecino de" say where a
person is from, and "fueron testigos" and "fue su padrino" name the people around the act. A name means nothing
until the formula around it is known: the same surname is a father after "hijo de" and a godfather after "fue su
padrino", and a reader who starts at the names reads the act backwards.

So the pass is read for its formulas first, over a text with its accents, case and punctuation folded, and each
formula comes back with the words that follow it: `hija de Pedro Corbela` says which father, and the words after
are what a reader has to look at on the ink. A formula held with the damage OCR does, one edit per six letters in
one of its words, is reported `broken` and never `found`, because a formula is the one part of an act whose shape
is known in advance and a shape that does not fit is a page to read again.

Nothing here is a reading, and a formula found is not a fact found.
"""
from __future__ import annotations

import csv
import io
import json
import sys
from pathlib import Path

from .names import fold

# the formulas an act of a Spanish parish or notary writes, by what each one says
FORMULAS = (
    ("filiation", ("hijo de", "hija de", "hijo del", "hija del")),
    ("marital", ("viudo de", "viuda de", "casado con", "casada con")),
    ("legitimacy", ("hijo legitimo", "hija legitima", "hijo natural", "hija natural")),
    ("origin", ("natural de", "vecino de", "vecina de")),
    ("witness", ("fueron testigos", "siendo testigos", "testigos fueron")),
    ("godparent", ("fue su padrino", "fue su madrina", "sus padrinos")),
    ("consent", ("con licencia de", "con permiso de")),
)
AFTER = 4  # words kept after a formula: enough to say which father, which witness
CAUTION = ("a screen, never a reading: a formula says what the names around it mean, not who they are")
COLUMNS = ["kind", "formula", "read", "after", "verdict", "count"]


def words(tsv: str) -> list[str]:
    """The words of a Tesseract table in the order the engine read them, without the engine's own page, block
    and line rows, which hold no word."""
    out = []
    for row in csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE):
        text = (row.get("text") or "").strip()
        if text:  # the engine's own page, block and line rows hold no word at all
            out.append(text)
    return out


def bare(word: str) -> str:
    """A word with its punctuation off, folded: the shape two readings of the same word share."""
    return fold(word.strip(".,;:!?()[]«»\"'-"))


def distance(a: str, b: str, limit: int) -> int:
    """Levenshtein distance of two folded words, given up on past the limit."""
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


def near(wanted: str, found: str) -> bool:
    """Whether two words are the same word with the damage OCR does: one edit per six letters."""
    a, b = bare(wanted), bare(found)
    return bool(a) and bool(b) and distance(a, b, max(1, len(a) // 6)) <= max(1, len(a) // 6)


def scan(read: list[str], formulas=FORMULAS) -> dict:
    """Every formula the pass holds, in the order the page reads them, with the words that follow it.

    Two formulas can fit the same words: "hijo de" and "hija de" are one letter apart, and that letter is the one
    that says whether the act names a son or a daughter. So at each place on the page the formula with the least
    damage wins, and an exact reading always wins: the shape closest to the words is the shape the act has."""
    folded = [bare(word) for word in read]
    best = {}
    for kind, group in formulas:
        for formula in group:
            parts = [bare(part) for part in formula.split()]
            limits = [max(1, len(part) // 6) for part in parts]
            for place in range(len(read) - len(parts) + 1):
                stretch = folded[place:place + len(parts)]
                gaps = [distance(part, word, limit) for part, word, limit in zip(parts, stretch, limits)]
                if any(gap > limit for gap, limit in zip(gaps, limits)):  # cada palabra, con su propio margen
                    continue
                score = sum(gaps)
                if place not in best or score < best[place][0]:
                    best[place] = (score, kind, formula, "found" if score == 0 else "broken", len(parts))
    rows, seen = [], {}
    for place in sorted(best):
        _, kind, formula, verdict, size = best[place]
        if formula in seen:
            seen[formula]["count"] += 1
            continue
        row = {"kind": kind, "formula": formula, "start": place, "verdict": verdict,
               "read": " ".join(read[place:place + size]),
               "after": " ".join(read[place + size:place + size + AFTER]), "count": 1}
        seen[formula] = row
        rows.append(row)
    return {"kind": "screen", "reading": False, "found": len(rows), "rows": rows}


def run(args, _client) -> int:
    try:
        if args.tsv and args.text:
            raise ValueError("--tsv and --text are two sources of the same text; give one")
        if not args.tsv and not args.text:
            raise ValueError("give the word table (--tsv) or the text (--text) the pass produced")
        if args.tsv:
            read = words(Path(args.tsv).read_text(encoding="utf-8", errors="replace"))
        else:
            read = Path(args.text).read_text(encoding="utf-8", errors="replace").split()
        report = scan(read)
    except OSError as exc:
        print(f"gwt-fetch ocr-formulas: {exc}", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(f"gwt-fetch ocr-formulas: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(report, ensure_ascii=False))
    else:
        print("\t".join(COLUMNS))
        for row in report["rows"]:
            print("\t".join(str(row[column]) for column in COLUMNS))
    print(f"gwt-fetch ocr-formulas: {report['found']} formulas, "
          f"{sum(1 for row in report['rows'] if row['verdict'] == 'broken')} broken", file=sys.stderr)
    print(f"gwt-fetch ocr-formulas: {CAUTION}", file=sys.stderr)
    return 0
