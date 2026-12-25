"""archivo.murcia.es: page images of the demographic registers (Registros demográficos de Murcia, 1841 to about 1880).

The portal serves a page image without a session at
`https://archivo.murcia.es/fondos/pdf.raw?query=id:"00<id>"&page=<n>&jpeg=true`. Each book has an index of
first names with the page where every letter starts. Three commands:

  murcia pages ID --pages 55-60 --out DIR      download page images, one manifest.tsv row each
  murcia sheet ID --pages 55-114 --out S.jpg   one contact sheet of the top of each page, page number in red
  murcia letter TABLE.csv BOOK LETTER          where a letter starts in a book, from a table you keep

`ID` is the four to ten ASCII digit number of the book (`1417464` or `0001417464`).
"""
from __future__ import annotations

import csv
import hashlib
import io
import math
import re
import sys
import time
from urllib.parse import quote

from .store import Store

BASE = "https://archivo.murcia.es/fondos/pdf.raw"
TABLE_COLUMNS = ("libro_RD", "id_pdf_raw", "letra", "pagina_inicio", "paginas_indice_letra")
MAX_PAGES = 200


def book_id(text: str) -> str:
    """The id the portal wants: ASCII digits only, left-padded with zeros to ten."""
    digits = text.strip()
    if not re.fullmatch(r"[0-9]{4,10}", digits):
        raise SystemExit(f"gwt-fetch: {text!r} is not a book id (4 to 10 ASCII digits, e.g. 0001417464)")
    return digits.zfill(10)


def page_url(book: str, page: int) -> str:
    return f'{BASE}?query=id:{quote(chr(34) + book_id(book) + chr(34), safe=":")}&page={page}&jpeg=true'


def pages_of(spec: str | None) -> list[int]:
    if not spec:
        raise SystemExit("gwt-fetch: --pages is required (for example 55-60 or 70,71)")
    out = {}
    for part in spec.split(","):
        m = re.fullmatch(r"(\d+)(?:-(\d+))?", part.strip())
        if not m:
            raise SystemExit(f"gwt-fetch: bad --pages {spec!r}")
        a, b = int(m.group(1)), int(m.group(2) or m.group(1))
        if a < 1 or b < a:
            raise SystemExit(f"gwt-fetch: bad --pages {spec!r}")
        if b - a + 1 > MAX_PAGES:  # refused before the span is walked
            raise SystemExit(f"gwt-fetch: the most one run takes is {MAX_PAGES} pages")
        for n in range(a, b + 1):
            out[n] = None
            if len(out) > MAX_PAGES:
                raise SystemExit(f"gwt-fetch: the most one run takes is {MAX_PAGES} pages")
    return list(out)


class MissingPage(Exception):
    """A missing scan, distinct from an access refusal or a transport error."""


def _image(client, url: str):
    r = client.get(url, allow_redirects=False)
    if r.status_code in (404, 504):
        raise MissingPage(f"HTTP {r.status_code} for {url}")
    ctype = r.headers.get("Content-Type", "")
    if r.status_code != 200 or not ctype.startswith("image/"):
        raise ValueError(f"HTTP {r.status_code} {ctype or 'no content type'} for {url}")
    return r.content, ctype


# The archive also fails without an error status: it serves its "504" notice as an image of exactly this many
# bytes (field report, 2026-12), an empty body, or a byte-identical copy of the previous page (a permanent gap).
ERROR_IMAGE_BYTES = 31251


def _suspect(data: bytes, previous_sha: str | None) -> str | None:
    """Why this page body is not a scan, or None when it looks like one."""
    if len(data) in (0, ERROR_IMAGE_BYTES):
        return "the archive's error notice or an empty body, not a scan"
    if previous_sha is not None and hashlib.sha256(data).hexdigest() == previous_sha:
        return "byte-identical to the previous page: the archive's way of marking a permanent gap"
    return None


def _fetch_round(client, store, book, pending, selected=(), gaps=None):
    """One pass over the pending pages; the ones that still fail.

    A page is checked against the page before it. When that page is in this run and has not arrived yet
    (it failed, and is not a known gap), the page waits for a later round: saved now, it could be the
    archive's copy of a predecessor that arrives later.

    `gaps` maps each page found to be a copy to the digest it repeated. Two missing scans in a row both
    repeat the last real page, so the page after a gap is compared with what that gap served."""
    gaps = {} if gaps is None else gaps
    failed = []
    for n in pending:
        url = page_url(book, n)
        stem = f"{book}_{n:04d}"
        if store.done(stem, f"{book} p. {n}", url, url):
            continue
        if n - 1 in selected and n - 1 not in gaps and store.find(f"{book}_{n - 1:04d}") is None:
            failed.append(n)
            print(f"gwt-fetch: page {n}: waits for page {n - 1}, which it must be compared with", file=sys.stderr)
            continue
        try:
            data, ctype = _image(client, url)
        except MissingPage as e:
            failed.append(n)
            print(f"gwt-fetch: {e}", file=sys.stderr)
            continue
        previous = store.find(f"{book}_{n - 1:04d}")
        previous_sha = store.rows.get(previous.name, {}).get("sha256") if previous else None
        if previous is None:
            previous_sha = gaps.get(n - 1)
        why = _suspect(data, previous_sha)
        if why:
            failed.append(n)
            if _suspect(data, None) is None:
                gaps[n] = previous_sha  # a copy of the page before: a known gap, so the page after it need not wait for it
            print(f"gwt-fetch: page {n}: {why}", file=sys.stderr)
            continue
        print(store.write(stem, [data], ctype, f"{book} p. {n}", url, url), file=sys.stderr)
    return failed


