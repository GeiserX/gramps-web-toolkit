"""refetch: ask again for the views a source refused, with a cap and a wait, and never record a negative.

A burst of downloads is answered, sooner or later, with an HTML error body or a small challenge image where a
view should be. Such a file is not a blank page: the act was never seen. `viewmap` marks it `refused`; this
command goes back for it. It reads `manifest.tsv`, asks each refused file's own URL again, and replaces the file
only when what comes back is a plausible view: a refusal is never written over the old file, and nothing is
recorded as empty.

It is a dry run unless `--apply` is given, it stops at `--max` views, and it waits `--wait` seconds between two
requests to the same host: the point is to be let back in, not to insist.
"""
from __future__ import annotations

import csv
import io
import json
import sys
import time
from pathlib import Path

COLUMNS = ["file", "url", "outcome"]
CHALLENGE_PX = 320  # a challenge is small and square; a real view is not


def manifest(folder: Path) -> dict[str, str]:
    """file -> URL, from the folder's own manifest.tsv. Rows without a URL are left out."""
    path = folder / "manifest.tsv"
    if not path.exists():
        return {}
    out: dict[str, str] = {}
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f, delimiter="\t"):
            name = (row.get("file") or "").strip()
            url = (row.get("image_url") or row.get("url") or "").strip()
            if name and url and name == Path(name).name:
                out[name] = url
    return out


def looks_like_a_refusal(body: bytes) -> bool:
    """True when what came back is an error page or a challenge image instead of a view."""
    head = body[:256]
    if not head:
        return True  # an empty answer served nothing
    text = head.lstrip()[:64].lower()
    if text.startswith(b"<"):
        return True
    try:
        decoded = head.decode("utf-8")
    except UnicodeDecodeError:
        decoded = ""
    if decoded and sum(1 for ch in decoded if ch.isprintable() or ch in "\r\n\t") / len(decoded) >= 0.9:
        return True  # a plain-text refusal ("403 Forbidden") with no markup at all
    try:
        from PIL import Image
        with Image.open(io.BytesIO(body)) as im:
            width, height = im.size
    except Exception:
        return False  # not text and not a readable image: it may still be a view worth keeping
    return max(width, height) <= CHALLENGE_PX and min(width, height) / max(width, height) >= 0.9


def refused_files(folder: Path, urls: dict[str, str]) -> list[tuple[str, str]]:
    """(file, url) for every view in the folder that was refused and whose source is known."""
    from .viewmap import _files, refusal
    out = []
    for p in _files(folder):
        if refusal(p) and p.name in urls:
            out.append((p.name, urls[p.name]))
    return out


def refetch(folder: Path, client, *, apply: bool, max_views: int, wait: float = 0.0) -> list[dict]:
    """Ask again for up to `max_views` refused views; return one row per file considered."""
    urls = manifest(folder)
    todo = refused_files(folder, urls)
    rows = []
    asked = 0
    for name, url in todo:
        if asked >= max_views:
            rows.append({"file": name, "url": url, "outcome": "left for the next run (cap reached)"})
            continue
        asked += 1
        if wait and asked > 1:
            time.sleep(wait)
        try:
            response = client.get(url)
            body = response.content
        except Exception as exc:  # a network that will not answer is not a verdict on the view
            rows.append({"file": name, "url": url, "outcome": f"no answer: {exc.__class__.__name__}"})
            continue
        if looks_like_a_refusal(body):
            rows.append({"file": name, "url": url, "outcome": "still refused: the file was left as it was"})
            continue
        if apply:
            target = folder / name
            temp = target.with_suffix(target.suffix + ".part")
            temp.write_bytes(body)
            temp.replace(target)
            rows.append({"file": name, "url": url, "outcome": "fetched"})
        else:
            rows.append({"file": name, "url": url, "outcome": "would fetch (dry run)"})
    return rows


def run(args, client) -> int:
    folder = Path(args.folder)
    if not folder.is_dir():
        print(f"gwt-fetch refetch: not a folder: {folder}", file=sys.stderr)
        return 2
    if not manifest(folder):
        print(f"gwt-fetch refetch: no manifest.tsv with an image_url column in {folder}: nothing to ask for",
              file=sys.stderr)
        return 2
    if client is None:
        from .net import Client
        client = Client(delay=args.wait)
    rows = refetch(folder, client, apply=args.apply, max_views=args.max, wait=args.wait)
    if args.json:
        print(json.dumps(rows, ensure_ascii=False))
    else:
        print("\t".join(COLUMNS))
        for row in rows:
            print("\t".join(row[c] for c in COLUMNS))
    fetched = sum(1 for row in rows if row["outcome"] in ("fetched", "would fetch (dry run)"))
    refused = sum(1 for row in rows if row["outcome"].startswith("still refused"))
    left = sum(1 for row in rows if row["outcome"].startswith("left for the next run"))
    verb = "fetched" if args.apply else "would fetch"
    print(f"gwt-fetch refetch: {len(rows)} refused views, {fetched} {verb}, {refused} still refused, {left} left "
          f"for the next run (cap {args.max}); a refusal is never written over a view", file=sys.stderr)
    return 0
