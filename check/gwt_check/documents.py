"""Offline inventory of event and document gaps; no image interpretation."""
import argparse
from collections import Counter, deque
import datetime
import gzip
import hashlib
import io
import json
from pathlib import Path
import sys
import zlib

from .checks import LIVING_YEARS
from .dates import span
from .person import _clean_id, _hidden
from .tree import APPLY_CLASSES, APPLY_SNAPSHOT, BadInput, Tree

KINDS = {'birth': 'nacimiento', 'baptism': 'bautismo', 'christening': 'bautismo',
         'marriage': 'matrimonio', 'death': 'defuncion', 'burial': 'entierro'}
PERSON = ('nacimiento', 'bautismo', 'defuncion', 'entierro')
LEVELS = {'pista': 1, 'indice': 2, 'original_cotejado': 3}
PRIVATE_FLAGS = frozenset(('--estadisticas-privadas', '--volcado-autorizado'))
PRIVATE_ERROR = 'gwt-check documentos: argumentos, volcado o evidencia no válidos para estadísticas privadas'
DUMP_LIMIT = 128 * 1024 * 1024
MANIFEST_LIMIT = 8 * 1024 * 1024
JSON_DEPTH = 48



def _typed_id(value, prefix, private_counts=False):
    clean = _clean_id(value)
    if private_counts and prefix == 'E' and clean.startswith('EV'):
        prefix = 'EV'
    suffix = clean[len(prefix):]
    return clean if (clean.startswith(prefix) and suffix.isascii() and suffix.isdigit()) else ''


def _eligible(obj, private_counts):
    if private_counts:
        return isinstance(obj, dict) and type(obj.get('private', False)) is bool
    return not _hidden(obj)


def _visible(objects, prefix, private_counts=False, *, native_event_ids=False):
    ids = {handle: _typed_id(obj.get('gramps_id'), prefix, private_counts or native_event_ids)
           for handle, obj in objects.items()}
    counts = Counter(ids.values())
    return {handle: obj for handle, obj in objects.items()
            if ids[handle] and counts[ids[handle]] == 1 and _eligible(obj, private_counts)}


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


def _bounded_input(path, limit):
    with Path(path).open('rb') as source:
        raw = source.read(limit + 1)
    if len(raw) > limit:
        raise ValueError('input too large')
    return raw


def _unpack(raw, limit):
    if not raw.startswith(b'\x1f\x8b'):
        return raw
    with gzip.GzipFile(fileobj=io.BytesIO(raw)) as source:
        decoded = source.read(limit + 1)
    if len(decoded) > limit:
        raise ValueError('decompressed input too large')
    return decoded


def _check_depth(text):
    depth = 0
    quoted = escaped = False
    for ch in text:
        if quoted:
            if escaped:
                escaped = False
            elif ch == '\\':
                escaped = True
            elif ch == '"':
                quoted = False
        elif ch == '"':
            quoted = True
        elif ch in '[{':
            depth += 1
            if depth > JSON_DEPTH:
                raise ValueError('JSON nesting limit exceeded')
        elif ch in ']}':
            depth -= 1
            if depth < 0:
                raise ValueError('JSON nesting is unbalanced')


def _document_tree(payload):
    data = json.loads(payload, object_pairs_hook=_no_duplicate_keys)
    if not isinstance(data, dict):
        raise ValueError('invalid dump')
    rows = data.get('objects', data)
    if not isinstance(rows, dict):
        raise ValueError('invalid objects')
    if data.get('format') == APPLY_SNAPSHOT:
        rows = {plural: rows.get(cls) for cls, plural in APPLY_CLASSES.items()}
    for label in ('people', 'families', 'events', 'citations', 'sources'):
        records = rows.get(label)
        if not isinstance(records, list):
            raise ValueError('invalid record list')
        seen = set()
        for record in records:
            handle = record.get('handle') if isinstance(record, dict) else None
            if not isinstance(handle, str) or not handle or handle in seen:
                raise ValueError('invalid or duplicate handle')
            seen.add(handle)
    return Tree(rows)


