#!/usr/bin/env python3
"""gwt-padron: turn a census page into concrete search leads with year windows, offline, standard library only.

A census page (padron) gives each household member a name, a role and an age. Read by hand it answers "who
lived here"; read with the year it answers "when was each one born, and which baptism and marriage acts should
exist". gwt-padron does that arithmetic and crosses the leads with the acts already transcribed, so a lane
spends its reading time on the acts still missing instead of re-finding the ones already in the ledger.

  gwt-padron PADRON.tsv --anio 1750 [--cards CARDS.tsv] [--hojas HOJAS.tsv] [--json]
  gwt-padron seguir PADRON.tsv --anio 1910 --nombre Antonio [--apellido Gadro] --nacido-esperado 1894

PADRON.tsv has a header. Two layouts: the simple one (columns hogar, nombre, rol, edad; an empty edad lists
the member with no window) and the Murcia census one (distrito, seccion_pedania, paraje, num_familia,
num_almas, rol, nombre, apellido1, apellido2, fecha_dia, fecha_mes, fecha_anio, edad, ...): the household is
paraje + num_familia (the number restarts per hamlet), the name is nombre + both surnames, and the birth year
keeps the written date and uses the age as a separate estimate. Lines starting with # are skipped.

Optional place columns, in either layout: residencia (street and number or the house as the census states it),
parcela (the plot or estate) and jurisdiccion (the parish, district or municipality that counted the household).
A household shows a value when its non-empty cells agree; different values are all listed as undetermined
(conflictos in --json) and none is chosen. A household with none prints exactly as before.
They are copied as read: the tool never guesses a place and never writes one into any tree.

seguir follows one person into another census: it prints every member whose first given name matches
--nombre (and first surname --apellido, when given) and whose birth year is --nacido-esperado, one each side,
edges included: the way to confirm or discard that the Antonio aged 16 of household 14 in the 1910 census is
the same child counted aged 6 in 1901. Roles: cabeza/marido is the head, esposa/mujer the spouse, hijo/hija a child, anything else is kept
as "otro". A birth year is anio - edad with a window of one year each side, edges included. For a head with a
spouse and children, the marriage window runs from six years before the eldest child's earliest birth year to
one year before it: a guess to aim the search, never a fact.

--cards crosses a gwt-acts cards file (columns card, type, given, surname, date_iso, father, mother): a
member whose first given name matches a bautismo or nacimiento card in the birth window is listed with that
card, its date and its parents, so the filiation can be checked; no match prints "buscar". --hojas crosses a
gwt-sheet file (columns imagen, acta, fecha, novio, padres_novio, novia, padres_novia) for the marriage
window of each couple the same way. Names match without case or accents, on the first given name.

Offline: reads the supplied files and writes nothing. Does not route recent or unnamed entries into a search.
Exit 0 on success, 2 on unusable input.
"""
import argparse, csv, datetime, itertools, json, os, re, sys, unicodedata

COLUMNS = ('hogar', 'nombre', 'rol', 'edad')
HEADS = ('cabeza', 'marido', 'jefe')
SPOUSES = ('esposa', 'mujer')
CHILDREN = ('hijo', 'hija')
BIRTH_TYPES = ('bautismo', 'nacimiento')
BIRTH_FIELDS = ('fecha_dia', 'fecha_mes', 'fecha_anio', 'lugar_nacimiento')
MONTHS = {name: i for i, name in enumerate((
    'enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto',
    'septiembre', 'octubre', 'noviembre', 'diciembre'), 1)}
MONTHS['setiembre'] = 9
PLACE_FIELDS = ('residencia', 'parcela', 'jurisdiccion')  # optional columns; an old file without them reads the same

def norm(text):
    text = unicodedata.normalize('NFKD', text or '')
    return ''.join(c for c in text if not unicodedata.combining(c)).lower().strip()

