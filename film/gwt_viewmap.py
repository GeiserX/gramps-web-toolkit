#!/usr/bin/env python3
"""gwt-viewmap: the view-to-year map of a register that is not one chronological series.

A book in a viewer can hold several sections (baptisms, marriages, burials) that run in different directions:
the baptisms from view 1 forward, the marriages from the last view backward. A plain binary search on the
views then reads the book backwards and lands nowhere. This tool keeps the dated views already read (the
anchors), works out each section's direction, and says which view to open next to reach a year.

  gwt-viewmap mapa --lecturas readings.tsv
  gwt-viewmap siguiente --lecturas readings.tsv --libro L --seccion bautismos --ano 1655
  gwt-viewmap alta --lecturas readings.tsv --libro L --seccion matrimonios --vue 303 --ano 1658 [--dudosa]
  gwt-viewmap lee --lecturas readings.tsv --libro L --seccion bautismos --transcripts DIR [--apellido NAME ...]
  gwt-viewmap portadillas --libro L --transcripts DIR [--seccion TYPE] [--json]

The readings sheet is a TSV with header: libro, seccion, vue, ano (a year alone, or a date whose year is
taken; a trailing "?" marks a doubtful reading, never used as an anchor). seccion is bautismos, matrimonios
or entierros. Offline, standard library only. Exit 0 on success, 1 when `siguiente` cannot place the year,
2 on input it cannot read. A year outside the readings, or beside contradictory anchors that are skipped
(with a warning), says so and extrapolates nothing.
"""
import argparse, csv, json, os, re, sys, unicodedata

from gwt_digits import ascii_digits

MIN_YEAR, MAX_YEAR = 1400, 1950

SECCIONES = ('bautismos', 'matrimonios', 'entierros')

def read_rows(path):
    try:
        with open(path, encoding='utf-8-sig') as fh:  # skipcq: PTC-W6004
            rows = list(csv.DictReader(fh, delimiter='\t', quoting=csv.QUOTE_NONE))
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
        year = ano[:4] if ascii_digits(ano[:4]) else ''
        if row['seccion'] not in SECCIONES or not ascii_digits(row['vue']) or not year:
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
        print(f'warning: the reading vue {vue} year {ano} contradicts itself and is not used as an anchor', file=sys.stderr)
    way = direction(anchors)
    if not anchors:
        print('no anchors for that book and section', file=sys.stderr)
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
        print(f'warning: vue {args.vue} year {args.ano} contradicts the direction of the section; '
              'repeat the reading or mark it --dudosa', file=sys.stderr)
    return 0

CENTURIES = {'quinientos': 1500, 'seiscientos': 1600, 'setecientos': 1700, 'ochocientos': 1800, 'novecientos': 1900}
TENS = {'veinte': 20, 'treinta': 30, 'cuarenta': 40, 'cincuenta': 50, 'sesenta': 60, 'setenta': 70,
        'ochenta': 80, 'noventa': 90}
UNITS = {'un': 1, 'uno': 1, 'dos': 2, 'tres': 3, 'cuatro': 4, 'cinco': 5, 'seis': 6, 'siete': 7, 'ocho': 8,
         'nueve': 9}
TEENS = {'diez': 10, 'once': 11, 'doce': 12, 'trece': 13, 'catorce': 14, 'quince': 15,
         'dieciseis': 16, 'diecisiete': 17, 'dieciocho': 18, 'diecinueve': 19,
         'veintiun': 21, 'veintiuno': 21, 'veintidos': 22, 'veintitres': 23, 'veinticuatro': 24,
         'veinticinco': 25, 'veintiseis': 26, 'veintisiete': 27, 'veintiocho': 28, 'veintinueve': 29}
NUMERAL = re.compile(r'\b(1[4-9]\d\d)\b')
WORDS = re.compile(r'[^\W\d_]+')

def fold(text):
    return ''.join(c for c in unicodedata.normalize('NFD', text.lower()) if unicodedata.category(c) != 'Mn')

