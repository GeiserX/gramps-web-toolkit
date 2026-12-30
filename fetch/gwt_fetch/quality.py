"""How readable a saved view is: sharpness, ink contrast and skew, measured, not guessed.

A reader who cannot see the page cannot say whether it was blank, empty or just unreadable. Three numbers
answer that before anyone spends a turn on it:

- `sharpness`, the variance of the image's Laplacian: a page that came back soft or rescaled sits low, a
  page with ink edges sits high. It says "fetch this view again", not "this view is blank".
- `ink_contrast`, the distance between the paper and the ink as the page's own grey levels give them, so a
  faded entry and a page photographed through a yellowed guard are told apart from a clean scan.
- `skew`, the rotation that makes the rows of ink line up, in degrees: a page a degree off reads worse than
  a clean one and a reader should know before blaming the hand.
- `px_per_line`, the distance between two lines of text in the pixels the file was saved in: it says whether
  the page can be read at all, before a reader spends a turn on a page of 9 px type.

`--report` turns the same measurements into one row per folder, so a lane compares three folders and decides
which to open instead of opening three hundred images.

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
LINE_PEAK_SHARE = 0.2  # a row this dark, against the darkest row of the page, may be the middle of a line
LINE_MIN_PITCH = 4  # two lines closer together than this many pixels are one line
COLUMNS = ["file", "sharpness", "ink_contrast", "skew", "px_per_line", "flag"]
REPORT_COLUMNS = ["folder", "views", "unreadable", "px_per_line", "sharpness", "ink_contrast", "skew",
                  "soft", "faint"]


def _load_measured(p: Path):
    """The copy every measurement is taken on, and the factor that takes it back to the file's own pixels."""
    from PIL import Image
    with Image.open(p) as im:
        im = im.convert("L")
        original = im.height
        im.thumbnail((MAX_SIDE, MAX_SIDE))
        copy = im.copy()
    return copy, (original / copy.height if copy.height else 1.0)


def _load(p: Path):
    return _load_measured(p)[0]


def _sharpness_of(im) -> float:
    from PIL import ImageFilter, ImageStat
    edges = im.filter(ImageFilter.Kernel((3, 3), LAPLACIAN, scale=1, offset=128))
    return round(float(ImageStat.Stat(edges).var[0]), 2)


def contrast_of(im) -> float:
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
        return contrast_of(_load(p))
    except Exception:
        return 0.0


def skew(p: Path) -> float:
    """The rotation, in degrees, that makes the rows of ink line up best."""
    try:
        return _skew_of(_load(p))
    except Exception:
        return 0.0


def _ink_rows(im) -> list[int]:
    """How much ink each row of the page carries: paper is 0 and a fully black row is the page's width."""
    width, height = im.size
    data = im.tobytes()  # one byte per pixel in L mode
    return [255 * width - sum(data[y * width:(y + 1) * width]) for y in range(height)]


def line_pitch(im) -> float:
    """The distance between two lines of text, in pixels of the image given. 0.0 when there are not two.

    The rows of ink are grouped into bands, one band per line of text, and the pitch is the median distance
    between two band centres: a page with a title, a gap and a body of text gives the body's pitch, which is
    the one a reader needs, and the two edges of one thick stroke stay in one band."""
    profile = _ink_rows(im)
    if len(profile) < 2 * LINE_MIN_PITCH:
        return 0.0
    last = len(profile) - 1
    smooth = [(profile[max(0, y - 1)] + profile[y] + profile[min(last, y + 1)]) / 3 for y in range(len(profile))]
    darkest = max(smooth)
    if darkest <= 0:
        return 0.0
    floor = darkest * LINE_PEAK_SHARE
    bands: list[list[int]] = []
    for y, value in enumerate(smooth):
        if value < floor:
            continue  # a row with almost no ink in it is paper between two lines, not a line
        if bands and y - bands[-1][1] <= 1:
            bands[-1][1] = y
        else:
            bands.append([y, y])
    merged: list[list[int]] = []
    for band in bands:  # two strokes closer than a line is one line of ink
        if merged and band[0] - merged[-1][1] < LINE_MIN_PITCH:
            merged[-1][1] = band[1]
        else:
            merged.append(band)
    if len(merged) < 2:
        return 0.0
    centres = [(start + end) / 2 for start, end in merged]
    return median([b - a for a, b in zip(centres, centres[1:])])


