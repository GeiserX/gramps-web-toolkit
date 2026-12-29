"""IIIF Presentation v2/v3: resolve a manifest, pick canvases, download each at the largest size served.

Also a bare IIIF Image API base (`--image-base .../info.json`), fetched at the native width that
info.json gives, for archives that serve no Presentation manifest.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import sys
from dataclasses import dataclass
from fractions import Fraction
from urllib.parse import parse_qs, urlsplit

from .store import Store, slug


@dataclass
class Canvas:
    index: int          # 1-based position in the manifest
    label: str
    service: str        # Image API base URL, or "" when the canvas only has a static image
    service_v3: bool
    image: str          # the static image URL from the manifest (fallback)
    canvas_id: str = ""  # the canvas's own id, only when safe to show (see _locator_fields)
    permalink: str = ""  # an archive permalink the manifest gives (ligeoPermalink), only when safe to show
    call_number: str = ""  # the archive's call number (Ligeo `ligeoClasseur.unitid`), only when printable
    refused: str = ""  # why the archive does not allow a download of this view; "" when it does


# ---------------------------------------------------------------- viewer URL -> manifest

AD41 = "https://www.archives41.fr/"
AD37 = "https://archives.touraine.fr/"
ANTENATI = "https://antenati.cultura.gov.it/"


def portal_referer(url: str) -> str | None:
    """The Referer a portal's WAF wants, whatever page the URL came from; None when any will do.

    Antenati's manifest server (dam-antenati) and image server (iiif-antenati) answer 403 unless
    the Referer is the portal itself; the manifest URL as Referer is refused too.
    """
    host = urlsplit(url).hostname or ""
    if host in ("dam-antenati.cultura.gov.it", "iiif-antenati.cultura.gov.it"):
        return ANTENATI
    if host in ("www.archives41.fr", "archives41.fr"):
        return AD41
    if host in ("archives.touraine.fr", "www.archives.touraine.fr"):
        return AD37
    return None


def _is_canadiana(host: str) -> bool:
    return host == "canadiana.ca" or host.endswith(".canadiana.ca")


CANADIANA_DELAY = 10.0  # https://heritage.canadiana.ca/robots.txt: Crawl-delay: 10


def resolve(url: str, client) -> tuple[str, str]:
    """Return (manifest_url, referer) for a manifest URL or a viewer URL from a known portal."""
    u = urlsplit(url)
    host = u.netloc.lower()
    q = parse_qs(u.query)
    for key in ("manifest", "iiif-content", "manifestUrl"):
        if key in q:
            manifest = q[key][0]  # parse_qs already decoded it; a second decode would turn %2F in the address into /
            return manifest, portal_referer(manifest) or url
    if host.endswith("antenati.cultura.gov.it") and "/ark:/" in u.path:
        html = client.text(url)
        m = re.search(r"https://dam-antenati\.cultura\.gov\.it/antenati/containers/\w+/manifest", html)
        if not m:
            raise SystemExit(f"gwt-fetch: no manifest link on the Antenati page {url}")
        return m.group(0), "https://antenati.cultura.gov.it/"
    m = re.search(r"/digital/collection/([^/]+)/id/(\d+)", u.path)
    if m:  # any CONTENTdm site, e.g. Memòria Digital de Catalunya (mdc.csuc.cat)
        return f"{u.scheme}://{u.netloc}/iiif/2/{m.group(1)}:{m.group(2)}/manifest.json", url
    m = re.search(r"europeana\.eu$", host) and re.search(r"/item/(\d+)/([^/?#]+)", u.path)
    if m:
        return f"https://iiif.europeana.eu/presentation/{m.group(1)}/{m.group(2)}/manifest", url
    m = _is_canadiana(u.hostname or "") and re.match(r"/view/([^/?#]+)", u.path)
    if m:  # Canadiana viewer, e.g. heritage.canadiana.ca/view/<id>/<page>
        return f"{u.scheme}://{u.netloc}/iiif/{m.group(1)}/manifest", url
    return url, portal_referer(url) or url


# ---------------------------------------------------------------- manifest parsing

def _label(v) -> str:
    if isinstance(v, str):
        return v
    if isinstance(v, list):
        return " ".join(_label(x) for x in v)
    if isinstance(v, dict):
        if "@value" in v:
            return str(v["@value"])
        for lang in ("es", "it", "ca", "gl", "eu", "en", "none", "@none"):
            if lang in v:
                return _label(v[lang])
        return _label(next(iter(v.values()), ""))
    return ""


def _service(obj) -> tuple[str, bool]:
    svc = obj.get("service")
    if isinstance(svc, list):
        svc = svc[0] if svc else None
    if not isinstance(svc, dict):
        return "", False
    sid = svc.get("@id") or svc.get("id") or ""
    v3 = svc.get("type") == "ImageService3" or "image/3" in str(svc.get("@context", ""))
    return sid.rstrip("/"), v3


def _http_locator(text) -> str:
    """A locator URL, only when it is safe to show: absolute http(s) with a host, no credentials, no spaces or
    control characters. Anything else is emptied, never followed or repaired."""
    if not isinstance(text, str) or any(ord(c) < 33 or ord(c) == 127 for c in text):
        return ""
    try:
        url = urlsplit(text)
    except ValueError:
        return ""
    return text if url.scheme in ("https", "http") and url.hostname and "@" not in url.netloc else ""


def _locator_fields(canvas: dict, id_field: str) -> tuple[str, str]:
    """(canvas id, permalink). An opaque id (`canvas-a`, `libro.7`) is kept as written; an id with URL or path
    syntax only when it is a safe http(s) locator."""
    identifier = canvas.get(id_field, "")
    permalink = _http_locator(canvas.get("ligeoPermalink"))
    if not isinstance(identifier, str) or any(ord(c) < 32 or ord(c) == 127 for c in identifier):
        return "", permalink
    try:
        scheme = urlsplit(identifier).scheme
    except ValueError:
        return "", permalink
    if scheme in ("https", "http"):
        return _http_locator(identifier), permalink
    if any(separator in identifier for separator in (":", "/", "\\")):
        return "", permalink
    return identifier, permalink


MAX_CALL_NUMBER = 120


def _call_number(canvas: dict) -> str:
    """The call number a Ligeo viewer (AD41 and others) gives in `ligeoClasseur.unitid`; "" when absent or odd."""
    box = canvas.get("ligeoClasseur")
    mark = box.get("unitid") if isinstance(box, dict) else None
    if not isinstance(mark, str):
        return ""
    mark = mark.strip()
    return mark if 1 <= len(mark) <= MAX_CALL_NUMBER and mark.isprintable() else ""


def _is_ligeo(manifest: dict, items: list) -> bool:
    """A Ligeo manifest (AD41 and others) states its reuse terms; any `ligeo*` key marks one."""
    return "ligeoReUseProfil" in manifest or any(
        isinstance(c, dict) and any(str(k).startswith("ligeo") for k in c) for c in items)


def _ligeo_refusal(manifest: dict, canvas: dict) -> str:
    """Why a Ligeo archive does not allow this view's download, or "". Missing or malformed terms are not
    permission: the manifest must say `manifestDownloadable: true` and the view `ligeoRestrictedAccess: false`."""
    reuse = manifest.get("ligeoReUseProfil")
    if not isinstance(reuse, dict) or reuse.get("manifestDownloadable") is not True:
        return "the archive does not mark this manifest downloadable"
    if canvas.get("ligeoRestrictedAccess") is not False:
        return "the archive marks this view restricted, or does not state public access"
    return ""


def canvases(manifest: dict) -> list[Canvas]:
    out: list[Canvas] = []
    if "sequences" in manifest:  # v2
        items = (manifest["sequences"] or [{}])[0].get("canvases", [])
        every = [c for seq in (manifest["sequences"] or []) if isinstance(seq, dict)
                 for c in (seq.get("canvases") if isinstance(seq.get("canvases"), list) else [])]
        ligeo = _is_ligeo(manifest, every)  # a ligeo view in any sequence marks the manifest, not just the first
        for i, c in enumerate(items, 1):
            res = ((c.get("images") or [{}])[0]).get("resource", {}) or {}
            sid, v3 = _service(res)
            out.append(Canvas(i, _label(c.get("label")), sid, v3, res.get("@id", ""), *_locator_fields(c, "@id"),
                              _call_number(c), _ligeo_refusal(manifest, c) if ligeo else ""))
    else:  # v3
        items = manifest.get("items", [])
        ligeo = _is_ligeo(manifest, items)
        for i, c in enumerate(items, 1):
            body = {}
            for page in c.get("items", []):
                for anno in page.get("items", []):
                    body = anno.get("body", {}) or {}
                    if isinstance(body, list):
                        body = body[0] if body else {}
                    break
                break
            sid, v3 = _service(body)
            out.append(Canvas(i, _label(c.get("label")), sid, v3, body.get("id", ""), *_locator_fields(c, "id"),
                              _call_number(c), _ligeo_refusal(manifest, c) if ligeo else ""))
    return out


def parse_pages(text: str, total: int | None = None) -> list[int]:
    """1-based positions from `1-5,9,12-`, in order, once each. An open end runs to `total`."""
    want: list[int] = []
    for part in text.split(","):
        part = part.strip()
        try:
            if "-" in part:
                a, b = part.split("-", 1)
                if not b and total is None:
                    raise SystemExit("gwt-fetch: --image-base cannot count the pages; give an end, e.g. 12-40")
                want.extend(range(int(a), int(b or total) + 1))
            elif part:
                want.append(int(part))
        except ValueError:
            raise SystemExit(f"gwt-fetch: --pages wants numbers and ranges such as 1-5,9,12-, got {text!r}")
    return list(dict.fromkeys(want))


def select(cs: list[Canvas], pages: str | None, labels: str | None) -> list[Canvas]:
    if pages:
        want = set(parse_pages(pages, len(cs)))
        cs = [c for c in cs if c.index in want]
    if labels:
        rx = re.compile(labels, re.I)
        cs = [c for c in cs if rx.search(c.label)]
    return cs


MAX_REGION_CHARS = 1024
REGION = re.compile(r"(?:pct:)?[0-9]+(?:\.[0-9]+)?(?:,[0-9]+(?:\.[0-9]+)?){3}")


def check_region(text: str | None) -> str | None:
    """A IIIF region (x,y,w,h or pct:x,y,w,h) ready for the URL, or None. Anything else is a typo:
    sending it would fetch a wrong or whole page and cost the archive a pointless request."""
    if text is None:
        return None
    value = text.strip()
    message = 'gwt-fetch: --region wants a non-empty rectangle in whole pixels or pct:x,y,w,h'
    if len(value) > MAX_REGION_CHARS:
        raise SystemExit(f'gwt-fetch: --region exceeds the {MAX_REGION_CHARS}-character input limit')
    if not REGION.fullmatch(value):
        raise SystemExit(message)
    percent = value.startswith('pct:')
    fields = value.removeprefix('pct:').split(',')
    if not percent and any('.' in field for field in fields):
        raise SystemExit(message)
    x, y, w, h = map(Fraction if percent else int, fields)
    if w <= 0 or h <= 0:
        raise SystemExit(message)
    if percent and (x + w > 100 or y + h > 100):
        raise SystemExit(message)
    return value


def region_widths(region: str, full: int) -> set[int]:
    """The pixel widths a server may legitimately give for `region` cut from an image `full` px wide.

    A pct region maps to pixels with the server's own rounding, so floor and ceiling both pass; a
    pixel region is clipped at the image's right edge. A width outside the set means the server
    rescaled the cut.
    """
    nums = region.split(",")
    if nums[0].startswith("pct:"):
        v = full * float(nums[2]) / 100
    else:
        x, w = float(nums[0]), float(nums[2])
        v = max(0.0, min(w, full - x))
    return {math.floor(v), round(v), math.ceil(v)}


def candidates(c: Canvas, region: str | None = None) -> list[str]:
    """Image URLs to try, best first: the largest size the Image API serves, then the static image.

    With `region` the Image API URLs cut it server-side; a static image has no server to cut it,
    so it still arrives whole.
    """
    urls = []
    if c.service:
        slot = region or "full"
        urls.append(f"{c.service}/{slot}/max/0/default.jpg")
        if not c.service_v3:
            urls.append(f"{c.service}/{slot}/full/0/default.jpg")
    if c.image and not (region and c.service):
        urls.append(_unwrap_thumbnail(c.image))
    return list(dict.fromkeys(urls))


def _unwrap_thumbnail(url: str) -> str:
    """Europeana builds manifests whose image is its own thumbnail proxy; take the original instead."""
    u = urlsplit(url)
    if u.netloc == "api.europeana.eu" and u.path.startswith("/thumbnail/"):
        q = parse_qs(u.query)
        if "uri" in q:
            return q["uri"][0]
    return url


# ---------------------------------------------------------------- command

def _pace_canadiana(url, client):
    if _is_canadiana(urlsplit(url).hostname or "") and client.delay < CANADIANA_DELAY:
        print(f"gwt-fetch: Canadiana asks for {CANADIANA_DELAY:.0f} s between requests; waiting that long",
              file=sys.stderr)
        client.delay = CANADIANA_DELAY


class UnexpectedImage(ValueError):
    """A successful HTTP response that did not contain an image."""


def _image_type(r, url):
    ctype = r.headers.get("Content-Type", "")
    if r.ok and not ctype.lower().startswith(("image/", "application/octet-stream")):
        r.close()
        raise UnexpectedImage(f"{url} -> {r.status_code} {ctype}")
    return ctype


def run(args, client) -> int:
    try:
        return _run(args, client)
    except UnexpectedImage as exc:
        print(f"gwt-fetch: stopped: {exc}", file=sys.stderr)
        return 1


LOCATORS_NEED = "gwt-fetch: --locators requires --list with an IIIF Presentation manifest or viewer URL"


def _run(args, client) -> int:
    locators = getattr(args, "locators", False)
    if locators and (not args.list or getattr(args, "image_base", None)):
        raise SystemExit(LOCATORS_NEED)
    if getattr(args, "image_base", None):
        return run_image_base(args, client)
    if not args.url:
        raise SystemExit("gwt-fetch: give a manifest or viewer URL, or --image-base URL")
    region = check_region(getattr(args, "region", None))
    manifest_url, referer = resolve(args.url, client)
    _pace_canadiana(manifest_url, client)
    manifest = client.json(manifest_url, referer=referer)
    if _is_image_info(manifest):
        raise SystemExit(f"gwt-fetch: {manifest_url} is a IIIF Image API info.json, not a manifest; "
                         f"use --image-base {manifest_url}")
    cs = select(canvases(manifest), args.pages, args.labels)
    title = _label(manifest.get("label"))
    print(f"gwt-fetch: {title or manifest_url}: {len(cs)} canvas(es) selected", file=sys.stderr)
    if locators:
        print(json.dumps([dict(index=c.index, label=c.label, canvas_id=c.canvas_id, permalink=c.permalink,
                               call_number=c.call_number) for c in cs], ensure_ascii=False))
        return 0
    if args.list:
        _list_canvases(args, cs, region)
        return 0
    store = Store(args.out)
    failed = sum(not _fetch_canvas(args, client, store, c, manifest_url, referer, region) for c in cs)
    if store.manifest.exists():
        print(f"gwt-fetch: manifest rows in {store.manifest}", file=sys.stderr)
    return 1 if failed else 0


def _list_canvases(args, cs, region=None):
    for c in cs:
        url = f"{c.service}/info.json" if getattr(args, "native", False) and c.service else \
            (candidates(c, region) or [""])[0]
        print(f"{c.index}\t{c.label}\t{url}")


MAX_REGION_TAG = 64


def region_tag(region: str) -> str:
    """The region for a file name: pct:1.2,3,4,5 is pct-1p2-3-4-5, so two different regions never share a name.
    A longer one keeps a prefix and a digest behind `-h`; a readable tag never holds an `h`, so the two never meet."""
    tag = region.replace("pct:", "pct-").replace(",", "-").replace(".", "p")
    if len(tag) > MAX_REGION_TAG:
        digest = hashlib.sha256(region.encode("ascii")).hexdigest()[:16]
        return f"{tag[:MAX_REGION_TAG - 18]}-h{digest}"
    return tag


def _fetch_canvas(args, client, store, c, manifest_url, referer, region=None):
    if c.refused:  # the archive said so in the manifest: no image request, not even for a cut
        print(f"gwt-fetch: canvas {c.index} ({c.label}) not fetched: {c.refused}", file=sys.stderr)
        return False
    stem = f"{c.index:04d}_{slug(c.label, 40)}"
    if region and c.service:
        stem += "_" + region_tag(region)  # a cut is a different file from the whole page of the same stem
    if getattr(args, "native", False) and c.service:
        return _fetch_native(client, store, stem, c.label, c.service, manifest_url, referer, region)
    urls = candidates(c, region)
    if store.done(stem, c.label, urls[0] if urls else "", manifest_url):
        return True
    tried = []
    for url in urls:
        r = client.get(url, referer=referer, stream=True)
        ctype = _image_type(r, url)
        if r.ok:
            p = store.write(stem, r.iter_content(1 << 16), ctype, c.label, url, manifest_url)
            print(f"{p}", file=sys.stderr)
            return True
        tried.append(f"{url} -> {r.status_code} {ctype}")
        r.close()
    print(f"gwt-fetch: canvas {c.index} ({c.label}) failed: {'; '.join(tried)}", file=sys.stderr)
    return False


# ---------------------------------------------------------------- Image API base, native width

def _is_image_info(doc) -> bool:
    if not isinstance(doc, dict) or "sequences" in doc or "items" in doc:
        return False
    return doc.get("protocol") == "http://iiif.io/api/image" or "/api/image/" in str(doc.get("@context", ""))


PAGE = re.compile(r"\{page(?::0?(\d+)d?)?\}")
NEGATIVE_PAGE_PAD = re.compile(r"\{page:-\d+d?\}")
MAX_PAGE_PAD = 32


def image_bases(spec: str, pages: str | None, pad: int = 0) -> list[tuple[int, str]]:
    """(position, base URL) for each image. `{page}` in the URL is replaced by each --pages number,
    `{page:04}` or `{page:04d}` by the number padded with zeros to 4 digits, and a plain `{page}`
    pads to --pad digits when --pad is given; an explicit width in the URL always wins over --pad."""
    base = re.sub(r"/info\.json$", "", spec.strip()).rstrip("/")
    padding_error = f"gwt-fetch: page padding must be 0 to {MAX_PAGE_PAD}"
    if NEGATIVE_PAGE_PAD.search(base):  # PAGE leaves it in the URL as written, so refuse it before any request
        raise SystemExit(padding_error)
    if not PAGE.search(base):
        if pages:
            raise SystemExit("gwt-fetch: --pages needs {page} in --image-base; the URL has no {page}")
        return [(1, base)]
    if not pages:
        raise SystemExit("gwt-fetch: --image-base with {page} needs --pages, e.g. --pages 1-20")
    want = parse_pages(pages)
    if not want:
        raise SystemExit(f"gwt-fetch: --pages {pages} selects no page")

    def repl(m, page):
        try:
            width = int(m.group(1)) if m.group(1) else pad
        except ValueError:  # past Python's limit on digits in an int conversion
            raise SystemExit(padding_error) from None
        if not 0 <= width <= MAX_PAGE_PAD:
            raise SystemExit(padding_error)
        return f"{page:0{width}d}" if width else str(page)

    return [(n, PAGE.sub(lambda m, page=n: repl(m, page), base)) for n in want]


def pixel_width(data: bytes) -> int | None:
    """Width in pixels of a JPEG or PNG, read from its header; None for anything else."""
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        return int.from_bytes(data[16:20], "big")
    if data[:2] != b"\xff\xd8":
        return None
    i = 2
    while i + 9 < len(data):
        if data[i] != 0xFF:
            return None
        marker = data[i + 1]
        if marker == 0xFF:  # fill byte
            i += 1
            continue
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:  # markers without a length
            i += 2
            continue
        size = int.from_bytes(data[i + 2:i + 4], "big")
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):  # start of frame
            return int.from_bytes(data[i + 7:i + 9], "big")
        i += 2 + size
    return None


NATIVE_URL = re.compile(r"/(?:full|(?:pct:)?[0-9.,]+)/[0-9]+,/0/default\.jpg$")


def _native_widths(info, region):
    """Respect size limits declared by the image service, including IIIF 2 profile entries."""
    width = int(info["width"])
    want = region_widths(region, width) if region else {width}
    height = int(info["height"]) if "height" in info else None
    if region and height is not None:
        _, y, _, h = region.split(",")
        if region.startswith("pct:"):
            height = math.ceil(height * float(h) / 100)
        else:
            height = min(int(h), height - int(y))
    if max(want) <= 0 or (height is not None and height <= 0):
        raise ValueError("region outside image")
    profile = info.get("profile", [])
    area = max(want) * height if height is not None else None
    for limits in [info, *(profile if isinstance(profile, list) else [profile])]:
        if not isinstance(limits, dict):
            continue
        limits = dict(limits)
        if "maxWidth" in limits:  # the Image API: a service that gives maxWidth alone caps the height at it too
            limits.setdefault("maxHeight", limits["maxWidth"])
        for key, value in (("maxWidth", max(want)), ("maxHeight", height), ("maxArea", area)):
            if key in limits and (value is None or value > int(limits[key])):
                raise ValueError(f"native request exceeds or cannot verify {key}")
    return width, want


def _fetch_native(client, store: Store, stem: str, label: str, base: str, source: str, referer: str,
                  region: str | None = None) -> bool:
    """Fetch one image at the width its info.json gives. Refuse (write nothing) a file of another width.

    With `region` the URL cuts it server-side and the width check is against the cut's width, not
    the page's. A file already saved at native width costs no request. One saved earlier from
    full/max (a plain run into the same folder) is kept, and the native image goes beside it as
    <stem>_native.
    """
    from .net import ArchiveRefused
    p = store.find(stem)
    row = store.rows.get(p.name) if p else None
    if row and not NATIVE_URL.search(row["image_url"]):
        stem += "_native"
        p = store.find(stem)
        row = store.rows.get(p.name) if p else None
    if row:
        return True
    try:
        info = client.json(f"{base}/info.json", referer=referer)
        width, want = _native_widths(info, region)
    except ArchiveRefused:
        raise
    except Exception as e:  # a missing page or a broken info.json fails this image, not the run
        print(f"gwt-fetch: {label}: {base}/info.json: {e.__class__.__name__}: {e}", file=sys.stderr)
        return False
    # A pct cut may round to either of two widths. Ask for the smaller: asking for the larger makes a
    # server whose cut is the smaller one enlarge it, which the Image API refuses without upscaling.
    requested = min(want)
    url = f"{base}/{region or 'full'}/{requested},/0/default.jpg"
    if store.done(stem, label, url, source):
        return True
    r = client.get(url, referer=referer)
    ctype = _image_type(r, url)
    if not r.ok:
        print(f"gwt-fetch: {label}: {url} -> {r.status_code} {ctype}", file=sys.stderr)
        r.close()
        return False
    got = pixel_width(r.content)
    if got not in want:
        if region:
            span = f"{min(want)}-{max(want)}" if len(want) > 1 else str(min(want))
            says = f"the {region} cut of {width} px is {span} px"
        else:
            says = f"info.json says {width}"
        print(f"gwt-fetch: {label}: {url} is {got} px wide, {says}; not saved "
              f"(the server rescaled it)", file=sys.stderr)
        return False
    p = store.write(stem, [r.content], ctype, label, url, source)
    print(f"{p}", file=sys.stderr)
    return True


def run_image_base(args, client) -> int:
    if getattr(args, "labels", None):
        raise SystemExit("gwt-fetch: --labels needs a manifest; --image-base has no labels to match")
    region = check_region(getattr(args, "region", None))
    bases = image_bases(args.image_base, args.pages, getattr(args, "pad", 0))
    print(f"gwt-fetch: {len(bases)} image(s) from a IIIF Image API base", file=sys.stderr)
    if args.list:
        for n, base in bases:
            print(f"{n}\t{base.rsplit('/', 1)[-1]}\t{base}/info.json")
        return 0
    _pace_canadiana(bases[0][1], client)
    store = Store(args.out)
    failed = 0
    for n, base in bases:
        label = base.rsplit("/", 1)[-1]
        referer = portal_referer(base) or f"{base}/info.json"
        stem = f"{n:04d}_{slug(label, 40)}"
        if region:
            stem += "_" + region_tag(region)
        ok = _fetch_native(client, store, stem, label, base, f"{base}/info.json", referer, region)
        failed += not ok
    if store.manifest.exists():
        print(f"gwt-fetch: manifest rows in {store.manifest}", file=sys.stderr)
    return 1 if failed else 0