def year_in(text):
    """(year, sure) of the first year the text writes, or None. A year in words with exact tens is sure. A
    tens word that is only a clipped OCR reading (Novta for noventa) is doubtful. A number in digits is
    read only when the text writes no year in words, and is always doubtful: a folio or an entry number
    such as 1655 looks like a year. A year whose tens word cannot be read at all is not guessed."""
    folded = fold(text)
    found = NUMERAL.search(folded)
    words = WORDS.findall(folded)
    for n, word in enumerate(words):
        if word != 'mil' or n + 1 >= len(words) or words[n + 1] not in CENTURIES:
            continue
        year, sure = CENTURIES[words[n + 1]], True
        rest = words[n + 2:n + 6]
        while rest and rest[0] in ('y', 'e'):
            rest = rest[1:]
        if not rest:
            break
        head = rest[0]
        if head in TENS:
            year += TENS[head]
        elif head in TEENS:
            year += TEENS[head]
        elif head in UNITS:
            year += UNITS[head]
        elif len(head) >= 3 and head[:3] == 'nov' and head not in CENTURIES:
            year, sure = year + 90, False
        else:
            break
        if head in TENS or head == 'diez' or not sure:
            if len(rest) >= 3 and rest[1] in ('y', 'e') and rest[2] in UNITS:
                year += UNITS[rest[2]]
        return year, sure
    if found:
        return int(found.group(1)), False
    return None

def cmd_lee(args):
    if args.seccion not in SECCIONES:
        print('seccion: bautismos, matrimonios o entierros', file=sys.stderr)
        return 2
    try:
        names = sorted(f for f in os.listdir(args.transcripts) if f.lower().endswith('.txt'))
    except OSError:
        print('no puedo leer ' + args.transcripts, file=sys.stderr)
        return 2
    known = set()
    if os.path.exists(args.lecturas):
        rows = read_rows(args.lecturas)
        if rows is None:
            return 2
        known = {(r['libro'], r['seccion'], r['vue']) for r in rows}
    surnames = [fold(a) for a in args.apellido]
    added = unread = 0
    for name in names:
        stem = name[:-4]
        if not ascii_digits(stem) or int(stem) < 1:
            print(f'{name}: el nombre debe ser el numero de la vista', file=sys.stderr)
            unread += 1
            continue
        vue = int(stem)
        with open(os.path.join(args.transcripts, name), encoding='utf-8') as fh:  # skipcq: PTC-W6004
            text = fh.read()
        for sn in surnames:
            at = fold(text).find(sn)
            if at >= 0:
                print(f'apellido\tvue {vue}\t' + ' '.join(text[max(0, at - 40):at + 60].split()))
        got = year_in(text)
        if got is None or not MIN_YEAR <= got[0] <= MAX_YEAR:
            print(f'vue {vue}: sin ano legible, no se anade', file=sys.stderr)
            unread += 1
            continue
        if (args.libro, args.seccion, vue) in known:
            continue
        mark = '' if got[1] else '?'
        new = not os.path.exists(args.lecturas)
        with open(args.lecturas, 'a+', encoding='utf-8') as fh:  # skipcq: PTC-W6004
            if new:
                fh.write('libro\tseccion\tvue\tano\n')
            else:
                fh.seek(0, os.SEEK_END)
                if fh.tell():
                    fh.seek(fh.tell() - 1)
                    if fh.read(1) != '\n':
                        fh.write('\n')
            fh.write(f'{args.libro}\t{args.seccion}\t{vue}\t{got[0]}{mark}\n')
        known.add((args.libro, args.seccion, vue))
        added += 1
    print(f'{added} lecturas anadidas, {unread} sin leer')
    return 0 if added or not unread else 1