def run_pages(args, client) -> int:
    if getattr(args, "page_retries", 2) < 0:
        print("gwt-fetch: --page-retries must be 0 or more", file=sys.stderr)
        return 2
    wait = getattr(args, "retry_wait", 10.0)
    if not math.isfinite(wait) or wait < 0:
        print("gwt-fetch: --retry-wait must be finite and 0 or more", file=sys.stderr)
        return 2
    book = book_id(args.id)
    pages = pages_of(args.pages)
    if args.list:
        for n in pages:
            print(f"{n}\t{page_url(book, n)}")
        return 0
    store = Store(args.out)
    client.retries = 0  # stop on a transient failure and resume from the saved pages later
    rounds = 1 + getattr(args, "page_retries", 2)
    pending, selected, gaps = sorted(pages), set(pages), {}
    for round_no in range(rounds):
        if round_no and pending:
            # the archive answers 504 at random; wait the burst out and try the failed pages again
            print(f"gwt-fetch: {len(pending)} page(s) failed; round {round_no + 1} of {rounds} in {wait:.0f}s",
                  file=sys.stderr)
            time.sleep(wait)
        try:
            pending = _fetch_round(client, store, book, pending, selected, gaps)
        except ValueError as exc:
            print(f"gwt-fetch: stopped: {exc}", file=sys.stderr)
            return 1
        if not pending:
            break
    if pending:
        print(f"gwt-fetch: {len(pending)} page(s) still failing after {rounds} rounds: {pending}", file=sys.stderr)
    return 1 if pending else 0


def make_sheet(images: dict, *, top: float = 0.2, width: int = 300, cols: int = 6):
    """Contact sheet from {page: bytes}. Each tile is the top `top` of the page scaled to `width` pixels,
    framed in blue with the page number in red. A page that could not be fetched is an empty tile."""
    from PIL import Image, ImageDraw
    if not 0 < top <= 1 or width < 50 or cols < 1:
        raise ValueError("top must be in (0, 1], width at least 50, cols at least 1")
    tiles = []
    for n in sorted(images):
        data = images[n]
        tile = None
        if data:
            with Image.open(io.BytesIO(data)) as im:
                im = im.convert("RGB")
                w, h = im.size
                crop = im.crop((0, 0, w, max(1, int(h * top))))
                tile = crop.resize((width, max(1, int(width * crop.size[1] / crop.size[0]))))
        tiles.append((n, tile))
    th = max([t.size[1] for _, t in tiles if t] or [int(width * 0.25)])
    rows = (len(tiles) + cols - 1) // cols
    sheet = Image.new("RGB", (width * cols, th * rows), "white")
    d = ImageDraw.Draw(sheet)
    for i, (n, tile) in enumerate(tiles):
        x, y = (i % cols) * width, (i // cols) * th
        if tile:
            sheet.paste(tile, (x, y))
        d.rectangle((x, y, x + width - 1, y + th - 1), outline="blue")
        d.text((x + 2, y + 2), str(n), fill="red")
    return sheet


def run_sheet(args, client) -> int:
    book = book_id(args.id)
    pages = pages_of(args.pages)

    if not 0 < args.top <= 1 or args.width < 50 or args.cols < 1:
        print("gwt-fetch: invalid sheet dimensions", file=sys.stderr)
        return 2
    from PIL import Image  # check the optional dependency before requesting pages
    client.retries = 0
    images, bodies = {}, {}
    for n in sorted(pages):
        try:
            data, _ = _image(client, page_url(book, n))
            bodies[n] = data
            # only the page just before counts: a selection of 3,7 has no neighbours to compare
            previous_sha = hashlib.sha256(bodies[n - 1]).hexdigest() if n - 1 in bodies else None
            images[n] = None if _suspect(data, previous_sha) else data
        except MissingPage as exc:
            print(f"gwt-fetch: {exc}", file=sys.stderr)
            images[n] = None
        except ValueError as exc:
            print(f"gwt-fetch: stopped: {exc}", file=sys.stderr)
            return 1
    missing = [n for n, v in images.items() if v is None]
    sheet = make_sheet(images, top=args.top, width=args.width, cols=args.cols)
    sheet.save(args.out, quality=85)
    print(f"{args.out}\t{sheet.size[0]}x{sheet.size[1]}\t{len(pages) - len(missing)}/{len(pages)} pages", file=sys.stderr)
    return 1 if missing else 0


def read_table(path: str) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    if rows and not set(TABLE_COLUMNS) <= set(rows[0]):
        raise SystemExit(f"gwt-fetch: {path} needs the columns {','.join(TABLE_COLUMNS)}")
    return rows


def run_letter(args, client=None) -> int:
    hits = [r for r in read_table(args.table)
            if r["libro_RD"].upper() == args.book.upper() and r["letra"].upper() == args.letter.upper()]
    if not hits:
        print(f"gwt-fetch: {args.book} {args.letter.upper()} is not in {args.table}: sweep its index with `murcia sheet` "
              "and add a row", file=sys.stderr)
        return 1
    for r in hits:
        print("\t".join(r[c] for c in TABLE_COLUMNS))
    return 0


def run(args, client) -> int:
    return {"pages": run_pages, "sheet": run_sheet, "letter": run_letter}[args.action](args, client)
