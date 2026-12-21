"""Read the ordinary AD37 IIIF manifest and identify one view, without requesting images."""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import sys
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from .iiif_manifest import ordered_canvases

HOST = 'https://archives.touraine.fr'
ARK = r'/ark:/37621/[0-9A-Za-z]{12}'
UUID = r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}'
MANIFEST = re.compile(re.escape(HOST) + '/iiif(?P<ark>' + ARK + r')/manifest\.json\Z')
CONTEXT = ('http://iiif.io/api/presentation/3/context.json', 'https://iiif.io/api/presentation/3/context.json')
LIMIT = 2 * 1024 * 1024
LANE = 'ad37-iiif-metadata'


class Refused(RuntimeError):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _pairs(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError('duplicate JSON field')
        out[key] = value
    return out


def _only(rows):
    if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
        raise ValueError('ambiguous IIIF annotation')
    return rows[0]


def view(raw, url, number):
    match = MANIFEST.fullmatch(url)
    if not match or len(raw) > LIMIT:
        raise ValueError('not an AD37 manifest')
    m = json.loads(raw, object_pairs_hook=_pairs)
    if not isinstance(m, dict) or m.get('id') != url or m.get('type') != 'Manifest':
        raise ValueError('manifest identity does not match')
    context = m.get('@context')
    if not isinstance(context, list) or not any(c in CONTEXT for c in context):
        raise ValueError('not Presentation 3')
    major, rows = ordered_canvases(m)
    if major != 3 or not isinstance(rows, list) or type(number) is not int or not 1 <= number <= len(rows) <= 3000:
        raise ValueError('view outside manifest')
    row = rows[number - 1]
    if not isinstance(row, dict) or row.get('type') != 'Canvas':
        raise ValueError('not a canvas')
    ark = match['ark']
    stem = HOST + '/iiif' + ark
    cid = row.get('id')
    uid = re.fullmatch(re.escape(stem) + f'/({UUID})/canvas/{number - 1}', cid or '') if isinstance(cid, str) else None
    if not uid:
        raise ValueError('canvas does not belong to this manifest and ordinal')
    page = _only(row.get('items'))
    ann = _only(page.get('items'))
    if page.get('type') != 'AnnotationPage' or ann.get('type') != 'Annotation' or ann.get('motivation') != 'painting' or ann.get('target') != cid:
        raise ValueError('annotation is not a painting of this canvas')
    body = ann.get('body')
    base = f'{stem}/{uid[1]}'
    if (not isinstance(body, dict) or body.get('id') != f'{base}/full/max/0/default.jpg'
            or body.get('type') != 'Image' or body.get('format') != 'image/jpeg'):
        raise ValueError('image reference does not identify this view')
    service = _only(body.get('service'))
    if service.get('id') != base or service.get('type') != 'ImageService3':
        raise ValueError('service does not identify this view')
    size = [body.get('width'), body.get('height')]
    if any(type(v) is not int or not 1 <= v <= 30000 for v in size) or size != [row.get('width'), row.get('height')]:
        raise ValueError('unverified image dimensions')
    return {'archivo': 'Archives départementales d’Indre-et-Loire (AD37)', 'manifiesto': url,
            'vista': number, 'total_vistas': len(rows), 'permalien': f'{HOST}{ark}/{uid[1]}',
            'dimensiones_anunciadas': size, 'modo': 'solo_metadatos', 'descarga_verificada': False}


def _read(opener, gate, url):
    from gwt_gate import challenge

    gate.wait(LANE)
    try:
        req = Request(url, headers={'Accept': 'application/json', 'Accept-Encoding': 'identity',
                                    'User-Agent': 'gramps-web-toolkit AD37 IIIF metadata'}, method='GET')
        with opener.open(req, timeout=20) as resp:
            if resp.status != 200 or resp.geturl() != url:
                raise Refused('respuesta no admitida; sin reintento ni alternativa')
            media = resp.headers.get_content_type()
            if media not in {'application/json', 'application/ld+json'}:
                if media == 'text/html' and challenge(resp.read(65536), url):
                    gate.hit(LANE, 'AD37 browser challenge')
                raise Refused('tipo de respuesta no admitido')
            if resp.headers.get('Content-Encoding', 'identity').lower() != 'identity':
                raise Refused('codificación no admitida')
            declared = resp.headers.get('Content-Length')
            if declared is not None and (not re.fullmatch(r'[0-9]{1,12}', declared) or int(declared) > LIMIT):
                raise Refused('longitud inválida o fuera del límite')
            raw = resp.read(LIMIT + 1)
            if len(raw) > LIMIT or (declared is not None and len(raw) != int(declared)):
                raise Refused('respuesta truncada o fuera del límite')
            return raw
    except HTTPError as exc:
        with exc:
            if exc.code in (401, 403):
                gate.block(24, f'AD37 HTTP {exc.code}')
            elif exc.code == 429 or (exc.code == 503 and exc.headers.get('Retry-After')):
                gate.hit(LANE, f'AD37 HTTP {exc.code}', retry_after=exc.headers.get('Retry-After'),
                         server_date=exc.headers.get('Date'))
            raise Refused(f'AD37 devolvió HTTP {exc.code}; sin reintento ni alternativa') from None
    except (URLError, TimeoutError):
        raise Refused('AD37 no respondió; no se reintentó') from None


def run(url, number, *, opener=None, gate=None):
    if not MANIFEST.fullmatch(url) or type(number) is not int or not 1 <= number <= 3000:
        print('gwt-fetch ad37-iiif: manifiesto o vista no admitidos', file=sys.stderr)
        return 2
    try:
        from gwt_gate import Gate, Paused
    except ModuleNotFoundError:
        print('gwt-fetch ad37-iiif: instala el Toolkit para disponer del control de acceso', file=sys.stderr)
        return 3
    try:
        if opener is None:
            opener = build_opener(ProxyHandler({}), NoRedirect)
        if gate is None:
            state = Path(os.environ.get('XDG_CACHE_HOME') or Path.home() / '.cache') / 'gwt-gate' / 'archives.touraine.fr'
            gate = Gate(str(state), start=3, floor=3, per_hour=30, burst=2, cooldown=12, max_wait=12)
        result = view(_read(opener, gate, url), url, number)
    except (ValueError, RecursionError):
        print('gwt-fetch ad37-iiif: estructura de manifiesto o vista no admitida', file=sys.stderr)
        return 2
    except (Refused, Paused, OSError):
        print('gwt-fetch ad37-iiif: consulta detenida; sin reintento ni alternativa', file=sys.stderr)
        return 3
    print(json.dumps(result, ensure_ascii=False))
    return 0