# Exact headings only. A transcript match is never an anchor or a verified section.
SECTION_TITLES = {
    'bautismos': ('bautismos', 'libro de bautismos', 'registre des baptemes', 'baptemes'),
    'matrimonios': ('matrimonios', 'libro de matrimonios', 'registre des mariages', 'mariages'),
    'entierros': ('entierros', 'libro de entierros', 'libro de sepulturas', 'registre des sepultures', 'sepultures'),
    'defunciones': ('defunciones', 'libro de defunciones', 'libro de difuntos', 'registre des deces',
                    'registre des actes de deces', 'deces'),
}


def heading_candidates(directory, libro, seccion=None):
    """List only first-line heading clues from regular numbered transcript files."""
    views = {}
    with os.scandir(directory) as entries:
        for entry in entries:
            match = re.fullmatch(r'([0-9]+)\.txt', entry.name, re.I)
            if not match or not entry.is_file(follow_symlinks=False):
                continue
            vue = int(match[1])
            if vue < 1 or vue in views:
                raise ValueError('las vistas numeradas deben ser positivas y no repetirse')
            views[vue] = entry.path
    titles = {title: kind for kind, values in SECTION_TITLES.items() for title in values}
    candidates = []
    for vue, path in sorted(views.items()):
        with open(path, encoding='utf-8-sig') as transcript:  # skipcq: PTC-W6004
            literal = next((line.rstrip('\r\n') for line in transcript if line.strip()), '')
        kind = titles.get(' '.join(fold(literal).split()))
        if kind and (seccion is None or kind == seccion):
            candidates.append(dict(libro=libro, vue=vue, seccion=kind, literal=literal,
                                   status='pista-portadilla'))
    return candidates


def cmd_portadillas(args):
    libro = args.libro.strip()
    if not libro or any(c in args.libro for c in '\t\r\n'):
        print('title pages: a book id is needed in a single cell', file=sys.stderr)
        return 2
    try:
        candidates = heading_candidates(args.transcripts, libro, args.seccion)
    except (OSError, UnicodeError):
        print('portadillas: no puedo leer las transcripciones UTF-8', file=sys.stderr)
        return 2
    except ValueError as error:
        print(f'portadillas: {error}', file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(candidates, ensure_ascii=False, indent=1))
    else:
        writer = csv.writer(sys.stdout, delimiter='\t', lineterminator='\n')
        writer.writerows((row['libro'], row['vue'], row['seccion'], row['status'], row['literal']) for row in candidates)
    return 0 if candidates else 1


def read_table(path, columns):
    """Rows of a TSV with these columns, or None (with a message) when it cannot be used."""
    try:
        with open(path, encoding='utf-8-sig') as fh:  # skipcq: PTC-W6004
            rows = list(csv.DictReader(fh, delimiter='\t', quoting=csv.QUOTE_NONE))
    except OSError:
        print('no puedo leer ' + path, file=sys.stderr)
        return None
    if rows and not all(k in rows[0] for k in columns):
        print('columnas: ' + ', '.join(columns), file=sys.stderr)
        return None
    return rows


def add_row(path, columns, values):
    if any(c in str(v) for v in values for c in '\t\r\n'):
        print('neither tabs nor line breaks', file=sys.stderr)
        return 2
    new = not os.path.exists(path)
    with open(path, 'a', encoding='utf-8') as fh:  # skipcq: PTC-W6004
        if new:
            fh.write('\t'.join(columns) + '\n')
        fh.write('\t'.join(str(v) for v in values) + '\n')
    return 0


# Folios. A face is 2*folio (+1 for the verso); an anchor says which face a view shows first, and how many
# faces each view of the book shows (2 for a double page: the verso of one leaf and the recto of the next).
FOLIOS = ('libro', 'vue', 'folio', 'lado', 'caras')


def folio_anchors(path, libro):
    """(sorted [(vue, face)], faces per view) of one book; a later row for a view replaces the earlier one."""
    rows = read_table(path, FOLIOS)
    if rows is None:
        return None
    mine = [r for r in rows if r['libro'] == libro]
    try:
        anchors = {int(r['vue']): 2 * int(r['folio']) + ('r', 'v').index(r['lado']) for r in mine}
        steps = {int(r['caras']) for r in mine}
    except (ValueError, TypeError):
        print('hoja de folios ilegible', file=sys.stderr)
        return None
    if len(steps) > 1 or not steps <= {1, 2}:
        print('caras: 1 o 2, la misma en todo el libro', file=sys.stderr)
        return None
    return sorted(anchors.items()), (steps.pop() if steps else 0)