def scope(people, families, root, private_counts=False):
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
                if not _eligible(c, private_counts) or c.get('ref') != h:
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


def _private_scope(people, families, root):
    if not root:
        return {h: None for h in people}, set(families), 0, set()
    matches = [h for h, p in people.items() if p['gramps_id'] == root]
    if len(matches) != 1:
        raise ValueError('invalid root')
    root, = matches
    backlinks = {}
    for fh, family in families.items():
        refs = family.get('child_ref_list')
        for ref in refs if isinstance(refs, list) else ():
            handle = ref.get('ref') if isinstance(ref, dict) else None
            if isinstance(handle, str):
                backlinks.setdefault(handle, {}).setdefault(fh, []).append(ref)
    prepared = {}

    def candidates_for(h):
        if h in prepared:
            return prepared[h]
        raw = people[h].get('parent_family_list', [])
        parent_refs = Counter(_refs(raw))
        child_refs = backlinks.get(h, {})
        bad, fams, edges = 0, set(), []
        if not isinstance(raw, list) or len(raw) != sum(parent_refs.values()):
            bad += 1
        candidates = {'father_handle': [], 'mother_handle': []}
        for fh in sorted(set(parent_refs) | set(child_refs)):
            refs = child_refs.get(fh, ())
            if parent_refs[fh] != 1 or len(refs) != 1 or not _eligible(refs[0], True):
                bad += 1
                fams.add(fh)
                continue
            f, ref = families[fh], refs[0]
            for role, rel in (('father_handle', 'frel'), ('mother_handle', 'mrel')):
                parent, relation = f.get(role), _safe_kind(ref.get(rel))
                if parent is None or parent == '':
                    continue
                if not isinstance(parent, str) or parent not in people or relation is None:
                    bad += 1
                    fams.add(fh)
                    continue
                if relation != 'birth':
                    fams.add(fh)
                    continue
                partners = people[parent].get('family_list')
                if not isinstance(partners, list) or partners.count(fh) != 1:
                    bad += 1
                    fams.add(fh)
                    continue
                candidates[role].append((parent, fh))
        for links in candidates.values():
            if len({parent for parent, _ in links}) > 1:
                bad += len(links)
                fams.update(fh for _, fh in links)
                continue
            edges.extend(links)
        prepared[h] = (edges, bad, fams)
        return prepared[h]

    def reaches(start, target):
        stack, seen = [start], set()
        while stack:
            node = stack.pop()
            if node == target:
                return True
            if node not in seen:
                seen.add(node)
                stack.extend(parent for parent, _ in candidates_for(node)[0])
        return False

    component, stack = set(), [root]
    while stack:
        node = stack.pop()
        if node not in component:
            component.add(node)
            stack.extend(parent for parent, _ in candidates_for(node)[0])
    uncertain, uncertain_families, cyclic, cyclic_families = 0, set(), set(), set()
    for h in component:
        links, bad, fams = candidates_for(h)
        uncertain += bad
        uncertain_families |= fams
        for parent, fh in links:
            if reaches(parent, h):
                uncertain += 1
                uncertain_families.add(fh)
                cyclic.add((h, parent))
                cyclic_families.add(fh)
    gen, found, todo = {root: 0}, set(), deque([root])
    while todo:
        h = todo.popleft()
        for parent, fh in candidates_for(h)[0]:
            if (h, parent) in cyclic:
                continue
            found.add(fh)
            if parent not in gen:
                gen[parent] = gen[h] + 1
                todo.append(parent)
    unclear_couples = (found & uncertain_families) | cyclic_families
    return gen, found - uncertain_families, uncertain, unclear_couples


def evidence(path, digest, private_counts=False):
    if not path:
        return {}
    if private_counts:
        payload = _unpack(_bounded_input(path, MANIFEST_LIMIT), MANIFEST_LIMIT).decode('utf-8')
        _check_depth(payload)
    else:
        payload = Path(path).read_text(encoding='utf-8')
    data = json.loads(payload, object_pairs_hook=_no_duplicate_keys)
    if not isinstance(data, dict) or set(data) != {'dump_sha256', 'revisiones'} or data['dump_sha256'] != digest:
        raise ValueError('invalid or stale evidence manifest')
    if not isinstance(data['revisiones'], list):
        raise ValueError('invalid evidence rows')
    result = {}
    for row in data['revisiones']:
        if not isinstance(row, dict) or set(row) != {'evento', 'cita', 'nivel'}:
            raise ValueError('invalid evidence row')
        event, citation, level = (row[k] for k in ('evento', 'cita', 'nivel'))
        if not _typed_id(event, 'E', private_counts):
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


