#!/usr/bin/env python3
"""gwt-trees: plan per-person searches on the big shared trees, and judge the results, offline.

  gwt-trees plan --dump DUMP.json --persons I1,I2 [--sites geneanet,wikitree,myheritage,familysearch] [--max-variants N]
  gwt-trees verdict --plan PLAN.jsonl [--hits HITS.jsonl] [--wikitree I1-brin.json ...]

One JSON line per person, site and surname variant: the address or the fields of the search worth running for
that person on that site. Nothing is fetched: a person, or an agent a person directs at a person's pace, opens
each address, and the pages it saves come back to the toolkit (`gwt-geneanet compare`, `gwt-mh`, ...). The
surname variants are the ones of `gwt-geneanet variants`: the surname itself first, then one letter swap at a
time. A person marked private in the tree is never planned, and neither is one whose dump row has no `private`
key at all (in doubt, the row counts as private), nor one with a private name, surname or vital event. A person
with no death in the tree and no birth year, or a birth at most LIVING_YEARS ago (the shared rule of
`gwt_core.rules`), may be alive and is skipped by default, counted on the error output; a dated death counts
even when open-ended («after 1900»). `--include-possibly-living` plans them anyway, with `death_known`: false in
every row.
"""
import argparse, datetime, json, os, re, sys, urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
try:
    from gwt_core.rules import DateError, END_TYPES, Index, LIVING_YEARS, latest_year, read_date
    import gwt_novelty as nov
    import gwt_geneanet as gen
    import gwt_mh as mh
except ImportError:
    sys.path.insert(0, os.path.join(HERE, '..', 'core'))
    from gwt_core.rules import DateError, END_TYPES, Index, LIVING_YEARS, latest_year, read_date
    sys.path.insert(0, os.path.join(HERE, '..', 'novelty'))
    sys.path.insert(0, os.path.join(HERE, '..', 'geneanet'))
    sys.path.insert(0, os.path.join(HERE, '..', 'myheritage'))
    import gwt_novelty as nov
    import gwt_geneanet as gen
    import gwt_mh as mh

SITES = ('geneanet', 'wikitree', 'myheritage', 'familysearch')
PARTICLES = frozenset(('de', 'del', 'la', 'las', 'los', 'y', 'e', 'di', 'da', 'van', 'von', 'der', 'den'))
WT_FIELDS = 'Name,FirstName,LastNameAtBirth,BirthDate,BirthLocation,IsLiving'
GENEANET_NOTE = ('open the individuals search in a signed-in Geneanet session with these fields; save each '
                 'results page under the variant name and read the pages with gwt-geneanet compare')
FAMILYSEARCH_NOTE = ('the FamilySearch family tree is searched by hand: its robots.txt keeps /tree/ away from '
                     'robots, so search this name and year in the signed-in tree search, at a person\'s pace')
YEAR = re.compile(r'(\d{4})')
YEAR_SLACK = 2


def load_tree(path):
    """A gwt-check dump or a gwt-apply snapshot as a core index; anything else is a ValueError."""
    d = nov.load(path)
    objs = d.get('objects') if isinstance(d, dict) else None
    if not isinstance(objs, dict) or not (objs.get('people') or objs.get('Person')):
        raise ValueError(path + ': not a gwt-check dump (no objects.people)')
    return Index(objs)


def _summary_year(summary):
    """Read a display date only if it has a known upper bound."""
    if not isinstance(summary, dict):
        return None
    try:
        return latest_year(read_date(summary.get('date'))) or None
    except DateError:
        return None


def _summary_dated(summary):
    """True when a display summary carries a readable date with a year, open-ended ones («after 1900») included:
    a dated death of the person's own is recorded, whatever its upper bound."""
    if not isinstance(summary, dict):
        return False
    try:
        dateval = read_date(summary.get('date')).get('dateval') or []
    except DateError:
        return False
    return len(dateval) > 2 and bool(dateval[2])


def _private_surname(p):
    """A private surname entry hides the name, even when the name itself is public."""
    surnames = (p.get('primary_name') or {}).get('surname_list') or []
    return any(isinstance(s, dict) and s.get('private') for s in surnames)


def _private_vitals(tree, p):
    # A private event can also appear in the display summary, without its privacy flag.
    for summary in (p.get('birth'), p.get('death')):
        if isinstance(summary, dict) and summary.get('private'):
            return True
    for ref in p.get('event_ref_list') or []:
        event = tree.events.get(ref.get('ref')) or {}
        kind = event.get('type')
        if isinstance(kind, dict):
            kind = kind.get('string')
        if kind in END_TYPES or kind == 'Birth':
            if ref.get('private') or event.get('private'):
                return True
    return False


def _vitals(tree, p):
    """Prefer primary event references over display summaries. A witness owns neither event."""
    births = tree.own_events(p, {'Birth'})
    deaths = tree.own_events(p, END_TYPES)
    if births:
        year = max(y for _, y, _ in births) if all(y for _, y, _ in births) else None
    else:
        year = _summary_year(p.get('birth'))
    return year, bool(deaths or _summary_dated(p.get('death')))