def first_name(text):
    parts = norm(text).split()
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
    familia = (row.get('num_familia') or '').strip()
    hogar = f"{(row.get('paraje') or '').strip()} {familia}".strip() if familia else ''
    nombre = ' '.join(x for x in ((row.get('nombre') or '').strip(), (row.get('apellido1') or '').strip(),
                                  (row.get('apellido2') or '').strip()) if x)
    out = {'hogar': hogar, 'nombre': nombre, 'rol': row.get('rol'), 'edad': row.get('edad'),
           'contexto': (row.get('paraje') or '').strip()}
    for field in PLACE_FIELDS + BIRTH_FIELDS + ('apellido1', 'apellido2'):
        out[field] = row.get(field) or ''
    return out

def read_tsv(path, needed):
    if not os.path.exists(path):
        print(f'gwt-padron: {path}: no such file', file=sys.stderr)
        return None
    try:
        with open(path, encoding='utf-8-sig', newline='') as fh:  # skipcq: PTC-W6004
            lines = (line for line in fh if not line.startswith('#'))
            reader = csv.DictReader(lines, delimiter='\t', strict=True)
            fields = reader.fieldnames or []
            if len(fields) != len(set(fields)):
                raise ValueError('duplicate TSV column')
            if any('\n' in field or '\r' in field for field in fields):
                raise ValueError('multiline TSV header')
            rows = []
            for row in reader:
                extras = row.get(None, ())
                if any('\n' in cell or '\r' in cell for cell in (*row.values(), *extras) if isinstance(cell, str)):
                    raise ValueError('multiline TSV field')
                if needed == COLUMNS and any(cell.strip() for cell in extras):
                    raise ValueError('surplus TSV cells')
                rows.append(row)
    except (OSError, ValueError, csv.Error):
        print('gwt-padron: invalid TSV', file=sys.stderr)
        return None
    if rows and all(c in rows[0] for c in MURCIA):
        rows = [from_murcia(r) for r in rows]
    if not rows:
        print(f'gwt-padron: {path}: header without rows', file=sys.stderr)
        return None
    missing = [c for c in needed if c not in rows[0]]
    if missing:
        print(f'gwt-padron: {path}: missing column(s): {", ".join(missing)}', file=sys.stderr)
        return None
    return rows

def year_of(date_iso):
    try:
        return int((date_iso or '').strip()[:4])
    except ValueError:
        return None

INFANT_AGE_LIMITS = {'mes': 11, 'meses': 11, 'semana': 52, 'semanas': 52, 'dia': 364, 'dias': 364}

def birth_window(anio, edad):
    infant = re.fullmatch(r'([0-9]{1,3})\s+(mes(?:es)?|semanas?|dias?)', norm(edad).strip())
    if infant:
        number, unit = infant.groups()
        return (anio - 1, anio) if int(number) <= INFANT_AGE_LIMITS[unit] else None
    try:
        age = int(str(edad).strip())
        if age < 0 or age > 130:
            return None
        born = anio - age
    except (TypeError, ValueError):
        return None
    return (born - 1, born + 1)

def households(rows):
    out = []
    for row in rows:
        hogar = (row.get('hogar') or '').strip()
        if not hogar or not out or out[-1][0] != hogar:
            out.append((hogar, []))
        out[-1][1].append(row)
    return out

def household_places(members):
    """A place field with one distinct non-empty value is definite; several go to conflictos, sorted, none chosen."""
    out, conflicts = {}, {}
    for field in PLACE_FIELDS:
        values = sorted({(m.get(field) or '').strip() for m in members} - {''})
        if len(values) == 1:
            out[field] = values[0]
        elif values:
            conflicts[field] = values
    if conflicts:
        out['conflictos'] = conflicts
    return out

