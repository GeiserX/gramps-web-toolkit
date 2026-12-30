"""Where a name or a year stands on a saved image, from Tesseract's word boxes.

Coordinates are pixels of the original image, ready for `gwt-fetch crop --box`. Tesseract is built for
print: on a manuscript register it misses most words, so no hit is never evidence of absence.
"""
from __future__ import annotations

import csv
import difflib
import io
import shutil
import subprocess
import sys
from pathlib import Path

from .crop import parse_box
from .names import fold

NEAR = 0.75


class Unreadable(RuntimeError):
    pass


def kind(wanted: str, found: str) -> str:
    """"exact", "near" or "" for a word read on the image. A year is only ever exact."""
    a, b = (fold(w).strip(".,;:!?()[]«»\"'") for w in (wanted, found))
    if not a or not b:
        return ""
    if a == b:
        return "exact"
    if len(a) >= 4 and not a.isdigit() and difflib.SequenceMatcher(None, a, b).ratio() >= NEAR:
        return "near"
    return ""


def matches(tsv: str, words, offset=(0, 0)):
    """(wanted, found, x, y, w, h, confidence, kind) for every Tesseract TSV word that matches."""
    for row in csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE):
        text = (row.get("text") or "").strip()
        for wanted in words:
            how = kind(wanted, text)
            if how:
                yield (wanted, text, int(row["left"]) + offset[0], int(row["top"]) + offset[1],
                       int(row["width"]), int(row["height"]), row["conf"], how)


def ocr(image: Path, lang: str, box=None, psm: int = 11) -> str:
    """Tesseract's words for an image, or for a box of it, with a page-segmentation mode.

    The default, 11, is sparse text: it finds a name or a year wherever it stands on a page. A printed cover is
    not sparse, it is one column of a few lines, and there mode 4 reads it where a finer mode returns nothing."""
    exe = shutil.which("tesseract")
    if not exe:
        raise Unreadable("tesseract is not installed (apt install tesseract-ocr tesseract-ocr-fra)")
    data, source = None, str(image.resolve())
    if box:
        try:
            from PIL import Image
        except ImportError:
            raise Unreadable("--box needs Pillow: pip install 'gramps-web-toolkit[crop]'") from None
        x, y, w, h = box
        with Image.open(image) as im:
            if x + w > im.width or y + h > im.height:
                raise Unreadable(f"box reaches past the {im.width}x{im.height} image")
            buf = io.BytesIO()
            im.crop((x, y, x + w, y + h)).save(buf, "PNG")
        data, source = buf.getvalue(), "stdin"
    done = subprocess.run([exe, source, "stdout", "-l", lang, "--psm", str(psm), "tsv"], input=data,
                          capture_output=True, timeout=300)
    if done.returncode:
        raise Unreadable(done.stderr.decode(errors="replace").strip() or "tesseract failed")
    return done.stdout.decode("utf-8", errors="replace")


def run(args) -> int:
    image = Path(args.image)
    try:
        if not image.is_file():
            raise Unreadable(f"no such file {image}")
        box = parse_box(args.box) if args.box else None
        hits = list(matches(ocr(image, args.lang, box), args.word, box[:2] if box else (0, 0)))
    except (Unreadable, OSError, subprocess.TimeoutExpired) as e:
        print(f"gwt-fetch locate: {e}", file=sys.stderr)
        return 2
    print("word\tread\tx\ty\tw\th\tconf\tmatch")
    for hit in hits:
        print("\t".join(map(str, hit)))
    if not hits:
        print("gwt-fetch locate: no hit; this is not proof of absence (handwriting is mostly unreadable to OCR)",
              file=sys.stderr)
    return 0 if hits else 1
