"""IIIF Presentation v2/v3: resolve a manifest, pick canvases, download each at the largest size served.

Also a bare IIIF Image API base (`--image-base .../info.json`), fetched at the native width that
info.json gives, for archives that serve no Presentation manifest.
"""
from __future__ import annotations

import json
import math
import re
import sys
from dataclasses import dataclass
from fractions import Fraction
from urllib.parse import parse_qs, unquote, urlsplit

from .iiif_manifest import ordered_canvases
from .net import ArchiveRefused
from .store import Store, slug


@dataclass
class Canvas:
    index: int          # 1-based position in the manifest
    label: str
    service: str        # Image API base URL, or "" when the canvas only has a static image
    service_v3: bool
    image: str          # the static image URL from the manifest (fallback)
    canvas_id: str = ""
    permalink: str = ""
    call_number: str = ""
    refused: str = ""


# ---------------------------------------------------------------- viewer URL -> manifest

ANTENATI = "https://antenati.cultura.gov.it/"
AD41 = "https://www.archives41.fr/"  # the archive's own viewer, never a page of another site
AD37 = "https://archives.touraine.fr/"  # same idea: the archive's own viewer


def portal_referer(url: str) -> str | None:
    """The Referer a portal's WAF wants, whatever page the URL came from; None when any will do.

    Antenati's manifest server (dam-antenati) and image server (iiif-antenati) answer 403 unless
    the Referer is the portal itself; the manifest URL as Referer is refused too. Archives du
    Loir-et-Cher (archives41) answers 403 to a request whose Referer is the manifest URL and 200 with
    its own viewer as Referer. Indre-et-Loire (archives.touraine.fr) serves its IIIF images with the
    toolkit's own User-Agent, and it gets its viewer as Referer too rather than the manifest URL,
    which is the shape archives41 refuses. A Referer says where the request comes from; it never
    pretends to be another client, so the toolkit keeps its own User-Agent here.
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
            manifest = unquote(q[key][0])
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


def _http_locator(text):
    """A locator URL, only when it is safe to show: absolute http(s), no credentials or controls."""
    if not isinstance(text, str) or any(ord(c) < 33 or ord(c) == 127 for c in text):
        return ""
    try:
        url = urlsplit(text)
    except ValueError:
        return ""
    return text if url.scheme in ("https", "http") and url.hostname and url.username is None else ""


def _locator_fields(canvas, id_field):
    """Keep an opaque canvas id as written; keep a locator URL only if safe to show."""
    identifier = canvas.get(id_field, "")
    permalink = _http_locator(canvas.get("ligeoPermalink"))
    if not isinstance(identifier, str) or any(ord(c) < 32 or ord(c) == 127 for c in identifier):
        identifier = ""
    elif identifier:
        try:
            url = urlsplit(identifier)
            scheme, netloc = url.scheme, url.netloc
        except ValueError:
            identifier = ""
        else:
            if scheme in ("https", "http"):
                identifier = _http_locator(identifier)
            elif any(separator in identifier for separator in (":", "/", "\\")):
                identifier = ""
    return identifier, permalink


AD41_MANIFEST_HOSTS = {"www.archives41.fr", "archives41.fr"}
MAX_CALL_NUMBER = 120


def _is_ligeo_object(value):
    return isinstance(value, dict) and any(isinstance(key, str) and key.startswith("ligeo") for key in value)


def _has_ligeo_terms(manifest, major, items):
    if _is_ligeo_object(manifest):
        return True
    if major == 2:
        # Even a marker in an unselected sequence tells us the manifest has access terms.
        return any(_is_ligeo_object(seq) or (isinstance(seq, dict)
                   and isinstance(seq.get("canvases"), list) and any(map(_is_ligeo_object, seq["canvases"])))
                   for seq in manifest.get("sequences") or [])
    return any(map(_is_ligeo_object, items))


def _ligeo_fields(manifest, canvas, required):
    if not required:
        return "", ""
    box = canvas.get("ligeoClasseur")
    value = box.get("unitid") if isinstance(box, dict) else None
    mark = value.strip(" ") if isinstance(value, str) and value.isprintable() else ""
    if len(mark) > MAX_CALL_NUMBER:
        mark = ""
    reuse = manifest.get("ligeoReUseProfil")
    if not isinstance(reuse, dict) or reuse.get("manifestDownloadable") is not True:
        return mark, "the archive does not mark this manifest downloadable"
    if canvas.get("ligeoRestrictedAccess") is not False:
        return mark, "the archive marks this view restricted, or does not state public access"
    return mark, ""


def canvases(manifest: dict, *, manifest_url="") -> list[Canvas]:
    out: list[Canvas] = []
    major, items = ordered_canvases(manifest)
    ligeo = urlsplit(manifest_url).hostname in AD41_MANIFEST_HOSTS or _has_ligeo_terms(manifest, major, items)
    if major == 2:
        for i, c in enumerate(items, 1):
            res = ((c.get("images") or [{}])[0]).get("resource", {}) or {}
            sid, v3 = _service(res)
            out.append(Canvas(i, _label(c.get("label")), sid, v3, res.get("@id", ""), *_locator_fields(c, "@id"),
                              *_ligeo_fields(manifest, c, ligeo)))
    else:  # v3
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
                              *_ligeo_fields(manifest, c, ligeo)))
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
    if region.startswith("pct:"):
        v = full * float(nums[2]) / 100
    else:
        x, w = float(nums[0]), float(nums[2])
        v = max(0.0, min(w, full - x))
    return {math.floor(v), round(v), math.ceil(v)}


def candidates(c: Canvas, region: str | None = None) -> list[str]:
    """Image URLs to try, best first: the largest size the Image API serves, then the static image.

    A service-backed crop only tries cropped URLs. A canvas with no service can only
    supply its whole static image.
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

