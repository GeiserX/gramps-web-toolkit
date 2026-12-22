"""Private, selected genealogy cards, offline and read-only."""

from collections import Counter, defaultdict, deque
import hashlib
import json
import sys
import unicodedata
import zlib

from . import documents as D, dossier_audit, dossier_private
from .person import _hidden, _locator_rows, name_of
from .tree import BadInput

MAX_PEOPLE = 100
DOUBT_TAGS = ('hipotesis', 'hypothes', 'weak', 'debil', 'faible', 'conflict', 'contradic')


def arguments(parser):
    parser.allow_abbrev = False
    parser.add_argument('volcado', help='one authorised private Gramps JSON dump or snapshot, optionally gzip')
    parser.add_argument('--raiz', required=True, metavar='ID', help='measure recorded relationships from this person')
    selection = parser.add_mutually_exclusive_group(required=True)
    selection.add_argument('--persona', action='append', metavar='ID', help='selected person; repeat up to 100 times')
    selection.add_argument('--auditoria', metavar='ARCHIVO', help='private dump-bound review batch, up to 10000 people')
    projection = parser.add_mutually_exclusive_group()
    projection.add_argument('--auditoria-agregada', action='store_true', help='roster counts only, no personal rows')
    projection.add_argument('--cola-cotejada', action='store_true', help='reviewed-case queue using opaque case keys only')
    parser.add_argument('--volcado-autorizado', action='store_true', help='operator scope declaration for private aggregate or queue')
    parser.add_argument('--corte-utc', help='exact countersigned queue cut (YYYY-MM-DDTHH:MM:SSZ)')
    parser.add_argument('--evidencia', metavar='ARCHIVO', help='optional reviewed-act manifest bound to this exact dump')


def _pid(value):
    return D._typed_id(value, 'I') or D._typed_id(value, 'P')


def _rows(value):
    return (r for r in value if isinstance(r, dict)) if isinstance(value, list) else ()


def _person_lookup(tree, root_id):
    matches = [h for h, p in tree.objs['people'].items() if p.get('gramps_id') == root_id]
    if len(matches) != 1 or type(tree.objs['people'][matches[0]].get('private', False)) is not bool:
        raise ValueError('root unavailable')
    return matches[0]


def _dubious(obj, tags):
    handles = obj.get('tag_list', [])
    if not isinstance(handles, list):
        return True
    for handle in handles:
        tag = tags.get(handle) if isinstance(handle, str) else None
        text = D._safe_kind(tag.get('name')) if isinstance(tag, dict) else None
        if not text:
            return True
        folded = ''.join(c for c in unicodedata.normalize('NFD', text) if not unicodedata.combining(c))
        if any(marker in folded for marker in DOUBT_TAGS):
            return True
    return False


def _parents(people, families, tags):
    """Validated reciprocal, visible birth links. An invalid competing role is not chosen."""
    back = defaultdict(dict)
    for fh, family in families.items():
        for ref in _rows(family.get('child_ref_list')):
            h = ref.get('ref')
            if isinstance(h, str) and h in people:
                back[h].setdefault(fh, []).append(ref)
    graph = {}
    for h, person in people.items():
        raw = person.get('parent_family_list', [])
        own = list(D._refs(raw))
        graph[h] = set()
        if _dubious(person, tags):
            continue
        if not isinstance(raw, list) or len(own) != len(raw) or len(set(own)) != len(own):
            continue
        child_families = back[h]
        if set(own) != set(child_families):
            continue
        for role, relation in (('father_handle', 'frel'), ('mother_handle', 'mrel')):
            valid, blocked = set(), False
            for fh in own:
                refs = child_families[fh]
                parent = families[fh].get(role)
                if parent is None or parent == '':
                    continue
                if len(refs) != 1 or _hidden(refs[0]) or _dubious(families[fh], tags) or _dubious(refs[0], tags):
                    blocked = True
                    continue
                kind = D._safe_kind(refs[0].get(relation))
                if kind in ('adopted', 'stepchild', 'foster', 'sponsored'):
                    continue
                if kind != 'birth' or not isinstance(parent, str) or parent not in people:
                    blocked = True
                    continue
                if _dubious(people[parent], tags):
                    blocked = True
                    continue
                links = people[parent].get('family_list')
                if not isinstance(links, list) or links.count(fh) != 1:
                    blocked = True
                    continue
                valid.add(parent)
            if not blocked and len(valid) == 1:
                graph[h].update(valid)
    # Do not label a path involving cycles. Pruning from nodes with no parents retains only acyclic paths.
    children, outdegree = defaultdict(set), {h: len(parents) for h, parents in graph.items()}
    for h, parents in graph.items():
        for parent in parents:
            children[parent].add(h)
    todo = deque(h for h, d in outdegree.items() if d == 0)
    while todo:
        for h in children[todo.popleft()]:
            outdegree[h] -= 1
            if outdegree[h] == 0:
                todo.append(h)
    return {h: parents if outdegree[h] == 0 else set() for h, parents in graph.items()}


