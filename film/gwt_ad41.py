"""Read one public AD41 IIIF view, locally, without accounts or tree access."""
from __future__ import annotations

import argparse
import errno
import hashlib
import http.client
import math
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from gwt_gate import Gate, Paused, challenge

HOST = 'https://www.archives41.fr'
ARK = r'/ark:/57457/vta[A-Za-z0-9]{4,80}'
MANIFEST = re.compile(re.escape(HOST) + ARK + r'/manifest\Z')
SERVICE = re.compile(re.escape(HOST) + r'/iiif/(?:[A-Za-z0-9_-]+/){1,12}[A-Za-z0-9_-]+\.[Jj][Pp][Ee]?[Gg]\Z')
PRESENTATION = ('http://iiif.io/api/presentation/2/context.json', 'https://iiif.io/api/presentation/2/context.json')
IMAGE_CONTEXT = ('http://iiif.io/api/image/2/context.json', 'https://iiif.io/api/image/2/context.json')
LEVELS = ('http://iiif.io/api/image/2/level1.json', 'http://iiif.io/api/image/2/level2.json',
          'https://iiif.io/api/image/2/level1.json', 'https://iiif.io/api/image/2/level2.json')
ARCHIVE = 'Archives départementales de Loir-et-Cher (AD41)'
MANIFEST_LIMIT = 12 * 1024 * 1024
IMAGE_LIMIT = 12 * 1024 * 1024
CANVAS_LIMIT = 3000
PIXEL_LIMIT = 4_000_000
OUT_WIDTH = 1600
LANE = 'ad41-iiif'
GATE_DIR = '~/.cache/gwt-gate-ad41'


class Invalid(ValueError):
    pass


class Unavailable(RuntimeError):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        return None  # Stop even on a same-site redirect to sign-in or a changed route.


def _object(x):
    if not isinstance(x, dict):
        raise Invalid('unrecognised IIIF structure')
    return x


def _only(items):
    if not isinstance(items, list) or len(items) != 1:
        raise Invalid('expected exactly one sequence or image')
    return _object(items[0])


def _count(value, limit):
    if type(value) is not int or not 1 <= value <= limit:
        raise Invalid('size or view number out of range')
    return value