def px_per_line(p: Path) -> float:
    """Pixels per line of text in the file as it was saved, measured on the copy `quality` reads."""
    try:
        im, scale = _load_measured(p)
    except Exception:
        return 0.0
    pitch = line_pitch(im)
    return round(pitch * scale, 1) if pitch else 0.0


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
    measured = []  # (path, sharpness, contrast, skew, px per line) in the folder's own order; Nones when it is not an image
    for p in _files(folder):
        try:
            im, scale = _load_measured(p)
        except Exception:  # a refusal body or a file that is not an image at all: not a view to measure
            measured.append((p, None, None, None, None))
            continue
        measured.append((p, _sharpness_of(im), contrast_of(im), _skew_of(im),  # decoded once per file
                         round(line_pitch(im) * scale, 1)))
    folder_median = median([item[1] for item in measured if item[1] is not None])
    out = []
    for p, sharp, contrast, turned, pitch in measured:
        if sharp is None:
            out.append({"file": p.name, "sharpness": "", "ink_contrast": "", "skew": "", "px_per_line": "",
                        "flag": "unreadable"})
            continue
        out.append({
            "file": p.name,
            "sharpness": f"{sharp:.2f}",
            "ink_contrast": f"{contrast:.3f}",
            "skew": f"{turned:.1f}",
            "px_per_line": f"{pitch:.1f}" if pitch else "",
            "flag": flag(sharp, contrast, blur_threshold, contrast_threshold, folder_median),
        })
    return out


def folder_row(folder: Path, blur_threshold: float = BLUR_THRESHOLD,
               contrast_threshold: float = CONTRAST_THRESHOLD) -> dict:
    """One line for a whole folder: the numbers a lane needs to decide whether to open it at all.

    The medians are the folder's own, so a register scanned soft as a whole shows it in one number instead of
    in three hundred rows, and `px_per_line` is the median distance between two lines, which is what decides
    whether the acts in it can be read."""
    data = rows(folder, blur_threshold, contrast_threshold)
    readable = [row for row in data if row["flag"] != "unreadable"]
    pitches = [float(row["px_per_line"]) for row in readable if row["px_per_line"]]
    return {
        "folder": folder.name or str(folder),
        "views": str(len(data)),
        "unreadable": str(len(data) - len(readable)),
        "px_per_line": f"{median(pitches):.1f}" if pitches else "",
        "sharpness": f"{median([float(row['sharpness']) for row in readable]):.0f}" if readable else "",
        "ink_contrast": f"{median([float(row['ink_contrast']) for row in readable]):.3f}" if readable else "",
        "skew": f"{max((abs(float(row['skew'])) for row in readable), default=0.0):.1f}" if readable else "",
        "soft": str(sum(1 for row in readable if "soft" in row["flag"])),
        "faint": str(sum(1 for row in readable if "faint" in row["flag"])),
    }


def _report_summary(data: list[dict]) -> str:
    if not data:
        return "gwt-fetch quality: no folders"
    views = sum(int(row["views"]) for row in data)
    unreadable = sum(int(row["unreadable"]) for row in data)
    soft = sum(int(row["soft"]) for row in data)
    faint = sum(int(row["faint"]) for row in data)
    measured = [(float(row["px_per_line"]), row["folder"]) for row in data if row["px_per_line"]]
    head = (f"gwt-fetch quality: {len(data)} folders, {views} views ({unreadable} unreadable), "
            f"{soft} soft, {faint} faint")
    if not measured:
        return head + "; no line pitch measured in any of them"
    pitch, where = min(measured)
    return head + f"; the tightest folder is {pitch:.1f} px per line, in {where}"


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
    folders = args.folder if isinstance(args.folder, (list, tuple)) else [args.folder]
    folders = [f for f in folders if f] or ["."]
    for name in folders:
        if not Path(name).is_dir():
            print(f"gwt-fetch quality: not a folder: {name}", file=sys.stderr)
            return 2
    if getattr(args, "report", False):
        return _run_report(args, folders)
    if len(folders) > 1:
        print("gwt-fetch quality: one folder at a time, or --report for one row per folder", file=sys.stderr)
        return 2
    folder = Path(folders[0])
    data = rows(folder, args.blur_threshold, args.contrast_threshold)
    text = "\t".join(COLUMNS) + "\n" + "".join("\t".join(row[c] for c in COLUMNS) + "\n" for row in data)
    if args.json:
        print(json.dumps(data, ensure_ascii=False))
    elif args.out:
        if not _write(args.out, text):
            return 2
    else:
        sys.stdout.write(text)
    print(_summary(data, args.blur_threshold, args.contrast_threshold), file=sys.stderr)
    return 0


def _write(out: str, text: str) -> bool:
    try:
        with open(out, "w", encoding="utf-8", newline="") as f:
            f.write(text)
    except OSError as exc:
        print(f"gwt-fetch quality: cannot write {out}: {exc}", file=sys.stderr)
        return False
    return True


def _run_report(args, folders: list[str]) -> int:
    data = [folder_row(Path(name), args.blur_threshold, args.contrast_threshold) for name in folders]
    text = "\t".join(REPORT_COLUMNS) + "\n" + "".join(
        "\t".join(row[c] for c in REPORT_COLUMNS) + "\n" for row in data)
    if args.json:
        print(json.dumps(data, ensure_ascii=False))
    elif args.out:
        if not _write(args.out, text):
            return 2
    else:
        sys.stdout.write(text)
    print(_report_summary(data), file=sys.stderr)
    return 0
