#!/usr/bin/env python3
"""gwt-atlas: which images of a film cover a year, from the shared film atlas, offline, stdlib only.

Lanes that page a film keep rediscovering which image range holds which years. The atlas TSV records each
contiguous stretch once, as the lanes verify it: film, item, imagen_desde, imagen_hasta, anio_desde,
anio_hasta, nota (a header line; both bounds included).

  gwt-atlas ATLAS.tsv --film 4E131/1 [--anio 1703] [--json]
  gwt-atlas REGISTROS.tsv --parroquia "Saint-Test" [--tipo BMS] [--acceso legible] [--anio 1703] [--json]
  gwt-atlas builtin:arxparr --arxparr --parroquia "Alzira" [--tipo visita-pastoral] [--anio 1817] [--json]

With only --film it prints every stretch of that film, in image order. With --anio it prints the stretch whose
year range holds it. A note saying "por confirmar" prints with the row: an unverified bound is a clue, not a
wall. Exit 0 when at least one row prints, 1 when nothing matches, 2 on input it cannot use (a missing file,
a missing column, a header without rows). Offline: it reads the atlas and nothing else, and writes nothing.
"""
import argparse, csv, os, sys, unicodedata

import gwt_arxparr

REGISTROS = ('parroquia', 'tipo', 'anios_desde', 'anios_hasta', 'cote', 'ark', 'vistas')

EXTRA = ('acceso', 'dgs', 'fecha')
ACCESO = ('legible', 'restringida', 'bloqueada')

COLUMNS = ('film', 'item', 'imagen_desde', 'imagen_hasta', 'anio_desde', 'anio_hasta', 'nota')

def numbered_rows(reader):
    """Yield each nonblank CSV record with its physical starting line."""
    while True:
        start = reader.line_num + 1
        cells = next(reader, None)
        if cells is None:
            return
        if cells:
            yield start, cells


def read_atlas(path, columns=None):
    if not os.path.exists(path):
        print('gwt-atlas: no such file', file=sys.stderr)
        return None
    try:
        with open(path, encoding='utf-8', newline='') as fh:  # skipcq: PTC-W6004
            reader = csv.reader(fh, delimiter='\t')
            header = next(reader, [])
            records = list(numbered_rows(reader))
    except UnicodeDecodeError:
        print('gwt-atlas: input is not UTF-8', file=sys.stderr)
        return None
    except OSError:
        print('gwt-atlas: could not read input', file=sys.stderr)
        return None
    if not records:
        print('gwt-atlas: a header with no rows', file=sys.stderr)
        return None
    required = columns or COLUMNS[:-1]
    missing = [c for c in required if c not in header]
    if missing:
        print(f'gwt-atlas: missing column(s): {", ".join(missing)}', file=sys.stderr)
        return None
    rows = []
    for start, cells in records:
        row = dict(zip(header, cells + [None] * max(0, len(header) - len(cells))))
        if len(cells) > len(header):
            row[None] = cells[len(header):]
        empty = [c for c in required if not (row[c] or '').strip()]
        if empty:
            print(f'gwt-atlas: line {start}: missing required value(s): {", ".join(empty)}', file=sys.stderr)
            return None
        if columns is None:
            for label, first, last in (('image', 'imagen_desde', 'imagen_hasta'), ('year', 'anio_desde', 'anio_hasta')):
                lo, hi = year(row[first]), year(row[last])
                if lo is None or hi is None or lo < 1 or hi < lo:
                    print(f'gwt-atlas: line {start}: invalid {label} interval', file=sys.stderr)
                    return None
        rows.append(row)
    return rows

def year(text):
    try:
        return int((text or '').strip())
    except ValueError:
        return None

def covers(row, anio):
    lo, hi = year(row.get('anio_desde')), year(row.get('anio_hasta'))
    return lo is not None and hi is not None and lo <= anio <= hi

def line(row):
    return (f"{row.get('imagen_desde')}-{row.get('imagen_hasta')}\t{row.get('item')}"
            f"\t{row.get('anio_desde')}-{row.get('anio_hasta')}\t{row.get('nota') or ''}".rstrip())

def plain(text):
    """Lower case, no accents, single spaces: 'Saint-Étienne' and 'saint etienne' compare equal."""
    text = unicodedata.normalize('NFD', (text or '').lower().replace('-', ' '))
    return ' '.join(''.join(c for c in text if unicodedata.category(c) != 'Mn').split())

