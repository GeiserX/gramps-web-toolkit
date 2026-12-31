"""AD41 (Archives départementales de Loir-et-Cher) IIIF helpers.

Turns an ark (e.g. "vtaEXAMPLE") into its manifest URL, parses the IIIF v2
manifest into an ordered list of vues (1-based, as shown in the viewer), and does
the page-splitting math: each vue is a two-page spread that we read as L/R halves
resized to a fixed reading width.

Stdlib only. Offline. Supply a saved manifest.
"""
from dataclasses import dataclass
from typing import Dict, List, Tuple
from urllib.parse import urlsplit

ARK_BASE = "https://www.archives41.fr/ark:/57457/"

Box = Tuple[int, int, int, int]


@dataclass
class Vue:
    index: int        # 1-based, matches "Image N sur M" and the viewer's vue number
    label: str
    image_url: str
    canvas_id: str


def manifest_url(ark: str) -> str:
    return "%s%s/manifest" % (ARK_BASE, ark)


def viewer_url(ark: str) -> str:
    return "%s%s" % (ARK_BASE, ark)


def parse_manifest(d: dict) -> List[Vue]:
    """IIIF v2 manifest -> ordered vues. Raises ValueError on v3 or empty."""
    seqs = d.get("sequences") if isinstance(d, dict) else None
    if not seqs:
        raise ValueError("not a IIIF v2 manifest (no sequences)")
    if not isinstance(seqs, list) or not isinstance(seqs[0], dict) or not isinstance(seqs[0].get("canvases"), list):
        raise ValueError("invalid IIIF v2 sequence")
    out = []
    for i, c in enumerate(seqs[0]["canvases"], 1):
        if not isinstance(c, dict) or not isinstance(c.get("images", []), list):
            raise ValueError("invalid canvas %d" % i)
        imgs = c.get("images") or []
        if not imgs:
            continue
        resource = imgs[0].get("resource") if isinstance(imgs[0], dict) else None
        url = resource.get("@id") if isinstance(resource, dict) else None
        if not isinstance(url, str) or not url.strip():
            raise ValueError("canvas %d has an image with no resource @id" % i)
        out.append(Vue(index=i, label=c.get("label", ""), image_url=url,
                       canvas_id=c.get("@id", "")))
    if not out:
        raise ValueError("manifest has no canvases with images")
    return out


def vue_image_url(vues: List[Vue], n: int) -> str:
    """URL of vue n, 1-based as the viewer shows it."""
    for v in vues:
        if v.index == n:
            return v.image_url
    if vues and vues[0].index <= n <= vues[-1].index:  # a canvas without images is skipped but keeps its number
        raise IndexError("vue %d has no image in this manifest (canvases without images are skipped)" % n)
    raise IndexError("vue %d out of range %d-%d" % (n, vues[0].index, vues[-1].index) if vues
                     else "vue %d: the manifest has no vues" % n)


def page_halves(width: int, height: int) -> Dict[str, Box]:
    """Split a spread into L/R page boxes (left page = first half)."""
    if width < 2 or height < 1:
        raise ValueError("invalid spread dimensions")
    mid = width // 2
    return {"L": (0, 0, mid, height), "R": (mid, 0, width, height)}


def fit_width(box: Box, target_width: int) -> Tuple[int, int]:
    """Resize dims for a crop shown at target_width, aspect preserved."""
    w, h = box[2] - box[0], box[3] - box[1]
    if min(target_width, w, h) <= 0:
        raise ValueError("crop dimensions must be positive")
    return (target_width, max(1, int(h * target_width / w)))


def margin_boxes(width: int, height: int, band_pct: int = 8, gutter_pct: int = 4) -> Dict[str, Box]:
    """The strips where the curé wrote the margin names of each act: the outer
    band of each page plus the gutter between them. A scan of margin strips
    finds the acts of a surname without reading whole pages; the full page is
    pulled only for a hit. Bands are a percentage of the spread width."""
    if width < 2 or height < 1:
        raise ValueError("width and height must be positive")
    if not 1 <= band_pct <= 25:
        raise ValueError("band_pct must be a percentage from 1 to 25")
    if not 1 <= gutter_pct <= 25:
        raise ValueError("gutter_pct must be a percentage from 1 to 25")
    centre = width // 2
    band = max(1, round(width * band_pct / 100))
    gut = max(1, round(width * gutter_pct / 100) // 2)
    return {
        "L": (0, 0, min(band, centre), height),
        "R": (max(centre, width - band), 0, width, height),
        "gutter": (max(0, centre - gut), 0, min(width, centre + gut), height),
    }


# Top heading strip of a vue, measured on a 1757-pixel-wide vue: 30 px of top edge,
# then 240 px of heading, requested from the IIIF server at 1400 px wide.
HEADER_STRIP: Box = (0, 30, 1757, 240)
HEADER_WIDTH: int = 1400


def header_region(width: int, height: int, strip: Box = HEADER_STRIP) -> Box:
    """Scale the measured heading strip to a vue of (width, height), clipped inside the page."""
    if width < 1 or height < 1:
        raise ValueError("width and height must be positive")
    x, y, w, h = strip
    if x < 0 or y < 0 or w < 1 or h < 1:
        raise ValueError("strip must start inside the vue and have positive size")
    scale = width / (x + w)
    left = min(width - 1, round(x * scale))
    top = min(height - 1, round(y * scale))
    wide = min(width - left, max(1, round(w * scale)))
    tall = min(height - top, max(1, round(h * scale)))
    return (left, top, wide, tall)


def region_url(image_url: str, region: Box, width: int = HEADER_WIDTH) -> str:
    """Build the IIIF Image API request for `region` at `width`: the server cuts and scales."""
    if not isinstance(image_url, str) or not image_url or any(ch.isspace() for ch in image_url):
        raise ValueError("image_url must be a non-empty URL without whitespace")
    parsed = urlsplit(image_url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc or not parsed.path.strip("/"):
        raise ValueError("image_url must be an http(s) URL with an image path")
    if "?" in image_url or "#" in image_url:
        raise ValueError("image_url must not include a query or fragment")
    x, y, w, h = region
    if x < 0 or y < 0 or w < 1 or h < 1 or width < 1:
        raise ValueError("region and width must be positive")
    base = image_url.rstrip("/")
    return "%s/%d,%d,%d,%d/%d,/0/default.jpg" % (base, x, y, w, h, width)
