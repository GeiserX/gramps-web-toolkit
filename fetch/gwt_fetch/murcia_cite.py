"""Record one viewer location from the public Murcia catalogue, with no network access."""
import json
import re
import sys
from urllib.parse import parse_qsl, urlsplit

HOST = 'archivo.murcia.es'
VIEWER = '/fondos/viewer.vm'


def check_viewer_url(url):
    """Accept only an observed book-viewer URL shape; this does not check access."""
    if len(url) > 512 or not url.isascii() or any(ord(c) < 33 for c in url) or '#' in url:
        raise ValueError('invalid viewer URL')
    u = urlsplit(url)
    if u.scheme != 'https' or u.netloc != HOST or u.path != VIEWER:
        raise ValueError('official Murcia viewer URL required')
    pairs = parse_qsl(u.query, keep_blank_values=True, strict_parsing=True, max_num_fields=3)
    fields = dict(pairs)
    if (len(fields) != len(pairs) or fields.keys() - {'id', 'view', 'lang'}
            or not re.fullmatch(r'[0-9]{4,10}', fields.get('id', ''), re.ASCII)
            or fields.get('view', 'archivo') != 'archivo' or fields.get('lang', 'es') not in {'es', 'en'}):
        raise ValueError('unrecognized viewer parameters')


def citation(url, signature, page, total):
    """Keep the official book link and entered page separate; do not invent a deep link or folio."""
    check_viewer_url(url)
    if not re.fullmatch(r'RD [1-9][0-9]{0,5}', signature, re.ASCII):
        raise ValueError('expected the catalogue signature, for example RD 123')
    if type(page) is not int or type(total) is not int or not 1 <= page <= total <= 10000:
        raise ValueError('viewer page must be between 1 and the indicated total')
    return {'archivo': 'Archivo Municipal de Murcia', 'visor': url, 'cota': signature,
            'pagina_visor': page, 'total_paginas_visor': total, 'modo': 'cita_manual',
            'metadatos_verificados': False, 'descarga_verificada': False}


def run(args):
    try:
        result = citation(args.visor, args.cota, args.pagina, args.total)
    except ValueError as exc:
        print(f'gwt-fetch murcia cite: {exc}', file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False))
    return 0