def _fields(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise Invalid('the manifest repeats a key')
        out[key] = value
    return out


def parse_manifest(raw, url):
    if not MANIFEST.fullmatch(url) or len(raw) > MANIFEST_LIMIT:
        raise Invalid('expected the HTTPS URL of a public AD41 manifest')
    m = _object(json.loads(raw, object_pairs_hook=_fields))
    reuse = _object(m.get('ligeoReUseProfil'))
    if (m.get('@context') not in PRESENTATION or m.get('@type') != 'sc:Manifest'
            or m.get('@id') != url or reuse.get('manifestDownloadable') is not True):
        raise Invalid('not a downloadable AD41 manifest in IIIF Presentation 2')
    canvases = _only(m.get('sequences')).get('canvases')
    if not isinstance(canvases, list):
        raise Invalid('the sequence has no views')
    _count(len(canvases), CANVAS_LIMIT)
    return canvases


def _download_announced(row, service):
    """Match the official original-download announcement to this exact image; never request it."""
    renders = row.get('rendering')
    resource_path = '/data/files/ad41.diffusion/images/' + service.removeprefix(HOST + '/iiif/')
    if row.get('ligeoMediaPath') != resource_path or not isinstance(renders, list):
        return False
    for item in renders:
        if not isinstance(item, dict) or not isinstance(item.get('format'), str) or not isinstance(item.get('@id'), str):
            continue
        if item['format'].lower() not in ('image/jpg', 'image/jpeg'):
            continue
        url = item['@id']
        try:
            parts = urlsplit(url)
            args = parse_qsl(parts.query, strict_parsing=True, max_num_fields=1)
        except ValueError:
            continue
        if (url.startswith(HOST + '/archive/download?') and parts.path == '/archive/download'
                and not parts.fragment and args == [('file', HOST + resource_path)]):
            return True
    return False


def view(canvases, url, number):
    _count(number, len(canvases))
    row = _object(canvases[number - 1])
    # Missing or malformed privacy is not permission, even with an image URL present.
    if row.get('ligeoRestrictedAccess') is not False:
        raise Unavailable('view restricted, or public access not stated')
    base = url.removesuffix('/manifest')
    canvas_id = row.get('@id')
    permalink = row.get('ligeoPermalink')
    box = _object(row.get('ligeoClasseur'))
    mark, filename = box.get('unitid'), box.get('strImageBase')
    if (row.get('@type') != 'sc:Canvas' or canvas_id != f'{base}/canvas/0/{number}'
            or not isinstance(filename, str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,180}', filename)
            or permalink != f'{base}/img:{filename}' or box.get('ark') != base.removeprefix(HOST)
            or not isinstance(mark, str) or not 1 <= len(mark.strip()) <= 120
            or not mark.isprintable()):
        raise Invalid('call number, view number or permalink cannot be verified')
    painting = _only(row.get('images'))
    src = _object(painting.get('resource'))
    service = _object(src.get('service'))
    sid = service.get('@id')
    if (painting.get('on') != canvas_id or painting.get('motivation') != 'sc:painting'
            or src.get('format') != 'image/jpeg' or src.get('@type') != 'dctypes:Image'
            or service.get('@context') not in IMAGE_CONTEXT or service.get('profile') not in LEVELS
            or 'service' in service or not isinstance(sid, str) or not SERVICE.fullmatch(sid)
            or Path(sid).stem != filename):
        raise Invalid('public JPEG service of this image cannot be verified')
    # Image-service coordinates refer to the resource pixels, not the canvas layout.
    dimensions = (_count(src.get('width'), 30000), _count(src.get('height'), 30000))
    # Citing a view never downloads it, so only `image` needs the original-download announcement.
    return {'archive': ARCHIVE, 'call_number': mark.strip(), 'view': number, 'total_views': len(canvases),
            'manifest': url, 'permalink': permalink, 'image_size': list(dimensions),
            'download_announced': _download_announced(row, sid)}, sid


def image_request(service, dimensions, region):
    w, h = dimensions
    if region is not None:
        if not re.fullmatch(r'\d{1,5},\d{1,5},\d{1,5},\d{1,5}', region, re.ASCII):
            raise Invalid('--crop takes x,y,width,height in pixels')
        x, y, rw, rh = map(int, region.split(','))
        if not rw or not rh or x + rw > w or y + rh > h or rw * rh > PIXEL_LIMIT:
            raise Invalid('crop outside the image or over the pixel limit')
        return f'{service}/{x},{y},{rw},{rh}/full/0/default.jpg', (rw, rh)
    width = min(w, OUT_WIDTH, max(1, int((PIXEL_LIMIT * w / h) ** 0.5)))
    while width > 1 and width * math.ceil(h * width / w) > PIXEL_LIMIT:
        width -= 1  # the server may round the height up
    if h * width / w < 1:
        raise Invalid('the preview would be less than one pixel high')
    return f'{service}/full/{width},/0/default.jpg', (width, h * width / w)


def _challenge(body, url):
    if challenge(body, url):
        return True
    page = body[:65536].lower()
    return b'anubis_challenge' in page or b'/.within.website/x/cmd/anubis/' in page


def _read(opener, gate, url, accept, limit):
    gate.wait(LANE)
    try:
        req = Request(url, headers={'Accept': accept, 'Accept-Encoding': 'identity',
                                    'User-Agent': 'gramps-web-toolkit AD41 IIIF'}, method='GET')
        with opener.open(req, timeout=20) as resp:
            if resp.status != 200 or resp.geturl() != url:
                raise Unavailable('partial answer or redirect; no other route is tried')
            declared = resp.headers.get('Content-Length')
            if declared is not None and (not declared.isascii() or not declared.isdecimal() or int(declared) > limit):
                raise Unavailable('answer over the size limit or with an invalid length')
            if resp.headers.get('Content-Encoding', 'identity').lower() != 'identity':
                raise Unavailable('unsupported content encoding')
            media = resp.headers.get_content_type()
            allowed = {'application/json', 'application/ld+json'} if accept == 'application/json' else {'image/jpeg'}
            if media not in allowed:
                prefix = resp.read(65536) if media == 'text/html' else b''
                if _challenge(prefix, url):
                    gate.hit(LANE, 'AD41 challenge')
                raise Unavailable('unexpected content type; no other route is tried')
            body = resp.read(limit + 1)
            if len(body) > limit or (declared is not None and len(body) != int(declared)):
                raise Unavailable('answer truncated or over the size limit')
            return body
    except HTTPError as exc:
        with exc:
            if exc.code == 429:
                gate.hit(LANE, 'AD41 HTTP 429', retry_after=exc.headers.get('Retry-After'),
                         server_date=exc.headers.get('Date'))
            elif exc.code in (401, 403):
                gate.block(24, f'AD41 HTTP {exc.code}')
            elif (exc.code == 503 and exc.headers.get('Retry-After')) or (
                    exc.headers.get_content_type() == 'text/html' and _challenge(exc.read(65536), url)):
                gate.hit(LANE, f'AD41 HTTP {exc.code}', retry_after=exc.headers.get('Retry-After'),
                         server_date=exc.headers.get('Date'))
            raise Unavailable(f'AD41 answered HTTP {exc.code}; no retry and no other route') from None
    except (URLError, TimeoutError, http.client.HTTPException, OSError):
        # A reset or a cut-off body during read() is a network failure, not a local one.
        raise Unavailable('AD41 did not answer in full; no retry') from None


def _decoder():
    try:
        from PIL import Image, ImageFile
    except ImportError:
        raise Unavailable('saving images needs the toolkit crop extra (Pillow)') from None
    if ImageFile.LOAD_TRUNCATED_IMAGES:
        raise Unavailable('the decoder is set to accept truncated images')

    def dimensions(data):
        if not data.startswith(b'\xff\xd8') or not data.endswith(b'\xff\xd9'):
            raise Unavailable('incomplete or unreadable JPEG')
        try:
            with Image.open(BytesIO(data), formats=('JPEG',)) as image:
                w, h = image.size
                if image.format != 'JPEG' or min(w, h) < 1 or w * h > PIXEL_LIMIT:
                    raise Unavailable('JPEG over the pixel limit')
                image.load()  # A header and end-of-image marker alone do not verify a JPEG.
                return w, h
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
            raise Unavailable('JPEG cannot be decoded') from None

    return dimensions


def _save_new(path, data):
    # Only expose a complete, private file; the link fails if anybody took the output name in the meantime.
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.gwt-ad41-', delete=False) as output:
        scratch = output.name
        try:
            output.write(data)
            output.close()
            try:
                os.link(scratch, path)
            except OSError as exc:
                if exc.errno not in (errno.ENOTSUP, errno.EPERM, errno.EXDEV):
                    raise
                _write_exclusive(path, data)  # a filesystem without hard links (FAT, some SMB mounts)
        finally:
            os.unlink(scratch)


def _write_exclusive(path, data):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, 'wb') as output:
            output.write(data)
    except BaseException:
        os.unlink(path)
        raise


