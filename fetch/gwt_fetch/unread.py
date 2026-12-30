"""Unread: what a sweep left unread and why, as the last line of its report.

A sweep reports the acts it found, and that reads as if it had seen the whole register. It has not: some views
were never downloaded, some came back as a refusal instead of an image, some are too small to be a page with
writing, and some were downloaded and simply never opened. Each of those is a different reason, and each one
asks for a different next step: fetch again, fetch at all, look before believing it is blank, or go back and
read it. This command counts them apart and names the views, so a report can say what it left unread instead of
leaving the reader to assume nothing.

It is offline: it reads the folder's files, the flags `viewmap` gives them, and a reading log. It never opens the
network and never counts a view as read.
"""
from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

from . import viewmap
from .coverage import parse_views, ranges

REASONS = ("refused", "absent", "blank", "not opened")
WHY = {
    "refused": "the server did not serve the view; fetch it again, never count it as read",
    "absent": "declared by the source and not in the folder",
    "blank": "below the folder median; confirm it before counting it as read",
    "not opened": "a usable view the reading log never names",
}
VIEW_COLUMNS = ("vista", "view", "imagen", "image", "file", "fichero")
STEM = re.compile(r"^(\d{4,})_")


def view_number(text: str) -> int | None:
    """The view a value names: '12', '0012', '0012_p3.jpg', 'v0012'. None when it names no view."""
    m = re.match(r"^\s*[vV]?(\d{1,6})(?!\d)", (text or "").strip())
    return int(m[1]) if m else None


def parse_read(expr: str, total: int | None) -> set[int]:
    """'1-5,9,12-' as view numbers. A range open at its end needs the register's total."""
    if total:
        return parse_views(expr, total)
    out: set[int] = set()
    for part in expr.split(","):
        part = part.strip()
        if not part:
            continue
        a, dash, b = part.partition("-")
        if not a.strip().isdigit() or (dash and not b.strip().isdigit()):
            raise ValueError(f"{part!r} needs --total: a range open at its end is the register's own size")
        lo = int(a)
        hi = int(b) if dash else lo
        if hi < lo:
            raise ValueError(f"{part!r} runs backwards")
        out.update(range(lo, hi + 1))
    return out


def log_views(path: str) -> set[int]:
    """The views a reading log names: a TSV with a view column, one view per row.

    The column may be `vista`, `view`, `imagen`, `image`, `file` or `fichero`, in any case; a value may be the
    number alone or a file name that starts with it. A file with no such column is an error, not an empty read.
    """
    p = Path(path)
    with open(p, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f, delimiter="\t")
        names = {(name or "").strip().lower(): name for name in (reader.fieldnames or [])}
        column = next((names[c] for c in VIEW_COLUMNS if c in names), None)
        if column is None:
            raise ValueError(f"{path} has no view column ({', '.join(VIEW_COLUMNS)}); cannot tell what was read")
        out: set[int] = set()
        for row in reader:
            n = view_number(row.get(column) or "")
            if n is not None:
                out.add(n)
    return out


def present(folder: str, threshold: float) -> dict[int, str]:
    """view number -> the flag `viewmap` gives it ('' when it looks like a page with writing)."""
    out: dict[int, str] = {}
    for row in viewmap.rows(Path(folder), threshold):
        m = STEM.match(row["file"])
        if not m:
            continue
        n = int(m[1])
        out[n] = row["flag"] or ""  # a view read twice keeps the last row, as every reader does
    return out


def classify(total: int | None, held: dict[int, str], read: set[int]) -> dict[str, list[int]]:
    """The unread views, one reason each, in the order the reasons ask to be acted on.

    A refused view is never counted as blank: nothing was served, so its size says nothing about the page. A
    view the log names is read whatever the folder holds, because the log is the record of the reading.
    """
    last = total if total else max(list(held) + list(read), default=0)
    out: dict[str, list[int]] = {reason: [] for reason in REASONS}
    for n in range(1, last + 1):
        if n in read:
            continue
        if n not in held:
            if total:
                out["absent"].append(n)
            continue
        flag = held[n]
        if flag == "refused":
            out["refused"].append(n)
        elif flag == "suspect_blank":
            out["blank"].append(n)
        else:
            out["not opened"].append(n)
    return {reason: views for reason, views in out.items() if views}


def report(total: int | None, unread: dict[str, list[int]]) -> tuple[list[str], bool]:
    """The lines to print and whether every view was read."""
    left = sum(len(v) for v in unread.values())
    if not left:
        return (["every view was read"] if total else ["no view was left unread"], True)
    of = f" of {total}" if total else ""
    lines = [f"{left}{of} views left unread"]
    for reason in REASONS:
        views = unread.get(reason)
        if views:
            lines.append(f"  {reason:<10} {len(views):>3}: {ranges(views)} ({WHY[reason]})")
    return lines, False


def run(args, _client) -> int:
    """Offline: the client the other commands share is not used."""
    total = getattr(args, "total", None)
    if total is not None and total < 1:
        print("gwt-fetch unread: --total must be at least 1", file=sys.stderr)
        return 2
    if not getattr(args, "dir", None):
        print("gwt-fetch unread: give --dir", file=sys.stderr)
        return 2
    try:
        read: set[int] = set()
        for expr in getattr(args, "read", None) or []:
            read |= parse_read(expr, total)
        if getattr(args, "log", None):
            read |= log_views(args.log)
        held = present(args.dir, getattr(args, "threshold", 0.55))
    except (OSError, ValueError, csv.Error) as e:
        print(f"gwt-fetch unread: {e}", file=sys.stderr)
        return 2
    if not held and not read:
        print("gwt-fetch unread: the folder holds no view and no log names one", file=sys.stderr)
        return 2
    unread = classify(total, held, read)
    lines, complete = report(total, unread)
    print("\n".join(lines))
    return 0 if complete else 1
