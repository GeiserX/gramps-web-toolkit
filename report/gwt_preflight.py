"""Offline audit of a list of acts before anyone pays for them: for each row, whether the record is worth ordering,
already held, or would only confirm what the tree already has. Reads a private TSV list and a `gwt-check dump`;
never touches the tree and never goes online.

Each row gets one verdict, `pagar`, `duda` or `no pagar`, with the motives that produced it. A row is `no pagar`
when the person is not in the tree, is not a direct ancestor, or the act is already cited there. A row is `duda`
when the act names people the tree does not link that way, when the dates or the parish do not fit, when a free
route is recorded, or when a field needed for a check is missing. An act that only confirms what the tree already
has is still `pagar`: it is worth ordering to confirm, and the row says that it opens no new direct line. Nothing
is written anywhere. Not to be confused with `public-preflight`, which checks a CSV before an upload.
"""
import collections
import csv
import json
import re
import sys

import gwt_report as R
import gwt_estimated_years as E
import gwt_missing_acts as M
import gwt_pedigree_reports as P

PAY, DOUBT, NO = 'pagar', 'duda', 'no pagar'
KINDS = {'bautismo': M.BIRTH, 'bautizo': M.BIRTH, 'nacimiento': M.BIRTH, 'birth': M.BIRTH, 'baptism': M.BIRTH,
         'matrimonio': ('Marriage',), 'boda': ('Marriage',), 'marriage': ('Marriage',),
         'defuncion': M.DEATH, 'muerte': M.DEATH, 'entierro': M.DEATH, 'sepelio': M.DEATH, 'death': M.DEATH,
         'burial': M.DEATH}
FIELDS = {'id_gramps': ('id_gramps', 'id', 'gramps', 'gramps_id'), 'nombre': ('nombre', 'persona', 'name'),
          'sosa': ('sosa',), 'acta': ('acta', 'tipo', 'type'), 'parroquia': ('parroquia', 'lugar', 'parish', 'place'),
          'anios': ('anios', 'ano', 'año', 'anio', 'year', 'years'),
          'nombrados': ('nombrados', 'nombres', 'named'), 'via_gratuita': ('via_gratuita', 'via', 'free_route'),
          'precio': ('precio', 'precio_max', 'price')}
FIELDS = {field: tuple(R.fold(name) for name in names) for field, names in FIELDS.items()}
SPOUSE_ROLES = ('conyuge', 'esposa', 'esposo', 'mujer', 'marido', 'wife', 'husband', 'spouse')
FATHER_ROLES = ('padre', 'father')
MOTHER_ROLES = ('madre', 'mother')


def columns(header):
    """The TSV header folded to the field names this report reads, in either language."""
    found = {}
    for cell in header:
        key = R.fold(cell).strip()
        for field, names in FIELDS.items():
            if key in names and field not in found:
                found[field] = header.index(cell)
    return found


def rows(path):
    with open(path, encoding='utf-8-sig', newline='') as handle:
        reader = csv.reader(handle, delimiter='\t')
        header = next(reader, None)
        if not header:
            raise ValueError('empty list')
        index = columns(header)
        if 'nombre' not in index and 'id_gramps' not in index:
            raise ValueError('the list needs a nombre or an id_gramps column')
        out = []
        for line in reader:
            if not any(cell.strip() for cell in line):
                continue
            out.append({field: (line[i].strip() if i < len(line) else '') for field, i in index.items()})
        return out


def index_names(T):
    out = collections.defaultdict(list)
    for handle, person in T['people'].items():
        name = R.fold(R.label(person)).strip()
        if name:
            out[name].append(handle)
    return out


def find(T, ref):
    """The handle of a person given a handle or a Gramps id, without needing the dump's id index."""
    if ref in T['people']:
        return ref
    for handle, person in T['people'].items():
        if person.get('gramps_id') == ref:
            return handle
    return None


def match(T, names, row):
    """(handle, motive): the person the row is about, or why it cannot be settled."""
    ref = row.get('id_gramps') or ''
    if ref:
        handle = find(T, ref)
        if handle is None:
            return None, (NO, f'el id {ref} no está en el árbol')
        return handle, None
    name = R.fold(row.get('nombre') or '').strip()
    hits = names.get(name) or []
    if not hits:
        return None, (NO, f'ninguna persona del árbol se llama «{row.get("nombre")}»')
    if len(hits) > 1:
        return None, (DOUBT, f'«{row.get("nombre")}» son {len(hits)} personas del árbol: falta el id')
    return hits[0], None


def held(T, person, types):
    """True when the tree already carries this act for the person: on the person, or on a family for a marriage."""
    if M.cited(T, person, types):
        return True
    if types != ('Marriage',):
        return False
    for fh in person.get('family_list') or []:
        family = T['families'].get(fh) if isinstance(fh, str) else None
        if not isinstance(family, dict):
            continue
        if any(M.cited_ref(T, ref, ('Marriage',), False) for ref in family.get('event_ref_list') or []):
            return True
    return False