def face_text(face):
    return f'{face // 2}{"rv"[face % 2]}'


def around(anchors, key, value):
    """The nearest anchor at or below, and at or above, on this coordinate."""
    low = max((a for a in anchors if a[key] <= value), key=lambda a: a[key], default=None)
    high = min((a for a in anchors if a[key] >= value), key=lambda a: a[key], default=None)
    return low, high


def answer(found, show):
    """One confirmed answer needs the anchors on both sides to agree; anything else exits 1 and says why."""
    values = {v for v in found if v is not None}
    if len(values) == 1 and None not in found:
        print(show(values.pop()))
        return 0
    if len(values) == 1:
        print(show(values.pop()) + '\tsin confirmar: solo hay un folio leido a ese lado')
    else:
        print('las anclas no coinciden (falta, sobra o se repite una hoja): ' +
              ' / '.join(sorted(show(v) for v in values)) + '; lee una vista intermedia', file=sys.stderr)
    return 1


def cmd_folio_alta(args):
    if args.vue < 1 or args.folio < 1:
        print('vue y folio desde 1', file=sys.stderr)
        return 2
    got = folio_anchors(args.hoja, args.libro) if os.path.exists(args.hoja) else ([], 0)
    if got is None:
        return 2
    if got[1] and got[1] != args.caras:
        print(f'este libro va anotado con {got[1]} caras por vista', file=sys.stderr)
        return 2
    return add_row(args.hoja, FOLIOS, (args.libro, args.vue, args.folio, args.lado, args.caras))


def cmd_folio(args):
    got = folio_anchors(args.hoja, args.libro)
    if got is None:
        return 2
    anchors, step = got
    if not anchors:
        print('no folios read for that book', file=sys.stderr)
        return 1
    found = [None if a is None else a[1] + (args.vue - a[0]) * step for a in around(anchors, 0, args.vue)]
    return answer(found, lambda f: ' '.join(face_text(f + i) for i in range(step)))


