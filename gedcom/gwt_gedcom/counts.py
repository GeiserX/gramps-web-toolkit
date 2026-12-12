"""Count what a GEDCOM file holds, so a file can be compared with itself before and after it travels. Writes nothing.

    gwt-import-gedcom count family.ged [--born-after 1922] [--this-year 2026] [--compare after.ged] [--json]

Counts people (INDI) and families (FAM), families with both spouses and with children, people the privacy rule
may mask (no death, born at most 110 years ago or no upper bound on the birth year), people already
written as a placeholder ("Living" or "Private"), and people born after a year (default 1922, the year after
which a site may hide a birth). With `--compare`, the second file is counted the same way and every count is
shown side by side with its difference. The exit code is 0, 1 when a compared count of people or families
differs, and 2 when a file cannot be read. It is a count, not a verdict: a site that hides living people drops
them on purpose, and the line `masked` says how many were expected to go.
"""

from __future__ import annotations

import datetime

from gwt_apply.dates import DateError, parse_date
from gwt_core.rules import LIVING_YEARS, latest_year

from .audit import BIRTHS, DEATHS, _first, _sortval
from .parse import Gedcom, ged_date
from .split import links

PLACEHOLDERS = ("living", "private")
# export writes a Baptism as BAPT (export.py EVENT_TAGS), so a file counted after an export round trip still
# finds that birth; BAPM is the GEDCOM 5.5.1 tag other programs write
COUNT_BIRTHS = BIRTHS + ("BAPT",)
KEYS = ("people", "families", "families_with_both_spouses", "families_with_children", "masked", "placeholders",
        "born_after")


def _name(rec) -> str:
    names = rec.all("NAME")
    return " ".join(names[0].value.replace("/", " ").split()).lower() if names and names[0].value else ""


def _birth_bound(event):
    """Unlike the sortable year, the latest year respects ranges and open-ended dates."""
    if event is None:
        return None
    text, _ = ged_date(event.val("DATE"))
    try:
        return latest_year(parse_date(text)) if text else None
    except (DateError, ValueError):  # ValueError: a date past the year 9999 has no Gregorian year to give
        return None


def count(ged: Gedcom, born_after: int = 1922, this_year: int | None = None) -> dict:
    """The counts of one file, by the names in KEYS."""
    year = this_year or datetime.date.today().year
    _, _, members = links(ged)
    out = dict.fromkeys(KEYS, 0)
    out["people"], out["families"] = len(ged.individuals), len(ged.families)
    for parents, kids in members.values():
        out["families_with_both_spouses"] += len(set(parents)) >= 2
        out["families_with_children"] += bool(kids)
    for rec in ged.individuals:
        birth = _first(rec, COUNT_BIRTHS)
        by = _sortval(birth)[1]
        bound = _birth_bound(birth)
        dead = any(c.tag in DEATHS for c in rec.children)
        out["masked"] += (not dead) and (not bound or year - bound <= LIVING_YEARS)
        out["placeholders"] += _name(rec) in PLACEHOLDERS
        out["born_after"] += bool(by and by > born_after)
    return out


def compare(before: dict, after: dict) -> list[tuple[str, int, int, int]]:
    """(count name, before, after, after minus before) for every count."""
    return [(k, before[k], after[k], after[k] - before[k]) for k in KEYS]


def differs(rows) -> bool:
    return any(d for k, _, _, d in rows if k in ("people", "families"))


def _labels(born_after: int) -> dict:
    return {"people": "people (INDI)", "families": "families (FAM)",
            "families_with_both_spouses": "families with both spouses", "families_with_children": "families with children",
            "masked": "people the privacy rule masks", "placeholders": 'people written as "Living" or "Private"',
            "born_after": f"people born after {born_after}"}


def summary(counts: dict, born_after: int) -> str:
    label = _labels(born_after)
    return "\n".join(f"{counts[k]:>7}  {label[k]}" for k in KEYS)


def summary_compare(rows, born_after: int) -> str:
    label = _labels(born_after)
    lines = [f"{'before':>7} {'after':>7} {'change':>7}  count"]
    lines += [f"{b:>7} {a:>7} {d:>+7}  {label[k]}" for k, b, a, d in rows]
    return "\n".join(lines)
