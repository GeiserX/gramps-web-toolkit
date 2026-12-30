"""gaps: what a sweep has and what it lacks, from the count the source declares and the files on disk.

A register that declares seventeen views and a folder of fifteen files looks complete in a listing: nothing
says the two in the middle were never downloaded, and the reader finds out when the act they need is one of
them. The declared count is the source's own (a viewer's counter, the `counts.media` of an AD37 unit) and the
files are the sweep's; this puts the two side by side and names the views in between.

A file counts as a view when its name starts with four or more digits and an underscore, which is what the
downloaders of the toolkit write; the downloader's `.part` files and empty files are not views yet.


A declared count is not always there, and a numbering that skips is not always a gap in the reading: a folder
can be complete against its own numbers and still have a hole in the middle, and the dates of the acts say
which. `holes` looks for both, the numbers a folder skips and the years a log of dates jumps over. And a register can be
bound out of order: the numbers run one way and the acts another, so a reader who follows the numbering reads the
book backwards. `view-order` puts the views in the order of their acts and names the ones whose number disagrees.
A declared count is not always there, and a numbering that skips is not always a gap in the reading: a folder
can be complete against its own numbers and still have a hole in the middle, and the dates of the acts say
which. `holes` looks for both, the numbers a folder skips and the years a log of dates jumps over.
book backwards. `view-order` puts the views in the order of their acts and names the ones whose number disagrees. And a series has
years of its own: `series` puts the years the acts cover against the years the book declares, so the search that
follows knows which years it still has to find instead of reading the whole run again.
"""
from __future__ import annotations

import datetime
import json
import re
import sys
from pathlib import Path

from .locate import Unreadable

VIEW = re.compile(r"^(\d{4,})_")
TEMPORARY = (".part", ".tmp", ".crdownload")
COLUMNS = ("declared", "downloaded", "missing", "extra")
HOLE_COLUMNS = ("kind", "from", "to", "detail")
DATE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")

HOLE_COLUMNS = ("kind", "from", "to", "detail")
ORDER_COLUMNS = ("view", "date", "problem")
SERIES_COLUMNS = ("year", "acts")
DATE = re.compile(r"(\d{4})-(\d{2})-(\d{2})")


def declared(text: str) -> int:
    """The number of views a source declares: a count as it stands, or a saved answer that carries it.

    The JSON shapes the toolkit already saves are read: `{"counts": {"media": N}}` (an AD37 unit) and a bare
    `{"media": N}`. Anything else is refused rather than guessed, because a wrong total hides the gaps."""
    text = (text or "").strip()
    if text.isdigit():
        return int(text)
    path = Path(text)
    if not path.is_file():
        raise Unreadable(f"not a count and not a file with one: {text!r}")
    try:
        got = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except json.JSONDecodeError as e:
        raise Unreadable(f"{path} is not JSON: {e}") from None
    for where in (got.get("counts") if isinstance(got, dict) else None, got):
        if isinstance(where, dict) and isinstance(where.get("media"), int):
            return where["media"]
    raise Unreadable(f"{path} carries no counts.media")


def views(folder: Path) -> dict[int, Path]:
    """The views a folder holds, by number: files named NNNN_label, not empty and not the downloader's own."""
    if not folder.is_dir():
        raise Unreadable(f"no such folder {folder}")
    found = {}
    for path in sorted(folder.iterdir()):
        match = VIEW.match(path.name)
        if not match or path.suffix in TEMPORARY or not path.is_file() or path.stat().st_size == 0:
            continue
        found.setdefault(int(match.group(1)), path)
    return found


def reconcile(count: int, folder: Path):
    """(missing, extra, downloaded) for a declared count against the views a folder holds.

    A view is missing when the count declares it and no file carries its number; a file is extra when it
    carries a number past the count, which is how a wrong unit or a second register gets noticed."""
    if count < 1:
        raise ValueError("a declared count is one or more views")
    got = views(folder)
    missing = [number for number in range(1, count + 1) if number not in got]
    extra = sorted(number for number in got if number > count)
    return missing, extra, len(got)



