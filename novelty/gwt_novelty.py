#!/usr/bin/env python3
"""gwt-novelty: before a finding is reported, say whether the tree already has it.

Offline. Reads a tree dump (the JSON lists Gramps Web returns: people, families, citations, events, notes)
and a JSON Lines file of candidates, one per finding, and prints one verdict per candidate:

  present   the record id (ark) is already cited, or the same name with the same parents is in the tree
  possible  the same name is in the tree but nothing proves it is the same person (parents missing)
  conflict  the same name and parents are in the tree but a date, an age or the parents disagree
  new       nothing in the tree matches

A dump only holds what the account that downloaded it can see. Every run says so and counts the
private-flagged people it saw. It never writes anywhere and never merges anything.

Candidate fields (all optional except name): name, father, mother, year (baptism or birth year), ark,
place, death_year and age_at_death (to test a link to a person who died), note. When year_kind,
place_kind or death_year_kind is present, it names the source event; a named baptism/christening year is an
approximation, never a birth contradiction, and the age at death is then checked against the stored birth
year when the tree has one. Only a person's own birth and death count, never one they witnessed, and only when
stored as an exact date: a range, "about", "before", "after", estimated or calculated is never a contradiction.
A stored surname prefix ("La" of "La Fota") is part of the name.
"""
import argparse, functools, gzip, json, os, re, sys, unicodedata, zlib

_core = os.path.join(os.path.dirname(os.path.realpath(__file__)), '..', 'core')
if os.path.isdir(_core) and _core not in sys.path:
    sys.path.insert(0, _core)
from gwt_core.rules import load_locale

# Spelling variants that are the same name in old Spanish registers. The written form is always kept.
def _req(code, key):
    words = load_locale(code)['novelty'][key]
    if not words:
        raise ValueError(f'locale {code!r} has empty novelty.{key}')
    return words


@functools.lru_cache(maxsize=8)
def _build_rules(_loader):
    fold_pairs = tuple((a, b) for a, b in _req('es', 'name_fold'))
    particles_rx = re.compile(r'\b(' + '|'.join(re.escape(w) for w in _req('es', 'name_particles')) + r')\b')
    join_particles = tuple(w.lower() for w in _req('es', 'name_join_particles'))
    join_rx = re.compile(r'(?i)\b(' + '|'.join(re.escape(w) for w in join_particles) + r')\s+(?=\w)')
    # A stored date written as a range, "about", "before", "after", estimated or calculated is not an exact year.
    qualifiers = _req('en', 'date_qualifiers')
    qualified_rx = re.compile(r'(?i)\b(?:' + '|'.join(re.escape(w) for w in qualifiers) + r')\b|\d{4}\D+\d{4}')
    return {
        '_FOLD': fold_pairs,
        '_PARTICLES_RX': particles_rx,
        '_JOIN_PARTICLES': join_particles,
        '_JOIN_PARTICLES_RX': join_rx,
        '_QUALIFIED': qualified_rx,
    }


def _rules():
    return _build_rules(load_locale)


_LAZY_ATTRS = ('_FOLD', '_PARTICLES_RX', '_JOIN_PARTICLES', '_JOIN_PARTICLES_RX', '_QUALIFIED')


def __getattr__(name):
    if name in _LAZY_ATTRS:
        return _rules()[name]
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__():
    return sorted(set(globals()) | set(_LAZY_ATTRS))


def strip_accents(s):
    return ''.join(c for c in unicodedata.normalize('NFD', s) if unicodedata.category(c) != 'Mn')


def name_key(s):
    """Fold case, accents, spacing and the usual old-register spelling swaps (Corvelan/Corbelan, La Fota/Lafota)."""
    r = _rules()
    join_particles = r['_JOIN_PARTICLES']
    s = strip_accents(str(s or '')).lower()
    s = re.sub(r'[^a-z ]', ' ', s)
    s = r['_PARTICLES_RX'].sub(lambda m: m.group(0) if m.group(0) in join_particles else '', s)
    for p in join_particles:
        s = s.replace(f' {p} ', f' {p}')
    s = s.replace(' ', '')
    for a, b in r['_FOLD']:
        s = s.replace(a, b)
    return re.sub(r'(.)\1+', r'\1', s)


