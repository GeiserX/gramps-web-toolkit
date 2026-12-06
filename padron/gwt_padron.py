#!/usr/bin/env python3
"""gwt-padron: turn a census page into concrete search leads with year windows, offline, standard library only.

A census page (padron) gives each household member a name, a role and an age. Read by hand it answers "who
lived here"; read with the year it answers "when was each one born, and which baptism and marriage acts should
exist". gwt-padron does that arithmetic and crosses the leads with the acts already transcribed, so a lane
spends its reading time on the acts still missing instead of re-finding the ones already in the ledger.

  gwt-padron PADRON.tsv --anio 1750 [--cards CARDS.tsv] [--hojas HOJAS.tsv] [--json]

PADRON.tsv has a header and the columns hogar, nombre, rol, edad (an empty edad lists the member with no
window). Roles: cabeza/marido is the head, esposa/mujer the spouse, hijo/hija a child, anything else is kept
as "otro". A birth year is anio - edad with a window of one year each side, edges included. For a head with a
spouse and children, the marriage window runs from six years before the eldest child's earliest birth year to
one year before it: a guess to aim the search, never a fact.

--cards crosses a gwt-acts cards file (columns card, type, given, surname, date_iso, father, mother): a
member whose first given name matches a bautismo or nacimiento card in the birth window is listed with that
card, its date and its parents, so the filiation can be checked; no match prints "buscar". --hojas crosses a
gwt-sheet file (columns imagen, acta, fecha, novio, padres_novio, novia, padres_novia) for the marriage
window of each couple the same way. Names match without case or accents, on the first given name.

Offline: it reads the three files and nothing else. Exit 0 on success, 2 on input it cannot use. No living
people: a padron this old holds none, and the tool writes nothing anywhere.
"""
import argparse, csv, datetime, json, os, sys, unicodedata

COLUMNS = ('hogar', 'nombre', 'rol', 'edad')
HEADS = ('cabeza', 'marido', 'jefe')
SPOUSES = ('esposa', 'mujer')
CHILDREN = ('hijo', 'hija')
BIRTH_TYPES = ('bautismo', 'nacimiento')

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

def read_tsv(path, needed):
    if not os.path.exists(path):
        print(f'gwt-padron: {path}: no such file', file=sys.stderr)
        return None
    with open(path, encoding='utf-8', newline='') as fh:  # skipcq: PTC-W6004
        rows = list(csv.DictReader(fh, delimiter='\t'))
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

def birth_window(anio, edad):
    try:
        born = anio - int(str(edad).strip())
    except (TypeError, ValueError):
        return None
    return (born - 1, born + 1)

def households(rows):
    out = []
    for row in rows:
        hogar = (row.get('hogar') or '').strip()
        if not out or out[-1][0] != hogar:
            out.append((hogar, []))
        out[-1][1].append(row)
    return out

def member_report(row, anio):
    window = birth_window(anio, row.get('edad'))
    return {'nombre': (row.get('nombre') or '').strip(), 'rol': role_of(row.get('rol')),
            'edad': (row.get('edad') or '').strip(), 'nacimiento': window}

def marriage_window(children):
    years = [w[0] for w in (c['nacimiento'] for c in children) if w]
    if not years:
        return None
    eldest = min(years)
    return (eldest - 6, eldest - 1)

def in_window(window, year):
    return bool(window) and year is not None and window[0] <= year <= window[1]

def card_candidates(cards, name, window):
    first = first_name(name)
    out = []
    for card in cards:
        if norm(card.get('type')) not in BIRTH_TYPES:
            continue
        if not in_window(window, year_of(card.get('date_iso'))):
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
        head = next((m for m in rep if m['rol'] == 'cabeza'), rep[0] if rep else None)
        spouse = next((m for m in rep if m['rol'] == 'esposa'), None)
        children = [m for m in rep if m['rol'] == 'hijo']
        entry = {'hogar': hogar, 'miembros': []}
        for m in rep:
            found = card_candidates(cards, m['nombre'], m['nacimiento']) if cards else []
            entry['miembros'].append({**m, 'candidatos': [
                {'card': c.get('card', ''), 'fecha': c.get('date_iso', ''),
                 'padres': f"{c.get('father', '')} y {c.get('mother', '')}".strip(' y')}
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
        print(f"hogar {e['hogar']}")
        for m in e['miembros']:
            if m['nacimiento']:
                line = f"  {m['nombre']} ({m['rol']}, {m['edad']}) -> nac. {m['nacimiento'][0]}-{m['nacimiento'][1]}"
            else:
                line = f"  {m['nombre']} ({m['rol']}) -> sin edad, sin ventana"
            if m['candidatos']:
                for c in m['candidatos']:
                    print(f"{line} | candidato: card {c['card']} {c['fecha']} padres {c['padres']}")
                    line = ' ' * 2
            else:
                print(line + (' | buscar' if m['nacimiento'] else ''))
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

def main(argv=None):
    p = argparse.ArgumentParser(prog='gwt-padron', description=__doc__.splitlines()[0])
    p.add_argument('padron', help='the census TSV (hogar, nombre, rol, edad)')
    p.add_argument('--anio', type=int, required=True, help='the census year')
    p.add_argument('--cards', help='a gwt-acts cards TSV to cross for baptisms')
    p.add_argument('--hojas', help='a gwt-sheet TSV to cross for marriages')
    p.add_argument('--json', action='store_true')
    args = p.parse_args(argv)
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
