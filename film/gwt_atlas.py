#!/usr/bin/env python3
"""gwt-atlas: which images of a film cover a year, from the shared film atlas, offline, stdlib only.

Lanes that page a film keep rediscovering which image range holds which years. The atlas TSV records each
contiguous stretch once, as the lanes verify it: film, item, imagen_desde, imagen_hasta, anio_desde,
anio_hasta, nota (a header line; both bounds included).

  gwt-atlas ATLAS.tsv --film 4E131/1 [--anio 1703] [--json]

With only --film it prints every stretch of that film, in image order. With --anio it prints the stretch whose
year range holds it. A note saying "por confirmar" prints with the row: an unverified bound is a clue, not a
wall. Exit 0 when at least one row prints, 1 when nothing matches, 2 on input it cannot use (a missing file,
a missing column, a header without rows). Offline: it reads the atlas and nothing else, and writes nothing.
"""
import argparse, csv, os, sys

COLUMNS = ('film', 'item', 'imagen_desde', 'imagen_hasta', 'anio_desde', 'anio_hasta', 'nota')

def read_atlas(path):
    if not os.path.exists(path):
        print(f'gwt-atlas: {path}: no such file', file=sys.stderr)
        return None
    with open(path, encoding='utf-8', newline='') as fh:  # skipcq: PTC-W6004
        rows = list(csv.DictReader(fh, delimiter='\t'))
    if not rows:
        print(f'gwt-atlas: {path}: a header with no rows', file=sys.stderr)
        return None
    missing = [c for c in COLUMNS[:-1] if c not in rows[0]]
    if missing:
        print(f'gwt-atlas: {path}: missing column(s): {", ".join(missing)}', file=sys.stderr)
        return None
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
            f"\t{row.get('anio_desde')}-{row.get('anio_hasta')}\t{row.get('nota', '')}".rstrip())

def main(argv=None):
    p = argparse.ArgumentParser(prog='gwt-atlas', description=__doc__.splitlines()[0])
    p.add_argument('atlas', help='the atlas TSV (film, item, imagen_desde, imagen_hasta, anio_desde, anio_hasta, nota)')
    p.add_argument('--film', required=True, help='the film to look up (exact match)')
    p.add_argument('--anio', type=int, help='the year to locate inside the film')
    p.add_argument('--json', action='store_true')
    args = p.parse_args(argv)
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
