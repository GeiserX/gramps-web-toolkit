"""Private offline inventory of missing and explicitly doubtful direct surnames."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from copy import copy
import json
import re
import sys
import unicodedata
import zlib

from .compare import MAX_GENERATIONS, ahnentafel
from .components import _birth_index
from . import documents as D
from .documents import KINDS, _catalog, _hidden, _refs, _safe_kind
from .person import _clean_id
from .tree import BadInput, load

PLACEHOLDERS = frozenset(('n n', 'nn', 'n n n', 'x', 'xx', 'xxx', 'xxxx', 'unknown', 'inconnu',
                           'inconnue', 'desconocido', 'desconocida', 'sin apellido', 'no consta', 's a'))
QUESTION = re.compile(r'[?*]|[\[(]\s*(?:dudoso|dudosa|incierto|incierta|incertain|incertaine|uncertain)\s*[\])]', re.I)
VITALS = ('nacimiento', 'bautismo', 'matrimonio', 'defuncion', 'entierro')
CASE_STATES = ('vacio', 'marcador', 'duda_explicita')
PRIVATE_ERROR = 'gwt-check apellidos-directos: argumentos, volcado o alcance privado no válidos'


def _fold(value):
    text = ''.join(c for c in unicodedata.normalize('NFKD', value.casefold()) if not unicodedata.combining(c))
    return ' '.join(re.findall(r'\w+', text.replace('_', ' ')))


def _mark(value):
    text = value.strip()
    if not text:
        return 'vacio'
    words = _fold(text)
    if (not any(c.isalpha() for c in words) or text == 'N' or words in PLACEHOLDERS
            or re.fullmatch(r'[*?xX_./\s]+', text)):
        return 'marcador'
    return 'duda_explicita' if QUESTION.search(text) else 'usable'


def _classify(person, *, private_counts=False):
    hidden = (lambda x: not D._eligible(x, True)) if private_counts else _hidden
    if hidden(person):
        return 'omitido'
    name = person.get('primary_name')
    if name is None:
        return 'vacio'
    if hidden(name):
        return 'omitido'
    parts = name.get('surname_list', [])
    if not isinstance(parts, list) or any(hidden(p) or not isinstance(p.get('surname', ''), str) for p in parts):
        return 'omitido'
    values = {_mark(p.get('surname', '')) for p in parts}
    if 'duda_explicita' in values:
        return 'duda_explicita'
    if 'usable' in values:
        return 'usable'
    return 'marcador' if 'marcador' in values else 'vacio'


def _branch(n):
    gen = n.bit_length() - 1
    # At generation >= 2 the 4 grandparents define branches, consistently across depths.
    return n >> max(0, gen - 2)


def _role(ref):
    value = ref.get('role')
    return None if isinstance(value, dict) and _hidden(value) else _safe_kind(value)


def _candidates(person, children, catalog):
    people, families, events, citations = catalog
    options = []

    def add(carrier, route, role, accepted, tier):
        refs = carrier.get('event_ref_list')
        if not isinstance(refs, list):
            return
        for ref in refs:
            if _hidden(ref) or _role(ref) != role:
                continue
            handle = ref.get('ref')
            event = events.get(handle) if isinstance(handle, str) else None
            if event is None:
                continue
            raw_kind = event.get('type')
            if isinstance(raw_kind, dict) and _hidden(raw_kind):
                continue
            typ = KINDS.get(_safe_kind(raw_kind))
            if typ not in accepted:
                continue
            ident = event['gramps_id']
            cited = sorted(citations[ident])
            row = {'acto': typ, 'via': route, 'evento': ident,
                   'estado': 'cita_por_cotejar' if cited else 'acto_en_ficha_por_buscar'}
            if cited:
                row['citas'] = cited
            options.append(((not cited, tier, VITALS.index(typ), ident), row))

    add(person, 'propio', 'primary', VITALS[:2], 0)
    for handle in _refs(person.get('family_list')):
        family = families.get(handle)
        if family is None or person['handle'] not in (family.get('father_handle'), family.get('mother_handle')):
            continue
        add(family, 'pareja_propia', 'family', ('matrimonio',), 1)
    for handle in sorted(children):
        if handle in people:
            add(people[handle], 'hijo_birth_de_la_linea', 'primary', VITALS[:2], 2)
    add(person, 'propio', 'primary', VITALS[3:], 3)
    if options:
        return min(options, key=lambda a: a[0])[1]
    return {'acto': 'matrimonio', 'via': 'propio', 'estado': 'sin_localizador'}


def _family_links(person, field):
    refs = person.get(field, [])
    if not isinstance(refs, list) or any(not isinstance(h, str) or not re.fullmatch(r"\S+", h) for h in refs):
        return []
    return refs


def _visible_child_ref(ref):
    # The typed relationship can carry its own privacy mark, independent of the ChildRef.
    return {key: value for key, value in ref.items()
            if key not in ('frel', 'mrel') or not isinstance(value, dict) or not _hidden(value)}


def _visible_positions(tree, mapping, people):
    """Require a wholly visible witness for each already-admitted structural position."""
    view = copy(tree)
    visible_families = {}
    for h, family in tree.objs['families'].items():
        links = family.get('child_ref_list', [])
        if not _hidden(family) and isinstance(links, list):
            visible_families[h] = {**family, 'child_ref_list': [_visible_child_ref(r) for r in links if not _hidden(r)]}
    visible_people = {h: {**p, 'family_list': _family_links(p, 'family_list'),
                          'parent_family_list': _family_links(p, 'parent_family_list')} for h, p in people.items()}
    view.objs = {**tree.objs, 'people': visible_people, 'families': visible_families}
    birth, _ = _birth_index(view)
    if mapping[1] not in people:
        return {}
    shown = {1: mapping[1]}
    for n, h in sorted(mapping.items()):
        if n == 1 or n // 2 not in shown:
            continue
        side = 'mother' if n % 2 else 'father'
        if h in birth.get(shown[n // 2], {}).get(side, ()):
            shown[n] = h
    return shown


def _unusable_refs(record, field):
    """Identifiable but private or malformed references are suppressions, never proof."""
    refs = record.get(field, [])
    if isinstance(refs, dict):
        return [refs]  # one identifiable but malformed list
    if not isinstance(refs, list):
        return []
    return [r for r in refs if _hidden(r) or (field == 'event_ref_list' and _role(r) is None)]


def _visible_couple(handle, family, people):
    father, mother = family.get('father_handle'), family.get('mother_handle')
    return (father != mother and all(isinstance(p, str) and p in people
            and handle in _family_links(people[p], 'family_list') for p in (father, mother)))


def _visible_catalog(tree, people):
    _, families, events, citations = _catalog(tree, {}, native_event_ids=True)
    # An event attached to a hidden person/family or by a hidden reference
    # cannot surface via a second, apparently visible copy of the link.
    held = set()
    for h, record in tree.objs['people'].items():
        if h not in people:
            held.update(D._event_associations(record))
        else:
            held.update(D._event_associations({'event_ref_list': _unusable_refs(record, 'event_ref_list')}))
    shown_families = {}
    for h, record in tree.objs['families'].items():
        child_refs = record.get('child_ref_list', [])
        child_safe = isinstance(child_refs, list) and all(
            isinstance(r, dict) and isinstance(r.get('ref'), str) and r['ref'] in people for r in child_refs)
        if (h not in families or not _visible_couple(h, record, people) or not child_safe
                or _unusable_refs(record, 'child_ref_list')):
            held.update(D._event_associations(record))
        else:
            shown_families[h] = record
            held.update(D._event_associations({'event_ref_list': _unusable_refs(record, 'event_ref_list')}))
    return people, shown_families, {h: e for h, e in events.items() if h not in held}, citations


def _summary(cases, key):
    groups = defaultdict(Counter)
    for row in cases:
        for label in row[key]:
            groups[label][row['estado']] += 1
    return [{'grupo': k, 'personas': sum(v.values()), 'estados': dict(sorted(v.items()))}
            for k, v in sorted(groups.items())]


def report(tree, root, *, private_counts=False):
    if not _clean_id(root):
        raise BadInput('apellidos-directos: la raíz debe ser un ID exacto')
    mapping = ahnentafel(tree, root, birth_conservative=True)
    if mapping.complete_depth is not None:
        raise BadInput('apellidos-directos: recorrido Sosa truncado; no se puede certificar el total')
    if any(n.bit_length()-1 == MAX_GENERATIONS for n in mapping):
        raise BadInput('apellidos-directos: alcanzado el límite de profundidad; revisar posibles ciclos')
    people = tree.objs['people']
    ids = Counter(p.get('gramps_id') for p in people.values() if _clean_id(p.get('gramps_id')))
    structural = set(mapping.values()) - {mapping[1]}
    if private_counts:
        admitted, catalog = mapping, None
    else:
        shown_people = {h: p for h, p in people.items() if ids.get(_clean_id(p.get('gramps_id'))) == 1
                        and _classify(p) != 'omitido'}
        admitted = _visible_positions(tree, mapping, shown_people)
        catalog = _visible_catalog(tree, shown_people)
    positions, children = defaultdict(list), defaultdict(set)
    for n, handle in admitted.items():
        if n != 1 and handle != mapping[1]:
            positions[handle].append(n)
            if not private_counts and n // 2 in admitted:
                children[handle].add(admitted[n // 2])
    cases, omitted = [], len(structural - positions.keys())
    for handle, nums in positions.items():
        person = people[handle]
        ident = person.get('gramps_id')
        status = _classify(person, private_counts=private_counts)
        if status == 'omitido' or not _clean_id(ident) or ids[ident] != 1:
            omitted += 1
            continue
        if status == 'usable':
            continue
        row = {'estado': status, 'generaciones': sorted({n.bit_length()-1 for n in nums}),
               'ramas_sosa': sorted({_branch(n) for n in nums})}
        if not private_counts:
            row.update(id=ident, sosa=sorted(nums), pieza_candidata=_candidates(person, children[handle], catalog))
        cases.append(row)
    totals = Counter(row['estado'] for row in cases)
    result = {
        'formato': 'gwt-apellidos-directos/1', 'uso': 'solo_local_privado',
        'politica': 'explicit_reciprocal_birth_unique_per_side',
        'directos_sin_raiz': len(structural), 'personas_con_raiz': len(structural) + 1,
        'posiciones_con_raiz': len(mapping), 'lados_birth_en_conflicto': len(mapping.blocked_sides),
        'omitidos_por_privacidad_o_identidad': omitted,
        'sin_apellido_aprovechable': totals['vacio'] + totals['marcador'],
        'con_duda_explicita': totals['duda_explicita'], 'por_generacion': _summary(cases, 'generaciones'),
        'por_rama_sosa': _summary(cases, 'ramas_sosa'),
    }
    if private_counts:
        result.update(modo='estadisticas_privadas', autorizacion_verificada_por_comando=False,
                      estados={k: totals[k] for k in CASE_STATES})
    else:
        cases.sort(key=lambda row: (row['sosa'][0], row['id']))
        result.update(modo='vista_visible', casos=cases)
        if 1 in admitted:
            result['raiz'] = root
    return result


def arguments(parser):
    parser.add_argument('volcado', help='copia JSON completa y autorizada, solo local')
    parser.add_argument('--raiz', required=True, help='ID exacto de la raíz Sosa')
    parser.add_argument('--estadisticas-privadas', action='store_true', help='solo recuentos, incluidos privados')
    parser.add_argument('--volcado-autorizado', action='store_true',
                        help='el operador declara que verificó el alcance; el comando no lo certifica')


class _PrivateParser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, PRIVATE_ERROR + '\n')


def private_main(argv):
    parser = _PrivateParser(prog='gwt-check apellidos-directos', allow_abbrev=False)
    arguments(parser)
    return command(parser.parse_args(argv))


def command(args):
    private_requested = args.estadisticas_privadas or args.volcado_autorizado
    try:
        if args.estadisticas_privadas != args.volcado_autorizado:
            raise BadInput('private counts require both flags')
        if private_requested:
            raw = D._bounded_input(args.volcado, D.DUMP_LIMIT)
            payload = D._unpack(raw, D.DUMP_LIMIT).decode('utf-8')
            D._check_depth(payload)
            tree = D._document_tree(payload)
        else:
            tree = load(args.volcado)
        result = report(tree, args.raiz, private_counts=private_requested)
    except (BadInput, ValueError, TypeError, KeyError, AttributeError, OverflowError,
            EOFError, OSError, RecursionError, MemoryError, zlib.error):
        # Never echo a path, record, or raw value from a private dump in diagnostics.
        print(PRIVATE_ERROR if private_requested else
              'gwt-check apellidos-directos: volcado completo, raíz única o recorrido no verificable', file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0
