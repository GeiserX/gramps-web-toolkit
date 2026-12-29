"""Read one public AD41 IIIF view, locally, without accounts or tree access."""
from __future__ import annotations

import argparse
import datetime
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl, quote, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

# The tool reads its siblings from a checkout: without them on the path, running it from anywhere but
# its own folder fails with ModuleNotFoundError (gwt_fetch, gwt_gate). Ask for them here, so no PYTHONPATH.
for _sibling in ('fetch', 'gate', 'core'):
    _path = Path(__file__).resolve().parents[1] / _sibling
    if _path.is_dir() and str(_path) not in sys.path:
        sys.path.insert(0, str(_path))
from gwt_fetch.iiif_manifest import ordered_canvases
from gwt_gate import Gate, Paused, challenge

HOST = 'https://www.archives41.fr'
USER_AGENT = 'gramps-web-toolkit AD41 IIIF'
REFERER = HOST + '/'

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
ERROR_IMAGE = (256, 256)  # el JPEG con el que el visor contesta un 404
PIXEL_LIMIT = 4_000_000
OUT_WIDTH = 1600
LANE = 'ad41-iiif'
INFO = re.compile(re.escape(HOST) + r'/iiif/(?:[A-Za-z0-9_-]+/){1,12}[A-Za-z0-9_-]+_[0-9]{4}\.[Jj][Pp][Ee]?[Gg]/info\.json\Z')
INFO_LIMIT = 64 * 1024


class Invalid(ValueError):
    pass


class Unavailable(RuntimeError):
    pass


class Missing(Unavailable):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        return None  # Stop even on a same-site redirect to sign-in or a changed route.


def _object(x):
    if not isinstance(x, dict):
        raise Invalid('IIIF structure not recognised')
    return x


def _only(items):
    if not isinstance(items, list) or len(items) != 1:
        raise Invalid('exactly one unambiguous sequence or image is required')
    return _object(items[0])


def _count(value, limit):
    if type(value) is not int or not 1 <= value <= limit:
        raise Invalid('size or vue number out of limits')
    return value


