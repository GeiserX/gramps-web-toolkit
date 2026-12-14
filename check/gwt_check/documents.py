"""Offline inventory of event and document gaps; no image interpretation."""
from collections import Counter, deque
import datetime
import gzip
import hashlib
import json
from pathlib import Path
import sys
import zlib

from .checks import possibly_living
from .person import _clean_id, _hidden
from .tree import APPLY_CLASSES, APPLY_SNAPSHOT, TYPES, BadInput, Tree

KINDS = {'birth': 'nacimiento', 'baptism': 'bautismo', 'christening': 'bautismo',
         'marriage': 'matrimonio', 'death': 'defuncion', 'burial': 'entierro'}
PERSON = ('nacimiento', 'bautismo', 'defuncion', 'entierro')
LEVELS = {'pista': 1, 'indice': 2, 'original_cotejado': 3}


def _typed_id(value, prefix):
    clean = _clean_id(value)
    return clean if (clean.startswith(prefix) and clean[1:].isascii() and clean[1:].isdigit()) else ''


def _visible(objects, prefix):
    ids = {handle: _typed_id(obj.get('gramps_id'), prefix) for handle, obj in objects.items()}
    counts = Counter(ids.values())
    return {handle: obj for handle, obj in objects.items()
            if ids[handle] and counts[ids[handle]] == 1 and not _hidden(obj)}


def _refs(values):
    return (v for v in values if isinstance(v, str)) if isinstance(values, list) else ()


def _safe_kind(value):
    if isinstance(value, dict):
        value = value.get('string')
    return (value.strip().lower() or None) if isinstance(value, str) else None


