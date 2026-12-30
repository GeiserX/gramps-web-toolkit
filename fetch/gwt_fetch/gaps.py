"""gaps: what a sweep has and what it lacks, from the count the source declares and the files on disk.

A register that declares seventeen views and a folder of fifteen files looks complete in a listing: nothing
says the two in the middle were never downloaded, and the reader finds out when the act they need is one of
them. The declared count is the source's own (a viewer's counter, the `counts.media` of an AD37 unit) and the
files are the sweep's; this puts the two side by side and names the views in between.

A file counts as a view when its name starts with four or more digits and an underscore, which is what the
downloaders of the toolkit write; the downloader's `.part` files and empty files are not views yet.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from .locate import Unreadable

VIEW = re.compile(r"^(\d{4,})_")
TEMPORARY = (".part", ".tmp", ".crdownload")
COLUMNS = ("declared", "downloaded", "missing", "extra")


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
