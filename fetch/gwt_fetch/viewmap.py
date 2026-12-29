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

A third flag, `refused`, is not about size at all. Archives answer a burst of downloads with
a refusal instead of the view: an HTML error body ("403 Forbidden"), or a small square
anti-bot challenge image. Such a file is not a blank page, and treating it as one writes a
false negative into the notebook: the act was never seen. `refused` says the server did not
serve the view, so the view is unread and must be fetched again, never recorded as empty.
"""
from __future__ import annotations

import contextlib
import csv
import os
import stat
import sys
import tempfile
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


REFUSAL_MAX_PX = 320
REFUSAL_MAX_BYTES = 64_000
REFUSAL_SQUARE = 0.9


def _looks_like_text(p: Path) -> bool:
    """An HTML or plain-text body where an image should be: the server refused."""
    try:
        with open(p, 'rb') as f:
            head = f.read(256)
    except OSError:
        return False
    body = head.lstrip()[:64].lower()
    if body.startswith(b'<') or body.startswith(b'<!doctype') or body.startswith(b'<html'):
        return True
    # A refusal can also arrive as plain text ("403 Forbidden", "Request forbidden by
    # administrative rules") with no markup at all.
    try:
        text = head.decode('utf-8')
    except UnicodeDecodeError:
        return False
    if not text:
        return False
    printable = sum(1 for ch in text if ch.isprintable() or ch in '\r\n\t')
    return printable / len(text) >= 0.9


def _is_challenge_image(p: Path) -> bool:
    """A real image, but a tiny square one: the anti-bot challenge, not a register view.

    A small view is not enough on its own: a cropped or downscaled register page is small and
    still a view. The challenge is square and light, so both are asked for, and a file too heavy
    to be a challenge is never called one."""
    try:
        if p.stat().st_size > REFUSAL_MAX_BYTES:
            return False
    except OSError:
        return False
    try:
        from PIL import Image
    except Exception:
        return False
    try:
        with Image.open(p) as im:
            width, height = im.size
    except Exception:
        return False
    if not width or not height or max(width, height) > REFUSAL_MAX_PX:
        return False
    return min(width, height) / max(width, height) >= REFUSAL_SQUARE


def refusal(p: Path) -> str:
    """Return why the file is a refusal, or an empty string when it is a plausible view."""
    if _looks_like_text(p):
        return 'refused'
    if _is_challenge_image(p):
        return 'refused'
    return ''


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
            "file": p.name,
            "bytes": str(n),
            "ratio_to_median": f"{ratio:.3f}",
            "flag": refusal(p) or ("suspect_blank" if ratio < threshold else ""),
        })
    if not median:
        for row in out:
            if row["bytes"] != "0":
                row["flag"] = ""
                row["ratio_to_median"] = ""
    return out


def render_tsv(data: list[dict]) -> str:
    records = []

    class LFRecords:
        def write(self, record):
            records.append(record[:-2] + '\n')

    # CRLF makes csv quote either line-break character inside a name. The sink
    # retains LF record separators without touching quoted field contents.
    writer = csv.writer(LFRecords(), delimiter="\t", lineterminator="\r\n")
    writer.writerow(COLUMNS)
    writer.writerows([row[c] for c in COLUMNS] for row in data)
    return ''.join(records)


def write_private(path: Path, content: bytes) -> None:
    """Replace only a regular destination, without following links or exposing a partial report."""
    with contextlib.suppress(FileNotFoundError):
        if not stat.S_ISREG(path.lstat().st_mode):
            raise ValueError('unsafe viewmap destination')
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix='.viewmap-', suffix='.tmp')
    try:
        with open(fd, 'wb') as output:
            os.fchmod(output.fileno(), 0o600)
            output.write(content)
        os.replace(temporary, path)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(temporary)


def run(args, _client) -> int:
    folder = Path(args.folder)
    try:
        if not folder.is_dir():
            print('gwt-fetch viewmap: no such folder or folder inaccessible', file=sys.stderr)
            return 2  # invalid folder
        data = rows(folder, args.threshold)
        text = render_tsv(data)
        content = text.encode('utf-8')
    except (OSError, ValueError, csv.Error):
        print('gwt-fetch viewmap: cannot read views', file=sys.stderr)
        return 2
    try:
        if args.write:
            write_private(folder / 'viewmap.tsv', content)
    except (OSError, ValueError):
        print('gwt-fetch viewmap: cannot write local report', file=sys.stderr)
        return 2
    try:
        stream = getattr(sys.stdout, 'buffer', None)
        if stream is not None and sys.stdout is sys.__stdout__:
            remaining = memoryview(content)
            while remaining:
                written = os.write(sys.stdout.fileno(), remaining)
                if not written:
                    raise OSError('stdout accepted no bytes')
                remaining = remaining[written:]
        elif stream is None:
            sys.stdout.write(text)  # text-only streams supplied by Python callers
            sys.stdout.flush()
        else:
            stream.write(content)
            stream.flush()
    except (OSError, ValueError):
        print('gwt-fetch viewmap: cannot write stdout', file=sys.stderr)
        return 2
    refused = sum(1 for row in data if row["flag"] == "refused")
    flagged = sum(1 for row in data if row["flag"] == "suspect_blank")
    print(f'gwt-fetch viewmap: {len(data)} views, {flagged} below {args.threshold:.2f}x median', file=sys.stderr)
    if refused:
        print(f'gwt-fetch viewmap: {refused} refused (the server did not serve the view: '
              f'not blank, not read; fetch them again and never record a negative)', file=sys.stderr)
    return 0