def _ancestors(graph, start):
    stack, seen = [start], set()
    while stack:
        h = stack.pop()
        if h not in seen:
            seen.add(h)
            stack.extend(graph.get(h, ()))
    return seen


def _relation(graph, h, root, ancestors_of_root):
    if h == root:
        return 'raiz'
    if h in ancestors_of_root:
        return 'directo'
    ancestors = _ancestors(graph, h)
    if root in ancestors:
        return 'descendiente'
    if ancestors & ancestors_of_root:
        return 'colateral'
    return 'indeterminado'


def _label(person):
    name = person.get('primary_name')
    label = ''
    if not _hidden(name):
        first = name.get('first_name')
        surnames = [part for part in _rows(name.get('surname_list'))
                    if not _hidden(part) and isinstance(part.get('surname'), str)]
        label = name_of({'primary_name': {'first_name': first if isinstance(first, str) else '',
                                         'surname_list': surnames}})
    return {'id': person['gramps_id'], 'nombre': label}


def _visible_date(raw):
    # The same guard applies to historical eligibility and rendered dates.
    return None if _hidden(raw) else D._vital_date(raw)


def _event_date(raw):
    try:
        date = _visible_date(raw)
    except (ValueError, OverflowError):
        return 'indeterminada'
    if date is None:
        return 'indeterminada'
    # The common text-only branch prints the source string; it does not print separate quality metadata.
    prefix = {1: 'est. ', 2: 'calc. '}.get(raw.get('quality'), '') if raw.get('modifier') == 6 else ''
    return prefix + date.text


def _event(tree, event, attached, sources):
    place = event.get('place')
    place = tree.objs['places'].get(place) if isinstance(place, str) else None
    label = ''
    if not _hidden(place):
        value = place.get('name')
        if not isinstance(value, dict) or not _hidden(value):
            value = value.get('value') if isinstance(value, dict) else value
            label = value if isinstance(value, str) else (place.get('title') or '')
    eid = event['gramps_id']
    refs = []
    for row in _locator_rows(tree, event.get('citation_list')):
        if row['id'] not in attached[eid]:
            continue
        title = sources.get(row['source'], {}).get('title')
        refs.append({**row, 'titulo_fuente': title if isinstance(title, str) else ''})
    return {'id': eid, 'tipo': D._safe_kind(event.get('type')),
            'fecha': _event_date(event.get('date')), 'lugar': label if isinstance(label, str) else '',
            'referencias': refs}


def _events(tree, record, events, role, attached, sources):
    rows = {}
    for ref in _rows(record.get('event_ref_list')):
        if _hidden(ref) or D._safe_kind(ref.get('role')) != role:
            continue
        handle = ref.get('ref')
        if isinstance(handle, str) and handle in events and D._safe_kind(events[handle].get('type')):
            rows[handle] = _event(tree, events[handle], attached, sources)
    return list(rows.values())


def _households(tree, person, people, families, events, attached, sources, reviewed):
    h = person['handle']
    for fh in dict.fromkeys(D._refs(person.get('family_list'))):
        f = families.get(fh)
        if f is None or h not in (f.get('father_handle'), f.get('mother_handle')):
            continue
        partner = f.get('mother_handle') if h == f.get('father_handle') else f.get('father_handle')
        children = []
        for ref in _rows(f.get('child_ref_list')):
            child = ref.get('ref')
            if not _hidden(ref) and isinstance(child, str) and child in people:
                children.append(_label(people[child]))
        yield {'id': f['gramps_id'], 'pareja': _label(people[partner]) if partner in people else None,
               'hijos_registrados': children, 'eventos': _events(tree, f, events, 'family', attached, sources),
               'documentos': D._group(events, attached, f, ('matrimonio',), 'family', reviewed)}