def spouses(T, person):
    out = []
    for fh in person.get('family_list') or []:
        family = T['families'].get(fh) if isinstance(fh, str) else None
        if not isinstance(family, dict):
            continue
        for key in ('father_handle', 'mother_handle'):
            handle = family.get(key)
            if isinstance(handle, str) and handle != person.get('handle') and handle in T['people'] \
                    and handle not in out:
                out.append(handle)
    return out


def parents(T, person):
    out = []
    for fh in person.get('parent_family_list') or []:
        family = T['families'].get(fh) if isinstance(fh, str) else None
        if not isinstance(family, dict):
            continue
        for key in ('father_handle', 'mother_handle'):
            handle = family.get(key)
            if isinstance(handle, str) and handle in T['people'] and handle not in out:
                out.append(handle)
    return out


def events(T, person):
    """(kind, year, place) for each event of the person that carries any of the three."""
    out = []
    for ref in person.get('event_ref_list') or []:
        event = T['events'].get(ref.get('ref')) if isinstance(ref, dict) else None
        if not isinstance(event, dict):
            continue
        place = (T['places'].get(event.get('place')) or {}).get('name') if isinstance(event.get('place'), str) else ''
        out.append((R.text_of(event.get('type')), R.year_of(event), R.text_of(place)))
    return out


def known_year(T, person, kinds):
    for kind, year, _ in events(T, person):
        if kind in kinds and year:
            return year
    return None


def known_places(T, person, kinds):
    return {R.fold(place).strip() for kind, _, place in events(T, person) if kind in kinds and place}


BEFORE = ('antes', 'before', 'anterior', 'previo', 'hasta')
AFTER = ('despues', 'after', 'desde', 'posterior')
ABOUT = ('hacia', 'circa', 'aprox', 'estimated', 'estimado', 'sobre')


def has_word(folded, words):
    return any(re.search(r'\b' + word + r'\b', folded) for word in words)


def act_span(text):
    """(low, high) of the years an act row gives: one year, a range, or a bound open on one side.
    A year marked as approximate widens by one on each side. None when the row gives no year."""
    folded = R.fold(text or '')
    years = [int(y) for y in re.findall(r'\b(1[5-9]\d\d|20\d\d)\b', folded)]
    if not years:
        return None
    low, high = min(years), max(years)
    if has_word(folded, BEFORE):
        low = None
    elif has_word(folded, AFTER):
        high = None
    elif has_word(folded, ABOUT) or re.search(r'\bc\.?\s*\d', folded):
        low, high = low - 1, high + 1
    return (low, high)


def within(span, year):
    low, high = span
    return (low is None or year >= low) and (high is None or year <= high)


def overlaps(span, first, last):
    """True when the span of the act shares a year with the window this act has to fall in."""
    low, high = span
    return (low is None or low <= last) and (high is None or high >= first)


def named(row):
    """(role, name) for each person the act names; a bare name has no role."""
    out = []
    for item in re.split(r'[|;]', row.get('nombrados') or ''):
        item = item.strip()
        if not item:
            continue
        role, _, name = item.partition(':')
        if name.strip():
            out.append((R.fold(role).strip(), name.strip()))
        else:
            out.append(('', item))
    return out


def parent_names(T, person):
    """(father, mother) as the tree links them, each a label or None."""
    father = mother = None
    for fh in person.get('parent_family_list') or []:
        family = T['families'].get(fh) if isinstance(fh, str) else None
        if not isinstance(family, dict):
            continue
        f, m = family.get('father_handle'), family.get('mother_handle')
        if isinstance(f, str) and f in T['people'] and father is None:
            father = R.label(T['people'][f])
        if isinstance(m, str) and m in T['people'] and mother is None:
            mother = R.label(T['people'][m])
    return father, mother


def named_motives(T, names, person, row):
    """Mismatches between the people the act names and the way the tree links them."""
    motives = []
    couple = [R.label(T['people'][h]) for h in spouses(T, person)]
    father, mother = parent_names(T, person)
    for role, name in named(row):
        folded = R.fold(name).strip()
        if role in SPOUSE_ROLES:
            if not couple:
                motives.append(f'el acta le da por cónyuge a «{name}» y el árbol no le tiene cónyuge')
            elif not any(folded in R.fold(other) for other in couple):
                motives.append(f'el acta le da por cónyuge a «{name}» y el árbol le tiene '
                               f'{", ".join("«" + other + "»" for other in couple)}')
        elif role in FATHER_ROLES or role in MOTHER_ROLES:
            tree = father if role in FATHER_ROLES else mother
            if tree is None:
                motives.append(f'el acta le da {role} «{name}» y el árbol no le tiene {role}')
            elif folded not in R.fold(tree):
                motives.append(f'el acta le da {role} «{name}» y el árbol le tiene «{tree}»')
        elif folded not in names:
            motives.append(f'el acta nombra a «{name}» y esa persona no está en el árbol')
    return motives


def directs_gained(T, person, types):
    """Direct ancestors the act would add: the missing parents of the person, or of the spouse a marriage opens."""
    if types == M.DEATH:
        return 0
    if types == ('Marriage',):
        couple = spouses(T, person)
        if not couple:
            return 1
        return max(2 - len(parents(T, T['people'][other])) for other in couple)
    return 2 - len(parents(T, person))


