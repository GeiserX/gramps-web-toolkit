"""How readable a saved view is: sharpness, ink contrast and skew, measured, not guessed.

A reader who cannot see the page cannot say whether it was blank, empty or just unreadable. Three numbers
answer that before anyone spends a turn on it:

- `sharpness`, the variance of the image's Laplacian: a page that came back soft or rescaled sits low, a
  page with ink edges sits high. It says "fetch this view again", not "this view is blank".
- `ink_contrast`, the distance between the paper and the ink as the page's own grey levels give them, so a
  faded entry and a page photographed through a yellowed guard are told apart from a clean scan.
- `skew`, the rotation that makes the rows of ink line up, in degrees: a page a degree off reads worse than
  a clean one and a reader should know before blaming the hand.

Every number is a comparison of one view with its own folder, so the Laplacian response is centred on 128
(`offset=128` in the kernel) and therefore clipped at both ends: absolute sharpness is not a physical
quantity here, and only the order and the distance between views of the same folder mean anything.

The command reads local files and nothing else.
"""
from __future__ import annotations

import json
import sys

from pathlib import Path

BLUR_THRESHOLD = 120.0  # variance of the Laplacian below which a view is called soft
CONTRAST_THRESHOLD = 0.35  # paper-to-ink distance, 0..1, below which a view is called faint
SOFT_AGAINST_THE_FOLDER = 0.5  # a view this far below its own folder's median sharpness is soft too
MAX_SIDE = 900  # every measurement is taken on a copy no larger than this: the numbers stay comparable
SKEW_STEPS = (-3.0, -2.5, -2.0, -1.5, -1.0, -0.5, 0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0)
LAPLACIAN = (-1, -1, -1, -1, 8, -1, -1, -1, -1)
COLUMNS = ["file", "sharpness", "ink_contrast", "skew", "flag"]


def _load(p: Path):
    from PIL import Image
    with Image.open(p) as im:
        im = im.convert("L")
        im.thumbnail((MAX_SIDE, MAX_SIDE))
        return im.copy()


def _sharpness_of(im) -> float:
    from PIL import ImageFilter, ImageStat
    edges = im.filter(ImageFilter.Kernel((3, 3), LAPLACIAN, scale=1, offset=128))
    return round(float(ImageStat.Stat(edges).var[0]), 2)


def _contrast_of(im) -> float:
    """Paper minus ink over the full grey range, both taken from the page's own histogram.

    The paper is the 95th percentile and the ink the 5th, so one black speck or one white scratch does not
    decide the answer."""
    hist = im.histogram()
    total = sum(hist) or 1

    def percentile(share: float) -> int:
        target, seen = share * total, 0
        for level, count in enumerate(hist):
            seen += count
            if seen >= target:
                return level
        return 255

    paper, ink = percentile(0.95), percentile(0.05)
    return round(max(0, paper - ink) / 255, 3)


def _row_variance(im) -> float:
    """How strongly the rows of ink alternate: highest when the text lines are level."""
    width, height = im.size
    data = im.tobytes()  # one byte per pixel in L mode: no deprecation, and fast
    rows = [sum(data[y * width:(y + 1) * width]) for y in range(height)]
    if not rows:
        return 0.0
    mean = sum(rows) / len(rows)
    return sum((r - mean) ** 2 for r in rows) / len(rows)


def _skew_of(im) -> float:
    """The rotation, in degrees, that makes the rows of ink line up best. 0.0 when it cannot be measured."""
    best_angle, best_score = 0.0, -1.0
    for angle in SKEW_STEPS:
        turned = im.rotate(angle, resample=0, fillcolor=255) if angle else im
        score = _row_variance(turned)
        if score > best_score:
            best_angle, best_score = angle, score
    return best_angle


def sharpness(p: Path) -> float:
    """Variance of the Laplacian: the higher, the more edge there is to read."""
    try:
        return _sharpness_of(_load(p))
    except Exception:
        return 0.0


def ink_contrast(p: Path) -> float:
    """Paper minus ink over the full grey range, from the page's own percentiles."""
    try:
        return _contrast_of(_load(p))
    except Exception:
        return 0.0


