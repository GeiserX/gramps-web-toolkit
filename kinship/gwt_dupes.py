#!/usr/bin/env python3
"""gwt-dupes: pairs of people in a dump that may be the same person entered twice. Offline and read-only: it reads a
`gwt-check` dump and prints candidates, it never merges, edits or contacts anything. Ids only, no names, no living people.

  gwt-dupes --dump dump.json[.gz] [--years 3] [--json]

Two people are a candidate pair when all of these hold:
  - the same first given name and the same first surname, compared without case or accents and without the particles
    de, del, la, las, los, y, e (so "de Quarvan de Ostrel" and "Quarvan" match; a second surname is not compared);
  - birth or baptism years at most --years apart (default 3). When one of the two has no year, the pair needs two links;
  - not brothers or sisters: they do not share a parent family;
  - at least one link (two when a year is missing) from this list:
      spouse      the same spouse id in both, or spouses with the same first name and surname
      child       the same child id in both, or children with the same first name and surname born at most one year apart
      parents     the same father id or the same mother id in two different parent families
A pair is a place to look, not a finding: a father and a son can share a name, so can two cousins. Nothing here is a fact
until the acts are read, and homonyms are never unified by this tool. Merging is for whoever owns the tree.
A person with no events, a private person without a death and without a birth before 1900, or a person born in 1900
or later with no death is taken as living and never listed.

Output: a TSV header and one row per pair (id_a, id_b, year_a, year_b, links), or JSON with --json.
Exit 0 when at least one pair is listed, 1 when there is none, 2 on bad input."""
import argparse, json, os, sys

HERE = os.path.dirname(os.path.realpath(__file__))
sys.path.insert(0, HERE)
import gwt_siblings as sib

PARTICLES = {'de', 'del', 'la', 'las', 'los', 'y', 'e'}
COLUMNS = ('id_a', 'id_b', 'year_a', 'year_b', 'links')


def name_key(person):
    """(first given name, surnames) folded, or None when the person has no usable name."""
    name = (person or {}).get('primary_name') or {}
    first = sib.fold(name.get('first_name')).split()
    words = sib.fold(' '.join(str(s.get('surname') or '') for s in name.get('surname_list') or [])).split()
    words = [w for w in words if w not in PARTICLES]
    return (first[0], words[0]) if first and words else None


def parent_ids(tree, pid):
    """[(family handle, father id, mother id)] of the parent families of a person."""
    out = []
    for handle in tree.people[pid].get('parent_family_list') or []:
        fam = tree.families.get(handle) or {}
        out.append((handle, tree.by_handle.get(fam.get('father_handle') or ''), tree.by_handle.get(fam.get('mother_handle') or '')))
    return out


def spouses(tree, pid):
    out = set()
    for fam in tree.spouse_families(tree.people[pid]):
        for key in ('father_handle', 'mother_handle'):
            other = tree.by_handle.get(fam.get(key) or '')
            if other and other != pid:
                out.add(other)
    return out


def children(tree, pid):
    out = set()
    for fam in tree.spouse_families(tree.people[pid]):
        for ref in fam.get('child_ref_list') or []:
            kid = tree.by_handle.get(ref.get('ref'))
            if kid:
                out.add(kid)
    return out


def links(tree, a, b):
    """The list of link names between two people, in a fixed order."""
    found = []
    sa, sb = spouses(tree, a), spouses(tree, b)
    if sa & sb or ({name_key(tree.people[x]) for x in sa} & {name_key(tree.people[x]) for x in sb}) - {None}:
        found.append('spouse')
    ca, cb = children(tree, a), children(tree, b)
    same_kid = bool(ca & cb)
    if not same_kid:
        for x in ca:
            for y in cb:
                kx, ky = name_key(tree.people[x]), name_key(tree.people[y])
                bx, by = tree.birth_year(tree.people[x]), tree.birth_year(tree.people[y])
                if kx and kx == ky and bx and by and abs(bx - by) <= 1:
                    same_kid = True
    if same_kid:
        found.append('child')
    pa, pb = parent_ids(tree, a), parent_ids(tree, b)
    for ha, fa, ma in pa:
        for hb, fb, mb in pb:
            if ha != hb and ((fa and fa == fb) or (ma and ma == mb)):
                if 'parents' not in found:
                    found.append('parents')
    return found


def share_family(tree, a, b):
    return bool({h for h, _, _ in parent_ids(tree, a)} & {h for h, _, _ in parent_ids(tree, b)})


def validate_tree(tree):
    """Reject malformed nested event dates before candidate processing."""
    for handle, event in tree.events.items():
        date = event.get('date')
        if date is not None and not isinstance(date, dict):
            raise ValueError(f'event {handle}: invalid date')
        if isinstance(date, dict) and date.get('dateval') is not None and not isinstance(date['dateval'], list):
            raise ValueError(f'event {handle}: invalid dateval')


def pairs(tree, years=3):
    """[(id_a, id_b, year_a, year_b, [links])] sorted by id, for the candidate pairs of the tree."""
    validate_tree(tree)
    blocks = {}
    for pid, person in tree.people.items():
        key = name_key(person)
        if key and not tree.living(person):
            blocks.setdefault(key, []).append(pid)
    out = []
    for ids in blocks.values():
        ids = sorted(ids)
        for i, a in enumerate(ids):
            for b in ids[i + 1:]:
                ya, yb = tree.birth_year(tree.people[a]), tree.birth_year(tree.people[b])
                if ya and yb and abs(ya - yb) > years:
                    continue
                if share_family(tree, a, b):
                    continue
                found = links(tree, a, b)
                if len(found) >= (1 if ya and yb else 2):
                    out.append((a, b, ya, yb, found))
    return sorted(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description='Candidate duplicate people in a dump (ids only, nothing is merged).')
    ap.add_argument('--dump', required=True, help='a gwt-check dump, .json or .json.gz')
    ap.add_argument('--years', type=int, default=3, help='largest gap in years between the two births (default 3)')
    ap.add_argument('--json', action='store_true', help='print JSON instead of a TSV')
    args = ap.parse_args(argv)
    if args.years < 0:
        print('gwt-dupes: --years must be 0 or more', file=sys.stderr)
        return 2
    try:
        tree = sib.Tree(sib.load_dump(args.dump))
        found = pairs(tree, args.years)
    except (OSError, ValueError, KeyError) as exc:
        print(f'gwt-dupes: {exc}', file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps([dict(zip(COLUMNS, (a, b, ya, yb, ','.join(l)))) for a, b, ya, yb, l in found], indent=2))
    else:
        print('\t'.join(COLUMNS))
        for a, b, ya, yb, l in found:
            print('\t'.join((a, b, str(ya or ''), str(yb or ''), ','.join(l))))
    print(f'gwt-dupes: {len(found)} candidate pair(s); none is a fact until the acts are read', file=sys.stderr)
    return 0 if found else 1


if __name__ == '__main__':
    sys.exit(main())