def registro_line(row, extra=()):
    base = (f"{row.get('tipo')}\t{row.get('anios_desde')}-{row.get('anios_hasta')}\t{row.get('cote')}"
            f"\t{row.get('ark')}\t{row.get('vistas')}")
    return '\t'.join([base] + [(row.get(c) or '') for c in extra])

def registros(args):
    rows = read_atlas(args.atlas, REGISTROS)
    if rows is None:
        return 2
    extra = tuple(c for c in EXTRA if c in rows[0])
    if args.acceso and 'acceso' not in extra:
        print('gwt-atlas: no acceso column to filter on', file=sys.stderr)
        return 2
    rows = [r for r in rows if plain(r.get('parroquia')) == plain(args.parroquia)]
    if args.acceso:
        rows = [r for r in rows if plain(r.get('acceso')) == plain(args.acceso)]
    if args.tipo:
        rows = [r for r in rows if plain(r.get('tipo')) == plain(args.tipo)]
    if args.anio is not None:
        rows = [r for r in rows if year(r.get('anios_desde')) is not None and year(r.get('anios_hasta')) is not None
                and year(r['anios_desde']) <= args.anio <= year(r['anios_hasta'])]
    rows.sort(key=lambda r: (year(r.get('anios_desde')) or 0, r.get('cote') or ''))
    if args.json:
        import json
        print(json.dumps([dict(r) for r in rows], ensure_ascii=False, indent=1))
    else:
        for row in rows:
            print(registro_line(row, extra))
    return 1 if not rows else 0

def main(argv=None):
    p = argparse.ArgumentParser(prog='gwt-atlas', description=__doc__.splitlines()[0])
    p.add_argument('atlas', help='the atlas TSV (film, item, imagen_desde, imagen_hasta, anio_desde, anio_hasta, nota)')
    p.add_argument('--film', help='the film to look up (exact match)')
    p.add_argument('--parroquia', help='list the registers of this parish from a register-list TSV '
                   '(parroquia, tipo, anios_desde, anios_hasta, cote, ark, vistas); accents and hyphens ignored')
    p.add_argument('--tipo', help='with --parroquia: only this type of register (BMS, etat civil, ...)')
    p.add_argument('--arxparr', action='store_true', help='query a reviewed ArxParrValencia book catalogue; no network')
    p.add_argument('--diocesis', choices=gwt_arxparr.DIOCESES, help='with --arxparr: disambiguate the parish')
    p.add_argument('--localidad', help='with --arxparr: disambiguate the parish')
    p.add_argument('--acceso', choices=(*ACCESO, *gwt_arxparr.ACCESS), help='with --parroquia: filter by access for the selected catalogue')
    p.add_argument('--anio', type=int, help='the year to locate inside the film')
    p.add_argument('--json', action='store_true')
    args = p.parse_args(argv)
    if bool(args.film) == bool(args.parroquia):
        p.error('give exactly one of --film or --parroquia')
    if args.tipo and not args.parroquia:
        p.error('--tipo goes with --parroquia')
    if args.acceso and not args.parroquia:
        p.error('--acceso goes with --parroquia')
    if args.arxparr:
        if not args.parroquia or (args.acceso and args.acceso not in gwt_arxparr.ACCESS):
            p.error('--arxparr needs --parroquia and an ArxParr access filter if present')
        return gwt_arxparr.query(args)
    if args.diocesis or args.localidad or args.acceso in gwt_arxparr.ACCESS:
        p.error('ArxParr filters require --arxparr')
    if args.parroquia:
        return registros(args)
    rows = read_atlas(args.atlas)
    if rows is None:
        return 2
    rows = [r for r in rows if (r.get('film') or '').strip() == args.film.strip()]
    if args.anio is not None:
        rows = [r for r in rows if covers(r, args.anio)]
    rows.sort(key=lambda r: year(r.get('imagen_desde')) or 0)
    if args.json:
        import json
        print(json.dumps([dict(r) for r in rows], ensure_ascii=False, indent=1))
    else:
        for row in rows:
            print(line(row))
    return 0 if rows else 1

if __name__ == '__main__':
    sys.exit(main())