def skew(p: Path) -> float:
    """The rotation, in degrees, that makes the rows of ink line up best."""
    try:
        return _skew_of(_load(p))
    except Exception:
        return 0.0


def median(values: list[float]) -> float:
    """The middle value, or the mean of the two middle ones: one rule for the rows and for the summary."""
    ordered = sorted(values)
    if not ordered:
        return 0.0
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2


def flag(sharp: float, contrast: float, blur_threshold: float, contrast_threshold: float,
         median_sharp: float = 0.0) -> str:
    """The one word a reader needs: `soft`, `faint`, both, or nothing.

    Softness is asked twice: against the threshold, and against the folder's own median, because one register
    scanned at a lower resolution is soft as a whole and that is not a fault of the view."""
    marks = []
    if sharp < blur_threshold or (median_sharp and sharp < median_sharp * SOFT_AGAINST_THE_FOLDER):
        marks.append("soft")
    if contrast < contrast_threshold:
        marks.append("faint")
    return "+".join(marks)


def rows(folder: Path, blur_threshold: float = BLUR_THRESHOLD,
         contrast_threshold: float = CONTRAST_THRESHOLD) -> list[dict]:
    from .viewmap import _files  # the same list viewmap reads: manifest.tsv first, then the folder
    measured = []  # (path, sharpness, contrast, skew) in the folder's own order; Nones when it is not an image
    for p in _files(folder):
        try:
            im = _load(p)
        except Exception:  # a refusal body or a file that is not an image at all: not a view to measure
            measured.append((p, None, None, None))
            continue
        measured.append((p, _sharpness_of(im), _contrast_of(im), _skew_of(im)))  # decoded once per file
    folder_median = median([item[1] for item in measured if item[1] is not None])
    out = []
    for p, sharp, contrast, turned in measured:
        if sharp is None:
            out.append({"file": p.name, "sharpness": "", "ink_contrast": "", "skew": "", "flag": "unreadable"})
            continue
        out.append({
            "file": p.name,
            "sharpness": f"{sharp:.2f}",
            "ink_contrast": f"{contrast:.3f}",
            "skew": f"{turned:.1f}",
            "flag": flag(sharp, contrast, blur_threshold, contrast_threshold, folder_median),
        })
    return out


def _summary(data: list[dict], blur_threshold: float, contrast_threshold: float) -> str:
    if not data:
        return "gwt-fetch quality: no views in the folder"
    soft = sum(1 for row in data if "soft" in row["flag"])
    faint = sum(1 for row in data if "faint" in row["flag"])
    unreadable = sum(1 for row in data if row["flag"] == "unreadable")
    readable = [row for row in data if row["flag"] != "unreadable"]
    worst = max((abs(float(row["skew"])) for row in readable), default=0.0)
    folder_median = median([float(row["sharpness"]) for row in readable])
    if not readable:
        return (f"gwt-fetch quality: {len(data)} files, none of them readable as an image "
                f"({unreadable} refused or unreadable): nothing to measure")
    return (f"gwt-fetch quality: {len(data)} views ({unreadable} unreadable), {soft} soft (sharpness below "
            f"{blur_threshold:g} or below {SOFT_AGAINST_THE_FOLDER:g}x the folder median, which is "
            f"{folder_median:.0f}), {faint} faint (ink contrast below {contrast_threshold:g}), "
            f"worst skew {worst:.1f} degrees")


def run(args, _client) -> int:
    folder = Path(args.folder)
    if not folder.is_dir():
        print(f"gwt-fetch quality: not a folder: {folder}", file=sys.stderr)
        return 2
    data = rows(folder, args.blur_threshold, args.contrast_threshold)
    text = "\t".join(COLUMNS) + "\n" + "".join("\t".join(row[c] for c in COLUMNS) + "\n" for row in data)
    if args.json:
        print(json.dumps(data, ensure_ascii=False))
    elif args.out:
        try:
            with open(args.out, "w", encoding="utf-8", newline="") as f:
                f.write(text)
        except OSError as exc:
            print(f"gwt-fetch quality: cannot write {args.out}: {exc}", file=sys.stderr)
            return 2
    else:
        sys.stdout.write(text)
    print(_summary(data, args.blur_threshold, args.contrast_threshold), file=sys.stderr)
    return 0