def cmd_vista(args):
    got = folio_anchors(args.hoja, args.libro)
    if got is None:
        return 2
    anchors, step = got
    if not anchors:
        print('no folios read for that book', file=sys.stderr)
        return 1
    face = 2 * args.folio + ('r', 'v').index(args.lado)
    found = [None if a is None else a[0] + (face - a[1]) // step for a in around(anchors, 1, face)]
    return answer(found, str)


# Orientation of a view. `todas` stands for the whole unit.
GIROS = ('libro', 'vue', 'grados')


def cmd_giro(args):
    if args.grados is not None:
        if args.vue is None or not (args.vue == 'todas' or args.vue.isascii() and args.vue.isdecimal()):
            print('para anotar: --vue N o --vue todas', file=sys.stderr)
            return 2
        return add_row(args.hoja, GIROS, (args.libro, args.vue, args.grados))
    rows = read_table(args.hoja, GIROS)
    if rows is None:
        return 2
    turns = {r['vue']: r['grados'] for r in rows if r['libro'] == args.libro}
    if args.vue is None:
        for vue, grados in turns.items():
            print(f'{vue}\t{grados}')
        return 0 if turns else 1
    print(turns.get(args.vue, turns.get('todas', '0')))
    return 0


# Where a book starts inside a film: each view looked at is `antes` (before the book) or `dentro` (in it, or
# past its first view), and the next one to open halves what is left.
CORTES = ('film', 'libro', 'vue', 'lado')


def cmd_corte(args):
    if args.lado is not None:
        if args.vue is None or args.vue < 1:
            print('para anotar: --vue N con --lado antes o dentro', file=sys.stderr)
            return 2
        status = add_row(args.hoja, CORTES, (args.film, args.libro, args.vue, args.lado))
        if status:
            return status
    rows = read_table(args.hoja, CORTES) if os.path.exists(args.hoja) else []
    if rows is None:
        return 2
    try:
        mine = {int(r['vue']): r['lado'] for r in rows if (r['film'], r['libro']) == (args.film, args.libro)}
    except (ValueError, TypeError):
        print('hoja de cortes ilegible', file=sys.stderr)
        return 2
    low = max((v for v, side in mine.items() if side == 'antes'), default=0)
    high = min((v for v, side in mine.items() if side == 'dentro'), default=None)
    if high is not None and high <= low:
        print(f'they contradict each other: inside at {high} and before at {low}; repeat those vues', file=sys.stderr)
        return 1
    if high == low + 1:
        print(f'it starts at vue {high}')
        return 0
    top = high if high is not None else args.total + 1 if args.total else None
    if top is None:
        print('either --total (images in the film) or a vue already inside the book is missing', file=sys.stderr)
        return 2
    if top <= low + 1:
        print('no empieza en este film', file=sys.stderr)
        return 1
    print(f'abre la vista {(low + top) // 2}')
    return 1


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
    l = sub.add_parser('lee', help='add the readings found in saved image transcripts (one TXT per view, named by its number)')
    l.add_argument('--lecturas', required=True)
    l.add_argument('--libro', required=True)
    l.add_argument('--seccion', required=True)
    l.add_argument('--transcripts', required=True, help='a folder of N.txt files, N being the view number')
    l.add_argument('--apellido', action='append', default=[], help='also list the views that mention this surname (repeatable)')
    l.set_defaults(fn=cmd_lee)
    p = sub.add_parser('portadillas', help='list heading clues in saved transcripts, without adding anchors')
    p.add_argument('--libro', required=True)
    p.add_argument('--transcripts', required=True, help='a folder of numbered TXT files already saved')
    p.add_argument('--seccion', choices=SECTION_TITLES)
    p.add_argument('--json', action='store_true')
    p.set_defaults(fn=cmd_portadillas)
    fa = sub.add_parser('folio-alta', help='note the folio a view shows first')
    fa.add_argument('--vue', type=int, required=True)
    fa.add_argument('--folio', type=int, required=True)
    fa.add_argument('--lado', choices=('r', 'v'), required=True)
    fa.add_argument('--caras', type=int, choices=(1, 2), required=True, help='faces per view: 2 for a double page')
    fa.set_defaults(fn=cmd_folio_alta)
    fo = sub.add_parser('folio', help='which folio a view shows')
    fo.add_argument('--vue', type=int, required=True)
    fo.set_defaults(fn=cmd_folio)
    vi = sub.add_parser('vista', help='which view shows a folio')
    vi.add_argument('--folio', type=int, required=True)
    vi.add_argument('--lado', choices=('r', 'v'), required=True)
    vi.set_defaults(fn=cmd_vista)
    gi = sub.add_parser('giro', help='note or ask how a view is turned (0 or 180 and so on)')
    gi.add_argument('--vue', help='a view number, or todas for the whole unit')
    gi.add_argument('--grados', type=int, choices=(0, 90, 180, 270), help='with --vue: note it; without: ask')
    gi.set_defaults(fn=cmd_giro)
    co = sub.add_parser('corte', help='find the first view of a book inside a film by halving')
    co.add_argument('--film', required=True)
    co.add_argument('--vue', type=int)
    co.add_argument('--lado', choices=('antes', 'dentro'), help='with --vue: what that view showed')
    co.add_argument('--total', type=int, help='images in the film')
    co.set_defaults(fn=cmd_corte)
    for command in (fa, fo, vi, gi, co):
        command.add_argument('--hoja', required=True, help='the TSV sheet this command keeps')
        command.add_argument('--libro', required=True)
    args = ap.parse_args(argv)
    return args.fn(args)

if __name__ == '__main__':
    sys.exit(main())
