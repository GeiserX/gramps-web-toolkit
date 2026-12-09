#!/usr/bin/env python3
"""gwt-trees: plan per-person searches on the big shared trees, offline.

  gwt-trees plan --dump DUMP.json --persons I1,I2 [--sites geneanet,wikitree,myheritage,familysearch] [--max-variants N]

One JSON line per person, site and surname variant: the address or the fields of the search worth running for
that person on that site. Nothing is fetched: a person, or an agent a person directs at a person's pace, opens
each address, and the pages it saves come back to the toolkit (`gwt-geneanet compare`, `gwt-mh`, ...). The
surname variants are the ones of `gwt-geneanet variants`: the surname itself first, then one letter swap at a
time. A person marked private in the tree is never planned, and neither is one whose dump row has no `private`
key at all: in doubt, the row counts as private. A person with no death in the tree and no birth year, or a birth
less than LIVING_YEARS ago (the shared rule of `gwt_core.rules`), may be alive and is skipped by default, counted
on the error output; `--include-possibly-living` plans them anyway, with `death_known`: false in every row.
"""
import argparse, datetime, json, os, sys, urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
try:
    import gwt_novelty as nov
    import gwt_geneanet as gen
    import gwt_mh as mh
except ImportError:
    sys.path.insert(0, os.path.join(HERE, '..', 'novelty'))
    sys.path.insert(0, os.path.join(HERE, '..', 'geneanet'))
    sys.path.insert(0, os.path.join(HERE, '..', 'myheritage'))
    import gwt_novelty as nov
    import gwt_geneanet as gen
    import gwt_mh as mh

# The value of gwt_core.rules.LIVING_YEARS: followed, not imported (rules.py needs Python 3.11 for tomllib).
LIVING_YEARS = 110

SITES = ('geneanet', 'wikitree', 'myheritage', 'familysearch')
PARTICLES = frozenset(('de', 'del', 'la', 'las', 'los', 'y', 'di', 'da', 'van', 'von', 'der', 'den'))
WT_FIELDS = 'Name,FirstName,LastNameAtBirth,BirthDate,BirthLocation,IsLiving'
GENEANET_NOTE = ('open the individuals search in a signed-in Geneanet session with these fields; save each '
                 'results page under the variant name and read the pages with gwt-geneanet compare')
FAMILYSEARCH_NOTE = ('the FamilySearch family tree is searched by hand: its robots.txt keeps /tree/ away from '
                     'robots, so search this name and year in the signed-in tree search, at a person\'s pace')


def load_tree(path):
    """A gwt-check dump or a gwt-apply snapshot as a novelty Tree; anything else is a ValueError."""
    d = nov.load(path)
    objs = d.get('objects') if isinstance(d, dict) else None
    if not isinstance(objs, dict) or not (objs.get('people') or objs.get('Person')):
        raise ValueError(path + ': not a gwt-check dump (no objects.people)')
    names = {'people': 'Person', 'families': 'Family', 'citations': 'Citation', 'notes': 'Note', 'events': 'Event'}
    g = lambda k: objs.get(k) or objs.get(names[k]) or []
    return nov.Tree(g('people'), g('families'), g('citations'), g('events'), g('notes'))


def person_name(p):
    """The (given, surname) of the primary name, or of the display name when there is no primary name."""
    pn = p.get('primary_name') or {}
    given, sur = pn.get('first_name', ''), ' '.join(s.get('surname', '') for s in pn.get('surname_list', []))
    if not (given or sur):
        sur, _, given = (p.get('name_display') or '').partition(',')
    return given.strip(), sur.strip()


def surname_words(p):
    """Each surname word worth searching, in tree order, no particle and no repeat. A Spanish compound
    surname searches every one of its surnames, never only the last."""
    pn = p.get('primary_name') or {}
    words = [w for s in pn.get('surname_list', []) or [] for w in str(s.get('surname', '')).split()]
    if not words:
        words = person_name(p)[1].split()
    out, seen = [], set()
    for w in words:
        key = nov.strip_accents(w).lower()
        if len(key) >= 2 and key not in PARTICLES and key not in seen:
            seen.add(key)
            out.append(w)
    return out


def _this_year():
    return datetime.date.today().year