def _group(events, attached, o, keys, role, reviewed, private_counts=False):
    groups = {k: [] for k in keys}
    refs = o.get('event_ref_list', [])
    unknown = not isinstance(refs, list)
    for ref in refs if isinstance(refs, list) else ():
        if not _eligible(ref, private_counts):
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
        if not entries:
            entries.append({'estado': 'no_verificada' if unknown else 'sin_evento'})
    if private_counts:
        return groups, unknown
    return groups


def _safe_partners(family, people):
    return all(parent is None or parent == '' or (isinstance(parent, str) and parent in people)
               for parent in (family.get('father_handle'), family.get('mother_handle')))


def _citation_source_ok(citation, sources):
    source = citation.get('source_handle')
    return isinstance(source, str) and source in sources


def _own_visible_events(person, events):
    refs = person.get('event_ref_list')
    for ref in refs if isinstance(refs, list) else ():
        if _hidden(ref) or _safe_kind(ref.get('role')) != 'primary':
            continue
        handle = ref.get('ref')
        if isinstance(handle, str) and handle in events:
            yield events[handle]


def _event_associations(record):
    """For suppression only: a recognisable handle is enough, even if its link is not usable evidence."""
    refs = record.get('event_ref_list')
    if isinstance(refs, dict):
        refs = [refs]
    for ref in refs if isinstance(refs, list) else ():
        handle = ref.get('ref') if isinstance(ref, dict) else None
        if isinstance(handle, str):
            yield handle


def _vital_date(raw):
    """Validate the serialized shape before using the shared, permissive interval reader."""
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ValueError('invalid vital date')
    fields = ('modifier', 'quality', 'calendar', 'newyear')
    if any(type(raw.get(key, 0)) is not int for key in fields):
        raise ValueError('invalid vital date metadata')
    mod, quality, calendar, newyear = (raw.get(key, 0) for key in fields)
    if mod not in range(7) or quality not in range(3) or calendar not in (0, 3) or newyear:
        raise ValueError('unsupported vital date')
    parts = raw.get('dateval')
    if mod == 6:
        if not isinstance(raw.get('text'), str) or calendar:
            raise ValueError('invalid textual vital date')
        if parts is None or parts == []:
            parts = [0, 0, 0, False]
    if not isinstance(parts, list) or len(parts) != (8 if mod in (4, 5) else 4):
        raise ValueError('invalid vital date parts')
    for i in range(0, len(parts), 4):
        day, month, year, dual = parts[i:i+4]
        if (any(type(n) is not int or n < 0 for n in (day, month, year))
                or type(dual) is not bool or dual or (day and not month)):
            raise ValueError('invalid vital date parts')
    if mod == 6 and parts != [0, 0, 0, False]:
        raise ValueError('textual vital date carries structured parts')
    if mod == 0 and calendar == 0 and parts == [0, 0, 0, False] and not raw.get('text'):
        return None
    result = span(dict(raw, dateval=parts))
    if result is None:
        raise ValueError('unreadable vital date')
    return result


def _possibly_living(own, cutoff, today, *, date_reader=_vital_date):
    groups = {kind: [] for kind in ('nacimiento', 'bautismo', 'defuncion', 'entierro')}
    undated_start = False
    for event in own:
        kind = KINDS.get(_safe_kind(event.get('type')))
        if kind not in groups:
            continue
        try:
            dates = date_reader(event.get('date'))
        except (OverflowError, ValueError):
            return True
        if kind in ('defuncion', 'entierro') and (dates is None or dates.hi > today):
            return True
        if dates is None:
            undated_start = True
        else:
            groups[kind].append(dates)
    earliest = None
    for dates in groups.values():
        if not dates:
            continue
        lo = max(item.lo for item in dates)
        hi = min(item.hi for item in dates)
        # One interval per kind, ordered birth, baptism, death, burial. Ties and overlap are allowed.
        earliest = lo if earliest is None else max(earliest, lo)
        if earliest > hi:
            return True
    if groups['defuncion'] or groups['entierro']:
        return False
    starts = groups['nacimiento'] + groups['bautismo']
    return undated_start or not starts or any(dates.hi >= cutoff for dates in starts)