ARK_ID = re.compile(r'(?<![\w-])([0-9A-Z]{3,5}-[0-9A-Z]{3,5})(?![\w-])')


def _ark_id(s):
    m = ARK_ID.search(str(s or ''))
    return m.group(1) if m else ''


def _exact(date):
    """False for a stored date that is a range or qualified (a modifier or a quality in Gramps' date object)."""
    if isinstance(date, dict):
        return not date.get('modifier') and not date.get('quality')
    return not _rules()['_QUALIFIED'].search(str(date or ''))


def _year(v):
    m = re.search(r'(\d{4})', str(v or ''))
    return int(m.group(1)) if m else None


def _surnames(name):
    """The surname words of a stored name, each with its prefix ("La" of "La Fota")."""
    return ' '.join(' '.join(w for w in (s.get('prefix', ''), s.get('surname', '')) if w)
                    for s in name.get('surname_list', []))


def _person_names(p):
    """All the (given, surname-words) forms a person is stored under, in either dump shape."""
    forms = []
    pn = p.get('primary_name') or {}
    if pn:
        given = pn.get('first_name', '')
        forms.append((given, _surnames(pn)))
    if p.get('name_display') or p.get('name_given'):
        forms.append((p.get('name_given', ''), p.get('name_surname', '')))
        if p.get('name_display') and not p.get('name_given'):
            sur, _, giv = p['name_display'].partition(',')
            forms.append((giv.strip(), sur.strip()))
    for a in p.get('alternate_names', []) or []:
        forms.append((a.get('first_name', ''), _surnames(a)))
    return [(g, s) for g, s in forms if g or s]


def _full_keys(p):
    return {name_key(g + ' ' + s) for g, s in _person_names(p)}


def _tokens(s):
    """The folded words of a name; joining particles (Spanish "la") stay joined to the next word, as in
    name_key, so "La Fota" and "Lafota" are one word."""
    s = _rules()['_JOIN_PARTICLES_RX'].sub(lambda m: m.group(1).lower(), str(s or ''))
    return {name_key(w) for w in re.split(r'[\s,]+', s) if name_key(w)}


def _parent_match(cand, p):
    """A parent named in a record matches a stored person when every word of it is among the person's
    words, so "Pedro Corvelan" matches a stored "Joseph Pedro Corbelan" (a second given name is not a conflict)."""
    ct = _tokens(cand)
    return bool(ct) and any(ct <= _tokens(g + ' ' + s) for g, s in _person_names(p))


def _cand_keys(name):
    name = str(name or '')
    keys = {name_key(name)}
    if ',' in name:
        sur, _, giv = name.partition(',')
        keys.add(name_key(giv + ' ' + sur))
    return keys


def load(path):
    """A JSON list, or {data: [...]}; gzip is told by its first two bytes, not by the name."""
    with open(path, 'rb') as f:
        raw = f.read()
    if raw[:2] == b'\x1f\x8b':
        raw = gzip.decompress(raw)
    d = json.loads(raw.decode('utf-8'))
    if isinstance(d, dict):
        d = d.get('data', d)
    return d