def census_birth(row, census_year):
    """Parse written fields without completing missing day/month or lifting a damaged date to exact."""
    day, month, year = ((row.get(k) or '').strip() for k in BIRTH_FIELDS[:3])
    if not (day or month or year):
        year = (row.get('nacido') or '').strip()
        if not year:
            return None, None
    if not re.fullmatch('[0-9]{4}', year) or not 1000 <= int(year) <= census_year:
        return None, 'fecha-escrita-invalida'
    y = int(year)
    precision = 'anio'
    value = year
    if month or day:
        m = int(month) if re.fullmatch('[0-9]{1,2}', month) else MONTHS.get(norm(month))
        if m is None or not 1 <= m <= 12:
            return None, 'fecha-escrita-invalida'
        precision, value = 'mes', f'{y:04d}-{m:02d}'
        if day:
            if not re.fullmatch('[0-9]{1,2}', day):
                return None, 'fecha-escrita-invalida'
            try:
                value = datetime.date(y, m, int(day)).isoformat()
            except ValueError:
                return None, 'fecha-escrita-invalida'
            precision = 'dia'
    return {'valor': value, 'precision': precision, 'anio': y}, None


BIRTHPLACE_MARKERS = {
    'no consta', 'no se lee', 'sin dato', 'sin datos', 'sin lugar', 'sin indicar',
    'desconocido', 'desconocida', 'indeterminado', 'indeterminada', 'ignorado', 'ignorada',
    'ilegible', 'ileg', 's d', 'sd', 'n c', 'nc', 'n a', 'na', 's l', 'sl',
}


def stated_birthplace(row):
    """No inference from a ditto, editorial placeholder or uncertain reading."""
    value = (row.get('lugar_nacimiento') or '').strip()
    words = re.findall(r'[^\W\d_]+', norm(value))
    if not words or '?' in value or '¿' in value:
        return ''
    if ' '.join(words) in BIRTHPLACE_MARKERS or words[0] == 'idem' or words[:2] == ['igual', 'que']:
        return ''
    return value


def birth_search(row, census_year, today=None):
    """Local search brief, not an act finding, claim, confirmed identity or outbound search."""
    stated, warning = census_birth(row, census_year)
    raw_age = str(row.get('edad') or '').strip()
    age_window = birth_window(census_year, raw_age)
    impossible_age = age_window is None and re.fullmatch(r'[+-]?\d(?:_?\d)*', raw_age)
    windows = []
    if stated:
        y = stated['anio']
        windows.append({'base': 'fecha-escrita', 'anios': (y-1, y+1), 'fecha': stated['valor'],
                        'precision': stated['precision']})
    if age_window and (not stated or not in_window(age_window, stated['anio'])):
        windows.append({'base': 'edad-estimada', 'anios': age_window})
    if len(windows) > 1:
        warning = 'fecha-y-edad-discrepan'
    plan = {'aviso_edad': 'edad-fuera-de-rango'} if impossible_age else {}
    if warning:
        plan['aviso'] = warning
    if not windows:
        return None, plan or None
    window = windows[0]['anios']
    if any(not 1000 <= part['anios'][0] <= part['anios'][1] <= census_year + 1 for part in windows):
        plan['aviso'] = 'ventana-fuera-de-rango'
        if stated:
            plan['fecha_escrita'] = dict(valor=stated['valor'], precision=stated['precision'])
        return None, plan
    today = today or datetime.date.today()
    if not (row.get('nombre') or '').strip() or any(part['anios'][1] >= today.year - 100 for part in windows):
        # Do not emit actionable targets for unnamed or possibly living people.
        plan['estado'] = 'requiere-cotejo-previo'
        if stated:
            plan['fecha_escrita'] = {k: stated[k] for k in ('valor','precision')}
        return window, plan
    place = stated_birthplace(row)
    plan.update(estado='buscar-y-cotejar' if place else 'confirmar-lugar-de-busqueda',
                ventanas=windows, tipos=['nacimiento', 'bautismo'])
    if place:
        plan['lugar_nacimiento'] = place
    return window, plan


def member_report(row, anio):
    window, plan = birth_search(row, anio)
    result = {'nombre': (row.get('nombre') or '').strip(), 'rol': role_of(row.get('rol')),
              'edad': (row.get('edad') or '').strip(), 'nacimiento': window}
    if plan:
        result['busqueda_actas'] = plan
    return result


PERSON_NAME_MARKERS = BIRTHPLACE_MARKERS | {
    'anonimo', 'anonima', 'sin nombre', 'nn', 'n n', 'nomen nescio', 'id', 'idem',
    'sin identificar', 'no identificado', 'no identificada', 'no legible', 'ininteligible',
    'sin determinar', 'sin registrar', 'no consignado', 'no consignada', 'en blanco',
    'desconocemos', 'no se puede leer', 'sin transcribir',
}


