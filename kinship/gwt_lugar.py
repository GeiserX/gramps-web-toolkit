#!/usr/bin/env python3
"""gwt-lugar: a probable birthplace for the direct ancestors who have none. A direct ancestor with no place of birth
or baptism cannot be matched to a book, so gwt-siblings has nothing to look in. This reads a `gwt-check` dump and, for
each such ancestor, counts the places where the children, the spouses and the brothers and sisters already in the tree
were born or baptised, and prints the places with their support. Offline and read-only; it writes nothing and never
changes the tree. Ids only (plus the place names the dump already holds); possibly living people are skipped, as a
subject and as support.

  gwt-lugar --dump dump.json[.gz] --root I0001 [--max-gen 30] [--json]

Every row is an indicio, not a fact: a child's place says where the parent lived when the child was born, a spouse's
place says where the other half came from, and only a brother or sister's place says much about the birthplace.
Exit 0 when at least one place is printed, 1 when none, 2 on bad input."""
import argparse, json, sys
from gwt_siblings import Tree, own_refs, direct_ancestors, fold, load_dump, _s

BIRTHS = ('Birth', 'Baptism', 'Christening')
SOURCES = ('hijo', 'conyuge', 'hermano')


def place_name(places, event):
    """The name of the place of an event, or ''."""
    place = places.get((event or {}).get('place') or '') or {}
    name = place.get('name')
    return ((name.get('value') if isinstance(name, dict) else name) or place.get('title') or '').strip()


def birth_place(tree, places, person):
    """The place of the first birth, baptism or christening of the person that names one, or ''."""
    for ref in own_refs(person):
        event = tree.events.get(ref.get('ref'))
        if event and _s(event.get('type')) in BIRTHS and place_name(places, event):
            return place_name(places, event)
    return ''


def relatives(tree, pid):
    """[(source, id)] of the children, spouses and siblings of a person that the tree holds."""
    person = tree.people[pid]
    out = [('hermano', other) for other in tree.siblings(pid)]
    for family in tree.spouse_families(person):
        for key in ('father_handle', 'mother_handle'):
            other = tree.by_handle.get(family.get(key) or '')
            if other and other != pid:
                out.append(('conyuge', other))
        out += [('hijo', tree.by_handle[c['ref']]) for c in family.get('child_ref_list', []) if c.get('ref') in tree.by_handle]
    return out


def support(tree, places, pid):
    """{folded place: {'lugar': name, 'hijo': n, 'conyuge': n, 'hermano': n}} for one person."""
    found = {}
    for source, other in dict.fromkeys(relatives(tree, pid)):  # a spouse of two families is one spouse
        if tree.living(tree.people[other]):
            continue
        name = birth_place(tree, places, tree.people[other])
        if name:
            entry = found.setdefault(fold(name), {'lugar': name, **dict.fromkeys(SOURCES, 0)})
            entry[source] += 1
    return found


OLD_GEN = 6  # a direct this deep was born centuries ago: nobody is alive


def old_direct(tree, person, gen):
    """A direct with no event references at all, not even as a witness (and never a private one), at generation
    OLD_GEN or deeper is long dead: living() keeps it out only by doubt, so the puntas without a single event still
    get their hint. No
    date test: a year found along the family can belong to an ancestor of a living redacted person, so only
    the depth unholds, never a date."""
    if person.get('private') or person.get('event_ref_list'):
        return False
    return gen is not None and gen >= OLD_GEN


def rows_for(tree, places, root, max_gen):
    """[dict(person, gen, lugar, apoyos, fuentes)] for every direct ancestor with no place, best supported first."""
    out = []
    for pid, gen in sorted(direct_ancestors(tree, root, max_gen).items(), key=lambda kv: (kv[1], kv[0])):
        person = tree.people[pid]
        if tree.living(person) or birth_place(tree, places, person):
            if not old_direct(tree, person, gen) or birth_place(tree, places, person):
                continue  # living, or a place already known; an old direct with no events and no place is listed
        found = sorted(support(tree, places, pid).values(), key=lambda e: (-sum(e[s] for s in SOURCES), e['lugar']))
        for entry in found:
            out.append(dict(person=pid, gen=gen, lugar=entry['lugar'], apoyos=sum(entry[s] for s in SOURCES),
                            fuentes=';'.join(f'{s}:{entry[s]}' for s in SOURCES if entry[s])))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog='gwt-lugar', description=__doc__.split('\n\n')[0])
    ap.add_argument('--dump', required=True)
    ap.add_argument('--root', required=True, help='the person whose direct ancestors are read')
    ap.add_argument('--max-gen', type=int, default=30, help='how many generations to walk (default 30)')
    ap.add_argument('--json', action='store_true')
    args = ap.parse_args(argv)
    try:
        objs = load_dump(args.dump)
        tree = Tree(objs)
        if args.root not in tree.people:
            raise ValueError(f'{args.root} is not in the dump')
        if args.max_gen < 1:
            raise ValueError('--max-gen must be 1 or more')
    except (OSError, ValueError) as exc:
        print(f'gwt-lugar: {exc}', file=sys.stderr)
        return 2
    places = {p['handle']: p for p in objs.get('places', [])}
    rows = rows_for(tree, places, args.root, args.max_gen)
    if args.json:
        print(json.dumps(dict(indicio=True, rows=rows), indent=1))
    else:
        print('person\tgen\tlugar\tapoyos\tfuentes\tindicio')
        for row in rows:
            print(f"{row['person']}\t{row['gen']}\t{row['lugar']}\t{row['apoyos']}\t{row['fuentes']}\tindicio")
        print(f'# {len({r["person"] for r in rows})} ancestor(s) with a probable place', file=sys.stderr)
    return 0 if rows else 1


if __name__ == '__main__':
    sys.exit(main())
