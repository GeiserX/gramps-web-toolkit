"""ocr-mark: keep the record of a screen beside the views, so nothing an OCR read is ever taken for a reading.

A folder of downloaded views has its own manifest, one row per file with the address it came from and its
checksum. What an OCR pass made of a view has nowhere to go, so it travels in a note, in a chat, or in someone's
memory, and a word the OCR read ends up quoted as if the ink had been read.

This command keeps that record where the views are: `screen.tsv`, beside `manifest.tsv`, one row per view with
what the pass read, what it kept and what the pass is worth. The download manifest is never touched: it says
where a file came from, and a screen is not a fact about the file. Every row says `screen` and none says `read`,
so a reader who finds the folder later can tell a page somebody read from a page a machine guessed at.

The record is replaced, not appended to, for a view screened twice: the last screen of a view is the one that
holds, and the row carries the time it was made.
"""
from __future__ import annotations

import csv
import io
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

MIN_CONF = 60  # a word read below this is not part of what the screen keeps
COLUMNS = ["view", "source", "words", "kept", "mean", "verdict", "screened_at"]
CAUTION = "a screen, never a reading: this record says what an OCR pass made of a view, not what the view says"
RECORD = "screen.tsv"


def words(tsv: str) -> list[dict]:
    """The word rows of a Tesseract table, without the engine's own page, block and line rows."""
    out = []
    for row in csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE):
        text = (row.get("text") or "").strip()
        if text:  # the engine's own page, block and line rows hold no word at all
            try:
                out.append({"text": text, "conf": float(row.get("conf") or -1)})
            except (TypeError, ValueError):
                raise ValueError("not a Tesseract word table: a row has no confidence") from None
    return out


def summarise(read: list[dict], min_conf: float = MIN_CONF) -> dict:
    """What the pass kept and what it is worth: a band is not asked for here, the whole view is one verdict."""
    kept = [word for word in read if word["conf"] >= min_conf]
    mean = sum(word["conf"] for word in kept) / len(kept) if kept else 0.0
    return {"words": len(read), "kept": len(kept), "mean": round(mean, 1),
            "verdict": "read" if kept and mean >= min_conf else "doubt"}


def record(folder: Path, view: str, source: str, summary: dict, when: str | None = None) -> dict:
    """One row in the folder's screen.tsv, replacing the row of a view screened before."""
    row = {"view": view, "source": source, "words": summary["words"], "kept": summary["kept"],
           "mean": f"{summary['mean']:.1f}", "verdict": summary["verdict"],
           "screened_at": when or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    path = folder / RECORD
    rows = []
    if path.exists():
        with open(path, newline="", encoding="utf-8") as f:
            rows = [kept for kept in csv.DictReader(f, delimiter="\t") if kept.get("view") != view]
    rows.append(row)
    rows.sort(key=lambda kept: kept["view"])
    part = path.with_suffix(".part")
    with open(part, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, COLUMNS, delimiter="\t", lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    os.replace(part, path)
    return row


def run(args, _client) -> int:
    folder = Path(args.folder)
    try:
        if not (folder / "manifest.tsv").is_file():
            raise ValueError(f"{folder} holds no manifest.tsv: a screen is recorded beside the views it is of")
        summary = summarise(words(Path(args.tsv).read_text(encoding="utf-8", errors="replace")))
    except OSError as exc:
        print(f"gwt-fetch ocr-mark: {exc}", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(f"gwt-fetch ocr-mark: {exc}", file=sys.stderr)
        return 2
    row = record(folder, args.view, Path(args.tsv).name, summary)
    if args.json:
        print(json.dumps(row, ensure_ascii=False))
    else:
        print("\t".join(COLUMNS))
        print("\t".join(str(row[column]) for column in COLUMNS))
    print(f"gwt-fetch ocr-mark: view {args.view} recorded in {folder / RECORD}, {summary['kept']} of "
          f"{summary['words']} words kept, {summary['verdict']}", file=sys.stderr)
    print(f"gwt-fetch ocr-mark: {CAUTION}", file=sys.stderr)
    return 0