def date_motives(T, person, types, row):
    """A year that does not fit the dates the tree already has. A range or a bound is compared as one."""
    span = act_span(row.get('anios'))
    if span is None:
        return ['la fila no dice el año del acta: no se pueden comprobar las fechas']
    shown = (row.get('anios') or '').strip()
    born = known_year(T, person, M.BIRTH)
    if not born:
        return []
    if types is M.BIRTH:
        if not within(span, born):
            return [f'el acta dice {shown} y el árbol le tiene el nacimiento en {born}']
    elif types == ('Marriage',):
        if not overlaps(span, born + 12, born + 60):
            return [f'el acta de matrimonio dice {shown} y el árbol le tiene el nacimiento en {born}']
    elif span[1] is not None and span[1] < born:
        return [f'el acta dice {shown} y el árbol le tiene el nacimiento en {born}']
    return []


def place_motives(T, person, types, row):
    parish = (row.get('parroquia') or '').strip()
    if not parish:
        return ['la fila no dice la parroquia: no se puede comprobar el lugar']
    if types is not M.BIRTH:
        return []
    places = known_places(T, person, M.BIRTH)
    folded = R.fold(parish).strip()
    if places and not any(folded in place or place in folded for place in places):
        return [f'el acta es de {parish} y sus actas de nacimiento son de {", ".join(sorted(places))}']
    return []


def verdict(T, names, slots, row):
    """One row of the list: the verdict, its motives, and what the row is about."""
    out = dict(nombre=row.get('nombre') or '', acta=row.get('acta') or '', anios=row.get('anios') or '',
               parroquia=row.get('parroquia') or '', motivos=[], notas=[], veredicto=PAY,
               id_gramps=row.get('id_gramps') or '', directos_nuevos=0)
    handle, problem = match(T, names, row)
    if problem:
        out.update(veredicto=problem[0], motivos=[problem[1]])
        return out
    person = T['people'][handle]
    out['id_gramps'] = person.get('gramps_id') or handle
    out['nombre'] = R.label(person)
    kinds = KINDS.get(R.fold(row.get('acta') or '').strip())
    if kinds is None:
        out.update(veredicto=DOUBT, motivos=[f'tipo de acta no reconocido: «{row.get("acta")}»'])
        return out
    sosa = (row.get('sosa') or '').strip()
    if handle not in slots and not (sosa.isdigit() and int(sosa) > 0):
        out.update(veredicto=NO, motivos=['no es ascendente directo: no abre ninguna línea directa'])
        return out
    if held(T, person, kinds):
        out.update(veredicto=NO, motivos=['el acta ya está en el árbol, con su cita'])
        return out
    hard = []
    out['directos_nuevos'] = directs_gained(T, person, kinds)
    if out['directos_nuevos'] <= 0:
        out['notas'].append('confirma lo que el árbol ya tiene: no abre ningún directo nuevo')
    hard += named_motives(T, names, person, row)
    hard += date_motives(T, person, kinds, row)
    hard += place_motives(T, person, kinds, row)
    if (row.get('via_gratuita') or '').strip():
        hard.append(f'hay una vía gratuita anotada: {row["via_gratuita"].strip()}')
    out['motivos'] = hard
    if hard:
        out['veredicto'] = DOUBT
    return out


def report(T, root, list_path):
    names = index_names(T)
    slots = set()
    if root:
        handle = find(T, root)
        if handle is None:
            raise R.BadInput(f'no person {root} in the file')
        slots, _ = P.ancestry(T, handle, 15, False)
        slots = {h for n, h in slots.items() if n >= 1}
    out = [verdict(T, names, slots, row) for row in rows(list_path)]
    counts = collections.Counter(row['veredicto'] for row in out)
    return dict(root=(T['people'][find(T, root)].get('gramps_id') if root else None),
                scope='acts audited before paying: verdict, motives and new directs; no names leave this file',
                rows=len(out), by_verdict={kind: counts.get(kind, 0) for kind in (PAY, DOUBT, NO)},
                note='' if root else 'sin --root no se comprueba la línea directa: solo cuenta la columna sosa',
                acts=out)


def show(result):
    print(f"preflight: {result['rows']} acta(s), root {result['root'] or '—'}")
    if result['note']:
        print(f"gwt-report: {result['note']}", file=sys.stderr)
    for n, row in enumerate(result['acts'], 1):
        print(f"{n}. {row['nombre']} ({row['id_gramps']}) — {row['acta']} {row['anios']} {row['parroquia']} "
              f"→ {row['veredicto']}")
        for motive in row['motivos']:
            print(f"   - {motive}")
        for note in row['notas']:
            print(f"   · {note}")
    counts = result['by_verdict']
    print(f"resumen: {counts[PAY]} pagar, {counts[DOUBT]} duda, {counts[NO]} no pagar")


def run(args):
    T = R.load(R.local_path(args.dump))
    result = report(T, args.root, args.filas)
    if getattr(args, 'json', False):
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        show(result)
    return 0
