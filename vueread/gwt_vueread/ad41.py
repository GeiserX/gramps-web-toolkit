"""AD41 (Archives départementales de Loir-et-Cher) IIIF helpers.

Turns an ark (e.g. "vta534d7def52e96") into its manifest URL, parses the IIIF v2
manifest into an ordered list of vues (1-based, as shown in the viewer), and does
the page-splitting math: each vue is a two-page spread that we read as L/R halves
resized to a fixed reading width.

Stdlib only. No network: fetching lives in fetch_ad41.py.
"""
from dataclasses import dataclass
from typing import Dict, List, Tuple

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
    seqs = d.get("sequences")
    if not seqs:
        raise ValueError("not a IIIF v2 manifest (no sequences)")
    out = []
    for i, c in enumerate(seqs[0].get("canvases", []), 1):
        imgs = c.get("images") or []
        if not imgs:
            continue
        out.append(Vue(index=i, label=c.get("label", ""),
                       image_url=imgs[0]["resource"]["@id"],
                       canvas_id=c.get("@id", "")))
    if not out:
        raise ValueError("manifest has no canvases with images")
    return out


def vue_image_url(vues: List[Vue], n: int) -> str:
    """URL of vue n, 1-based as the viewer shows it."""
    for v in vues:
        if v.index == n:
            return v.image_url
    raise IndexError("vue %d out of range 1-%d" % (n, vues[-1].index if vues else 0))


def page_halves(width: int, height: int) -> Dict[str, Box]:
    """Split a spread into L/R page boxes (left page = first half)."""
    mid = width // 2
    return {"L": (0, 0, mid, height), "R": (mid, 0, width, height)}


def fit_width(box: Box, target_width: int) -> Tuple[int, int]:
    """Resize dims for a crop shown at target_width, aspect preserved."""
    w, h = box[2] - box[0], box[3] - box[1]
    return (target_width, int(h * target_width / w))
