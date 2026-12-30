"""strips: ask the source again for the one band of a page that came back soft, not for the whole page.

A page can arrive sharp at the top and soft at the bottom: a scanner that lost focus on one pass, a burst
that clipped part of the image, a fold the lens never resolved. Asking for the whole page again costs the
whole page in bytes and in time on the archive. When the view came from a IIIF Image API the same server will
cut one band out for you, so this asks for the band and pastes it back into a copy of the page.

Three rules keep it from doing harm:

- A band is soft against the page's own median band, never against the folder's: one page scanned worse than
  its neighbours is a page, not a band.
- A band with no ink in it is paper, not a band that came back soft. Paper has no edges, so the same measure
  that finds a blurred line finds a blank half page, and asking for that band would cost bytes for nothing.
- A cut that arrives smaller than the band it should fill is not pasted: a rescaled cut reads worse than the
  band it would replace, so the page is left as it was and the run says why.

It is a dry run unless `--apply` is given, it never writes over a view, and it stops at `--max` bands, because
the point is to fix one strip, not to empty the archive's cache.
"""
from __future__ import annotations

import json
import sys

from pathlib import Path

BANDS = 6  # how many horizontal bands a page is measured in
BAND_SHARE = 0.5  # a band this far below the page's own median band is the one to ask again for
MIN_INK = 0.1  # a band with less paper-to-ink distance than this is paper, not a band that came back soft
MIN_BAND_SHARE = 0.9  # a cut smaller than this share of the band it should fill is not pasted
COLUMNS = ["file", "band", "region", "bytes", "outcome"]


def boxes(height: int, parts: int) -> list[tuple[int, int]]:
    """The pixel boxes of `parts` horizontal bands of a page `height` px tall, top to bottom."""
    parts = max(1, parts)
    edges = [round(i * height / parts) for i in range(parts + 1)]
    return [(edges[i], edges[i + 1]) for i in range(parts) if edges[i + 1] > edges[i]]


def band_sharpness(im, parts: int) -> list[float]:
    """Sharpness of each band, the same measure `quality` takes of a whole page."""
    from .quality import _sharpness_of
    return [_sharpness_of(im.crop((0, top, im.width, bottom))) for top, bottom in boxes(im.height, parts)]


def band_ink(im, parts: int) -> list[float]:
    """Paper-to-ink distance of each band, so a blank band is not mistaken for a blurred one."""
    from .quality import contrast_of
    return [contrast_of(im.crop((0, top, im.width, bottom))) for top, bottom in boxes(im.height, parts)]


def soft_bands(sharp: list[float], ink: list[float], share: float = BAND_SHARE) -> list[int]:
    """The bands that are soft against the page's own median band. A band with no ink is never one of them."""
    from .quality import median
    with_ink = [i for i, value in enumerate(ink) if value >= MIN_INK]
    if len(with_ink) < 2:
        return []
    middle = median([sharp[i] for i in with_ink])
    if middle <= 0:
        return []
    return [i for i in with_ink if sharp[i] < middle * share]


def _looks_like_region(seg: str) -> bool:
    if seg in ("full", "square"):
        return True
    if seg.startswith("pct:"):
        seg = seg[4:]
    fields = seg.split(",")
    return len(fields) == 4 and all(field.strip().replace(".", "", 1).isdigit() for field in fields)


def _looks_like_size(seg: str) -> bool:
    if seg in ("full", "max"):
        return True
    seg = seg.lstrip("!")
    fields = seg.split(",")
    if len(fields) == 1:
        return seg.isdigit()
    return len(fields) == 2 and all(field == "" or field.isdigit() for field in fields)


def _looks_like_rotation(seg: str) -> bool:
    if seg in ("0", "!0"):
        return True
    return seg.endswith("deg") and seg[:-3].lstrip("!").replace(".", "", 1).isdigit()


def _looks_like_quality(seg: str) -> bool:
    name, _, fmt = seg.partition(".")
    return bool(fmt) and name in ("default", "color", "gray", "bitonal", "native", "max")


