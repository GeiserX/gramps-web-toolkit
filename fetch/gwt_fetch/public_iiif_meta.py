"""Strict, bounded, one-manifest metadata reader for Gallica and Memòria Digital de Catalunya."""
import json
import os
from pathlib import Path
import re
import sys
from urllib.request import ProxyHandler, build_opener

from .iiif_manifest import ordered_canvases
from .iiif_transport import ManifestPolicy, NoRedirect, Refused, read_manifest

BNF = 'https://openapi.bnf.fr/presentation/iiif/gallica/1.0.0/presentation/v3/ark:/12148/'
MDC = 'https://mdc.csuc.cat/iiif/2/'
CDM = 'https://cdm21058.contentdm.oclc.org/iiif/'
GAL = re.compile(re.escape(BNF) + r'(?P<key>[a-z0-9]{4,64})/manifest\.json\Z')
CAT = re.compile(re.escape(MDC) + r'(?P<collection>[A-Za-z0-9_-]{1,40}):(?P<key>[1-9][0-9]{0,11})/manifest\.json\Z')
LIMIT = 8 * 1024 * 1024


def profile(url):
    for name, pattern in (('gallica', GAL), ('mdc', CAT)):
        match = pattern.fullmatch(url)
        if match:
            return name, match
    return None, None


TRANSPORT = ManifestPolicy(lambda url: profile(url)[0] is not None, LIMIT, 'application/ld+json, application/json',
                           'gramps-web-toolkit IIIF metadata', 'IIIF metadata', 'IIIF metadata challenge')


def _pairs(pairs):
    obj = {}
    for key, val in pairs:
        if key in obj:
            raise ValueError('duplicate manifest key')
        obj[key] = val
    return obj


def view(raw, url, ordinal):
    name, match = profile(url)
    if name is None or len(raw) > LIMIT or type(ordinal) is not int:
        raise ValueError('unknown profile or invalid ordinal')
    m = json.loads(raw, object_pairs_hook=_pairs)
    if not isinstance(m, dict):
        raise ValueError('expected manifest object')
    version = 3 if name == 'gallica' else 2
    context = m.get('@context')
    if not isinstance(context, list):
        context = [context]
    if not any(x in context for x in (f'http://iiif.io/api/presentation/{version}/context.json',
                                       f'https://iiif.io/api/presentation/{version}/context.json')):
        raise ValueError('wrong Presentation context')
    if name == 'gallica':
        if m.get('type') != 'Manifest' or m.get('id') != url:
            raise ValueError('manifest identity mismatch')
        row_type, key = 'Canvas', 'id'
        pattern = re.escape(BNF + match['key']) + r'/f[1-9][0-9]{0,5}/canvas'
    else:
        collection = match['collection']
        backend = f"{CDM}{collection}:{match['key']}/manifest.json"
        if m.get('@type') != 'sc:Manifest' or m.get('@id') not in (url, backend):
            raise ValueError('manifest identity mismatch')
        row_type, key = 'sc:Canvas', '@id'
        pattern = re.escape(f'{CDM}{collection}:') + r'[1-9][0-9]{0,11}/canvas/c[0-9]{1,8}'
    actual, rows = ordered_canvases(m, require_one_sequence=True)
    if actual != version or not isinstance(rows, list) or not 1 <= ordinal <= len(rows) <= 5000:
        raise ValueError('unsupported canvas selection')
    row = rows[ordinal - 1]
    if not isinstance(row, dict) or row.get('@type' if version == 2 else 'type') != row_type:
        raise ValueError('expected canvas')
    identity = row.get(key)
    if not isinstance(identity, str) or not re.fullmatch(pattern, identity):
        raise ValueError('canvas identity does not match the source')
    size = [row.get('width'), row.get('height')]
    if any(type(x) is not int or not 1 <= x <= 100000 for x in size):
        raise ValueError('invalid advertised dimensions')
    return {'perfil': name, 'manifiesto': url, 'presentation': version, 'vista': ordinal,
            'total_vistas': len(rows), 'dimensiones_anunciadas': size, 'modo': 'solo_metadatos',
            'descarga_verificada': False}


def run(url, ordinal, *, opener=None, gate=None):
    name, _ = profile(url)
    if not name or type(ordinal) is not int or not 1 <= ordinal <= 5000:
        print('gwt-fetch archive-meta: unsupported manifest or ordinal', file=sys.stderr)
        return 2
    try:
        from gwt_gate import Gate, Paused
    except ModuleNotFoundError:
        print('gwt-fetch archive-meta: install the Toolkit to get its access control', file=sys.stderr)
        return 3
    try:
        if opener is None:
            opener = build_opener(ProxyHandler({}), NoRedirect)
        if gate is None:
            host = 'openapi.bnf.fr' if name == 'gallica' else 'mdc.csuc.cat'
            state = Path(os.environ.get('XDG_CACHE_HOME') or Path.home() / '.cache') / 'gwt-gate' / host
            gate = Gate(str(state), start=12, floor=12, per_hour=30, burst=1, cooldown=12, max_wait=12)
        raw = read_manifest(TRANSPORT, opener, gate, f'{name}-iiif-metadata', url)
        print(json.dumps(view(raw, url, ordinal), ensure_ascii=False))
    except (ValueError, RecursionError):
        print('gwt-fetch archive-meta: manifest or view not accepted', file=sys.stderr)
        return 2
    except (Refused, Paused, OSError):
        print('gwt-fetch archive-meta: stopped; no retry or alternate route', file=sys.stderr)
        return 3
    return 0