def numbering(numbers):
    """(first, last) for each stretch of view numbers a folder skips, between the first and the last it holds.

    Nothing is claimed outside that range: a folder that starts at 12 is not missing 1 to 11, it is a sweep that
    began at 12, and the declared count is what says otherwise."""
    got = sorted(numbers)
    return [(one + 1, two - 1) for one, two in zip(got, got[1:]) if two - one > 1]


def date_holes(rows, months: int = 3):
    """(after, before, months) for each jump in the act dates of a log wider than `months`, in reading order.

    The dates are the acts' own, so a jump is what the book covers and not what the numbering says: a register
    whose acts run to 1750 and pick up in 1752 has a hole whatever the file names do."""
    if months < 1:
        raise ValueError("a jump is measured in months: one or more")
    parsed = []
    for view, text in rows:
        found = DATE.search(text or "")
        if not found:
            raise ValueError(f"{view}: not a date: {text!r}")
        parsed.append((view, datetime.date(*(int(g) for g in found.groups()))))
    holes = []
    for (view, before), (_next_view, after) in zip(parsed, parsed[1:]):
        months_apart = (after.year - before.year) * 12 + (after.month - before.month)
        if months_apart > months:
            holes.append((before.isoformat(), after.isoformat(), months_apart))
    return holes


def _number(view: str) -> int:
    """The number a view label carries, so two labels can be put in the order of the book."""
    found = re.search(r"\d+", view or "")
    if not found:
        raise ValueError(f"not a view label: {view!r}")
    return int(found.group(0))


def order_by_date(rows):
    """(view, date, problem) for each view whose number disagrees with the order of the acts, in date order.

    The rows are read as the log gives them and put in the order of their dates; a view whose number comes
    before the one before it in the calendar is what a book bound out of order looks like."""
    parsed = []
    for view, text in rows:
        found = DATE.search(text or "")
        if not found:
            raise ValueError(f"{view}: not a date: {text!r}")
        parsed.append((view, datetime.date(*(int(g) for g in found.groups())), _number(view)))
    problems = []
    ordered = sorted(parsed, key=lambda row: row[1])
    for (_view_a, _date_a, number_a), (view_b, date_b, number_b) in zip(ordered, ordered[1:]):
        if number_b < number_a:
            problems.append((view_b, date_b.isoformat(),
                             f"its number {number_b} comes after {number_a} in the calendar but before it in the book"))
    return problems


def run_order(args) -> int:
    """Put the views in the order of their acts and name the ones the numbering runs against."""
    try:
        path = Path(args.log)
        if not path.is_file():
            raise Unreadable(f"no such file {path}")
        rows = []
        for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if not line.strip():
                continue
            cells = [cell.strip() for cell in line.split("\t")]
            rows.append((cells[0] if len(cells) > 1 else str(number), cells[-1]))
        problems = order_by_date(rows)
    except (Unreadable, ValueError, OSError) as e:
        print(f"gwt-fetch view-order: {e}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps({"problems": [{"view": v, "date": d, "problem": p} for v, d, p in problems]},
                         ensure_ascii=False, indent=1))
    else:
        print("\t".join(ORDER_COLUMNS))
        for row in problems:
            print("\t".join(row))
    if problems:
        print(f"gwt-fetch view-order: {len(problems)} view(s) run against the numbering; read the register by the "
              "dates of its acts, or the book is read backwards", file=sys.stderr)
        return 1
    return 0



def parse_years(text: str):
    """(first, last) for a series as the catalogue writes it: `1835-1844`, or one year as both ends."""
    parts = [part.strip() for part in str(text).split("-")]
    if len(parts) not in (1, 2) or not all(part.isdigit() for part in parts):
        raise ValueError(f"a series of years is 1835-1844 or 1835, not {text!r}")
    first = int(parts[0])
    last = int(parts[-1])
    if not 1 <= first <= last <= 9999:
        raise ValueError(f"a series of years runs forwards inside 1-9999, not {text!r}")
    return first, last


def years_of(rows):
    """{year: how many acts of it the log carries}, from the dates in the last column of each row."""
    seen = {}
    for view, text in rows:
        found = DATE.search(text or "")
        if not found:
            raise ValueError(f"{view}: not a date: {text!r}")
        year = int(found.group(1))
        seen[year] = seen.get(year, 0) + 1
    return seen