def slots(url: str) -> dict[str, str] | None:
    """The Image API base of an image URL, and the rotation and quality it asks for, or None when the URL is
    not a IIIF Image API request at all (a static .jpg, a viewer page, a PDF)."""
    clean = url.split("?")[0].split("#")[0].rstrip("/")
    parts = clean.split("/")
    if len(parts) < 5:
        return None
    region, size, rotation, quality = parts[-4:]
    if not (_looks_like_region(region) and _looks_like_size(size) and _looks_like_rotation(rotation)
            and _looks_like_quality(quality)):
        return None
    return {"base": "/".join(parts[:-4]), "rotation": rotation, "quality": quality}


def region_url(url: str, box: tuple[int, int, int, int], width: int, height: int) -> str | None:
    """The same request cut down to one band of the page, or None when the URL is not a IIIF image.

    The band is asked for as a `pct:` region, which is what a server maps back to pixels with its own
    rounding, at `full` size: the cut has to arrive at the band's own resolution to be worth pasting."""
    from .iiif import REGION
    found = slots(url)
    if found is None or width <= 0 or height <= 0:
        return None
    left, top, right, bottom = box
    x = min(100.0, 100 * left / width)
    y = min(100.0, 100 * top / height)
    w = min(100.0 * (right - left) / width, 100.0 - x)
    h = min(100.0 * (bottom - top) / height, 100.0 - y)
    region = "pct:%.3f,%.3f,%.3f,%.3f" % (x, y, w, h)
    if not REGION.fullmatch(region) or w <= 0 or h <= 0:
        return None  # a region the API would refuse is not one to ask for
    return f"{found['base']}/{region}/full/{found['rotation']}/{found['quality']}"


def paste(page, body: bytes, box: tuple[int, int, int, int]):
    """The page with one band replaced by the cut that arrived, or None when the cut is not usable."""
    import io

    from PIL import Image
    try:
        with Image.open(io.BytesIO(body)) as cut:
            cut.load()
            piece = cut.convert(page.mode)
    except Exception:
        return None
    left, top, right, bottom = box
    want = (max(1, right - left), max(1, bottom - top))
    if piece.width < want[0] * MIN_BAND_SHARE or piece.height < want[1] * MIN_BAND_SHARE:
        return None  # a rescaled cut reads worse than the band it would replace
    piece = piece.resize(want, Image.BILINEAR)
    page.paste(piece, (left, top))
    return page


def _measure(path: Path):
    """The copy the bands are measured on, and the factor that takes a band back to the file's own pixels."""
    from PIL import Image

    from .quality import MAX_SIDE
    with Image.open(path) as im:
        im = im.convert("L")
        original = im.height
        im.thumbnail((MAX_SIDE, MAX_SIDE))
        copy = im.copy()
    return copy, (original / copy.height if copy.height else 1.0)


def _copy_of(path: Path):
    from PIL import Image
    with Image.open(path) as im:
        im.load()
        return im.convert("RGB") if im.mode not in ("L", "RGB") else im.copy()