def _no_duplicate_keys(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError('duplicate JSON key')
        obj[key] = value
    return obj


def _document_tree(payload):
    data = json.loads(payload, object_pairs_hook=_no_duplicate_keys)
    if not isinstance(data, dict):
        raise ValueError('invalid dump')
    rows = data.get('objects', data)
    if not isinstance(rows, dict):
        raise ValueError('invalid objects')
    if data.get('format') == APPLY_SNAPSHOT:
        rows = {plural: rows.get(cls) for cls, plural in APPLY_CLASSES.items()}
    for label in TYPES:
        records = rows.get(label)
        if label == 'tags' and records is None:
            continue
        if not isinstance(records, list):
            raise ValueError('invalid record list')
        seen = set()
        for record in records:
            handle = record.get('handle') if isinstance(record, dict) else None
            if not isinstance(handle, str) or not handle or handle in seen:
                raise ValueError('invalid or duplicate handle')
            seen.add(handle)
    return Tree(rows)


def scope(people, families, root):
    if not root:
        return {h: None for h in people}, set(families)
    matches = [h for h, p in people.items() if p['gramps_id'] == root]
    if len(matches) != 1:
        raise ValueError('invalid root')
    root, = matches
    gen, found, todo = {root: 0}, set(), deque([root])
    while todo:
        h = todo.popleft()
        for fh in _refs(people[h].get('parent_family_list')):
            f = families.get(fh)
            if f is None:
                continue
            child_refs = f.get('child_ref_list')
            for c in child_refs if isinstance(child_refs, list) else ():
                if _hidden(c) or c.get('ref') != h:
                    continue
                for role, rel in (('father_handle', 'frel'), ('mother_handle', 'mrel')):
                    parent = f.get(role)
                    if _safe_kind(c.get(rel)) != 'birth' or not isinstance(parent, str) or parent not in people:
                        continue
                    found.add(fh)
                    if parent not in gen:
                        gen[parent] = gen[h] + 1
                        todo.append(parent)
    return gen, found


def evidence(path, digest):
    if not path:
        return {}
    data = json.loads(Path(path).read_text(encoding='utf-8'), object_pairs_hook=_no_duplicate_keys)
    if not isinstance(data, dict) or set(data) != {'dump_sha256', 'revisiones'} or data['dump_sha256'] != digest:
        raise ValueError('invalid or stale evidence manifest')
    if not isinstance(data['revisiones'], list):
        raise ValueError('invalid evidence rows')
    result = {}
    for row in data['revisiones']:
        if not isinstance(row, dict) or set(row) != {'evento', 'cita', 'nivel'}:
            raise ValueError('invalid evidence row')
        event, citation, level = (row[k] for k in ('evento', 'cita', 'nivel'))
        if not _typed_id(event, 'E'):
            raise ValueError('invalid event')
        if not _typed_id(citation, 'C'):
            raise ValueError('invalid citation')
        if not isinstance(level, str) or level not in LEVELS or (event, citation) in result:
            raise ValueError('invalid or duplicate evidence')
        result[event, citation] = level
    return result


def _event_row(e, attached, reviewed):
    if 'citation_list' not in e or e['citation_list'] == []:
        return {'evento': e['gramps_id'], 'estado': 'sin_cita'}
    levels = [reviewed[e['gramps_id'], c] for c in attached if (e['gramps_id'], c) in reviewed]
    state = max(levels, key=LEVELS.get) if levels else 'no_verificada'
    return {'evento': e['gramps_id'], 'estado': state}


def _group(events, attached, o, keys, role, reviewed):
    groups = {k: [] for k in keys}
    refs = o.get('event_ref_list', [])
    unknown = not isinstance(refs, list)
    for ref in refs if isinstance(refs, list) else ():
        if _hidden(ref):
            unknown = True
            continue
        ref_role = _safe_kind(ref.get('role'))
        if ref_role is None:
            unknown = True
            continue
        if ref_role != role:
            continue
        handle = ref.get('ref')
        event = events.get(handle) if isinstance(handle, str) else None
        if event is None:
            unknown = True
            continue
        event_kind = _safe_kind(event.get('type'))
        if event_kind is None:
            unknown = True
            continue
        key = KINDS.get(event_kind)
        if key in groups:
            row = _event_row(event, attached[event['gramps_id']], reviewed)
            if row not in groups[key]:
                groups[key].append(row)
    for key, entries in groups.items():
        if unknown:
            entries.append({'estado': 'no_verificada'})
        elif not entries:
            entries.append({'estado': 'sin_evento'})
    return groups


def _safe_partners(family, people):
    return all(parent is None or parent == '' or (isinstance(parent, str) and parent in people)
               for parent in (family.get('father_handle'), family.get('mother_handle')))


def _citation_source_ok(citation, sources):
    source = citation.get('source_handle')
    return isinstance(source, str) and source in sources


def _maybe_living(person, events, year):
    """Possibly living by gwt-check's own rule, read only from visible event links and visible events.
    Anything unreadable counts as living, so a malformed record can only hide a row, never show one."""
    refs = person.get('event_ref_list', [])
    if not isinstance(refs, list):
        return True
    try:
        shown = dict(person, event_ref_list=[r for r in refs if not _hidden(r) and isinstance(r.get('ref'), str)])
        return possibly_living(shown, events, year)
    except (AttributeError, TypeError, IndexError, KeyError):
        return True


def report(tree, root, reviewed, this_year=None):
    if tree.partial:
        raise ValueError('incomplete dump')
    people = _visible(tree.objs['people'], 'I')
    families = _visible(tree.objs['families'], 'F')
    events = _visible(tree.objs['events'], 'E')
    sources = _visible(tree.objs['sources'], 'S')
    citations = {h: c['gramps_id'] for h, c in _visible(tree.objs['citations'], 'C').items()
                 if _citation_source_ok(c, sources)}
    attached = {e['gramps_id']: {citations[h] for h in _refs(e.get('citation_list')) if h in citations}
                for e in events.values()}
    for event, citation in reviewed:
        if event not in attached or citation not in attached[event]:
            raise ValueError('evidence is not attached to this event')
    gen, family_ids = scope(people, families, root)
    year = this_year or datetime.date.today().year
    living = {h for h in gen if _maybe_living(people[h], events, year)}
    couples = [f for h, f in families.items() if h in family_ids and _safe_partners(f, people)]
    partner_handles = {p for f in couples for p in (f.get('father_handle'), f.get('mother_handle')) if p}
    living_partners = living | {h for h in partner_handles - set(gen) if _maybe_living(people[h], events, year)}
    shown = [f for f in couples if not {f.get('father_handle'), f.get('mother_handle')} & living_partners]
    return {
        'personas': [dict(persona=people[h]['gramps_id'], generacion=gen[h],
                     documentos=_group(events, attached, people[h], PERSON, 'primary', reviewed))
                     for h in gen if h not in living],
        'parejas': [dict(pareja=f['gramps_id'], documentos=_group(events, attached, f, ('matrimonio',), 'family', reviewed))
                    for f in shown],
        'omitidas_posiblemente_vivas': {'personas': len(living), 'parejas': len(couples) - len(shown)},
    }


def arguments(parser):
    parser.add_argument('volcado')
    parser.add_argument('--directos', metavar='ID', help='include this person and biological ancestors')
    parser.add_argument('--evidencia', help='local human-reviewed evidence manifest')


def run(args):
    try:
        raw = Path(args.volcado).read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        payload = gzip.decompress(raw) if raw.startswith(b'\x1f\x8b') else raw
        out = report(_document_tree(payload), args.directos, evidence(args.evidencia, digest))
    except (OSError, ValueError, EOFError, zlib.error, BadInput, KeyError, TypeError):
        print('gwt-check documentos: volcado o evidencia no válidos', file=sys.stderr)
        return 2
    print(json.dumps(out, ensure_ascii=False))
    return 0