def possibly_living(tree, p):
    """Following gwt_core.rules.possibly_living (LIVING_YEARS): no death of their own in the tree, and
    no birth year or a birth less than LIVING_YEARS ago."""
    if tree.death_year(p) is not None:
        return False
    by = tree.birth_year(p)
    return by is None or by > _this_year() - LIVING_YEARS


def birth_place(p):
    birth = p.get('birth')
    return (birth.get('place') or '') if isinstance(birth, dict) else ''


def wikitree_url(given, variant, year):
    """The public searchPerson API call for one spelling, as wikitree/wikitree.py builds it."""
    q = [('action', 'searchPerson'), ('fields', WT_FIELDS), ('limit', '20')]
    if given:
        q.append(('FirstName', given))
    q.append(('LastName', variant))
    if year:
        q.append(('DateOfBirth', str(year)))
    return 'https://api.wikitree.com/api.php?' + urllib.parse.urlencode(q)


def plan_rows(tree, p, sites, limit):
    """One row per site and spelling for a person, or None when the person has no surname."""
    given, sur = person_name(p)
    surnames = surname_words(p)
    if not surnames:
        return None
    year = tree.birth_year(p)
    place = birth_place(p)
    base = {'person': p['gramps_id'], 'name': (given + ' ' + sur).strip(), 'birth_year': year,
            'death_known': tree.death_year(p) is not None}
    if place:
        base['place'] = place
    out = []
    for site in sites:
        for w in surnames:
            for v in gen.variants(w, limit):
                row = dict(base, site=site, surname=w, variant=v)
                if site == 'wikitree':
                    row['url'] = wikitree_url(given, v, year)
                elif site == 'myheritage':
                    row['url'] = mh.search_url(given, (v,), by=year)
                elif site == 'geneanet':
                    row['query'] = {'given': given, 'surname': v}
                    if place:
                        row['query']['place'] = place
                    row['note'] = GENEANET_NOTE
                else:
                    row['query'] = {'given': given, 'surname': v, 'birth_year': year}
                    if place:
                        row['query']['place'] = place
                    row['note'] = FAMILYSEARCH_NOTE
                out.append(row)
    return out


def cmd_plan(a):
    sites = [s.strip() for s in a.sites.split(',') if s.strip()]
    bad = [s for s in sites if s not in SITES]
    if bad:
        print('gwt-trees: unknown site ' + ', '.join(bad) + ': one of ' + ', '.join(SITES), file=sys.stderr)
        return 2
    if a.max_variants < 1:
        print('gwt-trees: --max-variants is at least 1', file=sys.stderr)
        return 2
    tree = load_tree(a.dump)
    by_id = {p['gramps_id']: p for p in tree.people}
    private = living = noname = 0
    for pid in [x.strip() for x in a.persons.split(',') if x.strip()]:
        p = by_id.get(pid)
        if p is None:
            print('gwt-trees: ' + pid + ' is not in the dump', file=sys.stderr)
            return 2
        if p.get('private') is not False:
            private += 1
            continue
        if not a.include_possibly_living and possibly_living(tree, p):
            living += 1
            continue
        rows = plan_rows(tree, p, sites, a.max_variants)
        if rows is None:
            noname += 1
            continue
        for r in rows:
            print(json.dumps(r, ensure_ascii=False))
    if private:
        print('gwt-trees: %d private people skipped' % private, file=sys.stderr)
    if living:
        print('gwt-trees: %d possibly living people skipped (no death in the tree; --include-possibly-living plans them)' % living, file=sys.stderr)
    if noname:
        print('gwt-trees: %d people with no surname skipped' % noname, file=sys.stderr)
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog='gwt-trees', description=__doc__.split('\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('plan', help='the searches worth running for people of the tree, per site and spelling')
    p.add_argument('--dump', required=True, help='a gwt-check dump (or gwt-apply snapshot) JSON')
    p.add_argument('--persons', required=True, help='comma list of tree ids (I...)')
    p.add_argument('--sites', default=','.join(SITES), help='comma list, default all: ' + ', '.join(SITES))
    p.add_argument('--max-variants', type=int, default=40, help='at most this many spellings per surname (default 40)')
    p.add_argument('--include-possibly-living', action='store_true', help='also plan people with no death in the '
                   'tree who may be alive (default: they are skipped and counted)')
    p.set_defaults(fn=cmd_plan)
    args = ap.parse_args(argv)
    try:
        return args.fn(args)
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print('gwt-trees: %s' % exc, file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