def strips(folder: Path, client, *, apply: bool, parts: int = BANDS, share: float = BAND_SHARE,
           out: Path | None = None, max_bands: int = 20, wait: float = 0.0) -> list[dict]:
    """Ask for the soft bands of every view in the folder; one row per band considered."""
    import time

    from .refetch import looks_like_a_refusal, manifest
    from .viewmap import _files
    urls = manifest(folder)
    rows: list[dict] = []
    asked = 0
    for path in _files(folder):
        try:
            im, scale = _measure(path)
        except Exception:  # a refusal body or a file that is not an image: nothing to measure
            rows.append({"file": path.name, "band": "", "region": "", "bytes": "",
                         "outcome": "unreadable: not an image"})
            continue
        soft = soft_bands(band_sharpness(im, parts), band_ink(im, parts), share)
        if not soft:
            rows.append({"file": path.name, "band": "", "region": "", "bytes": "",
                         "outcome": "nothing to repeat: no band came back soft"})
            continue
        url = urls.get(path.name, "")
        copy = None
        pasted = 0
        for index in soft:
            band = boxes(im.height, parts)[index]
            region = region_url(url, (0, band[0], im.width, band[1]), im.width, im.height)
            if region is None:
                rows.append({"file": path.name, "band": str(index + 1), "region": "", "bytes": "",
                             "outcome": "no region to ask for: the URL is not a IIIF image"})
                continue
            if asked >= max_bands:
                rows.append({"file": path.name, "band": str(index + 1), "region": region, "bytes": "",
                             "outcome": "left for the next run (cap reached)"})
                continue
            asked += 1
            if wait and asked > 1:
                time.sleep(wait)
            try:
                body = client.get(region).content
            except Exception as exc:  # a network that will not answer is not a verdict on the band
                rows.append({"file": path.name, "band": str(index + 1), "region": region, "bytes": "",
                             "outcome": f"no answer: {exc.__class__.__name__}"})
                continue
            if looks_like_a_refusal(body):
                rows.append({"file": path.name, "band": str(index + 1), "region": region, "bytes": str(len(body)),
                             "outcome": "still refused: nothing was pasted"})
                continue
            if not apply:
                rows.append({"file": path.name, "band": str(index + 1), "region": region, "bytes": str(len(body)),
                             "outcome": "would paste (dry run)"})
                continue
            if copy is None:
                copy = _copy_of(path)
            full = tuple(round(value * scale) for value in (0, band[0], im.width, band[1]))
            if paste(copy, body, full) is None:
                rows.append({"file": path.name, "band": str(index + 1), "region": region, "bytes": str(len(body)),
                             "outcome": "the cut came back smaller than the band: nothing was pasted"})
                continue
            pasted += 1
            name = path.stem + "_strips.png"
            rows.append({"file": path.name, "band": str(index + 1), "region": region, "bytes": str(len(body)),
                         "outcome": f"pasted into {name}"})
        if copy is not None and pasted:
            target_dir = out or (folder / "strips")
            target = target_dir / (path.stem + "_strips.png")
            if target.exists():
                rows.append({"file": path.name, "band": "", "region": "", "bytes": "",
                             "outcome": f"{target.name} already exists: the copy was not overwritten"})
                continue
            try:
                target_dir.mkdir(parents=True, exist_ok=True)
                copy.save(target)
            except OSError as exc:
                rows.append({"file": path.name, "band": "", "region": "", "bytes": "",
                             "outcome": f"cannot write {target.name}: {exc}"})
    return rows


def _summary(rows: list[dict], folder: Path) -> str:
    asked = [row for row in rows if row["region"]]
    pasted = sum(1 for row in rows if row["outcome"].startswith("pasted into"))
    region_bytes = sum(int(row["bytes"]) for row in asked if row["bytes"])
    whole = 0
    for name in {row["file"] for row in asked}:
        try:
            whole += (folder / name).stat().st_size
        except OSError:
            pass
    return (f"gwt-fetch strips: {len({row['file'] for row in rows})} views, {len(asked)} bands asked, "
            f"{pasted} pasted, {region_bytes} bytes of band against {whole} bytes of the pages they came from")


def run(args, client) -> int:
    folder = Path(args.folder)
    if not folder.is_dir():
        print(f"gwt-fetch strips: not a folder: {folder}", file=sys.stderr)
        return 2
    from .refetch import manifest
    if not manifest(folder):
        print(f"gwt-fetch strips: no manifest.tsv with an image_url column in {folder}: no band to ask for",
              file=sys.stderr)
        return 2
    if client is None:
        from .net import Client
        client = Client(delay=args.wait)
    rows = strips(folder, client, apply=args.apply, parts=args.parts, share=args.share,
                  out=Path(args.out) if args.out else None, max_bands=args.max, wait=args.wait)
    if args.json:
        print(json.dumps(rows, ensure_ascii=False))
    else:
        print("\t".join(COLUMNS))
        for row in rows:
            print("\t".join(row[column] for column in COLUMNS))
    print(_summary(rows, folder), file=sys.stderr)
    return 0
