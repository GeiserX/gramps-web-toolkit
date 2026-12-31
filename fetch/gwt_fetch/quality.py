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
PAPER_SHARE = 0.95  # nine pixels in twenty of a page are its paper: the light end of the page is where it sits
LINE_FLOOR_SHARE = 0.35  # a row this far from the page's quiet rows towards its darkest carries a line
LINE_MIN_PITCH = 4  # two lines closer together than this many pixels are one line
INK_SHARE_FLOOR = 0.001  # a view with less ink than this share of its pixels is a plate, not a page to read
SKEW_PITCH_MAX = 1.0  # a page this far off level does not give a line pitch to trust
SKEW_AT_LIMIT = 2.0  # at or beyond this the page is at the edge of the search (steps of half a degree to 3.0),
# so the number may be smaller than the tilt: it is named as at the limit instead of passed off as a measurement
COVER_SHARE = 0.05  # below this share of ink the page holds a title or a stamp, and its sharpness is read on it
COLUMNS = ["file", "sharpness", "ink_contrast", "skew", "px_per_line", "flag"]
PICK_COLUMNS = ["a", "b", "keep", "why"]
PICK_SHARPNESS = 0.05  # two downloads this close in sharpness are told apart by their ink contrast
SHA_COLUMNS = ["sha256", "source", "fetched_at"]
FORMAT_COLUMNS = ["file", "choice", "png_bytes", "jpeg_bytes", "why"]
JPEG_QUALITY = 90  # the quality the comparison encodes at: the one a reader would keep
REPORT_COLUMNS = ["folder", "views", "unreadable", "blank", "px_per_line", "pitch_unreliable", "sharpness",
                  "ink_contrast", "skew", "soft", "faint"]
REGION_COLUMNS = ["regions", "worst"]
REGIONS = ("top-left", "top-right", "bottom-left", "bottom-right")
WEAK_QUARTER = 0.6  # a quarter this far below the median of the page's four quarters is the one to fetch again
STRIP_COUNT = 8  # bands a page is cut into to find the one that came back soft
WEAK_STRIP = 0.7  # a band this far below the median of the page's bands is soft too
STRIP_MARGIN = 0.25  # a strip is widened by this share of its own height at each end, to keep the entry whole
STRIP_COLUMNS = ["file", "x0", "y0", "x1", "y1", "height_share", "why"]


def exif_turned(p: Path) -> bool:
    """True when the file carries an EXIF orientation that a viewer would apply: the page is stored on its side."""
    from PIL import Image
    try:
        with Image.open(p) as im:
            return int(im.getexif().get(274, 1) or 1) != 1
    except Exception:
        return False


def _load_measured(p: Path):
    """The copy every measurement is taken on, and the factor that takes it back to the file's own pixels.

    The copy is turned the way a viewer turns it: a photograph saved on its side carries the rotation in its
    EXIF and the pixels are still sideways, so measuring them untouched would describe a page nobody sees."""
    from PIL import Image, ImageOps
    with Image.open(p) as im:
        im = ImageOps.exif_transpose(im)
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


def _percentile(hist, total: int, share: float) -> int:
    """The grey level under which that share of the page sits."""
    target, seen = share * total, 0
    for level, count in enumerate(hist):
        seen += count
        if seen >= target:
            return level
    return 255


def contrast_of(im) -> float:
    """Paper minus ink over the full grey range, both taken from the page's own histogram.

    The paper is the 95th percentile and the ink the 5th, so one black speck or one white scratch does not
    decide the answer."""
    hist = im.histogram()
    total = sum(hist) or 1
    paper, ink = _percentile(hist, total, 0.95), _percentile(hist, total, 0.05)
    return round(max(0, paper - ink) / 255, 3)


def ink_box(im):
    """The box that holds the ink of a page, so a page with a title on it is measured on the title and not on the
    white around it: a crisp cover is not soft for being almost empty."""
    mask = im.point(lambda level: 255 if level < 128 else 0)
    return mask.getbbox()


