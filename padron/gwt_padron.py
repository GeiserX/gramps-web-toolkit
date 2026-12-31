#!/usr/bin/env python3
"""gwt-padron: turn a census page into concrete search leads with year windows, offline, standard library only.

A census page (padron) gives each household member a name, a role and an age. Read by hand it answers "who
lived here"; read with the year it answers "when was each one born, and which baptism and marriage acts should
exist". gwt-padron does that arithmetic and crosses the leads with the acts already transcribed, so the report
highlights the acts still missing.

  gwt-padron PADRON.tsv --anio 1750 [--cards CARDS.tsv] [--hojas HOJAS.tsv] [--json]
  gwt-padron seguir PADRON.tsv --anio 1910 --nombre Pere [--apellido Arnal] --nacido-esperado 1894
  gwt-padron localizar INDICE.tsv CONSULTAS.tsv

PADRON.tsv has a header. Two layouts: the simple one (columns hogar, nombre, rol, edad; an empty edad lists
the member with no window) and the Murcia census one (distrito, seccion_pedania, paraje, num_familia,
num_almas, rol, nombre, apellido1, apellido2, fecha_dia, fecha_mes, fecha_anio, edad, ...): the household is
distrito / seccion_pedania / paraje + num_familia (the number restarts per hamlet, and a hamlet name can repeat
in another district or section), the name is nombre + both surnames, and the birth year
comes from fecha_anio or, without a year there, from edad; when the two disagree both are shown and searched. Lines
starting with # are skipped. A line that does not fit the header stops the run (exit 2) with its number.

Optional place columns, in either layout: residencia (street and number or the house as the census states it),
parcela (the plot or estate) and jurisdiccion (the parish, district or municipality that counted the household).
A household shows the value its members state, or every value when they differ; a ditto mark is not a value. A row with
no household number is a household of its own.
They are copied as read: the tool never guesses a place and never writes one into any tree.

seguir follows one person into another census: it prints every member whose first given name matches
--nombre (and a whole surname --apellido, when given) and whose birth year is --nacido-esperado, one each side,
edges included. --apellido reads the surnames the file states: the Murcia apellido1 and apellido2, or an
apellidos column in the simple layout; a simple file without it cannot tell a second given name from a surname,
so seguir refuses --apellido there (exit 2). Roles: cabeza/marido is the head, esposa/mujer the spouse, hijo/hija a child, anything else is kept
as "otro". A birth year is anio - edad with a window of one year each side, edges included; a child counted in months
or days was born that year or the one before. For one named head with one named spouse and children, the marriage window runs from six years before the eldest child's earliest birth year to
one year before it: a guess to aim the search, never a fact.

--cards crosses a gwt-acts cards file (columns card, type, given, surname, date_iso, father, mother): a
member whose first given name matches a bautismo or nacimiento card in the birth window is listed with that
card, its date and its parents, so the filiation can be checked; no match prints "buscar". --hojas crosses a
gwt-sheet file (columns imagen, acta, fecha, novio, padres_novio, novia, padres_novia) for the marriage
window of each couple the same way. Names match without case or accents, on the first given name; a Murcia row
with an empty nombre has no given name and matches nothing. A card date bounded by bef, aft or abt is not put
in a window; a sheet fecha gives its year wherever it stands (10/05/1733 or 1733-05-10).

localizar plans which folios or images of an indexed census to open, without opening any. INDICE.tsv lists, per
unit and section, the numbering system (folio or vista), the numbering map, the checked criterion (nombre,
apellido, cabeza_nombre, or desconocido) and the inclusive range of each initial; CONSULTAS.tsv gives unidad,
seccion, nombre, apellido and nombre_cabeza per query. It prints JSON: each query by its position with its range
or why it has none, and the ranges two queries share in the same unit, system and map, cut to their
intersection. It never prints names, initials or unit keys, and refuses a contradictory index (exit 2).

Offline: it reads the three files and nothing else. Exit 0 on success, 2 on input it cannot use. The report includes names.
Keep the output as private as the input records.
"""
import argparse, csv, itertools, json, os, re, sys, unicodedata
from pathlib import Path