class Tree:
    def __init__(self, people, families=(), citations=(), events=(), notes=()):
        self.people = [p for p in people if p.get('gramps_id')]
        self.by_handle = {p.get('handle'): p for p in self.people if p.get('handle')}
        self.fams = {f.get('handle'): f for f in families}
        self.fam_of_child = {}
        for f in families:
            for c in f.get('child_ref_list', []) or []:
                self.fam_of_child.setdefault(c.get('ref'), []).append(f)
        self.arks = {}
        for kind, rows in (('citation', citations), ('event', events), ('note', notes), ('person', people)):
            for r in rows:
                txt = json.dumps(r, ensure_ascii=False)
                for m in ARK_ID.finditer(txt):
                    self.arks.setdefault(m.group(1), (kind, r.get('gramps_id', '')))
        self.events = {e.get('handle'): e for e in events if e.get('handle')}
        self.private = sum(1 for p in self.people if p.get('private'))

    def parent_pairs(self, p):
        fams = self.fam_of_child.get(p.get('handle'), [])
        if not fams:
            for fh in p.get('parent_family_list', []) or []:
                if fh in self.fams:
                    fams.append(self.fams[fh])
        for f in fams:
            out = []
            for role in ('father_handle', 'mother_handle'):
                q = self.by_handle.get(f.get(role))
                if q:
                    out.append((role[:6], q))
            yield out

    def parents(self, p):
        return [parent for pair in self.parent_pairs(p) for parent in pair]

    def _event_year(self, p, kind, summary):
        d = p.get(summary)
        if isinstance(d, dict) and d.get('date'):
            return _year(d.get('date')) if _exact(d.get('date')) else None
        for r in p.get('event_ref_list', []) or []:
            role = r.get('role')
            if (role.get('string') if isinstance(role, dict) else role) not in (None, '', 'Primary'):
                continue  # a birth or death the person only witnessed is not theirs
            e = self.events.get(r.get('ref'))
            t = e.get('type') if e else None
            t = t.get('string') if isinstance(t, dict) else t
            if e and t == kind:
                dt = e.get('date') or {}
                if not _exact(dt):
                    continue  # a range or an estimate is no exact year to contradict
                y = dt.get('year') or (dt.get('dateval') or [0, 0, 0])[2]
                if y:
                    return int(y)
        return None

    def birth_year(self, p):
        return self._event_year(p, 'Birth', 'birth')

    def death_year(self, p):
        return self._event_year(p, 'Death', 'death')


def age_conflict(birth_year, death_year, age, slack=1):
    """A baptism year and the age at death in a death act must roughly agree; None when it cannot be tested."""
    if None in (birth_year, death_year) or age in (None, ''):
        return None
    try:
        age = int(age)
    except (TypeError, ValueError):
        return None
    gap = abs((death_year - birth_year) - age)
    return gap > slack and {'expected_age': death_year - birth_year, 'stated_age': age, 'gap': gap} or None


def name_lookup(tree):
    """A function from name keys to the people stored under any of them, in tree order. The people are indexed once,
    on the first call, so a batch folds each stored name once instead of once per candidate. Make a new lookup for
    each batch: it does not see a later change to the tree."""
    index = None

    def matching(keys):
        nonlocal index
        if index is None:
            index = {}
            for i, p in enumerate(tree.people):
                for key in _full_keys(p):
                    index.setdefault(key, []).append(i)
        return [tree.people[i] for i in sorted({i for key in keys for i in index.get(key, ())})]

    return matching