def _single_subject_proof(tree, events):
    # A shared event may later be suppressed for another person or family. It cannot be the sole evidence
    # that unlocks a dossier. Build this conservative set without allowing hidden rows to support a profile.
    links = Counter()
    for kind in ('people', 'families'):
        for record in tree.objs[kind].values():
            links.update(set(D._event_associations(record)))
    return {h: event for h, event in events.items() if links[h] == 1}


def _visible_profiles(tree, reviewed):
    eligible, all_families, all_events, attached = D._catalog(tree, reviewed, native_event_ids=True)
    eligible.update(D._visible(tree.objs['people'], 'P'))
    historical = D._historical_view(tree, eligible, all_families, all_events, date_reader=_visible_date,
                                    proof_events=_single_subject_proof(tree, all_events))
    return eligible, all_families, attached, historical


def _visible_ids(tree):
    _, _, _, (people, _, _) = _visible_profiles(tree, {})
    return {p['gramps_id'] for p in people.values()}


def report(tree, root_id, ids, reviewed):
    root = _person_lookup(tree, root_id)
    eligible, all_families, attached, (people, families, events) = _visible_profiles(tree, reviewed)
    # A possibly living root is usable as an anchor, never as an exception to profile redaction.
    graph = _parents({**eligible, root: tree.objs['people'][root]}, all_families, tree.objs['tags'])
    ancestors = _ancestors(graph, root)
    by_id = {p['gramps_id']: p for p in people.values()}
    sources = {s['gramps_id']: s for s in D._visible(tree.objs['sources'], 'S').values()}
    rows = []
    for pid in ids:
        p = by_id.get(pid)
        if p is None:
            rows.append({'id': pid, 'estado': 'no_disponible'})
            continue
        h = p['handle']
        rows.append({**_label(p), 'estado': 'disponible', 'parentesco_registrado': _relation(graph, h, root, ancestors),
                     'padres_registrados': [_label(people[k]) for k in sorted(graph[h]) if k in people],
                     'eventos': _events(tree, p, events, 'primary', attached, sources),
                     'documentos': D._group(events, attached, p, D.PERSON, 'primary', reviewed),
                     'familias': list(_households(tree, p, people, families, events, attached, sources, reviewed))})
    return {'schema_version': 1, 'solo_uso_privado': True, 'raiz': root_id,
            'alcance': 'instantanea_local; parentesco_registrado_no_prueba_filiacion; sin_evento_no_prueba_ausencia_de_acta',
            'personas': rows}


def run(args):
    try:
        audit = getattr(args, 'auditoria', None)
        aggregate = getattr(args, 'auditoria_agregada', False)
        certified = getattr(args, 'cola_cotejada', False)
        private = aggregate or certified
        cut = getattr(args, 'corte_utc', None)
        if private != bool(getattr(args, 'volcado_autorizado', False)) or (private and not audit) or (cut and not private):
            raise ValueError('invalid private audit mode')
        if not _pid(args.raiz) or (not audit and (
                not 1 <= len(args.persona) <= MAX_PEOPLE or not all(map(_pid, args.persona)))):
            raise ValueError('invalid selection')
        raw = D._bounded_input(args.volcado, D.DUMP_LIMIT)
        digest = hashlib.sha256(raw).hexdigest()
        if audit:
            ids, cases, receipts, external, passes, historical = dossier_audit.load(audit, digest, args.raiz, _pid, allow_passes=private)
        else:
            ids = list(dict.fromkeys(args.persona))
        payload = D._unpack(raw, D.DUMP_LIMIT).decode('utf-8')
        D._check_depth(payload)
        tree = D._document_tree(payload)
        reviewed = D.evidence(args.evidencia, digest, private_counts=True)
        if private:
            out = dossier_private.run(tree, ids, args.raiz, reviewed, cases, receipts, external, passes, historical,
                                      cut=cut, counts_only=aggregate, evidence_supplied=bool(args.evidencia),
                                      visible_ids=_visible_ids)
        else:
            out = report(tree, args.raiz, ids, reviewed)
            if audit:
                out = dossier_audit.project(out, tree, cases, receipts, external, evidence_supplied=bool(args.evidencia))
    except (OSError, ValueError, EOFError, zlib.error, BadInput, AttributeError, KeyError, TypeError,
            RecursionError, MemoryError, OverflowError, IndexError):
        print('gwt-check ficha: selección, volcado o evidencia no válidos', file=sys.stderr)
        return 2
    print(json.dumps(out, ensure_ascii=False))
    if private:
        return 0
    return 0 if any(row['estado'] == 'disponible' for row in out['personas']) else 1