try:
    from gwt_folding import lower_trimmed as norm
except ModuleNotFoundError:  # Running from a checkout.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "core"))
    from gwt_folding import lower_trimmed as norm
from gwt_core.rules import LOCALES, load_locale

COLUMNS = ('hogar', 'nombre', 'rol', 'edad')
MAX_AGE = 130
AGE_UNITS = {'a': 'years', 'ano': 'years', 'anos': 'years', 'm': 'months', 'mes': 'months', 'meses': 'months',
             'semana': 'weeks', 'semanas': 'weeks', 'd': 'days', 'dia': 'days', 'dias': 'days'}
DITTO = ('id', 'idem')  # «id.», «ídem»: the same as the row above, never a value of its own
# an editor's words where a name is missing or repeats the row above («sin nombre», «ídem fila anterior»), at the start of a cell
PLACEHOLDER = re.compile(r'\W*(?:' + '|'.join(sorted({re.escape(norm(w)).replace(r'\ ', r'\s+') for code in LOCALES
                                                    for w in load_locale(code)['acts']['placeholder']})) + r')(?!\w)')
PARTICLES = ('de', 'del', 'la', 'las', 'los', 'y', 'e', 'i', 'da', 'do', 'dos')
HEADS = ('cabeza', 'marido', 'jefe')
SPOUSES = ('esposa', 'mujer')
CHILDREN = ('hijo', 'hija')
BIRTH_TYPES = ('bautismo', 'nacimiento')
PLACE_FIELDS = ('residencia', 'parcela', 'jurisdiccion')  # optional columns; an old file without them reads the same
CARD_DATE = re.compile(r'^(\d{4})(?:-\d{2}(?:-\d{2})?)?$')  # gwt-acts date_iso; bef/aft/abt bounds are not years
SHEET_YEAR = re.compile(r'(?<!\d)(1[5-9]\d\d|20\d\d)(?!\d)')  # gwt-sheet reads fecha the same way

def is_placeholder(text):
    """True for an editor's note that stands where a name should be: it names nobody, and its first letter is not an initial."""
    return bool(PLACEHOLDER.match(norm(text)))

def first_name(text):
    parts = [] if is_placeholder(text) else norm(text).split()
    return parts[0] if parts else ''

def role_of(text):
    r = norm(text)
    if r in HEADS:
        return 'cabeza'
    if r in SPOUSES:
        return 'esposa'
    if r in CHILDREN:
        return 'hijo'
    return 'otro'

MURCIA = ('num_familia', 'nombre', 'apellido1', 'rol', 'edad')

def from_murcia(row):
    casa = f"{(row.get('paraje') or '').strip()} {(row.get('num_familia') or '').strip()}".strip()
    hogar = ' / '.join(x for x in ((row.get('distrito') or '').strip(),
                                   (row.get('seccion_pedania') or '').strip(), casa) if x)
    nombre = ' '.join(x for x in ((row.get('nombre') or '').strip(), (row.get('apellido1') or '').strip(),
                                  (row.get('apellido2') or '').strip()) if x)
    out = {'hogar': hogar, 'nombre': nombre, 'pila': (row.get('nombre') or '').strip(),
           'rol': row.get('rol'), 'edad': row.get('edad'),
           'apellidos': ' '.join((row.get(k) or '').strip() for k in ('apellido1', 'apellido2') if not is_placeholder(row.get(k)))}
    out['nacido'] = (row.get('fecha_anio') or '').strip()
    out['fecha'] = ' '.join(x for x in ((row.get(k) or '').strip() for k in ('fecha_dia', 'fecha_mes', 'fecha_anio')) if x)
    out['sin_numero'] = not (row.get('num_familia') or '').strip()
    for field in PLACE_FIELDS:
        out[field] = row.get(field) or ''
    return out

