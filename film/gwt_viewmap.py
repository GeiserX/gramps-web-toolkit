#!/usr/bin/env python3
"""gwt-viewmap: the view-to-year map of a register that is not one chronological series.

A book in a viewer can hold several sections (baptisms, marriages, burials) that run in different directions:
the baptisms from view 1 forward, the marriages from the last view backward. A plain binary search on the
views then reads the book backwards and lands nowhere. This tool keeps the dated views already read (the
anchors), works out each section's direction, and says which view to open next to reach a year.

  gwt-viewmap mapa --lecturas readings.tsv
  gwt-viewmap siguiente --lecturas readings.tsv --libro L --seccion bautismos --ano 1655
  gwt-viewmap alta --lecturas readings.tsv --libro L --seccion matrimonios --vue 303 --ano 1658 [--dudosa]

The readings sheet is a TSV with header: libro, seccion, vue, ano (a year alone, or a date whose year is
taken; a trailing "?" marks a doubtful reading, never used as an anchor). seccion is bautismos, matrimonios
or entierros. Offline, standard library only. Exit 0 on success, 1 when `siguiente` cannot place the year,
2 on input it cannot read. A year outside the readings, or beside contradictory anchors that are skipped
(with a warning), says so and extrapolates nothing.
"""
import argparse, csv, os, sys

MIN_YEAR, MAX_YEAR = 1400, 1950

SECCIONES = ('bautismos', 'matrimonios', 'entierros')

def read_rows(path):
    try:
        with open(path, encoding='utf-8') as fh:  # skipcq: PTC-W6004
            rows = list(csv.DictReader(fh, delimiter='\t'))
    except OSError:
        print('no puedo leer ' + path, file=sys.stderr)
        return None
    if not rows or not all(k in rows[0] for k in ('libro', 'seccion', 'vue', 'ano')):
        print('columnas: libro, seccion, vue, ano', file=sys.stderr)
        return None
    out = []
    for n, row in enumerate(rows, 2):
        ano = (row['ano'] or '').strip()
        dudosa = ano.endswith('?')
        ano = ano.rstrip('?').strip()
        year = ano[:4] if ano[:4].isdigit() else ''
        if row['seccion'] not in SECCIONES or not row['vue'].isdigit() or not year:
            print(f'fila {n}: seccion desconocida, vue o ano ilegibles', file=sys.stderr)
            return None
        out.append({'libro': row['libro'], 'seccion': row['seccion'], 'vue': int(row['vue']),
                    'ano': int(year), 'dudosa': dudosa})
    return out

def sections(rows):
    """One key per (libro, seccion), with its sure anchors sorted by vue."""
    out = {}
    for row in rows:
        if not row['dudosa']:
            out.setdefault((row['libro'], row['seccion']), []).append((row['vue'], row['ano']))
    return {key: sorted(anchors) for key, anchors in out.items()}

def direction(anchors):
    """directo when the year grows with the view, inverso when it falls; None if it cannot tell."""
    ups = sum(1 for (v1, a1), (v2, a2) in zip(anchors, anchors[1:]) if a2 > a1)
    downs = sum(1 for (v1, a1), (v2, a2) in zip(anchors, anchors[1:]) if a2 < a1)
    if ups == 0 and downs == 0:
        return None
    return 'directo' if ups >= downs else 'inverso'

def contradictions(anchors, way):
    """Anchors that go against their section's direction: the second of a breaking pair, and a spike that
    also breaks with its previous neighbour."""
    bad = []
    for n, ((v1, a1), (v2, a2)) in enumerate(zip(anchors, anchors[1:])):
        if (way == 'directo' and a2 < a1) or (way == 'inverso' and a2 > a1):
            bad.append((v2, a2))
            if n > 0 and ((way == 'directo' and a1 > anchors[n - 1][1]) or
                          (way == 'inverso' and a1 < anchors[n - 1][1])):
                bad.append((v1, a1))
    return bad

def cmd_mapa(args):
    rows = read_rows(args.lecturas)
    if rows is None:
        return 2
    for (libro, seccion) in sorted(sections(rows)):
        anchors = sections(rows)[(libro, seccion)]
        way = direction(anchors)
        print(f'{libro}\t{seccion}\t{way or "sin direccion"}\t{len(anchors)} anclas\t' +
              ' '.join(f'v{v}={a}' for v, a in anchors))
        for vue, ano in contradictions(anchors, way):
            print(f'\tCONTRADICCION vue {vue} ano {ano}')
    return 0

