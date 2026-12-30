"""tiles: the pieces of a page, asked for the same way whatever the archive calls them.

An archive serves a page in its own shape. IIIF cuts a region out of the address and builds a tile grid from the
level's scale factor; a deep-zoom server keeps an `image.xml` and writes `<level>/<col>_<row>.<format>` files
beside it; Touraine serves one plain JPEG and a viewer cuts it with an `#xywh=` fragment; Murcia serves one plain
JPEG per page until a series turns out to answer IIIF too. Read one archive at a time, each copy of the reader
carried the same arithmetic again: which tiles hold a box, what address serves one, where a tile starts. It is
here once.

A route answers four questions of any archive: how big the page is, how deep its pyramid goes, which tiles cover
a box, and the address of a tile or of a region. What differs between archives is data, one file per archive in
`tile_routes/` (host, the address shape, the kind of route, the tile size, the deepest level, a note), so a new
archive is a new file rather than a new module, and two people adding archives never edit the same line.

A row says which archive and which shape; the numbers a page has (its size, its tile size, its overlap) are read
from the archive itself. A row is a pattern and a note, never a size copied by hand and going stale.

Three things every route needs are the same for every archive and live beside this file: a region too big for what
the service allows is cut into regions that fit (`tile_limits`), a page the server holds turned or mirrored is
turned back (`tile_transform`), and an info.json or a manifest is read once and kept (`tile_cache`). A route asks
them; none of them asks a route, so the wiring is one method each.
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

ROUTES = Path(__file__).with_name("tile_routes")  # one JSON file per archive
DEFAULT_TILE = 256
KINDS = ("iiif", "ad37", "xywh", "plain", "detect")
REQUIRED = ("name", "host", "kind", "pattern")
PLACEHOLDER = re.compile(r"\{([a-z_]+)\}")


class Refused(ValueError):
    """An archive answered that it will not serve this address. A refusal is never a shape of route.

    A 403 is a deliberate block and a 429 is a pace, and reading either as "this series is plain JPEG" would
    send the reader down a path the archive never offered."""


def check_box(box) -> tuple[int, int, int, int]:
    """x,y,w,h in whole pixels: four numbers, with a width and a height above zero.

    Whether the box fits the page is the route's business, because only the route knows the page's size."""
    try:
        x, y, w, h = (int(value) for value in box)
    except (TypeError, ValueError):
        raise ValueError(f"a box is x,y,w,h in whole pixels, not {box!r}") from None
    if x < 0 or y < 0:
        raise ValueError(f"a box starts at 0,0 or after it, not {x},{y}")
    if w <= 0 or h <= 0:
        raise ValueError(f"a box has a width and a height above zero, not {w}x{h}")
    return x, y, w, h


class TileRoute:
    """One archive's way of serving a page: the geometry every archive shares, and the addresses each differs in."""

    kind = "?"

    def __init__(self, base: str, info: dict | None = None, row: dict | None = None):
        self.base = (base or "").rstrip("/")
        if not self.base:
            raise ValueError("a route needs the address it serves")
        self.info = dict(info or {})
        self.row = dict(row or {})

    def __repr__(self) -> str:
        return f"{type(self).__name__}({self.base!r})"

    @property
    def name(self) -> str:
        return str(self.row.get("name") or self.kind)

    @property
    def size(self) -> tuple[int, int]:
        """The page in its own pixels, as the archive declares it."""
        try:
            width, height = int(self.info["width"]), int(self.info["height"])
        except (KeyError, TypeError, ValueError):
            raise ValueError(f"{self.base}: the route declares no page size (an info.json without width and "
                             f"height, or a plain JPEG whose size only the image knows)") from None
        if width <= 0 or height <= 0:
            raise ValueError(f"{self.base}: the route declares a {width}x{height} page")
        return width, height

    @property
    def levels(self) -> int:
        """The deepest level of the pyramid: 0 is the whole page in one tile, `levels` the page's own pixels."""
        declared = self.info.get("level")
        if isinstance(declared, int) and declared >= 0:
            return declared
        return math.ceil(math.log2(max(self.size)))

    @property
    def tile_size(self) -> int:
        """The tile side the archive serves, in pixels: what it declares, or the 256 a pyramid almost always has."""
        declared = self.info.get("tile") or self.row.get("tile") or DEFAULT_TILE
        tiles = self.info.get("tiles")
        if isinstance(tiles, list) and tiles and isinstance(tiles[0], dict) and tiles[0].get("width"):
            declared = tiles[0]["width"]
        try:
            size = int(declared)
        except (TypeError, ValueError):
            size = DEFAULT_TILE
        return size if size > 0 else DEFAULT_TILE

    @property
    def max_level(self) -> int:
        """The deepest level this route may be asked for: a catalogue row can stop short of the page's own, since
        some servers keep no tiles for the last levels."""
        declared = self.row.get("max_level")
        if isinstance(declared, int) and declared > 0:
            return min(self.levels, declared)
        return self.levels

    def scale(self, level: int) -> int:
        """How many of the page's own pixels one pixel of `level` covers."""
        if not isinstance(level, int) or isinstance(level, bool) or not 0 <= level <= self.levels:
            raise ValueError(f"{self.base}: the pyramid has levels 0 to {self.levels}, not {level!r}")
        return 2 ** (self.levels - level)

    def level_box(self, box, level: int) -> tuple[int, int, int, int]:
        """The box in the pixels of `level`: the page's own pixels divided by that level's scale, rounded outwards
        so a box that ends inside a level pixel keeps the pixel it touches."""
        x, y, w, h = check_box(box)
        scale = self.scale(level)
        x0, y0 = x // scale, y // scale
        return x0, y0, math.ceil((x + w) / scale) - x0, math.ceil((y + h) / scale) - y0

    def grid(self, box, level: int | None = None) -> list[tuple[int, int]]:
        """(column, row) of every tile the box touches, row by row, at `level` (default: the page's own pixels)."""
        level = self.levels if level is None else level
        x0, y0, width, height = self.level_box(box, level)
        tile = self.tile_size
        cols = range(x0 // tile, (x0 + width - 1) // tile + 1)
        rows = range(y0 // tile, (y0 + height - 1) // tile + 1)
        return [(col, row) for row in rows for col in cols]

    def tile_box(self, level: int, col: int, row: int) -> tuple[int, int, int, int]:
        """The box of the page's own pixels a tile covers."""
        if not isinstance(col, int) or not isinstance(row, int) or col < 0 or row < 0:
            raise ValueError(f"a tile is a column and a row, 0 or above, not {col},{row}")
        side = self.tile_size * self.scale(level)
        return col * side, row * side, side, side

    def requests(self, box, level: int | None = None) -> list[tuple[int, int, int, int]]:
        """The box as the fewest requests this service allows, each inside its `maxArea`, `maxWidth` and
        `maxHeight`.

        A box that fits comes back as itself, which is the common case; a box that does not is cut into pieces that
        fit, because asking for it whole gets either a refusal or a smaller image nobody was told about."""
        from .tile_limits import plan

        return plan(self.info, check_box(box))

    @property
    def transform(self) -> dict:
        """The turn and the mirror the server declares for this page, and nothing when it declares none."""
        from .tile_transform import declared

        turn, mirror = declared(self.info)
        return {"rotation": turn, "mirror": mirror} if turn or mirror else {}

    def upright(self, image):
        """An image this route served, as a reader sees it: the declared mirror flipped back and the declared turn
        undone."""
        from .tile_transform import apply

        return apply(image, self.info)

    def tile_url(self, level: int, col: int, row: int) -> str:
        raise NotImplementedError(f"{self.name}: this route does not serve tiles")

    def region_url(self, box, **kw) -> str:
        raise NotImplementedError(f"{self.name}: this route does not cut regions")


class IiifRoute(TileRoute):
    """A IIIF Image API service: the region in the address, the size asked for after it, and a tile grid that is
    the pyramid's own arithmetic over the page's pixels."""

    kind = "iiif"

    def region_url(self, box, size="max", rotation: int = 0, quality: str = "default", fmt: str = "jpg") -> str:
        x, y, w, h = check_box(box)
        want = size if isinstance(size, str) else f"{int(size)},"
        return f"{self.base}/{x},{y},{w},{h}/{want}/{rotation}/{quality}.{fmt.lstrip('.')}"

    def tile_url(self, level: int, col: int, row: int, fmt: str = "jpg") -> str:
        """The address of one tile: its region, asked at the tile size so the server downsamples it."""
        return self.region_url(self.tile_box(level, col, row), size=f"{self.tile_size},", fmt=fmt)


class Ad37Route(TileRoute):
    """A deep zoom served as files: the descriptor names the page, the tile, the overlap and the format, and the
    tiles are `<level>/<col>_<row>.<format>` in the folder the descriptor came from.

    There is no region cut on this server, so a box is assembled from the tiles that cover it, and that assembly
    is also the test of the route: the same box cut from the whole image has to come out pixel for pixel."""

    kind = "ad37"

    @property
    def overlap(self) -> int:
        """Rows and columns two neighbouring tiles share: the server writes the overlap into both copies."""
        try:
            return max(0, int(self.info.get("overlap") or 0))
        except (TypeError, ValueError):
            return 0

    @property
    def fmt(self) -> str:
        return str(self.info.get("format") or "jpg").lstrip(".")

    def tile_url(self, level: int, col: int, row: int) -> str:
        return f"{self.base}/{level}/{col}_{row}.{self.fmt}"

    def region_url(self, box, **kw) -> str:
        raise ValueError(f"{self.base}: this route serves tiles, not regions; assemble the box from its tiles")

    def assemble(self, paths, box, level: int | None = None):
        """The box, from the tiles that cover it: each tile pasted where its column and row put it, the overlap it
        shares with the neighbour already pasted trimmed away, so the seam is one copy of the paper."""
        from PIL import Image

        x, y, w, h = check_box(box)
        level = self.levels if level is None else level
        scale, tile, overlap = self.scale(level), self.tile_size, self.overlap
        x0, y0, width, height = self.level_box(box, level)
        canvas = Image.new("RGB", (width, height), "black")
        for col, row in self.grid(box, level):
            with Image.open(paths[(col, row)]) as tile_image:
                left, top = overlap if col else 0, overlap if row else 0
                body = tile_image.crop((left, top, min(tile_image.width, left + tile),
                                        min(tile_image.height, top + tile)))
                canvas.paste(body, (col * tile - x0, row * tile - y0))
        sx, sy = x // scale - x0, y // scale - y0
        return canvas.crop((sx, sy, sx + math.ceil(w / scale), sy + math.ceil(h / scale)))


class XywhRoute(TileRoute):
    """A plain JPEG that a viewer cuts with an `#xywh=` fragment.

    Some servers honour the fragment and send the cut; most send the page and let the viewer cut it. Both give
    the same pixels, so the address carries the box and what arrives whole is cut here."""

    kind = "xywh"

    def region_url(self, box) -> str:
        x, y, w, h = check_box(box)
        return f"{self.base}#xywh={x},{y},{w},{h}"

    def tile_url(self, level: int, col: int, row: int) -> str:
        return self.region_url(self.tile_box(level, col, row))

    def crop(self, image, box):
        """The box, cut here: the pixels a server that honours the fragment sends."""
        x, y, w, h = check_box(box)
        if x + w > image.width or y + h > image.height:
            raise ValueError(f"the box {x},{y},{w},{h} reaches past the {image.width}x{image.height} image")
        return image.crop((x, y, x + w, y + h))


class PlainRoute(XywhRoute):
    """A plain JPEG per page, with no fragment and no cut: the whole page is the piece."""

    kind = "plain"

    def region_url(self, box, **kw) -> str:
        check_box(box)
        return self.base


def info_url(base: str) -> str:
    """The address of a base's info.json: the file goes on the end of the path, and a query the base carries (a
    book id, a page number) stays where it is instead of ending up in the middle of the address."""
    parts = urlsplit(base)
    return urlunsplit((parts.scheme, parts.netloc, f"{parts.path.rstrip('/')}/info.json", parts.query, ""))


def detect(client, base: str, row: dict | None = None, cache=None) -> TileRoute:
    """The route a base actually serves: IIIF when its info.json gives a page size, a plain JPEG per page when it
    does not.

    One series of an archive can be IIIF and the next plain, and a reader that assumed either failed halfway
    through the book. This asks once and says which. A refusal is raised, never read as "plain": a block is not an
    absence, and the run that treats it as one writes a JPEG nobody can read."""
    url = info_url(base)
    if cache is not None:
        try:
            info = cache.json(client, url)
        except ValueError:  # a web page where an info.json was expected: a series of plain JPEGs
            return PlainRoute(base, row=row)
        if isinstance(info, dict) and info.get("width"):
            return IiifRoute(base, info, row)
        return PlainRoute(base, row=row)
    answer = client.get(url)
    status = answer.status_code
    if status in (400, 404):  # nothing there: a series of plain JPEGs, one per page
        return PlainRoute(base, row=row)
    if status != 200:
        raise Refused(f"HTTP {status} on {url}: neither IIIF nor plain, and a refusal is not a shape")
    try:
        info = json.loads(answer.content)
    except ValueError:  # a web page where an info.json was expected: a plain JPEG series
        return PlainRoute(base, row=row)
    if not isinstance(info, dict) or not info.get("width"):
        return PlainRoute(base, row=row)
    return IiifRoute(base, info, row)


def catalogue(folder: str | Path | None = None) -> list[dict]:
    """Every row of `tile_routes/`, checked before any of them is used.

    A route that is data is only worth having if a wrong row is refused by name, where it is read, instead of by
    a request that fails at the archive's door half an hour into a series."""
    where = Path(folder or ROUTES)
    if not where.is_dir():
        raise ValueError(f"{where}: no folder of route rows")
    rows, names = [], set()
    for path in sorted(where.glob("*.json")):
        try:
            row = json.loads(path.read_text(encoding="utf-8"))
        except ValueError as exc:
            raise ValueError(f"{path.name}: {exc}") from None
        if not isinstance(row, dict):
            raise ValueError(f"{path.name}: a route is an object, not {type(row).__name__}")
        missing = [key for key in REQUIRED if not row.get(key)]
        if missing:
            raise ValueError(f"{path.name}: no {', '.join(missing)}")
        if row["kind"] not in KINDS:
            raise ValueError(f"{path.name}: kind {row['kind']!r} is not one of {', '.join(KINDS)}")
        if not str(row["pattern"]).startswith(("http://", "https://")):
            raise ValueError(f"{path.name}: the pattern is an address, not {row['pattern']!r}")
        if row["name"] in names:
            raise ValueError(f"{path.name}: {row['name']} is already in the catalogue")
        for key in ("tile", "max_level", "overlap"):
            if key in row and row[key] is not None and not isinstance(row[key], int):
                raise ValueError(f"{path.name}: {key} is a whole number, not {row[key]!r}")
            if key in row and isinstance(row[key], int) and row[key] < 0:
                raise ValueError(f"{path.name}: {key} is 0 or above, not {row[key]}")
        if "tile_pattern" in row and not PLACEHOLDER.search(str(row.get("tile_pattern") or "")):
            raise ValueError(f"{path.name}: tile_pattern names no field to fill in")
        names.add(row["name"])
        rows.append(row)
    if not rows:
        raise ValueError(f"{where}: no route rows in the folder")
    return rows


def pattern_of(pattern: str) -> re.Pattern:
    """A row's pattern as a regular expression: every `{field}` stands for one run of characters up to the query,
    and a query or a fragment after the pattern is allowed, since the same page is asked with both."""
    parts, end = [], 0
    for found in PLACEHOLDER.finditer(pattern):
        parts.append(re.escape(pattern[end:found.start()]))
        parts.append("[^?#]+")
        end = found.end()
    parts.append(re.escape(pattern[end:]))
    return re.compile("".join(parts) + r"(?:[?#].*)?\Z")


def pick(url: str, rows: list[dict] | None = None) -> dict | None:
    """The row whose host and pattern answer this address, or None.

    Rows are tried in the catalogue's order, so a specific pattern is listed before the general one of the same
    host, and the first row that answers is the route."""
    for row in rows if rows is not None else catalogue():
        host = str(row["host"]).lower().lstrip(".")
        if host not in (url or "").lower():
            continue
        if pattern_of(str(row["pattern"])).match(url):
            return row
    return None


def route_for(url: str, client, rows: list[dict] | None = None, cache=None) -> TileRoute:
    """The route a page's address belongs to, with the page's own numbers read from the archive once.

    The row says which archive and which shape; a manifest says where that book's image service is; the service
    or the descriptor says how big the page is and how its tiles are cut. With a `cache`, the manifest and the
    info.json are asked for through it: they are the same document for every view of a book, and a book is read
    one view at a time."""
    row = pick(url, rows)
    if row is None:
        raise ValueError(f"{url}: no route in the catalogue answers this host and shape")
    kind = row["kind"]

    def document(address):  # the manifest and the info.json, through the cache when there is one
        return cache.json(client, address) if cache is not None else client.json(address)
    if kind == "ad37":
        from .mosaic import descriptor

        text = cache.get(client, url) if cache is not None else client.text(url)
        return Ad37Route(url.rsplit("/", 1)[0], descriptor(text), row)
    if kind == "iiif":
        base = url.rstrip("/")
        if base.endswith("manifest.json"):
            from . import iiif

            services = [c.service for c in iiif.canvases(document(base), manifest_url=base)
                        if getattr(c, "service", None)]
            if not services:
                raise ValueError(f"{base}: the manifest names no image service to take tiles from")
            base = services[0]
        base = re.sub(r"/info\.json\Z", "", base)
        return IiifRoute(base, document(info_url(base)), row)
    if kind == "xywh":
        return XywhRoute(url, row=row)
    if kind == "plain":
        return PlainRoute(url, row=row)
    if kind == "detect":
        return detect(client, url, row, cache)
    raise ValueError(f"{row['name']}: kind {kind!r} is not one of {', '.join(KINDS)}")


def probe(client, url: str) -> tuple[str, str]:
    """What one tile address answers, and in a word: the image, a challenge page, a refusal, nothing there.

    A route is worth trusting before a whole series is read through it, and the cheapest question is one tile:
    it costs a few kilobytes and tells whether the archive serves the route, wants a login, or has blocked the
    reader. A refusal is reported as one; it is never retried here and never read as an empty tile."""
    from .iiif import ERROR_IMAGE, pixel_size

    answer = client.get(url)
    status = answer.status_code
    ctype = answer.headers.get("Content-Type", "")
    if status == 403:
        return "refused", "HTTP 403: the archive refused this address, and a refusal is not retried"
    if status == 429:
        return "throttled", "HTTP 429: the archive asked for a slower pace"
    if status in (400, 404):
        return "absent", f"HTTP {status}: no tile at this address"
    if status != 200:
        return "unclear", f"HTTP {status}: neither a tile nor a refusal"
    if not ctype.startswith("image/"):
        return "challenge", f"HTTP 200 with {ctype or 'no type'}: a page where a tile was expected"
    size = pixel_size(answer.content)
    if size is None:
        return "unclear", f"HTTP 200 with {ctype} that is not an image this tool reads"
    if size == ERROR_IMAGE:
        return "challenge", f"HTTP 200 with the archive's {size[0]}x{size[1]} error image, not the tile"
    return "image", f"HTTP 200, {size[0]}x{size[1]} px, {len(answer.content)} bytes"


def run(args, client) -> int:
    """`gwt-fetch tiles`: which pieces a page is served in, and what one of them answers."""
    from .tile_cache import Cache

    rows = catalogue(getattr(args, "catalogue", None))
    row = pick(args.url, rows)
    if row is None:
        raise SystemExit(f"gwt-fetch tiles: {args.url} answers no route in the catalogue; add a row for its archive")
    cache = Cache(args.cache) if getattr(args, "cache", None) else None
    route = route_for(args.url, client, rows, cache)
    print(f"route {route.name} ({route.kind})")
    try:
        width, height = route.size
        print(f"page {width}x{height} px; {route.levels + 1} levels; tiles of {route.tile_size} px")
    except ValueError as exc:
        print(f"page size unknown: {exc}")
    if route.transform:
        turn, mirror = route.transform.get("rotation", 0), route.transform.get("mirror", False)
        print(f"the server holds this page {'turned %d degrees clockwise' % turn if turn else ''}"
              f"{' and ' if turn and mirror else ''}{'mirrored' if mirror else ''}: "
              f"a tile comes back as it lies, and this route turns it upright")
    if not getattr(args, "box", None):
        return 0
    box = check_box(part.strip() for part in args.box.split(","))
    level = getattr(args, "level", None)
    tiles = route.grid(box, level)
    print(f"box {box[0]},{box[1]},{box[2]},{box[3]}: {len(tiles)} tile(s) at level "
          f"{route.levels if level is None else level}")
    requests = route.requests(box)
    if len(requests) > 1:
        print(f"the service allows less than this box at once: {len(requests)} request(s) of at most "
              f"{max(w * h for _, _, w, h in requests)} px each")
        for x, y, w, h in requests:
            try:
                print(f"  {route.region_url((x, y, w, h))}")
            except (NotImplementedError, ValueError):
                print(f"  {x},{y},{w},{h}")
    for col, tile_row in tiles:
        try:
            print(route.tile_url(route.levels if level is None else level, col, tile_row))
        except (NotImplementedError, ValueError):
            print(f"{col}_{tile_row}")
    if getattr(args, "probe", False) and tiles:
        level = route.levels if level is None else level
        col, tile_row = tiles[0]
        kind, says = probe(client, route.tile_url(level, col, tile_row))
        print(f"probe {kind}: {says}")
        return 0 if kind == "image" else 1
    return 0

COMMANDS = ("tiles",)


def register(sub) -> tuple[str, ...]:
    """Add this command's subparser and answer the names it registered."""
    s = sub.add_parser("tiles", help="which pieces an archive serves a page in, and what one tile answers")
    s.add_argument("url", help="the page's address: a manifest, an info.json, an image.xml or the image itself")
    s.add_argument("--box", metavar="X,Y,W,H",
                   help="a box in the page's own pixels: print the tiles that cover it, and their addresses")
    s.add_argument("--level", type=int, help="the pyramid level to plan at (default: the page's own pixels)")
    s.add_argument("--probe", action="store_true",
                   help="ask for the first tile of the box and say whether it is the image, a challenge or a refusal")
    s.add_argument("--catalogue", metavar="DIR", help="the folder of route rows to read (default: the one shipped)")
    s.add_argument("--cache", metavar="DIR",
                   help="keep the manifest and the info.json in this folder and ask for them again only when they "
                        "may have changed")
    return COMMANDS