def table(path):
    """The rows of a TSV as {column: cell}, or ValueError with the line that does not fit its header: one shifted cell
    would give a person the age or the house of another. A row may stop early (a spreadsheet drops empty last cells)."""
    start = None  # the file line where the row being read begins

    def lines(fh):
        nonlocal start
        for number, line in enumerate(fh, 1):
            if not line.startswith('#'):
                start = start or number
                yield line

    header, rows = None, []
    with open(path, encoding='utf-8-sig', newline='') as fh:  # skipcq: PTC-W6004
        reader = csv.reader(lines(fh), delimiter='\t', strict=True)
        while True:
            start = None
            try:
                cells = next(reader, None)
            except csv.Error as e:
                raise ValueError(f'line {start}: a quote mark opens a cell and does not close it ({e})') from None
            if cells is None:
                return rows
            if any(c in cell for cell in cells for c in '\t\r\n'):
                raise ValueError(f'line {start}: a quoted cell runs into the next cell or line')
            if not any(cell.strip() for cell in cells):
                continue
            if header is None:
                header = cells
                while not header[-1].strip():   # a column with no name at the end would hide a shifted row
                    header.pop()
                twice = sorted({c for c in header if c and header.count(c) > 1})
                if twice:
                    raise ValueError(f'line {start}: repeated column(s): {", ".join(twice)}')
                continue
            if any(cell.strip() for cell in cells[len(header):]):
                raise ValueError(f'line {start}: more cells than the header has columns')
            rows.append(dict(itertools.zip_longest(header, cells[:len(header)], fillvalue='')))

def read_tsv(path, needed):
    if not os.path.exists(path):
        print(f'gwt-padron: {path}: no such file', file=sys.stderr)
        return None
    try:
        rows = table(path)
    except (OSError, UnicodeError):
        print(f'gwt-padron: {path}: not readable as UTF-8 text', file=sys.stderr)
        return None
    except ValueError as e:
        print(f'gwt-padron: {path}: {e}', file=sys.stderr)
        return None
    if needed == COLUMNS and rows and all(c in rows[0] for c in MURCIA):
        rows = [from_murcia(r) for r in rows]
    if not rows:
        print(f'gwt-padron: {path}: header without rows', file=sys.stderr)
        return None
    missing = [c for c in needed if c not in rows[0]]
    if missing:
        print(f'gwt-padron: {path}: missing column(s): {", ".join(missing)}', file=sys.stderr)
        return None
    return rows

def given_of(row):
    """The given name to match on: the Murcia nombre column alone (never a surname standing in for an empty one),
    or the whole simple-layout nombre, whose first word is the given name."""
    return row['pila'] if 'pila' in row else (row.get('nombre') or '')

def card_year(date_iso):
    """The year of a gwt-acts date_iso (YYYY, YYYY-MM or YYYY-MM-DD). A bef, aft or abt bound is not a year to
    put in a window, as gwt-acts itself does not match on one: None."""
    m = CARD_DATE.match((date_iso or '').strip())
    return int(m.group(1)) if m else None

def sheet_year(fecha):
    """The year of a gwt-sheet fecha, found anywhere in it as gwt-sheet finds it (10/05/1733, 1733-05-10)."""
    m = SHEET_YEAR.search(fecha or '')
    return int(m.group(1)) if m else None

def whole_number(digits):
    """int(), or infinity for more digits than Python converts: out of range either way, and never a traceback."""
    try:
        return int(digits)
    except ValueError:
        return float('inf')

def birth_window(anio, edad):
    """(the birth years an age gives, None) or (None, why it gives none). A child counted in months, weeks or days was
    born in the census year or the one before: that is a window to search, never a date."""
    text = norm(edad)
    if not text:
        return None, None
    if re.fullmatch(r'[+-]?\d+', text):
        age, infant = whole_number(text), False
    else:
        parts = re.findall(r'(\d+) ?([a-z]+)', text)
        if not re.fullmatch(r'\d+ ?[a-z]+\.?(?:(?: y |, ?| )\d+ ?[a-z]+\.?)*', text) or any(u not in AGE_UNITS for _, u in parts):
            return None, 'edad no leída'
        total = dict.fromkeys(AGE_UNITS.values(), 0)
        for n, unit in parts:
            total[AGE_UNITS[unit]] += whole_number(n)
        # in twelfths of a day, a month is 365: the parts are added before the full years are counted
        age = total['years'] + (total['months'] * 365 + (total['weeks'] * 7 + total['days']) * 12) // (365 * 12)
        infant = any(AGE_UNITS[u] != 'years' for _, u in parts)
    if not 0 <= age <= MAX_AGE:
        return None, 'edad fuera de rango'
    born = anio - age
    if infant:
        return (born - 1, born), None
    return (born - 1, born + 1), None

