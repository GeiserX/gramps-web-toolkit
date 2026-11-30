"""archivo.murcia.es: page images of the demographic registers (Registros demográficos de Murcia, 1841 to about 1880).

The portal serves a page image without a session at
`https://archivo.murcia.es/fondos/pdf.raw?query=id:"00<id>"&page=<n>&jpeg=true`. Each book has an index of
first names with the page where every letter starts. Three commands:

  murcia pages ID --pages 55-60 --out DIR      download page images, one manifest.tsv row each
  murcia sheet ID --pages 55-114 --out S.jpg   one contact sheet of the top of each page, page number in red
  murcia letter TABLE.csv BOOK LETTER          where a letter starts in a book, from a table you keep

`ID` is the seven to ten digit number of the book (`1417464` or `0001417464`).
"""
from __future__ import annotations

import csv
import io
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote

from .store import Store

BASE = "https://archivo.murcia.es/fondos/pdf.raw"
TABLE_COLUMNS = ("libro_RD", "id_pdf_raw", "letra", "pagina_inicio", "paginas_indice_letra")
MAX_PAGES = 200


def book_id(text: str) -> str:
    """The id the portal wants: digits only, left-padded with zeros to ten."""
    digits = text.strip()
    if not re.fullmatch(r"\d{4,10}", digits):
        raise SystemExit(f"gwt-fetch: {text!r} is not a book id (4 to 10 digits, e.g. 0001417464)")
    return digits.zfill(10)


def page_url(book: str, page: int) -> str:
    return f'{BASE}?query=id:{quote(chr(34) + book_id(book) + chr(34), safe=":")}&page={page}&jpeg=true'


def pages_of(spec: str | None) -> list[int]:
    if not spec:
        raise SystemExit("gwt-fetch: --pages is required (for example 55-60 or 70,71)")
    out: list[int] = []
    for part in spec.split(","):
        m = re.fullmatch(r"(\d+)(?:-(\d+))?", part.strip())
        if not m:
            raise SystemExit(f"gwt-fetch: bad --pages {spec!r}")
        a, b = int(m.group(1)), int(m.group(2) or m.group(1))
        if a < 1 or b < a:
            raise SystemExit(f"gwt-fetch: bad --pages {spec!r}")
        out.extend(range(a, b + 1))
    out = list(dict.fromkeys(out))
    if len(out) > MAX_PAGES:
        raise SystemExit(f"gwt-fetch: {len(out)} pages asked, the most one run takes is {MAX_PAGES}")
    return out


def _image(client, url: str):
    r = client.get(url)
    ctype = r.headers.get("Content-Type", "")
    if not r.ok or not ctype.startswith("image/"):
        raise OSError(f"HTTP {r.status_code} {ctype or 'no content type'} for {url}")
    return r.content, ctype


def run_pages(args, client) -> int:
    book = book_id(args.id)
    pages = pages_of(args.pages)
    store = None if args.list else Store(args.out)
    failed = 0
    for n in pages:
        url = page_url(book, n)
        stem = f"{book}_{n:04d}"
        if args.list:
            print(f"{n}\t{url}")
            continue
        if store.done(stem, f"{book} p. {n}", url, url):
            continue
        try:
            data, ctype = _image(client, url)
        except OSError as e:
            failed += 1
            print(f"gwt-fetch: {e}", file=sys.stderr)
            continue
        print(store.write(stem, [data], ctype, f"{book} p. {n}", url, url), file=sys.stderr)
    return 1 if failed else 0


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

    def get(n):
        try:
            return n, _image(client, page_url(book, n))[0]
        except OSError as e:
            print(f"gwt-fetch: {e}", file=sys.stderr)
            return n, None

    with ThreadPoolExecutor(max_workers=args.threads) as ex:
        images = dict(ex.map(get, pages))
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
