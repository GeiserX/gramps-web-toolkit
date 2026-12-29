"""Offline ArxParrValencia book catalogue for gwt-atlas; no person searches or scraping."""
import csv
import datetime as dt
import json
import re
from pathlib import Path
import sys
import unicodedata
from urllib.parse import parse_qsl, urlsplit


PORTAL = 'https://www.arxparrvalencia.org'
URLS = {
    'inventario_valencia': PORTAL + '/dio_fondos_buscar.html',
    'inventario_orihuela': PORTAL + '/oriola_alacant/dio_fondos_buscar_nou.php',
    'galerias': PORTAL + '/listados_categorias_nou.php',
    'buscador_indice_valencia': PORTAL + '/genealogiac_nou.php',
    'buscador_indice_orihuela': PORTAL + '/oriola_alacant/formulario_nou.php',
}
DIOCESES = ('valencia', 'orihuela-alicante')
ACCESS = ('imagen-abierta', 'solo-indice', 'solo-inventario')
TYPES = {
    'bautismo': 'bautismo', 'bautismos': 'bautismo', 'baptismes': 'bautismo',
    'matrimonio': 'matrimonio', 'matrimonios': 'matrimonio', 'matrimonis': 'matrimonio',
    'defuncion': 'defuncion', 'defunciones': 'defuncion', 'difuntos': 'defuncion', 'defuncions': 'defuncion',
    'confirmacion': 'confirmacion', 'confirmaciones': 'confirmacion', 'confirmacions': 'confirmacion',
    'quinque libri': 'quinque-libri', 'visita pastoral': 'visita-pastoral', 'otro': 'otro',
}
FIELDS = ('diocesis', 'localidad', 'parroquia', 'tipos', 'clasificacion', 'signatura',
          'rotulo', 'fechas', 'fuente', 'galeria', 'imagen_verificada', 'indice', 'rotulo_indice',
          'folio_indice', 'cotejado')
GALLERY_PARAMS = {'alias_compartido', 'rango', 'parent_id', 'catpath', 'nombre', 'cid'}
CATALOGUE_PAGES = {'dio_parroquias_nou.php', 'dio_parroquies_nou.php'}
INDEX_PAGES = {'formulari_nou.php', 'formulario_nou.php'}
YEAR_CELL = re.compile(r'([0-9]{4})(?:\s*[-\u2013]\s*([0-9]{4}))?')


def fold(value):
    value = unicodedata.normalize('NFD', value.casefold())
    value = ''.join(c for c in value if not unicodedata.combining(c))
    return ' '.join(re.findall(r'[^\W_]+', value))


def _clean(value):
    return not any(unicodedata.category(ch) in ('Cc', 'Cf') for ch in value)


def catalog_years(text):
    """Only an explicit ascending run is comparable; retain source labels even when malformed."""
    m = YEAR_CELL.fullmatch(text)
    if not m:
        return None
    lo, hi = int(m[1]), int(m[2] or m[1])
    return (lo, hi) if 0 < lo <= hi else None


def official_url(value, kind, diocesis):
    """Check public link shape only. This never opens the URL or verifies live availability."""
    if not _clean(value) or not value.startswith('https://') or '\\' in value:
        return False
    try:
        u = urlsplit(value)
        pairs = parse_qsl(u.query, keep_blank_values=True, strict_parsing=True, max_num_fields=8)
    except ValueError:
        return False
    if u.netloc not in ('www.arxparrvalencia.org', 'arxparrvalencia.org') or u.fragment:
        return False
    fields = dict(pairs)
    if len(fields) != len(pairs) or any(not _clean(v) for v in fields.values()):
        return False
    prefix = '/oriola_alacant/' if diocesis == 'orihuela-alicante' else '/'
    if kind == 'indice':
        index_paths = ({'/genealogiac_nou.php'} if diocesis == 'valencia'
                       else {prefix + page for page in INDEX_PAGES})
        return u.path in index_paths and not u.query
    if kind == 'fuente' and u.path in {prefix + page for page in CATALOGUE_PAGES}:
        return (set(fields) <= {'codic', 'submit'} and bool(re.fullmatch(r'[0-9]{1,8}', fields.get('codic', '')))
                and fields.get('submit', 'buscar').strip().casefold() == 'buscar')
    if kind not in ('fuente', 'galeria') or u.path != '/listado_categoria_nou.php' or set(fields) - GALLERY_PARAMS:
        return False
    catpath = fields.get('catpath', '').split('/')
    return (bool(re.fullmatch(r'[0-9]{1,12}', fields.get('cid', '')))
            and all(part not in ('.', '..') and re.fullmatch(r'[\w .-]{1,120}', part) for part in catpath))