def households(rows):
    """[(label, has a number, members)]. A row with no household number is nobody's housemate: it stays alone."""
    groups = {}
    for i, row in enumerate(rows):
        hogar = (row.get('hogar') or '').strip()
        alone = row.get('sin_numero', not hogar)
        groups.setdefault((hogar, i if alone else None), []).append(row)
    return [(hogar, i is None, members) for (hogar, i), members in groups.items()]

def household_label(hogar, numbered):
    return hogar if numbered else f'{hogar} (sin número)'.strip()

def is_value(text):
    """A cell that says something: not empty, and not an editor's «same as above» (a quote mark, a dash, id., ídem)."""
    words = re.findall(r'[^\W_]+', norm(text))
    return bool(words) and words[0] not in DITTO

def household_places(members):
    """The first residencia, parcela and jurisdiccion a household states, and under 'conflictos' every value of a field
    its members state differently; fields nobody states are left out."""
    out, conflicts = {}, {}
    for field in PLACE_FIELDS:
        stated = [m[field].strip() for m in members if is_value(m.get(field))]
        values = list({' '.join(norm(v).split()): v for v in reversed(stated)}.values())[::-1]
        if values:
            out[field] = stated[0]
        if len(values) > 1:
            conflicts[field] = values
    return {**out, 'conflictos': conflicts} if conflicts else out

def member_report(row, anio):
    """A member with the birth years its row gives. The date the census wrote leads; the age stands beside it, with its
    own window when the two do not agree."""
    by_age, warning = birth_window(anio, row.get('edad'))
    out = {'nombre': (row.get('nombre') or '').strip(), 'rol': role_of(row.get('rol')),
           'edad': (row.get('edad') or '').strip(), 'nacimiento': by_age}
    if row.get('fecha'):
        out['fecha_escrita'] = row['fecha']
    if re.fullmatch(r'\d{4}', row.get('nacido') or ''):
        born = int(row['nacido'])
        out['nacimiento'] = (born - 1, born + 1)
        if by_age and not in_window(by_age, born):
            out['nacimiento_edad'] = by_age
            warning = 'fecha y edad no coinciden'
    if warning:
        out['aviso'] = warning
    return out

def birth_windows(m):
    return [m['nacimiento'], m.get('nacimiento_edad')]

def member_text(m):
    age = f", {m['edad']}" if m['edad'] or m['nacimiento'] else ''
    if m['nacimiento']:
        line = f"{m['nombre']} ({m['rol']}{age}) -> nac. {m['nacimiento'][0]}-{m['nacimiento'][1]}"
    else:
        line = f"{m['nombre']} ({m['rol']}{age}) -> {'' if m['edad'] else 'sin edad, '}sin ventana"
    if 'fecha_escrita' in m:
        line += f" | fecha escrita {m['fecha_escrita']}"
    if 'nacimiento_edad' in m:
        line += f" | por edad {m['nacimiento_edad'][0]}-{m['nacimiento_edad'][1]}"
    return line + (f" | {m['aviso']}" if 'aviso' in m else '')

def surname_words(text):
    return set() if is_placeholder(text) else {w for w in re.findall(r'[^\W\d_]+', norm(text)) if w not in DITTO + PARTICLES}

def other_surname(row, card):
    """True when the row and the card both state surnames and share none: the same given name, maybe another family."""
    own, theirs = surname_words(row.get('apellidos')), surname_words(card.get('surname'))
    return bool(own and theirs) and not own & theirs

def named(m):
    return any(c.isalpha() for c in m['nombre']) and not is_placeholder(m['nombre'])

def marriage_window(births):
    years = [w[0] for w in births if w]
    if not years:
        return None
    eldest = min(years)
    return (eldest - 6, eldest - 1)

def in_window(window, year):
    return bool(window) and year is not None and window[0] <= year <= window[1]