def _fields(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise Invalid('the manifest holds a duplicate key')
        out[key] = value
    return out


def parse_manifest(raw, url):
    if not MANIFEST.fullmatch(url) or len(raw) > MANIFEST_LIMIT:
        raise Invalid('an HTTPS URL of a public AD41 manifest is required')
    m = _object(json.loads(raw, object_pairs_hook=_fields))
    reuse = _object(m.get('ligeoReUseProfil'))
    if (m.get('@context') not in PRESENTATION or m.get('@type') != 'sc:Manifest'
            or m.get('@id') != url or reuse.get('manifestDownloadable') is not True):
        raise Invalid('public AD41 manifest or Presentation 2 format not confirmed')
    major, canvases = ordered_canvases(m, require_one_sequence=True)
    if major != 2 or not isinstance(canvases, list):
        raise Invalid('the sequence holds no vues')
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
        raise Unavailable('view restricted, or public access not explicitly confirmed')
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
        raise Invalid('the archive cote, ordinal or permalink cannot be verified')
    painting = _only(row.get('images'))
    src = _object(painting.get('resource'))
    service = _object(src.get('service'))
    sid = service.get('@id')
    if (painting.get('on') != canvas_id or painting.get('motivation') != 'sc:painting'
            or src.get('format') != 'image/jpeg' or src.get('@type') != 'dctypes:Image'
            or service.get('@context') not in IMAGE_CONTEXT or service.get('profile') not in LEVELS
            or 'service' in service or not isinstance(sid, str) or not SERVICE.fullmatch(sid)
            or Path(sid).stem != filename):
        raise Invalid('public JPEG service of the same file not verifiable')
    if not _download_announced(row, sid):
        raise Unavailable('the archive does not announce the original download of this vue')
    # Image-service coordinates refer to the resource pixels, not the canvas layout.
    dimensions = (_count(src.get('width'), 30000), _count(src.get('height'), 30000))
    return {'archivo': ARCHIVE, 'cota': mark.strip(), 'vista': number, 'total_vistas': len(canvases),
            'manifiesto': url, 'permalink': permalink, 'dimensiones_imagen': list(dimensions)}, sid


def view_list(canvases, url):
    """Every view of the manifest with its full-size image address; a view that cannot be read says why."""
    out = []
    for number, row in enumerate(canvases, 1):
        try:
            meta, service = view(canvases, url, number)
        except (Unavailable, Invalid) as exc:
            out.append({'vista': number, 'no_disponible': str(exc)})
            continue
        label = row.get('label')
        out.append({'vista': number, 'rotulo': label if isinstance(label, str) else '', 'cota': meta['cota'],
                    'permalink': meta['permalink'], 'dimensiones_imagen': meta['dimensiones_imagen'],
                    'imagen': f'{service}/full/full/0/default.jpg'})
    return out


def screen_region(box, shown, size):
    """(x, y, w, h) in image pixels of `box`, a rectangle on screen, given `shown`, where the whole image lies on
    screen (it may start off screen), and its native `size`. The box is clipped to the image. Also the two scales."""
    fx, fy = size[0] / shown[2], size[1] / shown[3]
    left = max(0, round((box[0] - shown[0]) * fx))
    top = max(0, round((box[1] - shown[1]) * fy))
    right = min(size[0], round((box[0] + box[2] - shown[0]) * fx))
    bottom = min(size[1], round((box[1] + box[3] - shown[1]) * fy))
    if right <= left or bottom <= top:
        raise Invalid('the box falls outside the image')
    return (left, top, right - left, bottom - top), (fx, fy)


def box_command(a):
    try:
        def numbers(text, count):
            parts = [float(v) for v in re.split('[,x]', text)]
            if len(parts) != count or not all(abs(v) < 1e6 for v in parts) or min(parts[-2:]) <= 0:
                raise ValueError
            return parts
        box, shown, size = numbers(a.caja, 4), numbers(a.pantalla, 4), [int(v) for v in numbers(a.tamano, 2)]
        region, (fx, fy) = screen_region(box, shown, size)
    except (Invalid, ValueError) as exc:
        print(f'gwt-ad41: {exc or "--caja and --pantalla are x,y,width,height; --tamano is WIDTHxHEIGHT"}', file=sys.stderr)
        return 2
    if abs(fx - fy) > 0.01 * fx:
        print(f'gwt-ad41: warning: the horizontal scale ({fx:.3f}) and the vertical one ({fy:.3f}) do not match: '
              'measure --pantalla over the whole image', file=sys.stderr)
    if region[2] * region[3] > PIXEL_LIMIT:
        print(f'gwt-ad41: warning: the region is over {PIXEL_LIMIT} pixels; --recorte will refuse it', file=sys.stderr)
    print(','.join(map(str, region)))
    return 0


def image_request(service, dimensions, region):
    w, h = dimensions
    if region is not None:
        if not re.fullmatch(r'\d{1,5},\d{1,5},\d{1,5},\d{1,5}', region, re.ASCII):
            raise Invalid('the crop needs x,y,width,height in pixels')
        x, y, rw, rh = map(int, region.split(','))
        if not rw or not rh or x + rw > w or y + rh > h or rw * rh > PIXEL_LIMIT:
            raise Invalid('crop outside the image or over the pixel limit')
        return f'{service}/{x},{y},{rw},{rh}/full/0/default.jpg', (rw, rh)
    width = min(w, OUT_WIDTH, max(1, int((PIXEL_LIMIT * w / h) ** 0.5)))
    return f'{service}/full/{width},/0/default.jpg', (width, h * width / w)


COTE = re.compile(r'(?:DEMO-)?(\d{1,3})/(\d{1,3})', re.ASCII)  # DEMO-: cotes inventadas de los ejemplos
FOLDER = re.compile(r'[A-Za-z0-9_-]{1,80}')
# The extension is not the same in both fonds: the greffe serves .jpg and the e-depot .JPG, and asking with the
# other one is a 404 that looks like a missing image.
FONDS = {'e-depot': ('FRAD041_E_DEPOT', 'FRAD041_E_DEPOT', '.JPG'),
         '4e': ('FRAD041_REGPAROI', 'FRAD041_4_E', '.jpg'),
         '5mi': ('FRAD041_5_MI', 'FRAD041_5_MI', '.jpg')}
# The 5 MI series is served by the Image API v2 from a folder with the cote glued together and no separators
# (`5MI225R3`), holding files that do keep them (`FRAD041_5_MI_225_R3_0271.jpg`), and the size asked as a width
# (1600) instead of `max`; the cote is `NNN_RNNN` and does not follow the year. Checked on 2026-12-29 against the
# manifest of a 5 MI roll (its canvas service names this address) and against the image itself: 200 and a JPEG,
# where the encoded `/iiif/2/%2Fdata%2Ffiles...` path answers 404.
FIVE_MI = re.compile(r'(?:DEMO-)?(\d{1,3})_R(\d{1,3})', re.ASCII)
FIVE_MI_FOLDER = '5MI%dR%d'
FIVE_MI_SIZE = '1600,'


def image_address(fonds, commune, cote, vue):
    """The address of the image service of a vue: unit to three digits, vue to four. It asks for nothing.
"""
    if not 1 <= vue <= 9999:
        raise Invalid('--cote SERIE/UNIDAD, --comuna as in the file path and --vue 1-9999 are required')
    if fonds == '5mi':
        m = FIVE_MI.fullmatch(cote or '')
        if not m:
            raise Invalid('the 5 MI series takes --cote NNN_RNNN, for example DEMO-298_R096, and --vue 1-9999')
        folder = FIVE_MI_FOLDER % (int(m[1]), int(m[2]))
        unit = f'FRAD041_5_MI_{int(m[1]):03d}_R{int(m[2]):03d}'
        return f'{HOST}/iiif/FRAD041_5_MI/{folder}/{unit}_{vue:04d}.jpg'
    m = COTE.fullmatch(cote or '')
    if not m or not FOLDER.fullmatch(commune or ''):
        raise Invalid('--cote SERIE/UNIDAD, --comuna as in the file path and --vue 1-9999 are required')
    folder, prefix, ext = FONDS[fonds]
    unit = f'{prefix}_{int(m[1]):03d}_{int(m[2]):03d}'
    return f'{HOST}/iiif/{folder}/{commune}/{unit}/{unit}_{vue:04d}{ext}'


def iiif_request(address, size='max'):
    """The IIIF image request that opens the view at the size the server holds: what a reader opens from a cote
    alone, with no ark, no catalogue and no browser. The 5 MI series asks for a width instead of `max`."""
    return f'{address}/full/{size}/0/default.jpg'


ARKS_FILE = 'arks.tsv'
ARK_ID = re.compile(r'vta[A-Za-z0-9]{4,80}', re.ASCII)
ARK_HEADER = 'cote\tark\trecorded\n'


def arks_path(explicit=None):
    """Where the cote to ark map lives: the file given, else $GWT_STATE_DIR/arks.tsv, else the usual state dir."""
    if explicit is not None:
        return Path(explicit)
    return Path(os.environ.get('GWT_STATE_DIR') or Path.home() / '.local' / 'state' / 'gwt') / ARKS_FILE


def read_arks(path):
    """{cote: (ark, recorded)} from the map. A missing file is an empty map; a row that is not cote, ark and date
    is refused, because a half-read map would send the reader to another book without saying so."""
    if not path.is_file():
        return {}
    rows = {}
    for number, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
        if not line.strip() or (number == 1 and line.split('\t')[0] == 'cote'):
            continue
        cells = line.split('\t')
        if len(cells) != 3 or not COTE.fullmatch(cells[0]) or not ARK_ID.fullmatch(cells[1]):
            raise Invalid(f'{path}: line {number} is not cote, ark and date')
        rows[cells[0]] = (cells[1], cells[2])
    return rows


def record_ark(path, cote, ark, today):
    """One cote keeps one ark: 'added', 'already' when the same pair is recorded again, 'conflict' when the cote
    already carries another ark, and then nothing is written."""
    rows = read_arks(path)
    if cote in rows:
        return 'already' if rows[cote][0] == ark else 'conflict'
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = not path.exists() or not path.read_text(encoding='utf-8').strip()
    with path.open('a', encoding='utf-8') as fh:
        if fresh:
            fh.write(ARK_HEADER)
        fh.write(f'{cote}\t{ark}\t{today}\n')
    return 'added'


def manifest_for(rows, cote):
    """The manifest address of a cote already in the map: the step that used to mean opening the viewer."""
    if cote not in rows:
        raise Unavailable('that cote has no ark recorded; record it once with --ark')
    return f'{HOST}/ark:/57457/{rows[cote][0]}/manifest'


def ark_command(a):
    """`ark`: record a cote once, or give back the manifest address of one already recorded."""
    try:
        if not COTE.fullmatch(a.cote):
            raise Invalid('--cote SERIE/UNIDAD is required, for example DEMO-900/6')
        path = arks_path(a.file)
        if a.ark is not None:
            if not ARK_ID.fullmatch(a.ark):
                raise Invalid('--ark vta... is required, as the viewer shows it')
            today = a.fecha or datetime.date.today().isoformat()
            if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', today):
                raise Invalid('--fecha goes as 2026-12-28')
            result = record_ark(path, a.cote, a.ark, today)
            if result == 'conflict':
                print(f'gwt-ad41: the cote {a.cote} already carries another ark; nothing is written', file=sys.stderr)
                return 1
            if a.json:
                print(json.dumps({'cota': a.cote, 'ark': a.ark, 'fecha': today, 'resultado': result,
                                  'manifiesto': f'{HOST}/ark:/57457/{a.ark}/manifest',
                                  'fichero': str(path)}, ensure_ascii=False))
            else:
                print(f'{a.cote}\t{a.ark}\t{result}')
            return 0
        rows = read_arks(path)
        manifest = manifest_for(rows, a.cote)
        if a.json:
            print(json.dumps({'cota': a.cote, 'ark': rows[a.cote][0], 'fecha': rows[a.cote][1],
                              'manifiesto': manifest, 'fichero': str(path)}, ensure_ascii=False))
        else:
            print(manifest)
        return 0
    except Unavailable as exc:
        print(f'gwt-ad41: {exc}', file=sys.stderr)
        return 1
    except Invalid as exc:
        print(f'gwt-ad41: {exc}', file=sys.stderr)
        return 2


def halves(dimensions):
    """The --recorte boxes of each page of a double page, at native size. A page over the pixel limit of one request
    is cut into horizontal strips, top to bottom."""
    w, h = dimensions
    out = {}
    for side, x, width in (('left', 0, w // 2), ('right', w // 2, w - w // 2)):
        strips = -(-width * h // PIXEL_LIMIT)
        while width * -(-h // strips) > PIXEL_LIMIT:
            strips += 1
        step = -(-h // strips)
        out[side] = [f'{x},{y},{width},{min(step, h - y)}' for y in range(0, h, step)]
    return out


def _challenge(body, url):
    if challenge(body, url):
        return True
    page = body[:65536].lower()
    return b'anubis_challenge' in page or b'/.within.website/x/cmd/anubis/' in page


def _read(opener, gate, url, accept, limit):
    gate.wait(LANE)
    try:
        req = Request(url, headers={'Accept': accept, 'Accept-Encoding': 'identity',
                                    'User-Agent': USER_AGENT, 'Referer': REFERER}, method='GET')
        with opener.open(req, timeout=20) as resp:
            if resp.status != 200 or resp.geturl() != url:
                raise Unavailable('partial answer or redirect; no other route is tried')
            declared = resp.headers.get('Content-Length')
            if declared is not None and (not declared.isascii() or not declared.isdecimal() or int(declared) > limit):
                raise Unavailable('response over the limit or invalid length')
            if resp.headers.get('Content-Encoding', 'identity').lower() != 'identity':
                raise Unavailable('remote encoding not accepted')
            media = resp.headers.get_content_type()
            allowed = {'application/json', 'application/ld+json'} if accept == 'application/json' else {'image/jpeg'}
            if media not in allowed:
                prefix = resp.read(65536) if media == 'text/html' else b''
                if _challenge(prefix, url):
                    gate.hit(LANE, 'AD41 challenge')
                raise Unavailable('answer type not allowed; no other route is tried')
            body = resp.read(limit + 1)
            if len(body) > limit or (declared is not None and len(body) != int(declared)):
                raise Unavailable('truncated response or one over the limit')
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
            raise (Missing if exc.code == 404 else Unavailable)(
                f'AD41 answered HTTP {exc.code}; no retry and no fallback') from None
    except (URLError, TimeoutError):
        raise Unavailable('AD41 did not answer; nothing was retried') from None


def _decoder():
    try:
        from PIL import Image, ImageFile
    except ImportError:
        raise Unavailable('saving images needs the Toolkit crop extra (Pillow)') from None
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
            raise Unavailable('a JPEG that cannot be decoded') from None

    return dimensions


def _save_new(path, data):
    # Only expose a complete, private file; the link fails if anybody took the output name in the meantime.
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.gwt-ad41-', delete=False) as output:
        scratch = output.name
        try:
            output.write(data)
            output.close()
            os.link(scratch, path)
        finally:
            os.unlink(scratch)


def info_size(raw):
    """(width, height) of an Image API info.json; None for the 256x256 error picture."""
    doc = _object(json.loads(raw))
    size = (_count(doc.get('width'), 30000), _count(doc.get('height'), 30000))
    return None if size == ERROR_IMAGE else size


def view_url(info_url, view):
    return re.sub(r'_[0-9]{4}(\.[A-Za-z]+/info\.json)\Z', lambda m: f'_{view:04d}{m[1]}', info_url)


def count_views(exists, low=0, high=None):
    """(last view seen, first view missing) by doubling and then halving; views are numbered without gaps.
    `exists` may raise: the bounds reached are then in the exception's `bounds`."""
    try:
        while high is None:
            probe = min(max(64, low * 2), 9999)
            if exists(probe):
                if probe == 9999:
                    return probe, None
                low = probe
            else:
                high = probe
        while high - low > 1:
            mid = (low + high) // 2
            if exists(mid):
                low = mid
            else:
                high = mid
    except (Unavailable, Paused) as exc:
        exc.bounds = (low, high)
        raise
    return low, high


def _gate(max_wait=12):
    state = Path(os.environ.get('XDG_CACHE_HOME') or Path.home() / '.cache') / 'gwt-gate' / 'archives41.fr'
    return Gate(str(state), start=3, floor=3, per_hour=30, burst=2, cooldown=12, max_wait=max_wait)


def probe(a, opener, gate):
    try:
        if not INFO.fullmatch(a.info):
            raise Invalid('info')
        if a.cmd == 'info' and a.ancho_cm is not None and not 1 <= a.ancho_cm <= 200:
            raise Invalid('ancho')
        if a.cmd == 'count' and not (0 <= a.desde <= 9999 and (a.hasta is None or a.desde < a.hasta <= 9999)):
            raise Invalid('limites')
        opener = opener or build_opener(ProxyHandler({}), NoRedirect)
        # counting waits out the same pace instead of giving up after the first two probes
        gate = gate or _gate(600 if a.cmd == 'count' else 12)

        def size_of(url):
            return info_size(_read(opener, gate, url, 'application/json', INFO_LIMIT))

        if a.cmd == 'info':
            size = size_of(a.info)
            if size is None:
                raise Unavailable('is the 256x256 error image, not a vue')
            result = {'archivo': ARCHIVE, 'info': a.info, 'dimensiones_imagen': list(size)}
            if a.ancho_cm:
                result['pixeles_por_cm'] = round(size[0] / a.ancho_cm, 1)
        else:
            def exists(view):
                try:
                    return size_of(view_url(a.info, view)) is not None
                except Missing:
                    return False

            last, _ = count_views(exists, a.desde, a.hasta)
            if not last:
                raise Unavailable('not even vue 1 exists')
            result = {'archivo': ARCHIVE, 'total_vistas': last}
    except (Invalid, ValueError, UnicodeError, RecursionError):
        print('gwt-ad41: input or info.json not accepted', file=sys.stderr)
        return 2
    except (Unavailable, Paused) as exc:
        print(f'gwt-ad41: {exc}' if isinstance(exc, Unavailable) else 'gwt-ad41: site paused', file=sys.stderr)
        if a.cmd == 'count' and hasattr(exc, 'bounds'):
            low, high = exc.bounds
            print(f'gwt-ad41: to continue: --desde {low}' + (f' --hasta {high}' if high else ''), file=sys.stderr)
        return 3
    except OSError:
        print('gwt-ad41: the local state could not be read', file=sys.stderr)
        return 4
    print(json.dumps(result, ensure_ascii=False))
    return 0


def main(argv=None, *, opener=None, gate=None):
    p = argparse.ArgumentParser(prog='gwt-ad41', description=__doc__, allow_abbrev=False)
    s = p.add_subparsers(dest='cmd', required=True)
    for name, desc in [('manifest', 'count of the vues in the manifest'),
                       ('views', 'every vue with the address of its full-size image'), ('view', 'citation of a single public vue'),
                       ('halves', 'the --recorte boxes of both pages of a double vue, at native size'),
                       ('image', 'save one public vue as a JPEG, locally')]:
        q = s.add_parser(name, help=desc, allow_abbrev=False)
        q.add_argument('manifest', help='HTTPS /manifest URL of the official AD41 viewer')
        if name not in ('manifest', 'views'):
            q.add_argument('--vista', type=int, required=True)
        if name == 'image':
            q.add_argument('--salida', type=Path, required=True, help='a new .jpg file, never overwritten')
            q.add_argument('--recorte', help='x,y,width,height in the pixels of the resource, not of the canvas')
    for name, desc in [('info', 'measurements of a vue from its info.json'),
                       ('count', 'count the vues of a unit with no manifest, by probing')]:
        q = s.add_parser(name, help=desc, allow_abbrev=False)
        q.add_argument('info', help='URL HTTPS .../<unidad>_NNNN.jpg/info.json')
        if name == 'info':
            q.add_argument('--ancho-cm', type=float, help='width in cm of the paper the image covers: gives pixels per cm')
        else:
            q.add_argument('--desde', type=int, default=0, help='last vue known to exist')
            q.add_argument('--hasta', type=int, help='first vue known to be missing')
    q = s.add_parser('ark', help='record a cote with its ark once, or give the manifest of a cote already recorded',
                     allow_abbrev=False)
    q.add_argument('--cote', required=True, help='SERIE/UNIDAD, e.g. DEMO-900/6')
    q.add_argument('--ark', help='vta... as the viewer shows it: it records it in the map')
    q.add_argument('--file', type=Path, help='the map (by default $GWT_STATE_DIR/arks.tsv, otherwise the user state)')
    q.add_argument('--fecha', help='the day it is recorded (today by default)')
    q.add_argument('--json', action='store_true')
    q = s.add_parser('url', help='build the image address from cote and vue, with no network', allow_abbrev=False)
    q.add_argument('--fondo', choices=sorted(FONDS), default='e-depot')
    q.add_argument('--comuna', help='the commune folder as it goes in the file path (not used by the 5 MI series)')
    q.add_argument('--cote', required=True, help='SERIE/UNIDAD, e.g. DEMO-900/6')
    q.add_argument('--vue', type=int, required=True)
    q.add_argument('--iiif', action='store_true',
                   help='the full IIIF request (/full/max/0/default.jpg), the one that opens the vue')
    q = s.add_parser('caja', help='turn a screen box into the image pixel --recorte, with no network',
                     allow_abbrev=False)
    q.add_argument('--caja', required=True, help='x,y,width,height of what is wanted, on screen')
    q.add_argument('--pantalla', required=True, help='x,y,width,height of the WHOLE image on screen')
    q.add_argument('--tamano', required=True, help='WIDTHxHEIGHT of the image, as view gives it')
    a = p.parse_args(argv)
    if a.cmd == 'caja':
        return box_command(a)
    if a.cmd == 'ark':
        return ark_command(a)
    if a.cmd == 'url':
        try:
            address = image_address(a.fondo, a.comuna, a.cote, a.vue)
            size = FIVE_MI_SIZE if a.fondo == '5mi' else 'max'
            print(iiif_request(address, size) if a.iiif else address)
        except Invalid as exc:
            print(f'gwt-ad41: {exc}', file=sys.stderr)
            return 2
        return 0
    if a.cmd in ('info', 'count'):
        return probe(a, opener, gate)
    try:
        if not MANIFEST.fullmatch(a.manifest):
            raise Invalid('the HTTPS /manifest URL of the official AD41 viewer is required')
        if a.cmd == 'image' and (a.salida.suffix.lower() not in ('.jpg', '.jpeg') or a.salida.exists()):
            raise Invalid('the output must be a new JPEG file')
        if a.cmd == 'image':
            decode = _decoder()   # fail before an archive request if the extra is missing
        if opener is None:
            opener = build_opener(ProxyHandler({}), NoRedirect)
        if gate is None:
            gate = _gate()
        pages = parse_manifest(_read(opener, gate, a.manifest, 'application/json', MANIFEST_LIMIT), a.manifest)
        if a.cmd == 'manifest':
            result = {'archivo': ARCHIVE, 'manifiesto': a.manifest, 'total_vistas': len(pages)}
        elif a.cmd == 'views':
            result = {'archivo': ARCHIVE, 'manifiesto': a.manifest, 'vistas': view_list(pages, a.manifest)}
        else:
            result, service = view(pages, a.manifest, a.vista)
        if a.cmd == 'halves':
            result['recortes'] = halves(result['dimensiones_imagen'])
        if a.cmd == 'image':
            image_url, expected = image_request(service, result['dimensiones_imagen'], a.recorte)
            data = _read(opener, gate, image_url, 'image/jpeg', IMAGE_LIMIT)
            w, h = decode(data)
            if (w, h) == ERROR_IMAGE:
                raise Unavailable('the server answered with its 256x256 error image, not the page asked for')
            height_error = 0 if a.recorte else 1
            if w * h > PIXEL_LIMIT or w != expected[0] or abs(h - expected[1]) > height_error:
                raise Unavailable('JPEG dimensions differ from the ones asked for')
            _save_new(a.salida, data)
            result.update(bytes=len(data), sha256=hashlib.sha256(data).hexdigest(), salida=str(a.salida))
    except (Invalid, ValueError, UnicodeError, RecursionError):
        print('gwt-ad41: input or manifest not accepted', file=sys.stderr)
        return 2
    except (Unavailable, Paused) as exc:
        print(f'gwt-ad41: {exc}' if isinstance(exc, Unavailable) else 'gwt-ad41: site paused', file=sys.stderr)
        return 3
    except OSError:
        print('gwt-ad41: the local result could not be read or saved', file=sys.stderr)
        return 4
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
