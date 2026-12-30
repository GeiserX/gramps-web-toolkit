"""ocr-cost: what an OCR pass costs per page, and a run that stops when the afternoon is spent.

An OCR pass over a folder of views is work nobody can see: a register of 300 views is a few minutes on one machine
and most of an afternoon on another, and the run that starts at nine says nothing until it ends, so a lane either
waits or gives up on a folder it could have finished.

This command reads the views one at a time, measures each one (seconds, and the memory the process peaked at) and
prints the row as it goes, so the cost of a page is known before the cost of a folder. `--budget-seconds` stops the
run before starting a page that would be begun past the budget, and says how many views were left: a run cut short
on purpose is a run that knows what it did not do, not a run that died.
"""
from __future__ import annotations

import json
import resource
import sys
import time
from pathlib import Path

CAUTION = "a screen, never a reading: this measures what the pass cost, not what it read"
COLUMNS = ["file", "seconds", "peak_mb", "note"]


def now() -> float:
    return time.monotonic()


def peak_mb() -> float:
    """The memory the process has peaked at, in megabytes: ru_maxrss is kilobytes on Linux and bytes on macOS."""
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(peak / (1024 * 1024 if sys.platform == "darwin" else 1024), 1)


def read_page(path: Path, lang: str) -> str:
    """One page through the same Tesseract call `locate` makes."""
    from .locate import ocr

    return ocr(path, lang)


def run(args, _client) -> int:
    from .locate import Unreadable

    folder = Path(args.folder)
    if not folder.is_dir():
        print(f"gwt-fetch ocr-cost: not a folder: {folder}", file=sys.stderr)
        return 2
    from .viewmap import _files

    pages = _files(folder)
    if args.max:
        pages = pages[:args.max]
    rows, started, done = [], now(), 0
    left = 0
    for number, page in enumerate(pages):
        spent = now() - started
        if args.budget_seconds and number and spent >= args.budget_seconds:
            left = len(pages) - number
            break
        at, before = now(), peak_mb()
        try:
            read_page(page, args.lang)
            note = ""
        except (Unreadable, OSError) as exc:
            note = f"error: {exc}"
        rows.append({"file": page.name, "seconds": f"{now() - at:.1f}",
                     "peak_mb": f"{max(0.0, peak_mb() - before):.1f}", "note": note})
        done += 1
    total = sum(float(row["seconds"]) for row in rows)
    report = {"kind": "screen", "reading": False, "pages": done, "left": left, "seconds": round(total, 1),
              "mean": round(total / done, 1) if done else 0.0,
              "errors": sum(1 for row in rows if row["note"]), "rows": rows}
    if args.json:
        print(json.dumps(report, ensure_ascii=False))
    else:
        print("\t".join(COLUMNS))
        for row in rows:
            print("\t".join(str(row[column]) for column in COLUMNS))
    cut = f", cut at --budget-seconds {args.budget_seconds:g} with {left} view(s) left" if left else ""
    print(f"gwt-fetch ocr-cost: {done} pages, {total:.1f} s, {report['mean']:.1f} s a page, "
          f"{report['errors']} error(s){cut}", file=sys.stderr)
    print(f"gwt-fetch ocr-cost: {CAUTION}", file=sys.stderr)
    return 0