def card_candidates(cards, name, *windows):
    first = first_name(name)
    out = []
    for card in cards:
        if norm(card.get('type')) not in BIRTH_TYPES:
            continue
        if not any(in_window(w, card_year(card.get('date_iso'))) for w in windows):
            continue
        if first and first_name(card.get('given')) == first:
            out.append(card)
    return out

def sheet_candidates(hojas, name, *windows):
    first = first_name(name)
    out = []
    for hoja in hojas:
        if not any(in_window(w, sheet_year(hoja.get('fecha'))) for w in windows):
            continue
        if first and first_name(hoja.get('novio')) == first:
            out.append(hoja)
    return out

def report(rows, anio, cards, hojas):
    out = []
    for hogar, numbered, members in households(rows):
        rep = [member_report(r, anio) for r in members]
        heads = [i for i, m in enumerate(rep) if m['rol'] == 'cabeza']
        spouses = [m for m in rep if m['rol'] == 'esposa']
        children = [m for m in rep if m['rol'] == 'hijo']
        entry = {'hogar': hogar, **({} if numbered else {'sin_numero': True}), **household_places(members), 'miembros': []}
        for row, m in zip(members, rep):
            found = card_candidates(cards, given_of(row), *birth_windows(m)) if cards else []
            entry['miembros'].append({**m, 'candidatos': [
                {'card': c.get('card', ''), 'fecha': c.get('date_iso', ''),
                 'padres': ' y '.join(c[k].strip() for k in ('father', 'mother') if c.get(k) and c[k].strip()),
                 **({'apellido_distinto': True} if other_surname(row, c) else {})}
                for c in found]})
        # two heads or two wives do not say who married whom, and a couple nobody names has no act to look for
        if len(heads) == 1 and len(spouses) == 1 and named(rep[heads[0]]) and named(spouses[0]):
            head = heads[0]
            window = marriage_window([c['nacimiento'] for c in children])
            by_age = marriage_window([c.get('nacimiento_edad', c['nacimiento']) for c in children])
            found = sheet_candidates(hojas, given_of(members[head]), window, by_age) if hojas else []
            entry['matrimonio'] = {'novio': rep[head]['nombre'], 'ventana': window, **(
                {'ventana_edad': by_age} if by_age != window else {}), 'candidatos': [
                {'acta': h.get('acta', ''), 'fecha': h.get('fecha', ''), 'novia': h.get('novia', ''),
                 'padres_novio': h.get('padres_novio', ''), 'padres_novia': h.get('padres_novia', '')}
                for h in found]}
        out.append(entry)
    return out

def print_report(entries):
    for e in entries:
        conflicts = {f: ' / '.join(v) + ' (no coinciden)' for f, v in e.get('conflictos', {}).items()}
        places = ''.join(f" | {f}: {conflicts.get(f, e[f])}" for f in PLACE_FIELDS if f in e)
        print(f"hogar {household_label(e['hogar'], 'sin_numero' not in e)}{places}")
        for m in e['miembros']:
            line = '  ' + member_text(m)
            if m['candidatos']:
                for c in m['candidatos']:
                    other = ' | apellido distinto' if 'apellido_distinto' in c else ''
                    print(f"{line} | candidato: card {c['card']} {c['fecha']} padres {c['padres']}{other}")
                    line = ' ' * 2
            else:
                print(line + (' | buscar' if m['nacimiento'] else ''))
        if 'matrimonio' in e:
            mt = e['matrimonio']
            if mt['ventana']:
                print(f"  matrimonio de {mt['novio']}: ventana {mt['ventana'][0]}-{mt['ventana'][1]}", end='')
                if 'ventana_edad' in mt:
                    print(f" | por edad {mt['ventana_edad'][0]}-{mt['ventana_edad'][1]}", end='')
                if mt['candidatos']:
                    for c in mt['candidatos']:
                        print(f" | candidato: acta {c['acta']} {c['fecha']} con {c['novia']} (padres {c['padres_novio']} / {c['padres_novia']})", end='')
                else:
                    print(' | buscar', end='')
                print()
    return 0

