"""Read a local, versioned source-map snapshot as leads, never as acts."""
import hashlib
import json
import os
import re
import stat
import sys
from urllib.parse import urlsplit

MAX_BYTES = 16 * 1024 * 1024
_CATALOGUE_TEXT = ('codigo_territorio', 'ine', 'archivo', 'nivel', 'signatura', 'url', 'fecha_cotejo',
                   'desde', 'hasta', 'precision_fecha', 'relacion_territorial', 'acceso', 'siguiente_paso')
_CATALOGUE_OPTIONAL_TEXT = ('punto', 'serie', 'municipio', 'provincia')


def _unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate JSON field')
        result[key] = value
    return result


def _reject_constant(_):
    raise ValueError('invalid JSON numeric constant')


def _code(value, size):
    return isinstance(value, str) and re.fullmatch(f'[0-9]{{{size}}}', value) is not None


def load_snapshot(path, sha256):
    if not isinstance(sha256, str) or re.fullmatch('[a-f0-9]{64}', sha256) is None:
        raise ValueError('expected SHA-256 must be explicit')
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as source:
        if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
            raise ValueError('snapshot must be a regular file')
        body = source.read(MAX_BYTES + 1)
    if len(body) > MAX_BYTES or hashlib.sha256(body).hexdigest() != sha256:
        raise ValueError('snapshot size or SHA-256 mismatch')
    rows = json.loads(body.decode('utf-8'), object_pairs_hook=_unique, parse_constant=_reject_constant)
    if not isinstance(rows, list):
        raise ValueError('snapshot must be a list')
    for row in rows:
        if not isinstance(row, dict) or any(not isinstance(row.get(k), str) for k in _CATALOGUE_TEXT):
            raise ValueError('invalid source entry')
        code, town = row['codigo_territorio'], row['ine']
        if not _code(code, 2) or not 1 <= int(code) <= 52 or (town and (not _code(town, 5) or town[:2] != code)):
            raise ValueError('invalid territorial code')
        if type(row.get('fecha_apta_para_filtro')) is not bool:
            raise ValueError('date eligibility must be explicit')
        if row['fecha_apta_para_filtro'] and (not _code(row['desde'], 4) or not _code(row['hasta'], 4)
                                              or row['desde'] > row['hasta']):
            raise ValueError('invalid verified year interval')
        url = urlsplit(row['url'])
        if (url.scheme != 'https' or not url.hostname or url.username is not None or url.password is not None
                or any(c.isspace() or ord(c) < 32 for c in row['url'])):
            raise ValueError('invalid official locator URL')
    return rows


def _public_catalogue_record(row):
    # Only declared fields leave the snapshot boundary; all of them remain external data.
    record = {key: row[key] for key in _CATALOGUE_TEXT}
    record['fecha_apta_para_filtro'] = row['fecha_apta_para_filtro']
    for key in _CATALOGUE_OPTIONAL_TEXT:
        if key in row:
            if not isinstance(row[key], str):
                raise ValueError('invalid declared catalogue field')
            record[key] = row[key]
    names = row.get('toponimos_historicos')
    if names is not None:
        if not isinstance(names, list) or any(not isinstance(name, str) for name in names):
            raise ValueError('invalid declared catalogue field')
        record['toponimos_historicos'] = list(names)
    return record


def search(rows, *, territory=None, municipality=None, year=None, level=None):
    """Return exact filters and provenance, with scope and uncertainty intact."""
    if territory is not None and (not _code(territory, 2) or not 1 <= int(territory) <= 52):
        raise ValueError('invalid territory filter')
    if municipality is not None and (not _code(municipality, 5) or not 1 <= int(municipality[:2]) <= 52
                                     or (territory is not None and municipality[:2] != territory)):
        raise ValueError('invalid municipality filter')
    if year is not None and (type(year) is not int or not 1000 <= year <= 9999):
        raise ValueError('invalid year filter')
    return [dict(_public_catalogue_record(row), state='catalogue_lead', identity_verified=False, external_data=True) for row in rows
            if (territory is None or territory == row['codigo_territorio'])
            and (municipality is None or municipality == row['ine'])
            and (level is None or level == row['nivel'])
            and (year is None or (row['fecha_apta_para_filtro'] and int(row['desde']) <= year <= int(row['hasta'])))]


def add_parser(sub):
    cmd = sub.add_parser('archive-map', help='search a pinned local archive-map export, offline')
    cmd.add_argument('snapshot', help='local fuentes.json from a reviewed map snapshot')
    cmd.add_argument('--sha256', required=True, help='expected SHA-256 from that reviewed snapshot')
    cmd.add_argument('--territory', help='two-digit province or autonomous city code')
    cmd.add_argument('--municipality', help='five-digit INE municipality code')
    cmd.add_argument('--year', type=int, help='only rows whose documented range supports this filter')
    cmd.add_argument('--level', help='exact archival level')


def run(args):
    try:
        matches = search(load_snapshot(args.snapshot, args.sha256), territory=args.territory,
                         municipality=args.municipality, year=args.year, level=args.level)
    except (ValueError, OSError, RecursionError):
        print('gwt-fetch archive-map: invalid local snapshot, expected SHA-256 or filters', file=sys.stderr)
        return 2
    print(json.dumps(matches, ensure_ascii=True, allow_nan=False))
    return 0