def main(argv=None, *, opener=None, gate=None):
    p = argparse.ArgumentParser(prog='gwt-ad41', description=__doc__, allow_abbrev=False)
    s = p.add_subparsers(dest='cmd', required=True)
    for name, desc in [('manifest', 'count the views in a manifest'), ('view', 'cite one public view'),
                       ('image', 'save one public view, or one crop of it, as a local JPEG')]:
        q = s.add_parser(name, help=desc, allow_abbrev=False)
        q.add_argument('manifest', help='the HTTPS /manifest URL from the official AD41 viewer')
        q.add_argument('--gate-dir', help=f'shared request gate state (default {GATE_DIR})')
        if name != 'manifest':
            q.add_argument('--view', type=int, required=True, help='one-based view number, not a folio')
        if name == 'image':
            q.add_argument('--out', type=Path, required=True, help='a new .jpg file; never overwritten')
            q.add_argument('--crop', help='x,y,width,height in image-service pixels, not canvas pixels')
    a = p.parse_args(argv)
    try:
        if not MANIFEST.fullmatch(a.manifest):
            raise Invalid('expected the HTTPS /manifest URL from the official AD41 viewer')
        if a.cmd == 'image':
            if a.out.suffix.lower() not in ('.jpg', '.jpeg'):
                raise Invalid('--out must end in .jpg or .jpeg')
            if a.out.exists() or a.out.is_symlink():
                raise Invalid(f'{a.out} already exists; it is never overwritten')
            if not a.out.parent.is_dir() or not os.access(a.out.parent, os.W_OK):
                raise Invalid(f'{a.out.parent} is not a writable folder')
        if a.cmd == 'image':
            decode = _decoder()   # fail before an archive request if the extra is missing
        if opener is None:
            opener = build_opener(ProxyHandler({}), NoRedirect)
        if gate is None:
            gate = Gate(a.gate_dir or GATE_DIR, start=3, floor=3, per_hour=30, burst=2, cooldown=12, max_wait=12)
        pages = parse_manifest(_read(opener, gate, a.manifest, 'application/json', MANIFEST_LIMIT), a.manifest)
        if a.cmd == 'manifest':
            result = {'archive': ARCHIVE, 'manifest': a.manifest, 'total_views': len(pages)}
        else:
            result, service = view(pages, a.manifest, a.view)
        if a.cmd == 'image':
            if not result['download_announced']:
                raise Unavailable('the archive does not announce an original download for this view')
            image_url, expected = image_request(service, result['image_size'], a.crop)
            data = _read(opener, gate, image_url, 'image/jpeg', IMAGE_LIMIT)
            w, h = decode(data)
            height_error = 0 if a.crop else 1
            if w * h > PIXEL_LIMIT or w != expected[0] or abs(h - expected[1]) > height_error:
                raise Unavailable('the JPEG size differs from the one requested')
            _save_new(a.out, data)
            result.update(bytes=len(data), sha256=hashlib.sha256(data).hexdigest(), out=str(a.out))
    except Invalid as exc:
        print(f'gwt-ad41: {exc}', file=sys.stderr)
        return 2
    except (ValueError, UnicodeError, RecursionError):
        print('gwt-ad41: the manifest is not readable JSON', file=sys.stderr)
        return 2
    except Unavailable as exc:
        print(f'gwt-ad41: {exc}', file=sys.stderr)
        return 3
    except Paused as exc:
        where = a.gate_dir or GATE_DIR
        print(f'gwt-ad41: {exc}. To end it early: gwt-gate --dir {where} clear <reason>', file=sys.stderr)
        return 3
    except OSError as exc:
        print(f'gwt-ad41: could not write the local file: {exc.strerror or exc}', file=sys.stderr)
        return 4
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