def cmd_seguir(args):
    rows = read_tsv(args.padron, COLUMNS)
    if rows is None:
        return 2
    try:
        esperado = int(args.nacido_esperado)
    except (TypeError, ValueError):
        print('gwt-padron: seguir needs --nacido-esperado YYYY', file=sys.stderr)
        return 2
    if args.apellido and 'apellidos' not in rows[0]:
        print('gwt-padron: --apellido needs surname data: the Murcia layout or an apellidos column', file=sys.stderr)
        return 2
    found, undated = [], 0
    for row in rows:
        if first_name(given_of(row)) != first_name(args.nombre or ''):
            continue
        surnames = row.get('apellidos') or ''
        if args.apellido and f' {norm(args.apellido)} ' not in f' {norm(surnames)} ':
            continue
        m = member_report(row, args.anio)
        undated += not m['nacimiento']
        if not any(in_window(w, esperado) for w in birth_windows(m)):
            continue
        hogar = (row.get('hogar') or '').strip()
        found.append((household_label(hogar, not row.get('sin_numero', not hogar)), m))
    for hogar, m in found:
        print(f"hogar {hogar}\t{member_text(m)}")
    if undated:   # the count only: nothing here ruled those rows out, and nothing printed them
        print(f'gwt-padron: {undated} row(s) that match have no age or birth year to compare: read them by hand', file=sys.stderr)
    return 0 if found else 1

FOLIO_FIELDS = ('unidad', 'seccion', 'sistema', 'mapa', 'criterio', 'inicial', 'desde', 'hasta')
FOLIO_QUERY = ('unidad', 'seccion', 'nombre', 'apellido', 'nombre_cabeza')
FOLIO_FIELDS_BY_CRITERION = {'nombre': 'nombre', 'apellido': 'apellido', 'cabeza_nombre': 'nombre_cabeza'}


def folio_tsv(path, fields):
    with open(path, encoding='utf-8-sig', newline='') as file:  # skipcq: PTC-W6004 - the file the user named
        reader = csv.reader(file, delimiter='\t', strict=True)
        if tuple(next(reader, ())) != fields:
            raise ValueError('cabecera TSV no válida')
        rows = []
        for line in reader:
            if len(line) != len(fields):
                raise ValueError('fila TSV no válida')
            row = dict(zip(fields, (value.strip() for value in line)))
            if not row['unidad'] or not row['seccion']:
                raise ValueError('falta unidad o sección')
            rows.append(row)
    return rows


def folio_letters(text):
    # Accents on vowels can be folded, but Ñ is an independent index letter.
    return ''.join('ñ' if char.lower() == 'ñ' else norm(char)
                   for char in unicodedata.normalize('NFC', text))


def folio_index(rows):
    sections = {}
    for row in rows:
        key = row['unidad'], row['seccion']
        system, mapping = row['sistema'], row['mapa']
        criterion = row['criterio'] or 'desconocido'
        if not mapping or system not in ('folio', 'vista') or criterion not in (*FOLIO_FIELDS_BY_CRITERION, 'desconocido'):
            raise ValueError('sistema o criterio no válido')
        initial = folio_letters(row['inicial'])
        if len(initial) != 1 or not initial.isalpha():
            raise ValueError('inicial no válida')
        limits = row['desde'], row['hasta']
        if any(not value.isascii() or not value.isdecimal() for value in limits):
            raise ValueError('límites no válidos')
        start, end = map(int, limits)
        if not 1 <= start <= end:
            raise ValueError('tramo no válido')
        saved_system, saved_mapping, saved_criterion, ranges = sections.setdefault(key, (system, mapping, criterion, {}))
        if (saved_system, saved_mapping, saved_criterion) != (system, mapping, criterion) or initial in ranges:
            raise ValueError('índice duplicado o contradictorio')
        ranges[initial] = (start, end)
    return sections