def _unique_json_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON member")
        result[key] = value
    return result


def _reject_json_constant(_value):
    raise ValueError("nonstandard JSON constant")


class ManifestError(ValueError):
    """A manifest the reader will not use. The message says which refusal it is: a status, a page where a manifest
    was expected, or the JSON itself. One line for all of them hid the difference between a WAF and a broken file."""


def _refused_status(exc):
    """The HTTP status behind a failed request, or None when the client raises something else."""
    response = getattr(exc, "response", None)
    return getattr(response, "status_code", None)


def _read_manifest(client, manifest_url, referer):
    answer = client.get(manifest_url, referer=referer,
                        headers={"Accept": "application/json, application/ld+json"})
    try:
        answer.raise_for_status()
    except Exception as exc:  # requests raises HTTPError; a client of a caller may raise its own
        status = _refused_status(exc)
        if status is None:
            raise  # not a status this reader can name: keep the client's own error as it was
        if status in (401, 403):
            raise ManifestError(f"HTTP {status} for {manifest_url}: the archive refused this request "
                                f"(it may want a Referer from its own viewer, or refuse a non-browser client)") from exc
        raise ManifestError(f"HTTP {status} for {manifest_url}") from exc
    head = answer.content.lstrip()[:200].lower()
    if head.startswith(b"<"):
        raise ManifestError(f"the server answered with a page, not a manifest ({manifest_url}): "
                            f"a login, a consent screen or a bot gate, never JSON")
    try:
        manifest = json.loads(answer.content, object_pairs_hook=_unique_json_object,
                              parse_constant=_reject_json_constant)
    except ValueError as exc:
        raise ManifestError(f"invalid or ambiguous JSON: {exc}") from exc
    if not isinstance(manifest, dict):
        raise ManifestError("invalid or ambiguous JSON: a manifest must be a JSON object")
    return manifest


def run(args, client) -> int:
    locators = getattr(args, "locators", False)
    if locators and (not args.list or getattr(args, "image_base", None)):
        raise SystemExit("gwt-fetch: --locators requires --list with an IIIF Presentation manifest or viewer URL")
    if getattr(args, "image_base", None):
        if getattr(args, "count", False) or getattr(args, "probe", None):
            from . import probe
            return probe.run(args, client)
        return run_image_base(args, client)
    if not args.url:
        raise SystemExit("gwt-fetch: give a manifest or viewer URL, or --image-base URL")
    region = check_region(getattr(args, "region", None))
    manifest_url, referer = resolve(args.url, client)
    if _is_canadiana(urlsplit(manifest_url).hostname or "") and client.delay < CANADIANA_DELAY:
        print(f"gwt-fetch: Canadiana asks for {CANADIANA_DELAY:.0f} s between requests; waiting that long",
              file=sys.stderr)
        client.delay = CANADIANA_DELAY
    try:
        manifest = _read_manifest(client, manifest_url, referer)
    except (ValueError, RecursionError) as exc:
        print(f"gwt-fetch: manifest refused: {exc}", file=sys.stderr)
        return 1
    if _is_image_info(manifest):
        raise SystemExit(f"gwt-fetch: {manifest_url} is a IIIF Image API info.json, not a manifest; "
                         f"use --image-base {manifest_url}")
    cs = select(canvases(manifest, manifest_url=manifest_url), args.pages, args.labels)
    title = _label(manifest.get("label"))
    print(f"gwt-fetch: {title or manifest_url}: {len(cs)} canvas(es) selected", file=sys.stderr)
    if locators:
        print(json.dumps([dict(index=c.index, label=c.label, canvas_id=c.canvas_id, permalink=c.permalink,
                               **({"call_number": c.call_number} if c.call_number else {}))
                          for c in cs], ensure_ascii=False))
        return 0
    if args.list:
        _list_canvases(args, cs, region)
        return 0
    if cs and all(c.refused for c in cs):
        for c in cs:
            _report_refused(c)
        return 1
    store = Store(args.out)
    failed = sum(not _fetch_canvas(args, client, store, c, manifest_url, referer, region) for c in cs)
    if store.manifest.exists():
        print(f"gwt-fetch: manifest rows in {store.manifest}", file=sys.stderr)
    return 1 if failed else 0


def _list_canvases(args, cs, region=None):
    for c in cs:
        if c.refused:
            print(f"{c.index}\t{c.label}\t")
            continue
        url = f"{c.service}/info.json" if getattr(args, "native", False) and c.service else \
            (candidates(c, region) or [""])[0]
        print(f"{c.index}\t{c.label}\t{url}")


