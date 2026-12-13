"""Map a downloaded register folder: per-file size, ratio to the folder median, and a
suspect_blank flag for views that are likely blank pages or printed placeholder cards.

Why: sweeping a register view by view costs one image read per view, and reading is the
expensive step. Blank endpapers and placeholder cards compress to a fraction of a content
page of the same register (measured on one archive register with full-size IIIF downloads:
a printed placeholder card was about 0.3 of the median size of the content pages, covers
about 0.8). Files far below the folder median can be skipped or deprioritized on a first
pass, so the reader spends its turns on views that carry acts.

The flag is a hint, not a verdict: a short year bookend or a lightly written page can also
be small, and a blank endpaper with show-through can stay near the median. Confirm anything
you skip before reporting a range as read. The command reads local files only.
"""
from __future__ import annotations

import csv
import io
import sys
from pathlib import Path

IMG_EXT = {".jpg", ".jpeg", ".jp2", ".png", ".tif", ".gif", ".webp", ".pdf"}
COLUMNS = ["file", "bytes", "ratio_to_median", "flag"]


def _files(folder: Path) -> list[Path]:
    manifest = folder / "manifest.tsv"
    names: list[str] = []
    if manifest.exists():
        with open(manifest, newline="", encoding="utf-8") as f:
            names = [row["file"] for row in csv.DictReader(f, delimiter="\t") if row.get("file")]
    if not names:
        names = [p.name for p in sorted(folder.iterdir())]
    out = []
    for name in dict.fromkeys(names):
        if name != Path(name).name:
            continue
        p = folder / name
        if p.is_file() and p.suffix.lower() in IMG_EXT:
            out.append(p)
    return out


def rows(folder: Path, threshold: float) -> list[dict]:
    files = _files(folder)
    sizes = sorted(p.stat().st_size for p in files)
    if not sizes:
        return []
    median = sizes[len(sizes) // 2] if len(sizes) % 2 else (sizes[len(sizes) // 2 - 1] + sizes[len(sizes) // 2]) / 2
    out = []
    for p in sorted(files):
        n = p.stat().st_size
        ratio = n / median if median else 0.0
        out.append({
            "file": p.name,  # as on disk: two names that differ only in spacing stay two rows
            "bytes": str(n),
            "ratio_to_median": f"{ratio:.3f}",
            "flag": "suspect_blank" if ratio < threshold else "",
        })
    if not median:
        for row in out:
            if row["bytes"] != "0":
                row["flag"] = ""
                row["ratio_to_median"] = ""
    return out


def run(args, _client) -> int:
    folder = Path(args.folder)
    if not folder.is_dir():
        print(f"gwt-fetch viewmap: no such folder: {folder}", file=sys.stderr)
        return 2
    data = rows(folder, args.threshold)
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter="\t", lineterminator="\n")  # a tab or newline in a name is quoted, not lost
    writer.writerow(COLUMNS)
    writer.writerows([row[c] for c in COLUMNS] for row in data)
    text = buf.getvalue()
    if args.write:
        (folder / "viewmap.tsv").write_text(text, encoding="utf-8")
    sys.stdout.write(text)
    flagged = sum(1 for row in data if row["flag"])
    print(f"gwt-fetch viewmap: {len(data)} views, {flagged} below {args.threshold:.2f}x median", file=sys.stderr)
    return 0