def named_person(text):
    words = re.findall(r'[^\W\d_]+', norm(text))
    return (bool(words) and '?' not in text and '¿' not in text
            and ' '.join(words) not in PERSON_NAME_MARKERS
            and words[0] != 'idem' and words[:2] != ['igual', 'que'])


def marriage_window(children):
    years = [w[0] for w in (c['nacimiento'] for c in children) if w]
    if not years:
        return None
    eldest = min(years)
    return (eldest - 6, eldest - 1)

def in_window(window, year):
    return bool(window) and year is not None and window[0] <= year <= window[1]

SURNAME_PARTICLES = {'de', 'del', 'la', 'las', 'los', 'el', 'y', 'e', 'da', 'das', 'do', 'dos', 'di', 'du', 'van', 'von'}
SURNAME_MARKERS = BIRTHPLACE_MARKERS | {
    'no legible', 'sin apellido', 'sin identificar', 'no identificado', 'no identificada',
    'sin determinar', 'id', 'idem', 'n n', 'nn', 'no consignado', 'en blanco',
}


def surname_marker(value, words):
    if '?' in value or '¿' in value or ' '.join(words) in SURNAME_MARKERS:
        return True
    if words and (words[0] in ('id', 'idem') or words[:2] in (['igual', 'que'], ['lo', 'mismo'])):
        return True
    return False


def surname_evidence(value):
    value = value or ''
    words = re.findall(r'[^\W\d_]+', norm(value))
    if surname_marker(value, words):
        return set()
    return set(words) - SURNAME_PARTICLES


def other_surname(row, card):
    # A flag, never a filter; common particles alone do not support agreement.
    murcia = 'apellido1' in row and 'apellido2' in row
    if murcia:
        mine = surname_evidence(row.get('apellido1')) | surname_evidence(row.get('apellido2'))
    else:
        name_parts = (row.get('nombre') or '').split(maxsplit=1)
        mine = surname_evidence(name_parts[1]) if len(name_parts) > 1 else set()
    theirs = surname_evidence(card.get('surname'))
    return bool(mine and theirs) and not mine & theirs


def card_candidates(cards, name, window, *, extra_windows=()):
    first = first_name(name)
    out = []
    for card in cards:
        if norm(card.get('type')) not in BIRTH_TYPES:
            continue
        year = year_of(card.get('date_iso'))
        if not any(in_window(w, year) for w in (window, *extra_windows)):
            continue
        if first_name(card.get('given')) == first:
            out.append(card)
    return out

def sheet_candidates(hojas, name, window):
    first = first_name(name)
    out = []
    for hoja in hojas:
        if not in_window(window, year_of(hoja.get('fecha'))):
            continue
        if first_name(hoja.get('novio')) == first:
            out.append(hoja)
    return out

def report(rows, anio, cards, hojas):
    out = []
    for hogar, members in households(rows):
        rep = [member_report(r, anio) for r in members]
        heads = [m for m in rep if m['rol'] == 'cabeza']
        spouses = [m for m in rep if m['rol'] == 'esposa']
        head = heads[0] if len(heads) == 1 and named_person(heads[0]['nombre']) else None
        spouse = spouses[0] if len(spouses) == 1 and named_person(spouses[0]['nombre']) else None
        children = [m for m in rep if m['rol'] == 'hijo']
        entry = {'hogar': hogar, **household_places(members), 'miembros': []}
        if not hogar:
            paraje = next(((r.get('contexto') or '').strip() for r in members if (r.get('contexto') or '').strip()), '')
            if paraje:
                entry['paraje'] = paraje
        for row, m in zip(members, rep):
            plan = m.get('busqueda_actas', {})
            windows = [w['anios'] for w in plan.get('ventanas', [])]
            found = card_candidates(cards, m['nombre'], windows[0], extra_windows=windows[1:]) if windows else []
            if plan.get('ventanas'):
                plan['cruce_local'] = ('pistas-por-cotejar' if found else 'sin-pistas-en-el-fichero') if cards else 'sin-fichero-de-actas'
            entry['miembros'].append({**m, 'candidatos': [
                {'card': c.get('card', ''), 'fecha': c.get('date_iso', ''),
                 'padres': f"{c.get('father', '')} y {c.get('mother', '')}".strip(' y'),
                 **({'apellido_difiere': True} if other_surname(row, c) else {})}
                for c in found]})
        if head and spouse:
            window = marriage_window(children)
            found = sheet_candidates(hojas, head['nombre'], window) if hojas else []
            entry['matrimonio'] = {'novio': head['nombre'], 'ventana': window, 'candidatos': [
                {'acta': h.get('acta', ''), 'fecha': h.get('fecha', ''), 'novia': h.get('novia', ''),
                 'padres_novio': h.get('padres_novio', ''), 'padres_novia': h.get('padres_novia', '')}
                for h in found]}
        out.append(entry)
    return out

