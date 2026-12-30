"""ocr-nouns: the proper nouns an OCR pass read, and which of them the toolkit already knows.

A screened pass is useful before anyone reads the ink when it says which names are on the page and whether those
names are already in the tree. A noun the surname table already holds is a spelling to look for in the entries
that are already read; a noun that is one of a surname's known spellings is a variant to link with it; a noun the
table does not hold is a candidate for a name nobody has entered yet.

A proper noun is taken as a word that starts with a capital letter and is not one of the words an act capitalises
for its own reasons: the articles and prepositions of a sentence's first word, and the headings of a register
(`Item`, `Testigo`, `Bautismo`, `Ano`). That rule is a screen too, and it is wrong in both directions: a name
written in lower case is not seen, and a word that only looks like a heading is dropped.

The table is the one `variants` reads, a JSON object of surname to the spellings of that surname. Nothing here
touches the network, and a noun listed is not a person found.
"""
from __future__ import annotations

import csv
import io
import json
import sys
from pathlib import Path

from .names import fold
from .variants import load

# words an act or a register capitalises for its own reasons: a sentence's first word, a heading, a month
STOP = frozenset(fold(word) for word in (
    "En A El La Los Las De Del Al Y E Que Por Con Su Sus Se Lo Un Una Unos Unas Item Ano Anos Dia Dias Mes "
    "Testigo Testigos Padrino Madrina Bautismo Bautice Case Casamiento Entierro Doy Fe Certifico Folio Fol F "
    "Enero Febrero Marzo Abril Mayo Junio Julio Agosto Septiembre Octubre Noviembre Diciembre Don Dona D Dn "
    "Hijo Hija Hijos Hijas Viudo Viuda Natural Vecino Vecina Parroquia Iglesia"
).split())
CAUTION = ("a screen, never a reading: a noun the OCR read is a name to look for, not a person found")
COLUMNS = ["noun", "count", "link", "surname"]


def words(tsv: str) -> list[str]:
    """The words of a Tesseract table in the order the engine read them, without the engine's own page, block
    and line rows, which hold no word."""
    out = []
    for row in csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE):
        text = (row.get("text") or "").strip()
        if text:  # the engine's own page, block and line rows hold no word at all
            out.append(text)
    return out


def nouns(read, stop=STOP) -> dict[str, str]:
    """The proper nouns of a text, folded, with the spelling the page shows first. A word counts when it starts
    with a capital letter, holds at least one letter and is not a word the act capitalises for its own reasons."""
    found = {}
    for word in read:
        bare = word.strip(".,;:!?()[]«»\"'-")
        if len(bare) < 2 or not bare[:1].isupper() or not any(c.isalpha() for c in bare):
            continue
        if any(c.isdigit() for c in bare) or fold(bare) in stop:
            continue
        found.setdefault(fold(bare), bare)
    return found


def compare(found: dict[str, str], table: dict[str, list[str]] | None) -> list[dict]:
    """Each noun against the surname table: `known` when the table holds that surname, `variant` when it is one
    of a surname's spellings, `new` when the table holds neither."""
    known = {fold(surname): surname for surname in (table or {})}
    spellings = {fold(spelling): surname for surname, spellings in (table or {}).items() for spelling in spellings}
    rows = []
    for folded, shown in found.items():
        if folded in known:
            rows.append({"noun": shown, "link": "known", "surname": known[folded]})
        elif folded in spellings:
            rows.append({"noun": shown, "link": "variant", "surname": spellings[folded]})
        else:
            rows.append({"noun": shown, "link": "new", "surname": ""})
    return rows


def count(words, folded: str) -> int:
    return sum(1 for word in words if fold(word.strip(".,;:!?()[]«»\"'-")) == folded)


def run(args, _client) -> int:
    try:
        if args.tsv and args.text:
            raise ValueError("--tsv and --text are two sources of the same text; give one")
        if not args.tsv and not args.text:
            raise ValueError("give the word table (--tsv) or the text (--text) the pass produced")
        raw = (Path(args.tsv) if args.tsv else Path(args.text)).read_text(encoding="utf-8", errors="replace")
        read = words(raw) if args.tsv else raw.split()
        table = load(args.variants) if args.variants else None
    except OSError as exc:
        print(f"gwt-fetch ocr-nouns: {exc}", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(f"gwt-fetch ocr-nouns: {exc}", file=sys.stderr)
        return 2
    rows = compare(nouns(read), table)
    for row in rows:
        row["count"] = count(read, fold(row["noun"]))
    rows.sort(key=lambda row: (-row["count"], row["noun"]))
    report = {"kind": "screen", "reading": False, "nouns": len(rows),
              "known": sum(1 for row in rows if row["link"] == "known"),
              "variant": sum(1 for row in rows if row["link"] == "variant"),
              "new": sum(1 for row in rows if row["link"] == "new"), "rows": rows}
    if args.json:
        print(json.dumps(report, ensure_ascii=False))
    else:
        print("\t".join(COLUMNS))
        for row in rows:
            print("\t".join(str(row[column]) for column in COLUMNS))
    print(f"gwt-fetch ocr-nouns: {report['nouns']} nouns, {report['known']} in the table, "
          f"{report['variant']} a known spelling, {report['new']} new", file=sys.stderr)
    print(f"gwt-fetch ocr-nouns: {CAUTION}", file=sys.stderr)
    return 0
