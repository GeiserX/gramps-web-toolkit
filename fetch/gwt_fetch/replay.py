"""Replay: cut a folder's pieces again from their sources and say whether the same bytes come back.

A crop row records everything needed to make it again: the source file, the box in its pixels, the recipe in the
piece's name and the checksum of both the source and the piece. That is what makes a citation auditable — a
reader can take the row, cut the same box again, and hold the same bytes. This command does exactly that and
says, piece by piece, whether it did.

It checks three different things, because they fail for different reasons: the source still holds the pixels it
held (its checksum), the piece on disk is still the piece the row recorded (its checksum), and cutting the box
again gives the same bytes. When the bytes differ it compares the pixels, so a different encoder is told apart
from a different picture.

A piece cut from another piece is not replayed: its box is recorded in the root image's pixels, and the box of
its parent in its own. Saying so is the honest answer; guessing the parent's recipe is not. Offline; needs Pillow.
"""
from __future__ import annotations

import csv
import io
import re
import sys
from pathlib import Path

from . import crop
from .store import sha256_file

CROP_LABEL = re.compile(r"^crop (\d+),(\d+),(\d+),(\d+) of (\S+) sha256:([0-9a-f]{64})(?: (.*))?$")
TAG = re.compile(r"^_([cflsr])(.+)$")
KEYS = {"c": "contrast", "f": "flatten", "l": "levels", "s": "scale", "r": "rotate"}
STATUSES = ("same bytes", "same pixels, different bytes", "different pixels", "piece changed", "source changed",
            "no source", "not replayable")


def recipe_from_tag(tag: str) -> dict:
    """The recipe a piece's name carries, as `crop` reads it: `_c1.5_f2_l10-90` -> contrast, flatten, levels."""
    how: dict = {}
    for part in (tag or "").split("_"):
        if not part:
            continue
        m = TAG.match("_" + part)
        if not m:
            raise ValueError(f"{part!r} is not a recipe value")
        key, value = KEYS[m[1]], m[2]
        if key == "rotate":
            how[key] = int(value)
        elif key == "levels":
            how[key] = value.replace("-", ",", 1)
        else:
            how[key] = float(value)
    return how


def rows(folder: Path) -> list[dict]:
    """The crop rows of a folder's manifest, with the source, box and recipe each one records."""
    path = folder / "manifest.tsv"
    if not path.exists():
        raise ValueError(f"{folder} has no manifest.tsv")
    out = []
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f, delimiter="\t"):
            m = CROP_LABEL.match((row.get("label") or "").strip())
            if not m:
                continue
            x, y, w, h = (int(m[i]) for i in (1, 2, 3, 4))
            out.append({
                "file": (row.get("file") or "").strip(),
                "source": m[5],
                "box": (x, y, w, h),
                "source_sha": m[6],
                "recipe": recipe_from_tag(m[7] or ""),
                "sha256": (row.get("sha256") or "").strip(),
                "root_pixels": "#xywh=" in (row.get("image_url") or ""),
            })
    return out


def same_pixels(a: bytes, b: bytes) -> bool:
    """True when two images hold the same picture, whatever their bytes say."""
    try:
        from PIL import Image
    except ImportError:
        return False
    try:
        with Image.open(io.BytesIO(a)) as one, Image.open(io.BytesIO(b)) as two:
            one, two = one.convert("RGB"), two.convert("RGB")
            return one.size == two.size and one.tobytes() == two.tobytes()
    except Exception:
        return False


def check(folder: Path, row: dict, cut_from_piece: bool) -> tuple[str, str]:
    """The status of one piece and the words for it."""
    piece = folder / row["file"]
    source = folder / row["source"]
    if not piece.is_file():
        return "piece changed", "the piece is not in the folder"
    if row["sha256"] and sha256_file(piece) != row["sha256"]:
        return "piece changed", "the file is not the piece the row recorded"
    if cut_from_piece:
        return "not replayable", "cut from a piece: its box is in the root image's pixels"
    if not source.is_file():
        return "no source", f"the source {row['source']} is not in the folder"
    if sha256_file(source) != row["source_sha"]:
        return "source changed", "the source no longer holds the pixels the row recorded"
    from PIL import Image
    with Image.open(source) as im:
        im.load()
        x, y, w, h = row["box"]
        if x + w > im.width or y + h > im.height:
            return "source changed", "the box reaches past the source as it is now"
        made = crop.piece_bytes(im, (x, y, w, h), row["recipe"])
    if made == piece.read_bytes():
        return "same bytes", ""
    return ("same pixels, different bytes", "the same picture, written by another encoder") if same_pixels(
        made, piece.read_bytes()) else ("different pixels", "cutting the box again gives another picture")


def replay(folder: str) -> list[dict]:
    """Every crop row of a folder, checked against a fresh cut of its own source."""
    path = Path(folder)
    crops = rows(path)
    from_piece = {row["file"] for row in crops}
    out = []
    for row in crops:
        status, why = check(path, row, row["source"] in from_piece)
        out.append({"file": row["file"], **({"why": why} if why else {}), "status": status})
    return out


def run(args, _client) -> int:
    """Offline: the client the other commands share is not used."""
    try:
        from PIL import Image  # noqa: F401
    except ImportError:
        print("gwt-fetch replay needs Pillow: pip install 'gramps-web-toolkit[crop]' (or pip install Pillow)",
              file=sys.stderr)
        return 2
    try:
        results = replay(args.dir)
    except (OSError, ValueError, csv.Error) as e:
        print(f"gwt-fetch replay: {e}", file=sys.stderr)
        return 2
    if not results:
        print("gwt-fetch replay: the folder records no piece cut by crop", file=sys.stderr)
        return 2
    for row in results:
        print(f"{row['status']:<28} {row['file']}{'  ' + row['why'] if row.get('why') else ''}")
    bad = [row for row in results if row["status"] not in ("same bytes", "not replayable")]
    counted = [row for row in results if row["status"] != "not replayable"]
    print(f"replayed {len(counted) - len(bad)} of {len(counted)} pieces byte for byte"
          + (f"; {len(results) - len(counted)} not replayable" if len(results) != len(counted) else ""))
    return 0 if not bad else 1