def read_catalog(path):
    """Validate the complete file before returning any book; line numbers never echo row contents."""
    with Path(path).open(encoding='utf-8-sig', newline='') as source:
        rows = csv.reader(source, delimiter='\t', strict=True)
        if tuple(next(rows, [])) != FIELDS:
            raise ValueError('cabecera TSV incorrecta; consulta el esquema ArxParr')
        seen, out = set(), []
        for raw in rows:
            line = rows.line_num
            if not raw:
                continue
            if len(raw) != len(FIELDS) or any(not _clean(value) for value in raw):
                raise ValueError(f'línea {line}: columnas o caracteres no válidos')
            r = dict(zip(FIELDS, (value.strip() for value in raw)))
            types = tuple(TYPES.get(fold(value), '') for value in r['tipos'].split(','))
            if (r['diocesis'] not in DIOCESES or not types or not all(types) or len(types) != len(set(types))
                    or not all(fold(r[k]) for k in ('localidad', 'parroquia', 'rotulo'))
                    or not (r['clasificacion'] or r['signatura'])):
                raise ValueError(f'línea {line}: diócesis, localidad, parroquia, tipo o clave de libro no válidos')
            try:
                if dt.date.fromisoformat(r['cotejado']).isoformat() != r['cotejado']:
                    raise ValueError
            except ValueError:
                raise ValueError(f'línea {line}: fecha de cotejo incorrecta') from None
            if not official_url(r['fuente'], 'fuente', r['diocesis']):
                raise ValueError(f'línea {line}: enlace de fuente no admitido')
            if bool(r['galeria']) != bool(r['imagen_verificada']) or (r['galeria'] and (
                    not official_url(r['galeria'], 'galeria', r['diocesis'])
                    or not re.fullmatch(r'[0-9]{1,8}[rv]?', r['imagen_verificada']))):
                raise ValueError(f'línea {line}: la galería requiere enlace de libro e imagen cotejada')
            if any(r[k] for k in ('indice', 'rotulo_indice', 'folio_indice')) and (
                    not official_url(r['indice'], 'indice', r['diocesis']) or not fold(r['rotulo_indice'])
                    or not re.fullmatch(r'[0-9]{1,8}[rv]?', r['folio_indice'])):
                raise ValueError(f'línea {line}: el índice requiere ruta neutra, rótulo y folio del libro cotejado')
            if 'listado_categoria_nou.php' in urlsplit(r['fuente']).path and r['fuente'] != r['galeria']:
                raise ValueError(f'línea {line}: la fuente de galería sin inventario exige cotejo de esa imagen')
            identity = (r['diocesis'], fold(r['localidad']), fold(r['parroquia']),
                        fold(r['clasificacion'] or r['signatura']))
            if not identity[-1] or identity in seen:
                raise ValueError(f'línea {line}: clave de libro vacía o repetida')
            seen.add(identity)
            r['tipos'] = list(types)
            r['anios'] = catalog_years(r['fechas'])
            r['acceso'] = ('imagen-abierta' if r['galeria'] else 'solo-indice' if r['indice'] else 'solo-inventario')
            out.append(r)
    if not out:
        raise ValueError('catalogue with no books')
    return out


def query(args):
    """Use whole catalogue identity first, then optional type, access and inclusive year."""
    canonical_type = TYPES.get(fold(args.tipo)) if args.tipo else None
    if args.tipo and not canonical_type:
        print('gwt-atlas: tipo ArxParr no reconocido', file=sys.stderr)
        return 2
    if args.anio is not None and not 0 < args.anio <= 9999:
        print('gwt-atlas: the year has to be between 1 and 9999', file=sys.stderr)
        return 2
    if not fold(args.parroquia) or (args.localidad is not None and not fold(args.localidad)):
        print('gwt-atlas: a valid parish or place is missing', file=sys.stderr)
        return 2
    builtin = args.atlas == 'builtin:arxparr'
    try:
        rows = read_catalog(Path(__file__).with_name('arxparr-public.tsv') if builtin else args.atlas)
    except (OSError, UnicodeError, csv.Error):
        print('gwt-atlas: the ArxParr catalogue could not be read as UTF-8 TSV', file=sys.stderr)
        return 2
    except ValueError as exc:
        print(f'gwt-atlas: {exc}', file=sys.stderr)
        return 2
    rows = [r for r in rows if fold(r['parroquia']) == fold(args.parroquia)
            and (args.localidad is None or fold(r['localidad']) == fold(args.localidad))
            and (not args.diocesis or r['diocesis'] == args.diocesis)]
    scopes = {(r['diocesis'], fold(r['localidad'])) for r in rows}
    if len(scopes) > 1:
        print('gwt-atlas: ambiguous parish; give --diocesis and/or --localidad', file=sys.stderr)
        return 2
    rows = [r for r in rows if (not canonical_type or canonical_type in r['tipos'])
            and (not args.acceso or args.acceso == r['acceso'])]
    rows.sort(key=lambda r: (r['anios'] or (10000, 10000), r['clasificacion'], r['signatura']))
    uncertain = []
    if args.anio is not None:
        uncertain = [r for r in rows if r['anios'] is None]
        rows = [r for r in rows if r['anios'] and r['anios'][0] <= args.anio <= r['anios'][1]]
    if args.json:
        print(json.dumps({'fuente': 'ArxParrValencia', 'muestra': builtin, 'busqueda_de_actas': False,
                          'libros': rows, 'fechas_sin_confirmar': uncertain, 'rutas_oficiales': URLS},
                         ensure_ascii=False, indent=2))
    else:
        for r in rows:
            links = [r['fuente']] + [r[k] for k in ('galeria', 'indice') if r[k] and r[k] != r['fuente']]
            print('\t'.join((r['localidad'], r['parroquia'], ','.join(r['tipos']), r['fechas'] or 'sin fechas',
                             r['clasificacion'] or r['signatura'], r['acceso'], *links)))
        if uncertain:
            print(f'gwt-atlas: {len(uncertain)} libro(s) con fechas sin confirmar; consulta --json', file=sys.stderr)
        if not rows:
            print('gwt-atlas: no match in the local catalogue; that is not a negative answer about the acts', file=sys.stderr)
            for label, url in URLS.items():
                print(f'{label}: {url}', file=sys.stderr)
        elif builtin:
            print('gwt-atlas: a public sample, not a full census of the books', file=sys.stderr)
    return 0 if rows else 1
