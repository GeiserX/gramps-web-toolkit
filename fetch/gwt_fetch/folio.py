"""folio: which folio a view holds, from the corner the series writes it in.

A register is cited by folio, not by view number: the reader has the image, the citation needs the leaf. The
series says where its number is written (a corner) and how the leaves run (recto first, or verso first); from
those two the folio of any view follows, and the run prints it, offline, without opening an image.
"""
from __future__ import annotations

import re

CORNERS = {"top-right": "recto", "bottom-right": "recto", "top-left": "verso", "bottom-left": "verso"}


def parse_views(text: str) -> list[int]:
    """The views a range names: 12-18, or 7, or 3-5,9."""
    views = []
    for part in (text or "").split(","):
        part = part.strip()
        match = re.fullmatch(r"(\d+)(?:\s*-\s*(\d+))?", part)
        if not match:
            raise SystemExit(f"gwt-fetch folio: --views wants views or ranges, e.g. 12-18 or 3-5,9, got {text!r}")
        first = int(match.group(1))
        last = int(match.group(2) or first)
        if last < first:
            raise SystemExit(f"gwt-fetch folio: the range {part} runs backwards")
        views.extend(range(first, last + 1))
    return views


def folio_of(view: int, corner: str, first_view: int = 1, first_folio: int = 1, leaves: int = 1) -> int:
    """The folio a view holds.

    `corner` is where the series writes the number, which says whether the leaf is a recto (a right-hand page,
    numbered in a right corner) or a verso; `leaves` is how many views one leaf takes (1 when each side was
    scanned separately, 2 when both sides share one view)."""
    if corner not in CORNERS:
        raise SystemExit(f"gwt-fetch folio: --corner is one of {', '.join(sorted(CORNERS))}, got {corner!r}")
    if view < first_view:
        raise SystemExit(f"gwt-fetch folio: view {view} is before the series starts at {first_view}")
    if leaves not in (1, 2):
        raise SystemExit("gwt-fetch folio: --leaves is 1 (one side per view) or 2 (both sides in one view)")
    offset = view - first_view
    if leaves == 2:  # una vista, dos caras: la primera vista es el recto de su hoja
        return first_folio + offset
    side = CORNERS[corner]
    first_is_recto = side == "recto"
    # con una cara por vista, las vistas alternan recto y verso: el folio avanza una hoja cada dos vistas
    step = offset if first_is_recto else offset + 1
    return first_folio + step // 2


def run(args, _client) -> int:
    views = parse_views(args.views)
    for view in views:
        folio = folio_of(view, args.corner, args.first_view, args.first_folio, args.leaves)
        print(f"{view}\t{folio}")
    return 0