def series_coverage(first: int, last: int, seen):
    """(year, acts) for every year the series declares, with the acts of that year the log carries.

    A year with no act is a year the sweep has not read, which is not the same as a year the book does not
    cover: the second is a lacuna the catalogue declares, and only the catalogue can say it."""
    return [(year, seen.get(year, 0)) for year in range(first, last + 1)]


def run_series(args) -> int:
    """Put the years the acts cover against the years the book declares."""
    try:
        first, last = parse_years(args.years)
        path = Path(args.dates)
        if not path.is_file():
            raise Unreadable(f"no such file {path}")
        rows = []
        for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if not line.strip():
                continue
            cells = [cell.strip() for cell in line.split("\t")]
            rows.append((cells[0] if len(cells) > 1 else str(number), cells[-1]))
        found = series_coverage(first, last, years_of(rows))
    except (Unreadable, ValueError, OSError) as e:
        print(f"gwt-fetch series: {e}", file=sys.stderr)
        return 2
    empty = [year for year, acts in found if not acts]
    if args.json:
        print(json.dumps({"years": [{"year": year, "acts": acts} for year, acts in found],
                          "missing": empty}, ensure_ascii=False, indent=1))
    else:
        print("\t".join(SERIES_COLUMNS))
        for year, acts in found:
            print("\t".join((str(year), str(acts))))
    if empty:
        print(f"gwt-fetch series: {len(empty)} year(s) of {first}-{last} carry no act in the log: "
              f"{', '.join(map(str, empty))}. A year with no act is a year not read yet, not a lacuna",
              file=sys.stderr)
        return 1
    return 0


def run_holes(args) -> int:
    """Look for the holes a folder has: the numbers it skips, and the dates a log jumps over."""
    try:
        if not args.dir and not args.dates:
            raise ValueError("--dir (the numbers a folder skips) or --dates (the dates a log jumps over)")
        found = []
        if args.dir:
            folder = Path(args.dir)
            numbers = views(folder)
            if not numbers:
                raise Unreadable(f"no numbered view in {folder}")
            for first, last in numbering(numbers):
                found.append(("numbering", str(first), str(last), f"{last - first + 1} view(s) skipped"))
        if args.dates:
            path = Path(args.dates)
            if not path.is_file():
                raise Unreadable(f"no such file {path}")
            rows = []
            for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                if not line.strip():
                    continue
                cells = [cell.strip() for cell in line.split("\t")]
                rows.append((cells[0] if len(cells) > 1 else str(number), cells[-1]))
            for before, after, months in date_holes(rows, args.months):
                found.append(("dates", before, after, f"{months} months between two acts"))
    except (Unreadable, ValueError, OSError) as e:
        print(f"gwt-fetch holes: {e}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps({"holes": [{"kind": k, "from": f, "to": t, "detail": d} for k, f, t, d in found]},
                         ensure_ascii=False, indent=1))
    else:
        print("\t".join(HOLE_COLUMNS))
        for row in found:
            print("\t".join(row))
    if found:
        print(f"gwt-fetch holes: {len(found)} hole(s); a hole is where the book is not in the folder, and a "
              "declared lacuna is a fact to write down, not to fill", file=sys.stderr)
        return 1
    return 0


def run(args) -> int:
    try:
        count = declared(args.count)
        missing, extra, downloaded = reconcile(count, Path(args.dir))
    except (Unreadable, ValueError, OSError) as e:
        print(f"gwt-fetch reconcile: {e}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps({"declared": count, "downloaded": downloaded, "missing": missing, "extra": extra},
                         ensure_ascii=False, indent=1))
    else:
        print("\t".join(COLUMNS))
        print("\t".join((str(count), str(downloaded), ", ".join(map(str, missing)) or "-",
                         ", ".join(map(str, extra)) or "-")))
    if missing:
        print(f"gwt-fetch reconcile: {len(missing)} of {count} views are not in the folder: "
              f"{', '.join(map(str, missing[:20]))}{'...' if len(missing) > 20 else ''}", file=sys.stderr)
        return 1
    if extra:
        print(f"gwt-fetch reconcile: the folder carries {len(extra)} view(s) past the declared count: "
              "another unit, or a wrong count", file=sys.stderr)
    return 0