def _report_refused(canvas):
    print(f"gwt-fetch: canvas {canvas.index} not fetched: {canvas.refused}", file=sys.stderr)


def _fetch_canvas(args, client, store, c, manifest_url, referer, region=None):
    if c.refused:
        _report_refused(c)
        return False
    stem = f"{c.index:04d}_{slug(c.label, 40)}"
    if region and c.service:
        stem += "_" + slug(region)  # a cut is a different file from the whole page of the same stem
    if getattr(args, "native", False) and c.service:
        return _fetch_native(client, store, stem, c.label, c.service, manifest_url, referer, region)
    urls = candidates(c, region)
    if store.done(stem, c.label, urls[0] if urls else "", manifest_url):
        return True
    tried = []
    for url in urls:
        r = client.get(url, referer=referer, stream=True)
        ctype = r.headers.get("Content-Type", "")
        if r.ok and not ctype.startswith("text/"):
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
    if NEGATIVE_PAGE_PAD.search(base):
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
        except ValueError:
            raise SystemExit(padding_error) from None
        if not 0 <= width <= MAX_PAGE_PAD:
            raise SystemExit(padding_error)
        return f"{page:0{width}d}" if width else str(page)

    return [(n, PAGE.sub(lambda m, page=n: repl(m, page), base)) for n in want]


def pixel_size(data: bytes) -> tuple[int, int] | None:
    """(width, height) in pixels of a JPEG or PNG, read from its header; None for anything else."""
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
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
            return (int.from_bytes(data[i + 7:i + 9], "big"), int.from_bytes(data[i + 5:i + 7], "big"))
        i += 2 + size
    return None


def pixel_width(data: bytes) -> int | None:
    """Width in pixels of a JPEG or PNG, read from its header; None for anything else."""
    size = pixel_size(data)
    return size[0] if size else None


# An archive that answers a 404 with an image answers with its own error picture. The AD41 viewer sends a
# 256x256 JPEG: any image of exactly that size is a refusal, never a page.
ERROR_IMAGE = (256, 256)


NATIVE_URL = re.compile(r"/full/\d+,/0/default\.jpg$")


def _fetch_native(client, store: Store, stem: str, label: str, base: str, source: str, referer: str,
                  region: str | None = None) -> bool:
    """Fetch one image at the width its info.json gives. Refuse (write nothing) a file of another width.

    With `region` the URL cuts it server-side and the width check is against the cut's width, not
    the page's. A file already saved at native width costs no request. One saved earlier from
    full/max (a plain run into the same folder) is kept, and the native image goes beside it as
    <stem>_native.
    """
    p = store.find(stem)
    row = store.rows.get(p.name) if p else None
    if row and not NATIVE_URL.search(row["image_url"]):
        stem += "_native"
        p = store.find(stem)
        row = store.rows.get(p.name) if p else None
    if row:
        return True
    try:
        width = int(client.json(f"{base}/info.json", referer=referer)["width"])
    except ArchiveRefused:
        raise
    except Exception as e:  # a missing page or a broken info.json fails this image, not the run
        hint = ""
        if getattr(getattr(e, "response", None), "status_code", None) == 404:
            hint = (" (this server has no IIIF Image API endpoint for this unit: save the image from the archive's "
                    "viewer instead, for AD41 see gwt-ad41)")
        print(f"gwt-fetch: {label}: {base}/info.json: {e.__class__.__name__}: {e}{hint}", file=sys.stderr)
        return False
    # A region is asked at size `full`: the cut itself is the native pixels. Archives that only answer
    # `/full/` (AD41 among them) reply 404 to any other size, including the pixel width that a whole
    # image needs.
    size = 'full' if region else f'{width},'
    url = f"{base}/{region or 'full'}/{size}/0/default.jpg"
    if store.done(stem, label, url, source):
        return True
    r = client.get(url, referer=referer)
    ctype = r.headers.get("Content-Type", "")
    if not r.ok or ctype.startswith("text/"):
        print(f"gwt-fetch: {label}: {url} -> {r.status_code} {ctype}", file=sys.stderr)
        r.close()
        return False
    if pixel_size(r.content) == ERROR_IMAGE:
        print(f"gwt-fetch: {label}: {url} -> the archive's 256x256 error image, not the page; not saved",
              file=sys.stderr)
        r.close()
        return False
    got = pixel_width(r.content)
    want = region_widths(region, width) if region else {width}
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
    store = Store(args.out)
    failed = 0
    for n, base in bases:
        label = base.rsplit("/", 1)[-1]
        referer = portal_referer(base) or f"{base}/info.json"
        stem = f"{n:04d}_{slug(label, 40)}"
        if region:
            stem += "_" + slug(region)
        ok = _fetch_native(client, store, stem, label, base, f"{base}/info.json", referer, region)
        failed += not ok
    if store.manifest.exists():
        print(f"gwt-fetch: manifest rows in {store.manifest}", file=sys.stderr)
    return 1 if failed else 0


NATIVE_URL = re.compile(r"/full/\d+,/0/default\.jpg$")