def print_report(entries):
    for e in entries:
        places = ''
        for f in PLACE_FIELDS:
            if f in e:
                places += f" | {f}: {e[f]}"
            elif f in e.get('conflictos', {}):
                places += f" | {f}: sin determinar (observado: {' / '.join(e['conflictos'][f])})"
        if e.get('paraje'):
            places += f" | paraje: {e['paraje']}"
        print(f"hogar {e['hogar']}{places}")
        for m in e['miembros']:
            plan = m.get('busqueda_actas', {})
            hints = plan.get('ventanas', [])
            if hints and 'fecha' in hints[0]:
                lo, hi = hints[0]['anios']
                age = f", edad declarada {m['edad']}" if m['edad'] else ''
                line = (f"  {m['nombre']} ({m['rol']}{age}) -> fecha escrita: {hints[0]['fecha']}"
                        f" | ventana de búsqueda: {lo}-{hi}")
            elif 'fecha_escrita' in plan:
                line = f"  {m['nombre']} ({m['rol']}) -> fecha escrita: {plan['fecha_escrita']['valor']}"
            elif m['nacimiento']:
                line = f"  {m['nombre']} ({m['rol']}, {m['edad']}) -> nac. {m['nacimiento'][0]}-{m['nacimiento'][1]}"
            else:
                line = f"  {m['nombre']} ({m['rol']}) -> sin edad, sin ventana"
            if plan.get('aviso'):
                line += ' | ' + plan['aviso']
            if plan.get('aviso_edad'):
                line += ' | ' + plan['aviso_edad']
            if m['candidatos']:
                for c in m['candidatos']:
                    warning = ' | apellido distinto' if c.get('apellido_difiere') else ''
                    print(f"{line} | candidato: card {c['card']} {c['fecha']} padres {c['padres']}{warning}")
                    line = ' ' * 2
            else:
                print(line + (' | buscar' if plan.get('estado') == 'buscar-y-cotejar' else ''))
            if hints:
                if len(hints) > 1:
                    lo, hi = hints[1]['anios']
                    print(f'    alternativa por edad: {lo}-{hi}')
                place = plan.get('lugar_nacimiento')
                if place:
                    print(f'    siguiente: buscar y cotejar nacimiento y bautismo en {place}')
                else:
                    print('    siguiente: confirmar lugar de nacimiento antes de buscar nacimiento o bautismo')
            elif plan.get('estado') == 'requiere-cotejo-previo':
                print('    siguiente: cotejo previo; no se emite una búsqueda')
        if 'matrimonio' in e:
            mt = e['matrimonio']
            if mt['ventana']:
                print(f"  matrimonio de {mt['novio']}: ventana {mt['ventana'][0]}-{mt['ventana'][1]}", end='')
                if mt['candidatos']:
                    for c in mt['candidatos']:
                        print(f" | candidato: acta {c['acta']} {c['fecha']} con {c['novia']} (padres {c['padres_novio']} / {c['padres_novia']})", end='')
                else:
                    print(' | buscar', end='')
                print()
    return 0