def _catalog(tree, reviewed, private_counts=False, *, native_event_ids=False):
    if tree.partial:
        raise ValueError('incomplete dump')
    if private_counts:
        eligible_people = _visible(tree.objs['people'], 'I', True) | _visible(tree.objs['people'], 'P', True)
    else:
        eligible_people = _visible(tree.objs['people'], 'I')
    families = _visible(tree.objs['families'], 'F', private_counts)
    events = _visible(tree.objs['events'], 'E', private_counts, native_event_ids=native_event_ids)
    sources = _visible(tree.objs['sources'], 'S', private_counts)
    citations = {h: c['gramps_id'] for h, c in _visible(tree.objs['citations'], 'C', private_counts).items()
                 if _citation_source_ok(c, sources)}
    attached = {e['gramps_id']: {citations[h] for h in _refs(e.get('citation_list')) if h in citations}
                for e in events.values()}
    for event, citation in reviewed:
        if event not in attached or citation not in attached[event]:
            raise ValueError('evidence is not attached to this event')
    return eligible_people, families, events, attached


def _historical_view(tree, eligible_people, families, events, *, date_reader=_vital_date, proof_events=None):
    now = datetime.date.today()
    cutoff = datetime.date(now.year - LIVING_YEARS, 1, 1).toordinal()
    today = now.toordinal()
    # All visible evidence can withhold a profile. When a safer positive subset is supplied, it must also
    # independently support eligibility; removing an event from that subset cannot lift an ordinary veto.
    shown_people = {h: p for h, p in eligible_people.items()
                    if not _possibly_living(_own_visible_events(p, events), cutoff, today, date_reader=date_reader)
                    and (proof_events is None or not _possibly_living(
                        _own_visible_events(p, proof_events), cutoff, today, date_reader=date_reader))}
    # Read excluded records only to suppress IDs. This pass cannot feed classification or ancestry.
    held_events = set()
    for handle, person in tree.objs['people'].items():
        if handle not in shown_people:
            held_events.update(_event_associations(person))
    for handle, family in tree.objs['families'].items():
        if handle not in families or not _safe_partners(family, shown_people):
            held_events.update(_event_associations(family))
    shown_events = {h: e for h, e in events.items() if h not in held_events}
    shown_families = {h: f for h, f in families.items() if _safe_partners(f, shown_people)}
    return shown_people, shown_families, shown_events


def report(tree, root, reviewed, *, private_counts=False):
    eligible_people, families, events, attached = _catalog(tree, reviewed, private_counts)
    if private_counts:
        gen, family_ids, uncertain, unclear_couples = _private_scope(eligible_people, families, root)
        grouped = [_group(events, attached, eligible_people[h], PERSON, 'primary', reviewed, True) for h in gen]
        partners = [_group(events, attached, f, ('matrimonio',), 'family', reviewed, True)
                    for h, f in families.items() if h in family_ids and _safe_partners(f, eligible_people)]
        population = {'personas_del_volcado': len(tree.objs['people']), 'familias_del_volcado': len(tree.objs['families']),
                      'personas_en_denominador': len(grouped), 'familias_en_denominador': len(partners)}
        return _aggregate(grouped, partners, population, bool(root), attached, uncertain, len(unclear_couples))
    # Traverse before hiding rows, so a hidden direct descendant does not cut off a historical branch.
    gen, family_ids = scope(eligible_people, families, root, private_counts)
    shown_people, shown_families, shown_events = _historical_view(tree, eligible_people, families, events)
    return {
        'personas': [dict(persona=shown_people[h]['gramps_id'], generacion=gen[h],
                     documentos=_group(shown_events, attached, shown_people[h], PERSON, 'primary', reviewed))
                     for h in gen if h in shown_people],
        'parejas': [dict(pareja=f['gramps_id'],
                     documentos=_group(shown_events, attached, f, ('matrimonio',), 'family', reviewed))
                    for h, f in shown_families.items() if h in family_ids],
    }


