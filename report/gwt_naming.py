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


def child_years(T, handles):
    """[(year, handle)] oldest first, or None when one child has no dated birth or baptism of its own."""
    out = []
    for h in handles:
        years = E.dated(T, T['people'][h], BIRTH)
        if not years:
            return None
        out.append((min(years), h))
    return sorted(out)


def grandparent(T, parent_handle, key):
    """The father's or mother's own father or mother handle in the parent's first family of origin, or None."""
    families = T['people'].get(parent_handle or '', {}).get('parent_family_list') or []
    return T['families'].get(families[0], {}).get(key) if families else None


def verdict(T, child, parent_handle, key):
    gp = grandparent(T, parent_handle, key)
    if not gp or gp not in T['people']:
        return dict(result='predicted', given=given(T['people'][child]))
    return dict(result='match' if set(given_words(T['people'][gp])) & set(given_words(T['people'][child])) else 'miss',
                grandparent=T['people'][gp].get('gramps_id', gp))


def slot_rows(T, family, kids, include_private):
    rows = []
    for name, sex, side, key in SLOTS:
        same = [h for _, h in kids if T['people'][h].get('gender') == sex]
        if len(same) <= ORDINAL[name]:
            continue
        child = same[ORDINAL[name]]
        if not P.deceased(T, T['people'][child], include_private):
            continue
        parent = family.get(side + '_handle')
        rows.append(dict(slot=name, child=T['people'][child].get('gramps_id', child),
                         **verdict(T, child, parent, key)))
    return rows


def families_of(T, slots, include_private):
    seen, out = set(), []
    for _, handle in sorted(slots.items()):
        for fam in T['people'][handle].get('family_list', []):
            f = T['families'].get(fam)
            if not f or fam in seen:
                continue
            seen.add(fam)
            parents = [f.get('father_handle'), f.get('mother_handle')]
            if all(p in T['people'] and P.deceased(T, T['people'][p], include_private) for p in parents):
                out.append(f)
    return out


def report(T, root, max_generation=12, include_private=False):
    slots, _ = P.ancestry(T, root, max_generation, include_private)
    couples, unordered = [], 0
    for f in families_of(T, slots, include_private):
        kids = child_years(T, [c['ref'] for c in f.get('child_ref_list', []) if c.get('ref') in T['people']])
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