def judge(tree, c, *, lookup=None):
    out = {'name': c.get('name', ''), 'ark': c.get('ark', '')}
    aid = _ark_id(c.get('ark', ''))
    if aid and aid in tree.arks:
        kind, ref = tree.arks[aid]
        out.update(verdict='present', why=f'record {aid} is already cited ({kind} {ref})', refs=[ref])
        return out
    if not name_key(c.get('name')):
        out.update(verdict='possible', why='the record has no usable name', refs=[])
        return out
    keys = _cand_keys(c.get('name'))
    hits = (lookup or name_lookup(tree))(keys)
    if not hits:
        out.update(verdict='new', why='no person with this name or spelling variant', refs=[])
        return out
    want = [(r, c.get(r)) for r in ('father', 'mother') if c.get(r)]
    y = _year(c.get('year'))
    results = []
    for p in hits:
        notes = []
        # A pair of parents must come from one family. A missing parent is unknown.
        status = 'conflict'
        for pair in list(tree.parent_pairs(p)) or [[]]:
            parents = dict(pair)
            same = sum(1 for role, name in want if role in parents and _parent_match(name, parents[role]))
            if want and same == len(want):
                status = 'present'
                break
            if same == sum(role in parents for role, _ in want):
                status = 'possible'
        if status == 'conflict':
            notes.append(f"{p['gramps_id']} has other parents in the tree")
        by = tree.birth_year(p)
        proxy_birth = c.get('year_kind') in ('baptism', 'christening')
        far_from_birth = y and by and abs(by - y) > 2
        if far_from_birth and not proxy_birth:
            status = 'conflict'
            notes.append(f"{p['gramps_id']} is born {by}, candidate {y}")
        elif far_from_birth:
            notes.append(f"{p['gramps_id']} is born {by}, candidate {c.get('year_kind')} {y}; approximation, not a birth contradiction")
        # A named baptism year is only an approximation of the birth: the age at death is checked against the
        # stored birth year when there is one.
        base, base_kind = (by, 'birth') if proxy_birth and by else (y, c.get('year_kind') or 'baptism')
        ac = age_conflict(base, tree.death_year(p), c.get('age_at_death'))
        if ac:
            status = 'conflict'
            notes.append(f"{p['gramps_id']} died {tree.death_year(p)} aged {ac['stated_age']}: a {base} {base_kind} implies {ac['expected_age']}")
        death = _year(c.get('death_year'))
        ac = age_conflict(base, death, c.get('age_at_death'))
        if ac and status != 'conflict':
            status = 'conflict'
            notes.append(f"candidate age check: {base_kind} {base} vs death {death} aged {ac['stated_age']}")
        results.append((status, notes))
    status, notes = min(results, key=lambda result: _RANK[result[0]])
    refs = [p['gramps_id'] for p, (verdict, _) in zip(hits, results) if verdict == status]
    if status == 'possible':  # no namesake is present: a contradiction on another namesake must stay visible
        for p, (verdict, more) in zip(hits, results):
            if verdict == 'conflict':
                refs.append(p['gramps_id'])
                notes = notes + more
    why = {'present': 'same name with the same parents is already in the tree',
           'possible': 'same name is in the tree but nothing proves it is the same person',
           'conflict': 'same name is in the tree and something disagrees'}[status]
    if notes:
        why += ': ' + '; '.join(dict.fromkeys(notes))
    out.update(verdict=status, why=why, refs=refs)
    return out


def run(tree, cands):
    lookup = name_lookup(tree)
    res = [judge(tree, c, lookup=lookup) for c in cands]
    return {'visibility': {'people_seen': len(tree.people), 'private_flagged_seen': tree.private,
                           'warning': 'a dump holds only what the downloading account can see; a "new" verdict '
                                      'is not proof the writer tree lacks it'},
            'results': res}


PERSON_COLUMNS = ('name', 'years', 'records', 'arks', 'answer', 'verdict', 'refs', 'why')
_RANK = {'present': 0, 'possible': 1, 'conflict': 2}
_ANSWER = {'present': 'known', 'possible': 'doubtful', 'conflict': 'doubtful', 'new': 'new'}


def read_persons(path):
    """The rows of a `<key>.persons.tsv` that gwt-read writes: a header, then one line per person."""
    with open(path, encoding='utf-8') as f:
        rows = [l.rstrip('\n').split('\t') for l in f if l.strip()]
    if not rows or rows[0][:3] != ['name', 'years', 'father']:
        raise SystemExit(f'{path}: not a persons.tsv (header missing); nothing judged')
    head = rows[0]
    return [dict(zip(head, r + [''] * (len(head) - len(r)))) for r in rows[1:]]


def judge_person(tree, row):
    """One answer for one person of a persons.tsv. known: one of its record ids is cited, or the same name with
    the same parents is in the tree. new: nothing in the tree has the name. doubtful: the name is there and
    nothing proves it is the same person, something disagrees, or the person has no name (never new: nothing can be
    said). A year range is tried at both ends and the better verdict kept."""
    out = {'name': row.get('name', ''), 'years': row.get('years', ''), 'records': row.get('records', ''),
           'arks': row.get('arks', '')}
    arks = [a for a in (row.get('arks') or '').split(',') if a]
    for a in arks:
        aid = _ark_id(a)
        if aid and (aid in tree.arks):
            kind, ref = tree.arks[aid]
            out.update(verdict='present', why=f'record {aid} is already cited ({kind} {ref})', refs=ref)
            break
    else:
        if not name_key(row.get('name', '')):
            out.update(verdict='possible', why='the record has no name: nothing can be said, a person decides', refs='')
        else:
            ys = [y for y in re.findall(r'\d{4}', row.get('years', ''))] or [None]
            # The years are a baptism or christening only when every event kind behind them is one.
            kinds = [k.strip() for k in (row.get('year_kinds') or '').split('/') if k.strip()]
            kind = kinds[0] if kinds and all(k in ('baptism', 'christening') for k in kinds) else ''
            best = None
            for y in sorted({ys[0], ys[-1]}, key=str):
                r = judge(tree, {'name': row['name'], 'father': row.get('father', ''), 'mother': row.get('mother', ''),
                                 'year': y, 'year_kind': kind})
                if best is None or _RANK.get(r['verdict'], 3) < _RANK.get(best['verdict'], 3):
                    best = r
            out.update(verdict=best['verdict'], why=best['why'], refs=','.join(best['refs']))
    out['answer'] = _ANSWER[out['verdict']]
    return out