def ink_share_of(im) -> float:
    """The share of the page that is ink: the pixels darker than the middle between the page's own ink and
    paper. A plate the viewer serves between two registers, and a cover with a title on it, both come out here
    with almost nothing, and neither is a page a reader has to look at."""
    hist = im.histogram()
    total = sum(hist) or 1
    middle = (_percentile(hist, total, 0.95) + _percentile(hist, total, 0.05)) / 2
    return round(sum(count for level, count in enumerate(hist) if level < middle) / total, 4)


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
    """How much ink each row of the page carries, measured against the paper of that same row.

    The paper of a row is the light end of its own pixels (one in twenty is lighter), so the row's shade cancels
    out: a row of plain paper is 0 whether the page is white, grey or dark, and a line of text is how far its
    strokes sit below that paper. A rule that runs down the whole page adds the same small amount to every row
    instead of hiding the lines. A page whose paper is darker than its ink needs no turning round: the paper of
    its rows is the light end of them, so its lines group into bands either way and the distance between them is
    the same."""
    width, height = im.size
    data = im.tobytes()  # one byte per pixel in L mode
    hist = im.histogram()
    page_paper = _percentile(hist, sum(hist), PAPER_SHARE)  # the page's own light end, for a row that is all ink
    rows = []
    for y in range(height):
        row = data[y * width:(y + 1) * width]
        row_paper = sorted(row)[width * 95 // 100]
        # a row that is nearly all ink has no paper of its own, so the page's paper answers for it
        paper = row_paper if row_paper * 2 >= page_paper else page_paper
        below = [value for value in row if value < paper]
        rows.append(paper * len(below) - sum(below))
    return rows


def _ink_floor(profile: list[float]) -> float:
    """The ink a row must carry to be part of a line: a third of the way up from the page's quietest rows.

    A clean page has rows of bare paper at zero and the floor lands well above them; a grey photograph of a page
    has no zero at all, and a share of the darkest row would leave every row above the floor, so the whole page
    would be one band and no line pitch. Taking the quiet tenth of the rows as the floor's foot measures both."""
    if not profile:
        return 0.0
    ordered = sorted(profile)
    quiet = ordered[len(ordered) // 10]
    darkest = ordered[-1]
    if darkest <= quiet:
        return 0.0
    return quiet + (darkest - quiet) * LINE_FLOOR_SHARE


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
    floor = _ink_floor(smooth)
    if floor <= 0:
        return 0.0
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


def region_contrast(im) -> list[float]:
    """Paper-to-ink distance of each quarter of the page: where the writing still stands out, and where it does not."""
    width, height = im.size
    boxes = ((0, 0, width // 2, height // 2), (width // 2, 0, width, height // 2),
             (0, height // 2, width // 2, height), (width // 2, height // 2, width, height))
    return [contrast_of(im.crop(box)) for box in boxes]


def illegible(quarters: list[float], contrast_threshold: float) -> bool:
    """No quarter of the page reaches the contrast threshold: there is nothing to read anywhere, so the view has to
    be fetched again rather than read harder."""
    return bool(quarters) and max(quarters) < contrast_threshold


def region_sharpness(im) -> list[float]:
    """Sharpness of each quarter of the page, in the order of `REGIONS`.

    A page is rarely soft all over: it is soft where the lens was, or where a fold stood up, and the number for the
    whole page hides that. The quarters are measured the way the page is, so the four numbers compare with each other
    and not with another view's."""
    width, height = im.size
    boxes = ((0, 0, width // 2, height // 2), (width // 2, 0, width, height // 2),
             (0, height // 2, width // 2, height), (width // 2, height // 2, width, height))
    return [_sharpness_of(im.crop(box)) for box in boxes]


def worst_quarter(quarters: list[float]) -> str:
    """The quarter a reader should look at again, or empty when none of them stands below the page's own median."""
    middle = median(quarters)
    if not middle:
        return ""
    lowest = min(range(len(quarters)), key=lambda i: quarters[i])
    if quarters[lowest] < middle * WEAK_QUARTER:
        return REGIONS[lowest]
    return ""


def redo_strip(p: Path, strips: int = STRIP_COUNT) -> dict:
    """The pixel box of the one strip of a page that came back soft, in the file's own pixels.

    Fetching a whole view again to fix a band of it costs a full download and, worse, loses the rest of the page the
    reader had already got right. The soft part is where the lens was or where a fold stood up, and it is a band
    across the page, so the page is cut into `strips` bands, each measured the way the page is. The softest band, and
    the bands next to it that are soft too, become one box; it is widened a little at both ends so the entry that
    straddles the edge is not cut in half.

    A band that carries almost no ink has no edges to lose, so it is not judged: the foot of a page whose text stops
    halfway would otherwise be the softest strip on every view.

    The box is in the file's own pixels, so it can be handed straight to a crop of the original download. A page
    whose bands are all alike has no strip to redo and says so."""
    copy, factor = _load_measured(p)
    width, height = copy.size
    band = max(1, height // strips)
    boxes = [(0, top, width, min(height, top + band)) for top in range(0, height, band)][:strips]
    measured = [_sharpness_of(copy.crop(box)) for box in boxes]
    inks = [ink_share_of(copy.crop(box)) for box in boxes]
    ink_floor = median(inks) * 0.5  # a band with less ink than this than the page carries is not judged
    judged = [i for i, ink in enumerate(inks) if ink >= ink_floor]
    middle = median([measured[i] for i in judged])
    row = {"file": p.name, "x0": "", "y0": "", "x1": "", "y1": "", "height_share": "",
           "why": "no strip stands below the rest of the page: the whole view is as good as it gets"}
    if not judged or not middle:
        return row
    lowest = min(judged, key=lambda i: measured[i])
    if measured[lowest] >= middle * WEAK_STRIP:
        return row
    first = last = lowest
    while first > 0 and first - 1 in judged and measured[first - 1] < middle * WEAK_STRIP:
        first -= 1
    while last < len(measured) - 1 and last + 1 in judged and measured[last + 1] < middle * WEAK_STRIP:
        last += 1
    top = boxes[first][1]
    bottom = boxes[last][3]
    margin = int((bottom - top) * STRIP_MARGIN)
    top = max(0, top - margin)
    bottom = min(height, bottom + margin)
    row.update({
        "x0": "0", "y0": str(int(round(top * factor))), "x1": str(int(round(width * factor))),
        "y1": str(int(round(bottom * factor))),
        "height_share": f"{(bottom - top) / height:.2f}",
        "why": f"strip {first + 1}-{last + 1} of {len(measured)} is soft ({measured[lowest]:.0f} against "
               f"{middle:.0f} for the page): fetch only this box again",
    })
    return row


def flag(sharp: float, contrast: float, blur_threshold: float, contrast_threshold: float,
         median_sharp: float = 0.0, ink_share: float = 1.0, turned: float = 0.0, pitch: float = 1.0,
         quarters: list[float] | None = None) -> str:
    """The one word a reader needs: `blank`, `soft`, `faint`, `pitch?`, in any combination, or nothing.

    A view with almost no ink is a plate the viewer served, not a page: it is not called soft, because a plate
    has no edges to be soft about, and it is not called faint, because it has no ink to be faint. Softness is
    asked twice, against the threshold and against the folder's own median, because one register scanned at a
    lower resolution is soft as a whole and that is not a fault of the view. `pitch?` says the line pitch is
    not a measurement to use: the page is off level enough for the rows of ink to smear, or the rows did not
    group into two lines at all, and a page that cannot give a pitch is not a page of large type."""
    if ink_share < INK_SHARE_FLOOR:
        return "blank"
    marks = []
    if sharp < blur_threshold or (median_sharp and sharp < median_sharp * SOFT_AGAINST_THE_FOLDER):
        marks.append("soft")
    if contrast < contrast_threshold:
        # una pagina floja se lee donde la tinta aguanta; si no aguanta en ningun cuarto, no hay nada que leer
        marks.append("illegible" if illegible(quarters or [], contrast_threshold) else "faint")
    if abs(turned) >= SKEW_PITCH_MAX or not pitch:
        marks.append("pitch?")
    return "+".join(marks)


def pick(a: Path, b: Path) -> dict:
    """Which of two downloads of the same view to keep, and why.

    Two fetches of one view are rarely identical: a server that served a rescaled copy, a connection that dropped a
    band, a viewer that answered a different zoom. The sharper one is the one to keep, because softness cannot be
    recovered and contrast can be stretched; when they are within PICK_SHARPNESS of each other the ink contrast
    decides, which is the case of two sharp fetches of different quality."""
    first, second = _load_measured(a)[0], _load_measured(b)[0]
    sharp_a, sharp_b = _sharpness_of(first), _sharpness_of(second)
    contrast_a, contrast_b = contrast_of(first), contrast_of(second)
    if abs(sharp_a - sharp_b) <= max(sharp_a, sharp_b) * PICK_SHARPNESS:
        keep = "a" if contrast_a >= contrast_b else "b"
        why = (f"sharpness within {PICK_SHARPNESS:.0%} of each other, so the higher ink contrast decides "
               f"({contrast_a:.3f} against {contrast_b:.3f})")
    else:
        keep = "a" if sharp_a > sharp_b else "b"
        why = (f"the sharper view ({sharp_a:.0f} against {sharp_b:.0f}): softness cannot be recovered and "
               f"contrast can be stretched")
    return {"a": a.name, "b": b.name, "keep": keep, "why": why,
            "a_sharpness": f"{sharp_a:.2f}", "b_sharpness": f"{sharp_b:.2f}",
            "a_ink_contrast": f"{contrast_a:.3f}", "b_ink_contrast": f"{contrast_b:.3f}"}
def sha256_of(p: Path) -> str:
    """The hash of the bytes as they are on disk now: what a reader of the manifest can compare against."""
    import hashlib
    digest = hashlib.sha256()
    with open(p, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def manifest_rows(folder: Path) -> dict:
    """The folder's manifest by file name, when it has one: the row that says what was fetched and when."""
    import csv
    path = folder / "manifest.tsv"
    if not path.is_file():
        return {}
    with open(path, newline="", encoding="utf-8") as f:
        return {row["file"]: row for row in csv.DictReader(f, delimiter="\t") if row.get("file")}


def provenance(folder: Path) -> dict:
    """For each file the manifest knows: its hash now, where it came from, when, and whether the bytes still match.

    The manifest records the hash of what was fetched. Recomputing it is the only way to know that the file a
    reader is about to read is the file that was downloaded, and not one a run, a resize or a hand has replaced."""
    out = {}
    for name, row in manifest_rows(folder).items():
        path = folder / name
        if not path.is_file():
            continue
        current = sha256_of(path)
        recorded = (row.get("sha256") or "").strip()
        out[name] = {"sha256": current[:12], "source": row.get("image_url", ""),
                     "fetched_at": row.get("fetched_at", ""),
                     "changed": bool(recorded) and recorded != current}
    return out
def preferred_format(p: Path, jpeg_quality: int = JPEG_QUALITY) -> dict:
    """Which format to keep a view in, measured by encoding it both ways and comparing the bytes.

    A page of writing is flat: large areas of one paper level, strokes with hard edges, few distinct greys. That is
    what PNG compresses well and what JPEG spends its bits on, and the other way round for a photographed page with
    grain. So the answer is not a rule about documents but two encodings of this file, which is the only evidence
    that cannot be wrong about it."""
    import io
    from PIL import Image
    with Image.open(p) as im:
        page = im.convert("L") if im.mode not in ("L", "RGB") else im.copy()
    png = io.BytesIO()
    page.save(png, "PNG", optimize=True)
    jpeg = io.BytesIO()
    page.save(jpeg, "JPEG", quality=jpeg_quality)
    png_size, jpeg_size = len(png.getvalue()), len(jpeg.getvalue())
    choice = "png" if png_size <= jpeg_size else "jpeg"
    why = (f"PNG {png_size} bytes against JPEG {jpeg_size} at quality {jpeg_quality}: "
           f"{'flat writing compresses without loss' if choice == 'png' else 'grain and tone cost PNG more than JPEG'}")
    return {"file": p.name, "choice": choice, "png_bytes": str(png_size), "jpeg_bytes": str(jpeg_size),
            "why": why}


def rows(folder: Path, blur_threshold: float = BLUR_THRESHOLD,
         contrast_threshold: float = CONTRAST_THRESHOLD, regions: bool = False,
         sha: bool = False) -> list[dict]:
    from .viewmap import _files  # the same list viewmap reads: manifest.tsv first, then the folder
    measured = []  # (path, sharpness, contrast, skew, px per line, ink share, sharp quarters, contrast quarters); Nones when it is not an image
    for p in _files(folder):
        try:
            im, scale = _load_measured(p)
        except Exception:  # a refusal body or a file that is not an image at all: not a view to measure
            measured.append((p, None, None, None, None, None, None, None))
            continue
        share = ink_share_of(im)
        sharp = _sharpness_of(im)
        if share < COVER_SHARE:  # a title or a stamp: measured where its ink is, not on the white around it
            box = ink_box(im)
            if box and box[2] - box[0] > 2 and box[3] - box[1] > 2:
                sharp = _sharpness_of(im.crop(box))
        sharp_quarters = region_sharpness(im) if regions else None
        measured.append((p, sharp, contrast_of(im), _skew_of(im),  # decoded once per file
                         round(line_pitch(im) * scale, 1), share, sharp_quarters, region_contrast(im)))
    folder_median = median([item[1] for item in measured if item[1] is not None])
    prov = provenance(folder) if sha else {}
    out = []
    for p, sharp, contrast, turned, pitch, share, sharp_quarters, contrast_quarters in measured:
        if sharp is None:
            row = {"file": p.name, "sharpness": "", "ink_contrast": "", "skew": "", "px_per_line": "",
                   "flag": "unreadable"}
            if regions:
                row["regions"], row["worst"] = "", ""
            if sha:
                row["sha256"], row["source"], row["fetched_at"] = "", "", ""
            out.append(row)
            continue
        at_limit = abs(turned) >= SKEW_AT_LIMIT
        marks = flag(sharp, contrast, blur_threshold, contrast_threshold, folder_median, share, turned,
                     pitch, contrast_quarters)
        if at_limit and "blank" not in marks:  # el numero es el borde de la busqueda, no una medida: se dice
            marks = "+".join([m for m in (marks, "skew at limit") if m])
        if exif_turned(p):
            marks = "+".join([m for m in (marks, "exif turned") if m])
        row = {
            "file": p.name,
            "sharpness": f"{sharp:.2f}",
            "ink_contrast": f"{contrast:.3f}",
            "skew": f"{turned:.1f}",
            "px_per_line": f"{pitch:.1f}" if pitch else "",
            "flag": marks,
        }
        if regions:
            row["regions"] = " ".join(f"{q:.0f}" for q in sharp_quarters) if sharp_quarters else ""
            row["worst"] = worst_quarter(sharp_quarters) if sharp_quarters else ""
        if sha:
            seen = prov.get(p.name, {})
            row["sha256"], row["source"], row["fetched_at"] = (seen.get("sha256", ""), seen.get("source", ""),
                                                              seen.get("fetched_at", ""))
            if seen.get("changed"):
                row["flag"] = f"{row['flag']}+changed" if row["flag"] else "changed"
        out.append(row)
    return out


def folder_row(folder: Path, blur_threshold: float = BLUR_THRESHOLD,
               contrast_threshold: float = CONTRAST_THRESHOLD) -> dict:
    """One line for a whole folder: the numbers a lane needs to decide whether to open it at all.

    The medians are the folder's own, so a register scanned soft as a whole shows it in one number instead of
    in three hundred rows, and `px_per_line` is the median distance between two lines, which is what decides
    whether the acts in it can be read."""
    data = rows(folder, blur_threshold, contrast_threshold)
    unreadable = [row for row in data if row["flag"] == "unreadable"]
    plates = [row for row in data if row["flag"] == "blank"]
    pages = [row for row in data if row["flag"] not in ("unreadable", "blank")]
    pitches = [float(row["px_per_line"]) for row in pages if row["px_per_line"] and "pitch?" not in row["flag"]]
    return {
        "folder": folder.name or str(folder),
        "views": str(len(data)),
        "unreadable": str(len(unreadable)),
        "blank": str(len(plates)),
        "px_per_line": f"{median(pitches):.1f}" if pitches else "",
        "pitch_unreliable": str(sum(1 for row in pages if "pitch?" in row["flag"] or not row["px_per_line"])),
        "sharpness": f"{median([float(row['sharpness']) for row in pages]):.0f}" if pages else "",
        "ink_contrast": f"{median([float(row['ink_contrast']) for row in pages]):.3f}" if pages else "",
        "skew": f"{max((abs(float(row['skew'])) for row in pages), default=0.0):.1f}" if pages else "",
        "soft": str(sum(1 for row in pages if "soft" in row["flag"])),
        "faint": str(sum(1 for row in pages if "faint" in row["flag"])),
    }


def _report_summary(data: list[dict]) -> str:
    if not data:
        return "gwt-fetch quality: no folders"
    views = sum(int(row["views"]) for row in data)
    unreadable = sum(int(row["unreadable"]) for row in data)
    plates = sum(int(row["blank"]) for row in data)
    soft = sum(int(row["soft"]) for row in data)
    faint = sum(int(row["faint"]) for row in data)
    unreliable = sum(int(row["pitch_unreliable"]) for row in data)
    measured = [(float(row["px_per_line"]), row["folder"]) for row in data if row["px_per_line"]]
    head = (f"gwt-fetch quality: {len(data)} folders, {views} views ({unreadable} unreadable, {plates} plates), "
            f"{soft} soft, {faint} faint, {unreliable} with no pitch to trust")
    if not measured:
        return head + "; no line pitch measured in any of them"
    pitch, where = min(measured)
    return head + f"; the tightest folder is {pitch:.1f} px per line, in {where}"


def _summary(data: list[dict], blur_threshold: float, contrast_threshold: float,
             regions: bool = False) -> str:
    if not data:
        return "gwt-fetch quality: no views in the folder"
    soft = sum(1 for row in data if "soft" in row["flag"])
    faint = sum(1 for row in data if "faint" in row["flag"])
    blind = sum(1 for row in data if "illegible" in row["flag"])
    unreadable = sum(1 for row in data if row["flag"] == "unreadable")
    readable = [row for row in data if row["flag"] != "unreadable"]
    worst = max((abs(float(row["skew"])) for row in readable), default=0.0)
    folder_median = median([float(row["sharpness"]) for row in readable])
    if not readable:
        return (f"gwt-fetch quality: {len(data)} files, none of them readable as an image "
                f"({unreadable} refused or unreadable): nothing to measure")
    quarters = f", {sum(1 for row in readable if row.get('worst'))} with a weak quarter" if regions else ""
    at_limit = sum(1 for row in readable if "skew at limit" in row["flag"])
    limit_note = (f" (and {at_limit} at the limit of the search: more tilted than it can measure)"
                  if at_limit else "")
    return (f"gwt-fetch quality: {len(data)} views ({unreadable} unreadable), {soft} soft (sharpness below "
            f"{blur_threshold:g} or below {SOFT_AGAINST_THE_FOLDER:g}x the folder median, which is "
            f"{folder_median:.0f}), {faint} faint and {blind} illegible (ink contrast below "
            f"{contrast_threshold:g}; illegible means no quarter of the page reaches it), "
            f"worst skew {worst:.1f} degrees{limit_note}{quarters}")


def run(args, _client) -> int:
    chosen = getattr(args, "pick", None)
    if chosen:
        first, second = Path(chosen[0]), Path(chosen[1])
        for path in (first, second):
            if not path.is_file():
                print(f"gwt-fetch quality: not a file: {path}", file=sys.stderr)
                return 2
        row = pick(first, second)
        if args.json:
            print(json.dumps([row], ensure_ascii=False))
        else:
            print("\t".join(PICK_COLUMNS))
            print("\t".join(row[c] for c in PICK_COLUMNS))
            print("\t".join(row[c] for c in ("a_sharpness", "b_sharpness", "a_ink_contrast", "b_ink_contrast")))
        print(f"gwt-fetch quality: keep {row['keep']} ({first.name if row['keep'] == 'a' else second.name}): "
              f"{row['why']}", file=sys.stderr)
        return 0
    asked = getattr(args, "format_for", None)
    if asked:
        path = Path(asked)
        if not path.is_file():
            print(f"gwt-fetch quality: not a file: {path}", file=sys.stderr)
            return 2
        row = preferred_format(path)
        if args.json:
            print(json.dumps([row], ensure_ascii=False))
        else:
            print("\t".join(FORMAT_COLUMNS))
            print("\t".join(row[c] for c in FORMAT_COLUMNS))
        print(f"gwt-fetch quality: keep {path.name} as {row['choice']}", file=sys.stderr)
        return 0
    strip = getattr(args, "redo_strip", None)
    if strip:
        path = Path(strip)
        if not path.is_file():
            print(f"gwt-fetch quality: not a file: {path}", file=sys.stderr)
            return 2
        row = redo_strip(path)
        if args.json:
            print(json.dumps([row], ensure_ascii=False))
        else:
            print("\t".join(STRIP_COLUMNS))
            print("\t".join(row[c] for c in STRIP_COLUMNS))
        print(f"gwt-fetch quality: {path.name}: {row['why']}", file=sys.stderr)
        return 0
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
    regions = bool(getattr(args, "regions", False))
    sha = bool(getattr(args, "sha", False))
    data = rows(folder, args.blur_threshold, args.contrast_threshold, regions, sha)
    columns = COLUMNS + (REGION_COLUMNS if regions else []) + (SHA_COLUMNS if sha else [])
    text = "\t".join(columns) + "\n" + "".join("\t".join(row[c] for c in columns) + "\n" for row in data)
    if args.json:
        print(json.dumps(data, ensure_ascii=False))
    elif args.out:
        if not _write(args.out, text):
            return 2
    else:
        sys.stdout.write(text)
    print(_summary(data, args.blur_threshold, args.contrast_threshold, regions), file=sys.stderr)
    if sha:
        changed = sum(1 for row in data if "changed" in row["flag"])
        print(f"gwt-fetch quality: {changed} view(s) whose bytes no longer match the manifest", file=sys.stderr)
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
