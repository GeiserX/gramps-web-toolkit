"""Offline, read-only check of the old naming custom against a tree dump: the first son takes the name of the
father's father, the first daughter the father's mother, the second son the mother's father, the second daughter the
mother's mother. For each couple of deceased direct ancestors whose children all have a dated birth or baptism, it
says for each of the four slots whether a given name of the grandparent was given (match), was not (miss), or the
grandparent is not in the tree (predicted: the first name to search for). Only deceased children are read; a living
child in a slot leaves that slot unknown. Given names appear only for the predicted slots. Nothing is written."""
import json
import gwt_report as R
import gwt_estimated_years as E
import gwt_pedigree_reports as P

SLOTS = (('father-father', 1, 'father', 'father_handle'), ('father-mother', 0, 'father', 'mother_handle'),
         ('mother-father', 1, 'mother', 'father_handle'), ('mother-mother', 0, 'mother', 'mother_handle'))
BIRTH = ('Birth',) + E.BAPTISM_TYPES
ORDINAL = {'father-father': 0, 'father-mother': 0, 'mother-father': 1, 'mother-mother': 1}


def given_words(person):
    return R.fold(R.text_of((person or {}).get('primary_name', {}).get('first_name'))).split()


def given(person):
    words = given_words(person)
    return words[0] if words else ''


def birth_key(event, year):
    """(year, month, day) of a birth or baptism, 0 for a part the date does not give. A date that is not a plain
    date (before, after, about, a range) or is not Gregorian orders no one: (0, 0, 0)."""
    d = event.get('date') or {}
    v = d.get('dateval') or []
    if d.get('modifier') or d.get('calendar'):
        return (0, 0, 0)  # "before 1850" may be 1830; a Julian day is not a Gregorian one
    exact = len(v) > 2 and all(isinstance(x, int) for x in v[:3])
    return (year, v[1], v[0]) if exact else (year, 0, 0)


def child_years(T, handles):
    """[((year, month, day), handle)] oldest first, or None when one child has no dated birth or baptism of its own."""
    out = []
    for h in handles:
        keys = [birth_key(e, y) for e, y in E.own_events(T, T['people'][h]) if y and R.text_of(e.get('type')) in BIRTH]
        if not keys:
            return None
        out.append((min([k for k in keys if k[0]] or keys), h))
    return sorted(out)


def born_before(a, b):
    """True or False when the dates order the two births, None when they cannot (same day, or a missing part)."""
    for x, y in zip(a, b):
        if not x or not y:
            return None
        if x != y:
            return x < y
    return None


def ordered_at(keys, same, k):
    """Whether the dates put same[k] at place k among the children of its sex, whatever the unknown parts."""
    child = same[k]
    order = [born_before(keys[o], keys[child]) for o in same if o != child]
    return None not in order and order.count(True) == k


def verdict(T, child, parent_handle, key, include_private):
    # A blocked or ambiguous grandparent is not a missing grandparent.
    slots, issues = P.ancestry(T, parent_handle, 1, include_private)
    slot = 2 if key == 'father_handle' else 3
    gp = slots.get(slot)
    if not gp or gp not in T['people']:
        if any(issue['slot'] == slot for issue in issues):
            return None
        return dict(result='predicted', given=given(T['people'][child]))
    if not P.deceased(T, T['people'][gp], include_private):
        return None
    if not include_private and T['people'][gp].get('primary_name', {}).get('private'):
        return None
    return dict(result='match' if set(given_words(T['people'][gp])) & set(given_words(T['people'][child])) else 'miss',
                grandparent=T['people'][gp].get('gramps_id', gp))


def slot_rows(T, family, kids, include_private):
    rows = []
    keys = {h: k for k, h in kids}
    unknown_sex = [h for _, h in kids if T['people'][h].get('gender') not in (0, 1)]
    for name, sex, side, key in SLOTS:
        same = [h for _, h in kids if T['people'][h].get('gender') == sex]
        if len(same) <= ORDINAL[name]:
            continue
        if not ordered_at(keys, same, ORDINAL[name]):
            continue  # two births the dates cannot order: the slot is unknown
        child = same[ORDINAL[name]]
        if any(born_before(keys[child], keys[h]) is not True for h in unknown_sex):
            continue  # a child of unknown sex born earlier, or not known to be later, may hold the slot
        if not P.deceased(T, T['people'][child], include_private):
            continue
        parent = family.get(side + '_handle')
        if not include_private and T['people'][child].get('primary_name', {}).get('private'):
            continue
        result = verdict(T, child, parent, key, include_private)
        if result:
            rows.append(dict(slot=name, child=R.gramps_id(T, child), **result))
    return rows


def families_of(T, slots, include_private):
    seen, out = set(), []
    for n, handle in sorted(slots.items()):
        parents = [slots.get(2 * n), slots.get(2 * n + 1)]
        if None in parents or parents[0] == parents[1]:
            continue
        for fam in T['people'][handle].get('parent_family_list') or []:
            f = T['families'].get(fam)
            if not f or fam in seen or (f.get('private') and not include_private) or P.conflicted(T, f):
                continue
            if [f.get('father_handle'), f.get('mother_handle')] != parents:
                continue
            if not any(c.get('ref') == handle for c in f.get('child_ref_list') or []):
                continue
            seen.add(fam)
            if all(p in T['people'] and P.deceased(T, T['people'][p], include_private) for p in parents):
                out.append(f)
    return out


def report(T, root, max_generation=12, include_private=False):
    slots, _ = P.ancestry(T, root, max_generation, include_private)
    view = E.report_view(T, include_private)
    couples, unordered = [], 0
    for f in families_of(T, slots, include_private):
        refs = f.get('child_ref_list') or []
        if any(c.get('ref') not in view['people'] or (c.get('private') and not include_private) or P.conflicted(T, c)
               for c in refs):
            continue  # Dropping a hidden or disputed child would shift every later ordinal.
        kids = child_years(view, [c['ref'] for c in refs])
        if kids is None:
            unordered += 1
            continue
        rows = slot_rows(T, f, kids, include_private)
        if rows:
            couples.append(dict(family=f.get('gramps_id', f.get('handle')), slots=rows))
    counts = {k: sum(1 for c in couples for r in c['slots'] if r['result'] == k) for k in ('match', 'miss', 'predicted')}
    return dict(schema_version=1, root=T['people'][root].get('gramps_id', root), couples_checked=len(couples),
                couples_children_without_dates=unordered, results=counts, couples=couples,
                scope='deceased couples of direct ancestors; given names only for predicted slots')


def run(args):
    T = R.load(R.local_path(args.dump))
    root = R.person_handle(T, args.root)
    print(json.dumps(report(T, root, args.max_generation, args.include_private_deceased), ensure_ascii=False, indent=2))
    return 0