def person_name(p):
    """The (given, surname) of the primary name, or of the display name when there is no primary name."""
    pn = p.get('primary_name') or {}
    given, sur = pn.get('first_name') or '', ' '.join(s.get('surname') or '' for s in pn.get('surname_list') or [])
    if not (given or sur):
        sur, _, given = (p.get('name_display') or '').partition(',')
    return given.strip(), sur.strip()


def surname_words(p):
    """Each surname word worth searching, in tree order, no particle and no repeat. A Spanish compound
    surname searches every one of its surnames, never only the last."""
    pn = p.get('primary_name') or {}
    words = [w for s in pn.get('surname_list', []) or [] for w in (s.get('surname') or '').split()]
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
    no birth year or a birth at most LIVING_YEARS ago."""
    by, dead = _vitals(tree, p)
    return not dead and (by is None or by >= _this_year() - LIVING_YEARS)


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
        q.append(('BirthDate', str(year)))
    return 'https://api.wikitree.com/api.php?' + urllib.parse.urlencode(q)


def plan_rows(tree, p, sites, limit):
    """One row per site and spelling for a person, or None when the person has no surname."""
    given, sur = person_name(p)
    surnames = surname_words(p)
    if not surnames:
        return None
    year, dead = _vitals(tree, p)
    place = birth_place(p)
    base = {'person': p['gramps_id'], 'name': (given + ' ' + sur).strip(), 'given': given,
            'surnames': surnames, 'birth_year': year, 'death_known': dead}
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


def _fold(s):
    return nov.strip_accents(str(s or '')).lower()


def _year_of(v):
    if type(v) is int:  # a year read_wikitree or a plan already parsed, 999 included; never a bool
        return v if v > 0 else None
    m = YEAR.search(str(v or ''))
    return int(m.group(1)) if m else None


def _word_list(s):
    """The folded words of a name worth comparing, in order and with repeats: no particle and no one-letter
    word, so a shared 'de la' never makes two different people match."""
    return [w for w in _fold(s).split() if len(w) >= 2 and w not in PARTICLES]


def _name_words(s):
    return set(_word_list(s))


def name_verdict(person, hit_name):
    """'strong', 'weak' or 'different': how the hit's name stands against the person's. Strong needs at
    least two comparable words in the hit, the given name (its first word) and one of the real surnames
    the plan row carries from the tree, each matched by its own word of the hit in either order: one
    «Rosa» never stands for both the given name and the surname. A particle, a one-letter word or a
    second given name never counts as a surname. A hit that shares some word but falls short of that
    is weak: it never rises to same, whatever the year says."""
    pw, hw = _name_words(person.get('name')), _name_words(hit_name)
    if not pw or not hw or pw.isdisjoint(hw):
        return 'different'
    gparts = _fold(person.get('given')).split()
    given = gparts[0] if gparts else ''
    surnames = _name_words(' '.join(str(w) for w in person.get('surnames') or []))
    words = _word_list(hit_name)
    at_given = [i for i, w in enumerate(words) if w == given]
    at_surname = [i for i, w in enumerate(words) if w in surnames]
    if any(i != j for i in at_given for j in at_surname):
        return 'strong'
    return 'weak'


def hit_verdict(person, hit):
    """'same', 'doubtful' or 'different' for one hit against the person the plan row describes. Same needs a
    strong name, a birth year off by at most YEAR_SLACK on both sides, and places that do not contradict (a
    place on both sides that neither contains the other turns a same into a doubtful). A weak name, a missing
    year or a wider gap is doubtful; a name with no word in common is a different person."""
    nv = name_verdict(person, hit.get('name'))
    if nv == 'different':
        return 'different'
    py, hy = person.get('birth_year'), _year_of(hit.get('birth_year'))
    if py is None or hy is None or abs(py - hy) > YEAR_SLACK:
        return 'doubtful'
    pp, hp = _fold(person.get('place')), _fold(hit.get('place'))
    if pp and hp and pp not in hp and hp not in pp:
        return 'doubtful'
    return 'same' if nv == 'strong' else 'doubtful'


def _living(v):
    """True only for the values the WikiTree API uses for a living profile: 1, True, '1' or 'true'. A 0, a
    '0' or a missing key is not living: a string '0' must never drop a profile."""
    if isinstance(v, str):
        return v.strip().lower() in ('1', 'true')
    return v is True or v == 1


def read_hits(path):
    """The hits JSONL: one line per hit, with person, site, name, and optionally birth_year, place, url."""
    out = []
    with open(path, encoding='utf-8') as f:
        for i, line in enumerate(f, 1):
            if not line.strip():
                continue
            h = json.loads(line)
            if not isinstance(h, dict) or not h.get('person') or not h.get('name'):
                raise ValueError(path + ': line %d is not a hit (needs person and name)' % i)
            if not isinstance(h['person'], str) or not isinstance(h['name'], str):
                raise ValueError(path + ': line %d has invalid hit fields' % i)
            if not _living(h.get('IsLiving')):
                out.append(h)
    return out


def read_wikitree(path):
    """One hit per match of a saved searchPerson response, named <person>-<variant>.json. A living profile
    is dropped, never matched."""
    stem = os.path.splitext(os.path.basename(path))[0]
    person, _, variant = stem.partition('-')
    if not person or not variant:
        raise ValueError(path + ': name it <person>-<variant>.json so the hit knows who was searched')
    with open(path, encoding='utf-8') as f:
        doc = json.load(f)
    doc = doc[0] if isinstance(doc, list) and doc else doc
    matches = doc.get('matches') if isinstance(doc, dict) else None
    if not isinstance(matches, list):
        raise ValueError(path + ': not a saved searchPerson response (no matches list)')
    out = []
    for m in matches:
        if not isinstance(m, dict):
            raise ValueError(path + ': invalid searchPerson match')
        if _living(m.get('IsLiving')):
            continue
        parts = (m.get('FirstName') or '', m.get('LastNameAtBirth') or '')
        if not all(isinstance(x, str) for x in parts):
            raise ValueError(path + ': invalid searchPerson name')
        name = ' '.join(x for x in parts if x)
        out.append({'person': person, 'site': 'wikitree', 'name': name,
                    'birth_year': _year_of(m.get('BirthDate')), 'place': m.get('BirthLocation', ''),
                    'url': 'https://www.wikitree.com/wiki/' + str(m.get('Name', ''))})
    return out


def cmd_verdict(a):
    if not a.hits and not a.wikitree:
        print('gwt-trees: nothing to judge: pass --hits or --wikitree (an empty answer says nobody searched)', file=sys.stderr)
        return 2
    persons = {}
    with open(a.plan, encoding='utf-8') as f:
        for line in f:
            if not line.strip():
                continue
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError(a.plan + ': invalid plan row')
            if 'given' not in row or 'surnames' not in row:
                print('gwt-trees: ' + a.plan + ' has no given/surnames fields: print the plan again with this version',
                      file=sys.stderr)
                return 2
            pid = row.get('person')
            if (not isinstance(pid, str) or not pid or not isinstance(row['given'], str)
                    or not isinstance(row['surnames'], list) or not all(isinstance(w, str) for w in row['surnames'])
                    or (row.get('birth_year') is not None and type(row['birth_year']) is not int)):
                raise ValueError(a.plan + ': invalid plan fields')
            persons.setdefault(pid, row)
    try:
        hits = read_hits(a.hits) if a.hits else []
        for path in a.wikitree or []:
            hits.extend(read_wikitree(path))
    except (OSError, ValueError) as e:
        print('gwt-trees: ' + str(e), file=sys.stderr)
        return 2
    by_person = {}
    for h in hits:
        pid = h['person']
        if pid not in persons:
            print('gwt-trees: hit for ' + str(pid) + ', which is not in the plan', file=sys.stderr)
            return 2
        by_person.setdefault(pid, []).append(h)
    counts = {'consta': 0, 'dudoso': 0, 'nuevo': 0}
    for pid in persons:
        same, doubtful = [], []
        for h in by_person.get(pid, []):
            v = hit_verdict(persons[pid], h)
            if v == 'same':
                same.append(h.get('url') or h.get('name'))
            elif v == 'doubtful':
                doubtful.append(h.get('url') or h.get('name'))
        verdict = 'consta' if same else ('dudoso' if doubtful else 'nuevo')
        counts[verdict] += 1
        print(json.dumps({'person': pid, 'name': persons[pid].get('name', ''), 'verdict': verdict,
                          'same': same, 'doubtful': doubtful}, ensure_ascii=False))
    print('gwt-trees: %d consta, %d dudoso, %d nuevo' % (counts['consta'], counts['dudoso'], counts['nuevo']),
          file=sys.stderr)
    return 0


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
    by_id = {p['gramps_id']: p for p in tree.people.values() if p.get('gramps_id')}
    private = living = noname = 0
    for pid in [x.strip() for x in a.persons.split(',') if x.strip()]:
        p = by_id.get(pid)
        if p is None:
            print('gwt-trees: ' + pid + ' is not in the dump', file=sys.stderr)
            return 2
        if (p.get('private') is not False or (p.get('primary_name') or {}).get('private') or _private_surname(p)
                or _private_vitals(tree, p)):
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
    v = sub.add_parser('verdict', help='judge the saved results of the searches plan printed: consta, dudoso or nuevo per person')
    v.add_argument('--plan', required=True, help='the JSONL plan printed (its person rows)')
    v.add_argument('--hits', help='JSONL of the hits found, one per line: person, site, name, and optionally birth_year, place, url')
    v.add_argument('--wikitree', nargs='+', help='saved searchPerson responses, each named <person>-<variant>.json')
    v.set_defaults(fn=cmd_verdict)
    args = ap.parse_args(argv)
    try:
        return args.fn(args)
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print('gwt-trees: %s' % exc, file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