def surname_words(text):
    return re.findall(r'[^\W\d_]+', norm(text))


def has_surname(row, surname):
    wanted = surname_words(surname)
    if not wanted:
        return False
    if 'apellido1' in row and 'apellido2' in row:
        fields = [surname_words(row.get('apellido1')), surname_words(row.get('apellido2'))]
    else:
        name_parts = (row.get('nombre') or '').split(maxsplit=1)
        fields = [surname_words(name_parts[1]) if len(name_parts) > 1 else []]
    return any(words[j:j + len(wanted)] == wanted for words in fields for j in range(len(words)))


def cmd_seguir(args):
    rows = read_tsv(args.padron, COLUMNS)
    if rows is None:
        return 2
    try:
        esperado = int(args.nacido_esperado)
    except (TypeError, ValueError):
        print('gwt-padron: seguir needs --nacido-esperado YYYY', file=sys.stderr)
        return 2
    found, undated = [], 0
    for row in rows:
        if first_name(row.get('nombre')) != first_name(args.nombre or ''):
            continue
        if args.apellido and not has_surname(row, args.apellido):
            continue
        m = member_report(row, args.anio)
        plan = m.get('busqueda_actas', {})
        windows = plan.get('ventanas', [])
        literal = windows[0].get('fecha') if windows else plan.get('fecha_escrita', {}).get('valor')
        if not windows and m['nacimiento']:
            windows = [{'anios': m['nacimiento'], 'base': 'fecha-escrita' if literal else 'edad-estimada'}]
        if not windows:
            undated += 1
            continue
        match = next((w for w in windows if in_window(w['anios'], esperado)), None)
        if match is None:
            continue
        found.append((row.get('hogar', ''), m, match, literal))
    for hogar, m, match, literal in found:
        lo, hi = match['anios']
        base = 'fecha escrita' if match['base'] == 'fecha-escrita' else 'edad estimada'
        line = (f"hogar {hogar}\t{m['nombre']} ({m['rol']}, {m['edad']})"
                f" -> ventana compatible: {lo}-{hi} (base: {base})")
        if literal:
            line += f" | fecha escrita: {literal}"
        print(line)
    if undated:
        print(f'gwt-padron: {undated} con ese nombre sin fecha ni edad utilizable: no quedan descartados', file=sys.stderr)
        if not found:
            return 3
    return 0 if found else 1

FOLIO_FIELDS = ('unidad', 'seccion', 'sistema', 'mapa', 'criterio', 'inicial', 'desde', 'hasta')
FOLIO_QUERY = ('unidad', 'seccion', 'nombre', 'apellido', 'nombre_cabeza')
FOLIO_FIELDS_BY_CRITERION = {'nombre': 'nombre', 'apellido': 'apellido', 'cabeza_nombre': 'nombre_cabeza'}


def folio_tsv(path, fields):
    with open(path, encoding='utf-8-sig', newline='') as file:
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
            initial = folio_letters(literal)[:1] if named_person(literal) else ''
            if criterion == 'apellido' and surname_marker(literal, re.findall(r'[^\W\d_]+', norm(literal))):
                initial = ''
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
    parser = argparse.ArgumentParser(prog='gwt-padron localizar', description='Plan local de folios o vistas, sin abrir imágenes.')
    parser.add_argument('indice')
    parser.add_argument('consultas')
    args = parser.parse_args(argv)
    try:
        index = folio_index(folio_tsv(args.indice, FOLIO_FIELDS))
        plan = folio_plan(index, folio_tsv(args.consultas, FOLIO_QUERY))
    except (OSError, UnicodeError, csv.Error, ValueError):
        print('gwt-padron localizar: índice o consultas no válidos', file=sys.stderr)
        return 2
    print(json.dumps(plan, ensure_ascii=False))
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == 'localizar':
        return localizar(argv[1:])
    p = argparse.ArgumentParser(prog='gwt-padron', description=__doc__.splitlines()[0])
    p.add_argument('cmd_or_padron', help='the census TSV, or seguir to follow one person into it')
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
        if not args.padron or not args.nombre:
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
