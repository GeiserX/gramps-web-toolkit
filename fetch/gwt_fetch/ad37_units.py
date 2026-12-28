"""Read the whole view list of an AD37 unit and write the two files `gwt-ad37 units` reads.

The whole-list call (no `start`, no `end`) carries `counts.media`, the true number of views, but its `media`
array stops at fifteen. The rest comes in ranges (`start`/`end`), which the API answers as a flat object keyed
by the index of each view. This reader asks the base call once, then one range at a time until the count is
covered, and never asks for an `end` past the last view: past it the API answers something else.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
import sys
from urllib.request import ProxyHandler, build_opener

from .iiif_transport import ManifestPolicy, NoRedirect, Refused, read_manifest

HOST = 'https://archives.touraine.fr'
ARK = r'[0-9A-Za-z]{12}'
API = re.compile(re.escape(HOST) + r'/visualizer/api\?arkName=' + ARK +
                 r'(?:&start=[0-9]{1,6}&end=[0-9]{1,6})?&group=0\Z')
LIMIT = 8 * 1024 * 1024
LANE = 'ad37-units'
CHUNK = 15  # what the whole-list answer carries before it cuts

TRANSPORT = ManifestPolicy(API.fullmatch, LIMIT, 'application/json',
                           'gramps-web-toolkit AD37 view list', 'AD37', 'AD37 browser challenge')


def base_url(ark):
    if not re.fullmatch(ARK, ark or ''):
        raise ValueError('an ark is 12 letters and digits: ' + str(ark))
    return f'{HOST}/visualizer/api?arkName={ark}&group=0'


def range_url(ark, start, end):
    if not 0 <= start <= end:
        raise ValueError('a range needs 0 <= start <= end')
    return f'{HOST}/visualizer/api?arkName={ark}&start={start}&end={end}&group=0'


def total_of(document):
    """The number of views the archive says the unit has; without it there is no way to know what is missing."""
    counts = document.get('counts') if isinstance(document, dict) else None
    total = counts.get('media') if isinstance(counts, dict) else None
    if not isinstance(total, int) or isinstance(total, bool) or total < 1:
        raise ValueError('the whole-list answer has no counts.media')
    return total


def views_in(document):
    """How many views an answer carries, whichever of the two shapes it has."""
    if isinstance(document, dict) and isinstance(document.get('media'), list):
        return len(document['media'])
    if isinstance(document, dict):
        return len([key for key in document if str(key).isdigit()])
    raise ValueError('an answer is an object')


def collect(ark, fetch, out):
    """Ask for the whole list and the ranges that complete it, and write them under `out`. Returns the views written."""
    folder = Path(out)
    folder.mkdir(parents=True, exist_ok=True)
    base = fetch(base_url(ark))
    total = total_of(base)
    (folder / 'base.json').write_text(json.dumps(base, ensure_ascii=False), encoding='utf-8')
    written = views_in(base)
    while written < total:
        start, end = written, min(written + CHUNK - 1, total - 1)
        answer = fetch(range_url(ark, start, end))
        got = views_in(answer)
        if got != end - start + 1:
            raise ValueError(f'the range {start}-{end} answered {got} views, not {end - start + 1}')
        (folder / f'range-{start}-{end}.json').write_text(json.dumps(answer, ensure_ascii=False), encoding='utf-8')
        written += got
    return written, total


def session_headers(path):
    """The `Cookie` header a saved viewer session gives, from a cookies file (Netscape format) or a line that
    already reads `Cookie: a=b; c=d`. The session belongs to the person who opened the viewer; this only carries it."""
    if path is None:
        return {}
    text = Path(path).read_text(encoding='utf-8', errors='replace')
    for line in text.splitlines():
        line = line.strip()
        if line.lower().startswith('cookie:'):
            value = line.split(':', 1)[1].strip()
            if value:
                return {'Cookie': value}
    pairs = []
    for line in text.splitlines():
        raw = line.strip()
        if not raw:
            continue
        if raw.startswith('#HttpOnly_'):
            raw = raw[len('#HttpOnly_'):]  # a browser marks the session cookie HttpOnly; it still belongs to it
        elif raw.startswith('#'):
            continue
        fields = raw.split('\t')
        if len(fields) >= 7 and fields[0].endswith('archives.touraine.fr') and fields[5]:
            pairs.append(f'{fields[5]}={fields[6]}')
    return {'Cookie': '; '.join(pairs)} if pairs else {}


def run(ark, out, *, opener=None, gate=None, fetch=None, cookie_file=None):
    if not re.fullmatch(ARK, ark or ''):
        print('gwt-fetch ad37-units: el ark son 12 letras y digitos', file=sys.stderr)
        return 2
    try:
        from gwt_gate import Gate, Paused
    except ModuleNotFoundError:
        print('gwt-fetch ad37-units: instala el Toolkit para disponer del control de acceso', file=sys.stderr)
        return 3
    try:
        headers = session_headers(cookie_file)
    except OSError as exc:
        print(f'gwt-fetch ad37-units: no puedo leer el fichero de cookies: {exc}', file=sys.stderr)
        return 2
    session = bool(headers)
    if fetch is None:
        def fetch(url):
            return json.loads(read_manifest(TRANSPORT, opener or build_opener(ProxyHandler({}), NoRedirect),
                                            gate or _gate(), LANE, url, headers))

    try:
        written, total = collect(ark, fetch, out)
    except ValueError as exc:
        print(f'gwt-fetch ad37-units: {exc}', file=sys.stderr)
        return 2
    except (Refused, Paused, OSError):
        if session:
            tail = ('La lista de vistas sigue contestando 403 con la sesión que le pasas: puede ser una sesión '
                    'caducada o el muro que pide la huella de un navegador, que este comando no finge; si es el '
                    'muro, la enumeración se hace dentro de la página del visor')
        else:
            tail = ('La lista de vistas contesta 403 a un cliente plano: puede faltar la sesión del visor (pasa '
                    '--cookie-file con las cookies de tu navegador) o puede ser el muro que pide la huella de un '
                    'navegador, que este comando no finge')
        print(f'gwt-fetch ad37-units: consulta detenida; sin reintento ni alternativa. {tail}', file=sys.stderr)
        return 3
    print(f'gwt-fetch ad37-units: {written} vistas en {out} (counts.media {total})', file=sys.stderr)
    return 0


def _gate():
    from gwt_gate import Gate
    state = Path(os.environ.get('XDG_CACHE_HOME') or Path.home() / '.cache') / 'gwt-gate' / 'archives.touraine.fr'
    return Gate(str(state), start=3, floor=3, per_hour=30, burst=2, cooldown=12, max_wait=12)