def bracket(anchors, way, year):
    """The two anchors that enclose the year, respecting the direction, or None."""
    prev = None
    for vue, ano in anchors:
        ahead = (ano >= year) if way == 'directo' else (ano <= year)
        if ahead:
            return prev, (vue, ano)
        prev = (vue, ano)
    return prev, None

def usable(anchors, way):
    """The anchors without the contradictory ones, and those contradictory ones."""
    bad = set(contradictions(anchors, way)) if way else set()
    return [a for a in anchors if a not in bad], sorted(bad)

def out_of_range(anchors, year, edge):
    print(f'ano {year} fuera de lo leido (anos {min(a for _, a in anchors)}-{max(a for _, a in anchors)}): '
          f'extrapola desde vue {edge}', file=sys.stderr)
    return 1

def cmd_siguiente(args):
    rows = read_rows(args.lecturas)
    if rows is None:
        return 2
    anchors = sections(rows).get((args.libro, args.seccion), [])
    way = direction(anchors)
    anchors, bad = usable(anchors, way)
    for vue, ano in bad:
        print(f'aviso: la lectura vue {vue} ano {ano} se contradice y no se usa como ancla', file=sys.stderr)
    way = direction(anchors)
    if not anchors:
        print('sin anclas para ese libro y seccion', file=sys.stderr)
        return 1
    exact = [vue for vue, ano in anchors if ano == args.ano]
    if exact:
        print(exact[0])
        return 0
    if way is None:
        return out_of_range(anchors, args.ano, anchors[0][0])
    low, high = bracket(anchors, way, args.ano)
    if low is None:
        return out_of_range(anchors, args.ano, high[0])
    if high is None:
        return out_of_range(anchors, args.ano, low[0])
    if high[0] - low[0] <= 1:
        print('el ano cae entre vistas leidas', file=sys.stderr)
        return 1
    print((low[0] + high[0]) // 2)
    return 0

def cmd_alta(args):
    if args.seccion not in SECCIONES:
        print('seccion: bautismos, matrimonios o entierros', file=sys.stderr)
        return 2
    if args.vue < 1 or not MIN_YEAR <= args.ano <= MAX_YEAR:
        print(f'vue desde 1 y ano entre {MIN_YEAR} y {MAX_YEAR}', file=sys.stderr)
        return 2
    mark = '?' if args.dudosa else ''
    new = not os.path.exists(args.lecturas)
    with open(args.lecturas, 'a', encoding='utf-8') as fh:  # skipcq: PTC-W6004
        if new:
            fh.write('libro\tseccion\tvue\tano\n')
        fh.write(f'{args.libro}\t{args.seccion}\t{args.vue}\t{args.ano}{mark}\n')
    rows = read_rows(args.lecturas)
    anchors = (sections(rows) if rows else {}).get((args.libro, args.seccion), [])
    if not args.dudosa and (args.vue, args.ano) in contradictions(anchors, direction(anchors)):
        print(f'aviso: vue {args.vue} ano {args.ano} contradice la direccion de la seccion; '
              'repite la lectura o marcala --dudosa', file=sys.stderr)
    return 0

def main(argv=None):
    ap = argparse.ArgumentParser(prog='gwt-viewmap', description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    m = sub.add_parser('mapa', help='each section with its direction, anchors and contradictions')
    m.add_argument('--lecturas', required=True)
    m.set_defaults(fn=cmd_mapa)
    s = sub.add_parser('siguiente', help='the view to open next to reach a year')
    s.add_argument('--lecturas', required=True)
    s.add_argument('--libro', required=True)
    s.add_argument('--seccion', required=True)
    s.add_argument('--ano', type=int, required=True)
    s.set_defaults(fn=cmd_siguiente)
    a = sub.add_parser('alta', help='add a reading to the sheet')
    a.add_argument('--lecturas', required=True)
    a.add_argument('--libro', required=True)
    a.add_argument('--seccion', required=True)
    a.add_argument('--vue', type=int, required=True)
    a.add_argument('--ano', type=int, required=True)
    a.add_argument('--dudosa', action='store_true')
    a.set_defaults(fn=cmd_alta)
    args = ap.parse_args(argv)
    return args.fn(args)

if __name__ == '__main__':
    sys.exit(main())
