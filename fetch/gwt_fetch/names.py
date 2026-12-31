"""Look one person up in the Gaceta de Madrid, the BOE up to 1959 and the BOE from 1960, in one command.

A person is written as given name, surname(s) and the spellings to try for the first surname.
Each spelling is searched in both orders the gazette prints names in: `Given Sur1 Sur2` and
`Sur1 Sur2, Given`. Every hit is downloaded and the words around the surname are printed, because
a hit says only that the words occur in the item, and a same-name hit is not kinship.
Use it only for people confirmed dead: the gazettes print living people's names too.
"""
from __future__ import annotations

import re
import sys
import unicodedata
from pathlib import Path
from types import SimpleNamespace

from . import boe, gazeta
from .store import Store

try:
    from gwt_folding import lower_name as fold
except ModuleNotFoundError:  # Running from a checkout.
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core"))
    from gwt_folding import lower_name as fold

COLUMNS = ["person", "ref", "date", "source", "query", "context"]
SOURCES = {"gazeta": gazeta, "boe": boe}


def parse_person(spec: str) -> tuple[str, str]:
    """`Given/Surname1 Surname2` -> (given, surnames)."""
    if "/" not in spec or not all(p.strip() for p in spec.split("/", 1)):
        raise ValueError(f"person must be Given/Surname1 Surname2, got {spec!r}")
    given, surnames = (p.strip() for p in spec.split("/", 1))
    return given, surnames


def queries(given: str, surnames: str, spellings=()) -> list[str]:
    parts = surnames.split()
    seen, out = set(), []
    for first in [parts[0], *spellings]:
        sur = " ".join([first, *parts[1:]])
        for q in (f'"{given} {sur}"', f'"{sur}, {given}"'):
            if fold(q) not in seen:  # the search ignores accents, so Garcia and García are one query
                seen.add(fold(q))
                out.append(q)
    return out


def _fold_spans(text: str) -> tuple[str, list[tuple[int, int]]]:
    """Map each comparison character to its base and trailing marks in the OCR."""
    out, spans = [], []
    start = 0
    while start < len(text):
        end = start + 1
        while end < len(text) and unicodedata.combining(text[end]):
            end += 1
        original = text[start:end].lower()
        unit = unicodedata.normalize("NFKD", original)
        if sum(not unicodedata.combining(c) for c in unit) > 1:
            # Preserve ligatures rather than introducing new multi-letter spellings.
            unit = unicodedata.normalize("NFD", original)
        for c in unit:
            if not unicodedata.combining(c):
                out.append(c)
                spans.append((start, end))
            elif c == "\u0303" and out and out[-1] == "n":
                out[-1] = "ñ"
        start = end
    return "".join(out), spans


def fold_chars(s: str) -> str:
    """Ignore case and accents in OCR, keeping ñ distinct from n."""
    return _fold_spans(s)[0]


def context(text: str, surnames, given: str, width: int = 100) -> str:
    """The words around the first place a full surname stands next to the whole given name.

    `surnames` are complete spellings such as `Ejemplo Uno`. Both orders the gazettes print are
    accepted, `Given Sur1 Sur2` and `Sur1 Sur2, Given`, with whole words only: `Juanita` is not
    `Juan` and `Ejemplote` is not `Ejemplo`. When the full surname is there but not next to the
    given name, the first such place comes back marked.
    """
    flat = re.sub(r"\s+", " ", text)
    low, spans = _fold_spans(flat)
    giv = re.escape(" ".join(fold_chars(given).split())).replace(r"\ ", r"\s+")
    sur = "|".join(re.escape(s).replace(r"\ ", r"\s+") for x in surnames if (s := fold_chars(x).strip()))
    if not low or not sur:
        return ""

    def excerpt(match):
        start = spans[match.start()][0]
        end = spans[match.end() - 1][1]
        return flat[max(0, start - width):end + width]

    edge, gap = r"(?<!\w)", r"[\s.,;:-]{1,4}"
    found = [m for pat in (rf"{edge}{giv}{gap}(?:{sur})(?!\w)", rf"{edge}(?:{sur}){gap}{giv}(?!\w)")
             if giv and (m := re.search(pat, low))]
    if found:  # the earlier of the two orders
        m = min(found, key=lambda m: m.start())
        return excerpt(m)
    m = re.search(rf"{edge}(?:{sur})(?!\w)", low)
    return ("(given name not adjacent) " + excerpt(m)) if m else ""


def hits(client, query, sources, date_from, date_to, limit):
    for name in sources:
        for r in SOURCES[name].search(client, text=query, date_from=date_from, date_to=date_to, limit=limit):
            yield name, r


def problem(args) -> str:
    """What is wrong with the arguments, or an empty string; checked before the first request is made."""
    for spec in args.person:
        try:
            parse_person(spec)
        except ValueError as e:
            return str(e)
    if any(not x.strip() for x in args.spell):
        return "--spell needs a spelling"
    return boe.problem(SimpleNamespace(text="x", title=None, date_from=args.date_from, date_to=args.date_to,
                                       limit=args.limit))


def collect(client, args, given, surnames) -> dict:
    found = {}
    for q in queries(given, surnames, args.spell):
        for name, r in hits(client, q, args.source, args.date_from, args.date_to, args.limit):
            found.setdefault(r["ref"], (name, r, q))
    return found


def run(args, client) -> int:
    bad = problem(args)
    if bad:
        print(f"gwt-fetch: {bad}", file=sys.stderr)
        return 2
    store, rows, failed = Store(args.out), [], 0
    for spec in args.person:
        given, surnames = parse_person(spec)
        try:
            found = collect(client, args, given, surnames)
        except boe.SearchRefused as e:
            print(f"gwt-fetch: {e}", file=sys.stderr)
            return 2
        for ref, (name, r, q) in sorted(found.items(), key=lambda kv: kv[1][1]["date"]):
            failed += gazeta.fetch(client, ref, store) != 0
            path = store.find(ref + "_text")
            path = path if path and path.exists() else None  # OCR moved to the bucket has no text to read here
            full = [" ".join([first, *surnames.split()[1:]]) for first in [surnames.split()[0], *args.spell]]
            ctx = context(path.read_text(errors="ignore"), full, given) if path else ""
            rows.append({"person": spec, "ref": ref, "date": r["date"], "source": name, "query": q,
                         "context": ctx or ("(surname not in the OCR text: open the PDF)" if path else "(no text: open the PDF)")})
    print("\t".join(COLUMNS))
    for r in rows:
        print("\t".join(boe.cell(r[c]) for c in COLUMNS))
    print(f"gwt-fetch: {len(rows)} item(s). A hit is the same name, not proof of kinship.", file=sys.stderr)
    return 1 if failed else 0