def write_persons(rows, stream):
    clean = lambda v: re.sub(r'[\t\r\n]+', ' ', str(v))
    stream.write('\t'.join(PERSON_COLUMNS) + '\n')
    for r in rows:
        stream.write('\t'.join(clean(r.get(k, '')) for k in PERSON_COLUMNS) + '\n')


def load_dump(path):
    """The file `gwt-check dump` writes: {tree, objects: {people, families, events, citations, notes, ...}}."""
    d = load(path)
    objs = d.get('objects') if isinstance(d, dict) else None
    if not isinstance(objs, dict) or not objs.get('people'):
        raise SystemExit(f'{path}: not a gwt-check dump (no objects.people); refusing to say "new" from nothing')
    g = lambda *ks: next((objs[k] for k in ks if objs.get(k)), [])
    tree = Tree(objs['people'], g('families'), g('citations'), g('events'), g('notes'))
    if not tree.people:
        raise ValueError('dump has no people with Gramps IDs')
    return tree


def main(argv=None):
    ap = argparse.ArgumentParser(prog='gwt-novelty', description=__doc__.split('\n\n')[0])
    ap.add_argument('--dump', help='a gwt-check dump (live tree, read-only); replaces the separate files below')
    ap.add_argument('--people')
    ap.add_argument('--families')
    ap.add_argument('--citations')
    ap.add_argument('--events')
    ap.add_argument('--notes')
    ap.add_argument('--candidates', help='JSON Lines, one candidate per line')
    ap.add_argument('--persons', help='a persons.tsv written by gwt-read: one answer per person, as a TSV')
    ap.add_argument('--only-new', action='store_true', help='print only the candidates verdict new')
    a = ap.parse_args(argv)
    try:
        return report(ap, a)
    except (OSError, ValueError, LookupError, AttributeError, TypeError, EOFError, zlib.error) as e:
        ap.error(str(e))
    except SystemExit as e:
        if isinstance(e.code, str):
            ap.error(e.code)
        raise


def report(ap, a):
    ld = lambda p: load(p) if p else []
    if a.dump:
        tree = load_dump(a.dump)
    elif a.people:
        tree = Tree(load(a.people), ld(a.families), ld(a.citations), ld(a.events), ld(a.notes))
    else:
        ap.error('give --dump or --people')
    if not tree.people:
        ap.error('no people with Gramps IDs')
    if bool(a.candidates) == bool(a.persons):
        ap.error('give --candidates or --persons, not both and not neither')
    if a.persons:
        rows = [judge_person(tree, r) for r in read_persons(a.persons)]
        if a.only_new:
            rows = [r for r in rows if r['answer'] == 'new']
        print(f'gwt-novelty: {len(tree.people)} people seen in the dump, {tree.private} private-flagged among them; '
              'a new answer is about the dump, not the writer tree', file=sys.stderr)
        write_persons(rows, sys.stdout)
        return 0
    with open(a.candidates, encoding='utf-8-sig') as fh:
        cands = [json.loads(line) for line in fh if line.strip()]
    if not all(isinstance(c, dict) for c in cands):
        ap.error('each candidate must be a JSON object')
    rep = run(tree, cands)
    if a.only_new:
        rep['results'] = [r for r in rep['results'] if r['verdict'] == 'new']
    json.dump(rep, sys.stdout, ensure_ascii=False, indent=1)
    print()
    return 0


if __name__ == '__main__':
    sys.exit(main())