def folio_plan(sections, queries):
    results, comparisons, spans = [], [], []
    for number, query in enumerate(queries, 1):
        system, mapping, criterion, ranges = sections.get(
            (query['unidad'], query['seccion']), (None, None, 'desconocido', {}))
        row = {'consulta': number, 'criterio': criterion}
        if system is None:
            row['estado'] = 'sin_seccion'
        elif criterion == 'desconocido':
            row['estado'] = 'sin_criterio'
        else:
            literal = query[FOLIO_FIELDS_BY_CRITERION[criterion]]
            initial = '' if is_placeholder(literal) else folio_letters(literal)[:1]
            if not initial or not initial.isalpha():
                row['estado'] = 'falta_dato'
            elif initial not in ranges:
                row['estado'] = 'sin_tramo'
            else:
                start, end = ranges[initial]
                row.update(estado='tramo', sistema=system, tramo=[start, end])
                spans.append((number, query['unidad'], system, mapping, start, end))
        results.append(row)
    for (i, unit, system, mapping, lo, hi), (j, other, other_system, other_mapping, start, end) in itertools.combinations(spans, 2):
        if unit != other or system != other_system or mapping != other_mapping:
            continue
        left, right = max(lo, start), min(hi, end)
        if left <= right:
            kind = 'mismo_tramo' if (lo, hi) == (start, end) else 'solapamiento'
            comparisons.append({'consultas': [i, j], 'tramo': [left, right], 'tipo': kind})
    return {'consultas': results, 'coincidencias': comparisons}


def localizar(argv):
    parser = argparse.ArgumentParser(prog='gwt-padron localizar', description='Plan which folios or images to open, offline, without opening any.')
    parser.add_argument('indice', help='the index TSV: unidad, seccion, sistema, mapa, criterio, inicial, desde, hasta')
    parser.add_argument('consultas', help='the queries TSV: unidad, seccion, nombre, apellido, nombre_cabeza')
    args = parser.parse_args(argv)
    try:
        index = folio_index(folio_tsv(args.indice, FOLIO_FIELDS))
        plan = folio_plan(index, folio_tsv(args.consultas, FOLIO_QUERY))
    except (OSError, UnicodeError, csv.Error, ValueError):
        print('gwt-padron localizar: the index or the queries file is not readable or not valid', file=sys.stderr)
        return 2
    print(json.dumps(plan, ensure_ascii=False))
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == 'localizar':
        return localizar(argv[1:])
    p = argparse.ArgumentParser(prog='gwt-padron', description=__doc__.splitlines()[0])
    p.add_argument('cmd_or_padron', help='the census TSV; seguir to follow one person into it; localizar INDICE.tsv CONSULTAS.tsv to plan '
                   'which folios or images to open')
    p.add_argument('padron2', nargs='?', help=argparse.SUPPRESS)
    p.add_argument('--nombre', help='seguir: the first given name to follow')
    p.add_argument('--apellido', help='seguir: a surname to narrow it')
    p.add_argument('--nacido-esperado', help='seguir: the expected birth year')
    p.add_argument('--anio', type=int, required=True, help='the census year')
    p.add_argument('--cards', help='a gwt-acts cards TSV to cross for baptisms')
    p.add_argument('--hojas', help='a gwt-sheet TSV to cross for marriages')
    p.add_argument('--json', action='store_true')
    args = p.parse_args(argv)
    args.padron = args.padron2 if args.cmd_or_padron == 'seguir' else args.cmd_or_padron
    if args.cmd_or_padron == 'seguir':
        if not args.padron or not first_name(args.nombre):
            print('gwt-padron: seguir needs PADRON.tsv and --nombre', file=sys.stderr)
            return 2
        return cmd_seguir(args)
    rows = read_tsv(args.padron, COLUMNS)
    if rows is None:
        return 2
    cards = hojas = None
    if args.cards:
        cards = read_tsv(args.cards, ('card', 'type', 'given', 'date_iso'))
        if cards is None:
            return 2
    if args.hojas:
        hojas = read_tsv(args.hojas, ('acta', 'fecha', 'novio'))
        if hojas is None:
            return 2
    entries = report(rows, args.anio, cards or [], hojas or [])
    if args.json:
        print(json.dumps({'anio': args.anio, 'hogares': entries}, ensure_ascii=False, indent=2))
        return 0
    return print_report(entries)

if __name__ == '__main__':
    sys.exit(main())