STATES = ('sin_evento', 'sin_cita', 'no_verificada', 'pista', 'indice', 'original_cotejado')


def _aggregate(people, families, population, direct, attached, uncertain, unclear_couples):
    by_type = {}
    for types, records in ((PERSON, people), (('matrimonio',), families)):
        for kind in types:
            counts = dict.fromkeys(STATES, 0)
            multiple = registered = valid_citation = unclear = 0
            for record, unknown in records:
                rows = record[kind]
                states = [entry['estado'] for entry in rows]
                registered += any('evento' in row for row in rows)
                valid_citation += any(attached.get(row.get('evento')) for row in rows)
                unclear += unknown
                counts[max(states, key=STATES.index)] += 1
                multiple += len(states) > 1
            by_type[kind] = {'denominador': len(records), 'estados': counts, 'varios_eventos': multiple,
                             'evento_registrado': registered, 'evento_con_cita_y_fuente_validas': valid_citation,
                             'referencia_indeterminada': unclear}
    out = {'alcance_declarado': 'directos' if direct else 'volcado_completo', 'autorizacion_verificada_por_comando': False,
           'solo_uso_privado': True, 'poblacion': population, 'por_tipo': by_type}
    if direct:
        out['vinculos_indeterminados'] = uncertain
        out['parejas_indeterminadas'] = unclear_couples
    return out


def private_requested(argv):
    for arg in argv:
        name = arg.split('=', 1)[0]
        if len(name) > 2 and name.startswith('--'):
            if any(flag.startswith(name) for flag in PRIVATE_FLAGS):
                return True
    return False


class _PrivateParser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, PRIVATE_ERROR + '\n')


def private_main(argv):
    parser = _PrivateParser(prog='gwt-check documentos', allow_abbrev=False)
    arguments(parser)
    return run(parser.parse_args(argv))


def arguments(parser):
    parser.add_argument('volcado')
    parser.add_argument('--directos', metavar='ID', help='include this person and the ancestors reachable through unambiguous birth links recorded in the dump; the traversal is not proof of filiation')
    parser.add_argument('--evidencia', help='local human-reviewed evidence manifest')
    parser.add_argument('--estadisticas-privadas', action='store_true',
                        help='emit aggregate counts only, including private objects from an already scoped local export')
    parser.add_argument('--volcado-autorizado', action='store_true',
                        help='declare operator-checked scope; the command does not verify authorization or separate trees')


def run(args):
    try:
        if args.directos is not None and not args.directos.strip():
            raise ValueError('an empty supplied root must not widen the scope')
        if args.estadisticas_privadas != args.volcado_autorizado:
            raise ValueError('private statistics require explicit scoped input')
        if args.estadisticas_privadas:
            raw = _bounded_input(args.volcado, DUMP_LIMIT)
            payload = _unpack(raw, DUMP_LIMIT).decode('utf-8')
            _check_depth(payload)
        else:
            raw = Path(args.volcado).read_bytes()
            payload = gzip.decompress(raw) if raw.startswith(b'\x1f\x8b') else raw
        digest = hashlib.sha256(raw).hexdigest()
        out = report(_document_tree(payload), args.directos,
                     evidence(args.evidencia, digest, args.estadisticas_privadas),
                     private_counts=args.estadisticas_privadas)
    except (OSError, ValueError, EOFError, zlib.error, BadInput, KeyError, TypeError, RecursionError, MemoryError):
        print(PRIVATE_ERROR if args.estadisticas_privadas or args.volcado_autorizado else
              'gwt-check documentos: volcado o evidencia no válidos', file=sys.stderr)
        return 2
    print(json.dumps(out, ensure_ascii=False))
    return 0
