"""Offline, read-only notice of what changed in a tree between two dumps: counts per kind of object, the Gramps ids
of added and removed people, and the birth and death years that moved. Names are never printed and people who could
be living are only counted, never listed with dates. The same holds for anyone private, conflict-tagged or not known
deceased in either dump that has them."""
from collections import defaultdict
import json
import re
import gwt_report as R
import gwt_estimated_years as E
import gwt_pedigree_reports as P


def _unique_fields(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError('duplicate JSON field')
    return obj


def load_changes(path):
    """Inspect all rows before indexing handles, without changing other report readers."""
    try:
        data = R.read_json(R.local_path(path), object_pairs_hook=_unique_fields)
        objects = R.classes_of(path, data)
        view, duplicate_handles, duplicate_ids = {}, {}, set()
        for kind in R.CLASSES.values():
            rows = objects.get(kind, [])
            if not isinstance(rows, list):
                raise ValueError('invalid record list')
            seen, duplicates = {}, set()
            for row in rows:
                if not isinstance(row, dict) or not isinstance(h := row.get('handle'), str) or not h:
                    raise ValueError('invalid record handle')
                if h in seen:
                    duplicates.add(h)
                else:
                    seen[h] = row
            if kind == 'people':
                duplicate_ids = {key for row in rows if row['handle'] in duplicates
                                 and (key := public_id(row)) is not None}
            for h in duplicates:
                seen[h] = {'handle': h, '_ambiguous': True}
            view[kind] = seen
            duplicate_handles[kind] = duplicates
        view['_ambiguous'] = duplicate_handles
        view['_blocked_ids'] = duplicate_ids
        return view
    except (OSError, EOFError, ValueError, RecursionError, R.BadInput) as exc:
        raise R.BadInput('invalid or unreadable changes input') from exc


def counts(old, new, kind):
    a, b = set(old[kind]), set(new[kind])
    changed = sum(1 for h in a & b if old[kind][h] != new[kind][h])
    return dict(added=len(b - a), removed=len(a - b), changed=changed)


def conflicting(T, obj):
    tags = obj.get('tag_list', [])
    ambiguous = T.get('_ambiguous', {}).get('tags', ())
    return (not isinstance(tags, list)
            or any(not isinstance(t, str) or t in ambiguous or not isinstance(T['tags'].get(t), dict)
                   or not isinstance(R.text_of(T['tags'][t].get('name')), str) for t in tags)
            or P.conflicted(T, obj))


def vital_view(T, person):
    """Visible, coherent own vital facts only, or None when the person cannot be listed."""
    refs = person.get('event_ref_list', [])
    if not isinstance(refs, list):
        return None
    facts = []
    for ref in refs:
        if not isinstance(ref, dict) or not isinstance(ref.get('ref'), str):
            return None
        if ref.get('role', 'Primary') != 'Primary':
            continue
        event = T['events'].get(ref['ref'])
        if not isinstance(event, dict) or ref['ref'] in T.get('_ambiguous', {}).get('events', ()):
            return None
        kind = R.text_of(event.get('type'))
        if kind not in ('Birth', 'Death') + E.BURIAL_TYPES:
            continue
        if not (E.visible(ref, False) and E.visible(event, False)) or conflicting(T, event) or conflicting(T, ref):
            return None
        facts.append((kind, R.year_of(event)))
    return facts


def eligible(T, person):
    """One dump allows listing this person only when its own public evidence agrees."""
    if not E.visible(person, False) or person.get('living', False) is not False or conflicting(T, person):
        return False
    facts = vital_view(T, person)
    if facts is None:
        return False
    births = {year for kind, year in facts if kind == 'Birth' and year}
    deaths = {year for kind, year in facts if kind == 'Death' and year}
    ends = {year for kind, year in facts if kind in ('Death',) + E.BURIAL_TYPES and year}
    if len(births) > 1 or len(deaths) > 1 or (births and ends and max(births) > min(ends)):
        return False
    return any(kind in ('Death',) + E.BURIAL_TYPES for kind, _ in facts) or any(year <= 1900 for year in births)


def public_id(person):
    key = person.get('gramps_id')
    return key if isinstance(key, str) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,79}', key) else None


def flags(T):
    ids = {}
    for person in T['people'].values():
        key = public_id(person)
        if key is not None:
            ids[key] = key not in ids and eligible(T, person)
    return ids


def linked_private_ids(old, new, blocked):
    """Hold every ID tied to uncertain identity by any handle or ID in either dump."""
    links = defaultdict(set)
    pending = [('id', key) for key in blocked if key is not None]
    for tree in (old, new):
        for handle, person in tree['people'].items():
            h = ('handle', handle)
            key = public_id(person)
            if key is None:
                if not eligible(tree, person):
                    pending.append(h)
            else:
                k = ('id', key)
                links[h].add(k)
                links[k].add(h)
    visited = set()
    while pending:
        node = pending.pop()
        if node not in visited:
            visited.add(node)
            pending.extend(links[node] - visited)
    return {value for kind, value in visited if kind == 'id'}


def year_moves(old, new, allowed):
    """Deceased people whose birth or death year differs: (id, field, before, after)."""
    moves = []
    for handle, person in new['people'].items():
        before = old['people'].get(handle)
        key = public_id(person)
        if not before or public_id(before) != key or key not in allowed:
            continue
        a = {k: y for k, y in vital_view(old, before) if y}
        b = {k: y for k, y in vital_view(new, person) if y}
        for kind in ('Birth', 'Death'):
            was, now = a.get(kind), b.get(kind)
            if was != now:
                moves.append(dict(person=key, field=kind, before=was, after=now))
    return sorted(moves, key=lambda m: (m['person'], m['field']))


def ids(T, handles, allowed):
    return sorted(key for h in handles if (key := public_id(T['people'][h])) in allowed)


def report(old, new):
    a, b = set(old['people']), set(new['people'])
    old_flags, new_flags = flags(old), flags(new)
    blocked = old.get('_blocked_ids', set()) | new.get('_blocked_ids', set())
    blocked |= {key for key, permitted in old_flags.items() if not permitted}
    blocked |= {key for key, permitted in new_flags.items() if not permitted}
    blocked = linked_private_ids(old, new, blocked)
    allowed = {key for key in old_flags.keys() | new_flags.keys() if key not in blocked}
    added, removed = ids(new, b - a, allowed), ids(old, a - b, allowed)
    return dict(schema_version=1, scope='changes between two dumps; ids only, no names, sensitive people only counted',
                counts={kind: counts(old, new, kind) for kind in R.CLASSES.values()},
                people_added_deceased=added, people_added_other=len(b - a) - len(added),
                people_removed=removed, people_removed_other=len(a - b) - len(removed),
                year_moves=year_moves(old, new, allowed))


def run(args):
    print(json.dumps(report(load_changes(args.old), load_changes(args.new)), ensure_ascii=False, indent=2))
    return 0
