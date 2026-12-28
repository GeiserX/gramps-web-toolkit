#!/usr/bin/env python3
"""gwt-geneanet: read Geneanet archival-index pages (Cercles) as structured records, check them against the tree.

Offline and read-only. It reads saved HTML or page text without opening Geneanet or writing to the tree.
Commands:

  parse    pages -> JSON Lines, one record per page: kind, date, place, source, record id, spouses, parents
  tree     saved tree-person pages -> JSON Lines: events, parents, children, siblings, sources
  match    records + a live tree dump -> a verdict per record: new, confirms, conflict, possible or different_surname
  gaps     tree dump -> a closed queue of search tasks, by surname and place (the birth summary, else the birth event's place), for people with no parents (--genae-urls adds the Genae search address, text only)
  variants surname -> the spellings worth searching
  compare  saved search-results pages -> one row per result, `found_by` the files (spellings) that found it; a readable copy of a result replaces an unreadable one
  export   match output -> CSV rows ready to paste into the control workbook; a record with no Cercles id is tied to its verdict by its page file, never by another record's

A quarantine list (--quarantine) compares spellings without the matching key's folding: `Barela, Varela` stay two
surnames even though matching reads them as one, so a person stored only under the other spelling is never a match.

A page whose index is masked (the "obfuscated" flag, or values that are only stars) is reported as masked and
yields no fields; stars in any copy of a repeated field mask it too. A page type it has no field map for keeps
its values as `extra` with structured=false, never guessed.
Marriage records (type M) are read in English and French; births, baptisms, deaths and burials (types N, B, D, S) in French labels, as the pages sampled show them.
"""
import argparse, copy, csv, datetime, html, json, os, re, sys, time, urllib.parse, zlib
from html.parser import HTMLParser

HERE = os.path.dirname(os.path.abspath(__file__))
try:
    from gwt_core import rules
except ModuleNotFoundError:
    sys.path.insert(0, os.path.join(HERE, '..', 'core'))
    from gwt_core import rules
try:
    import gwt_novelty as nov
except ImportError:
    sys.path.insert(0, os.path.join(HERE, '..', 'novelty'))
    import gwt_novelty as nov

_LABELS = {
    'type of record': 'type', "type d'acte": 'type',
    'date of record': 'date', "date d'acte": 'date',
    "place's code": 'place_code', 'code lieu': 'place_code',
    'place': 'place', 'lieu': 'place',
    'source': 'source', 'cote': 'source',
    "husband's last name": 'h_sur', "husband's first name": 'h_giv',
    "wife's last name": 'w_sur', "wife's first name": 'w_giv',
    "name of husband's father": 'hf_sur', "first name of husband's father": 'hf_giv',
    "name of husband's mother": 'hm_sur', "first name of husband's mother": 'hm_giv',
    "name of wife's father": 'wf_sur', "first name of wife's father": 'wf_giv',
    "name of wife's mother": 'wm_sur', "first name of wife's mother": 'wm_giv',
    'type acte': 'type', 'date acte': 'date', 'note 1': 'note',
    'nom': 'p_sur', 'prénom': 'p_giv', 'nom père': 'pf_sur', 'prénom père': 'pf_giv',
    'nom mère': 'pm_sur', 'prénom mère': 'pm_giv', 'nom conjoint': 'ps_sur', 'prénom conjoint': 'ps_giv',
    'nom époux': 'h_sur', 'prénom époux': 'h_giv', 'nom épouse': 'w_sur', 'prénom épouse': 'w_giv',
    'nom père époux': 'hf_sur', 'prénom père époux': 'hf_giv', 'nom mère époux': 'hm_sur', 'prénom mère époux': 'hm_giv',
    'nom père épouse': 'wf_sur', 'prénom père épouse': 'wf_giv', 'nom mère épouse': 'wm_sur', 'prénom mère épouse': 'wm_giv',
}
_TOP_FIELDS = ('type', 'date', 'place', 'place_code', 'source')  # read into the record itself on every page
_EVENTS = {'N': 'birth', 'B': 'baptism', 'D': 'death', 'S': 'burial'}
_ID = re.compile(r'(col[a-z0-9]+)\s*(?:#|/)\s*(\d+)')
_URL = re.compile(r'https?://[a-z.]*geneanet\.org/cercles/view/([a-z0-9]+)/(\d+)')


def _label(s):
    s = html.unescape(s).replace('\xa0', ' ').strip().rstrip(':').strip()
    return re.sub(r'\s+', ' ', s).lower()


class _Pairs(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.pairs, self.cur, self.buf, self.masked, self.title, self.comments = [], None, None, False, '', []
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ('th', 'td'):
            self.buf = []
            self.cur = tag
        elif tag == 'input' and a.get('id') == 'acte-is-obfuscated' and (a.get('value') or '').strip():
            self.masked = True
        elif tag == 'title':
            self._in_title = True

    def handle_endtag(self, tag):
        if tag == 'title':
            self._in_title = False
        if tag in ('th', 'td') and self.buf is not None:
            txt = re.sub(r'\s+', ' ', ''.join(self.buf)).strip()
            if tag == 'th':
                self.pairs.append([_label(txt), None])
            elif self.pairs and self.pairs[-1][1] is None:
                self.pairs[-1][1] = txt
            self.buf = None

    def handle_data(self, d):
        if self._in_title:
            self.title += d
        if self.buf is not None:
            self.buf.append(d)

    def handle_comment(self, d):
        self.comments.append(d)


def _text_pairs(text):
    """Each known label takes the next value, unless another label intervenes."""
    pairs, pending = [], None
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.endswith(':') and _label(line) in _LABELS:
            pending = _label(line)
        elif pending:
            pairs.append((pending, line))
            pending = None
    return pairs


def iso_date(s):
    m = re.fullmatch(r'\s*(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})\s*', s or '')
    if not m:
        return ''
    d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
    try:
        return datetime.date(y, mo, d).isoformat()
    except ValueError:
        return ''


def _person(giv, sur):
    """(display name, deceased flag). Geneanet marks a dead parent with a trailing +."""
    giv, sur = (giv or '').strip(), (sur or '').strip()
    dead = giv.endswith('+') or sur.endswith('+')
    giv, sur = giv.rstrip('+ ').strip(), sur.rstrip('+ ').strip()
    name = ' '.join(w for w in (giv, sur.title() if sur.isupper() else sur) if w)
    return name, dead


def _only_stars(v):
    return bool(v) and not re.sub(r'[\s*•·.\-_?]', '', v)


def parse_record(text, url=''):
    """One page (HTML or text) -> a record dict. Never raises on an odd page: it says what it could not read."""
    is_html = bool(re.search(r'<(table|div|html|body)\b', text, re.I))
    comments, masked, title = [], False, ''
    if is_html:
        p = _Pairs()
        p.feed(text)
        pairs, masked, title, comments = [x for x in p.pairs if x[1] is not None], p.masked, p.title, p.comments
    else:
        pairs = _text_pairs(text)
        m = re.search(r'^T[ií]tulo:\s*(.+)$|^Title:\s*(.+)$', text, re.M)
        title = (m.group(1) or m.group(2)) if m else ''
        m = re.search(r'^URL:\s*(\S+)', text, re.M)
        url = url or (m.group(1) if m else '')
    rec = {'record_id': '', 'url': url, 'masked': masked, 'structured': False, 'warnings': []}
    blob = ' '.join([title, url] + comments)
    m = _URL.search(blob) or _ID.search(blob)
    if m:
        rec['record_id'] = f'{m.group(1)}/{m.group(2)}'
        rec['url'] = rec['url'] or f'https://en.geneanet.org/cercles/view/{m.group(1)}/{m.group(2)}'
    f, extra, label_of = {}, {}, {}
    for lab, val in pairs:
        key = _LABELS.get(lab)
        if key and key not in f:
            f[key], label_of[key] = val, lab
        else:
            extra[lab] = val
    # every value of a known label counts, a repeated one too: stars in a later copy still mask the page
    if any(_only_stars(v) for lab, v in pairs if lab in _LABELS):
        rec['masked'] = True
    if rec['masked']:
        rec['warnings'].append('index is masked: no fields trusted')
        return rec
    rec['kind'] = (f.get('type') or '').strip().upper()
    rec['date_raw'] = f.get('date', '')
    rec['date'] = iso_date(f.get('date', ''))
    if f.get('date') and not rec['date']:
        rec['warnings'].append(f"date not read: {f['date']!r}")
    rec['place'] = f.get('place', '')
    rec['place_code'] = f.get('place_code', '')
    rec['source'] = f.get('source', '')
    if extra:
        rec['extra'] = extra
    if rec['kind'] == 'M' and f.get('h_sur') and f.get('w_sur'):
        rec['structured'] = True
        for role, pre in (('husband', 'h'), ('wife', 'w')):
            name, _ = _person(f.get(pre + '_giv'), f.get(pre + '_sur'))
            par = {}
            for prole, pp in (('father', pre + 'f'), ('mother', pre + 'm')):
                pn, dead = _person(f.get(pp + '_giv'), f.get(pp + '_sur'))
                if pn:
                    par[prole] = pn
                    if dead:
                        par[prole + '_deceased'] = True
            rec[role] = dict(name=name, surname=(f.get(pre + '_sur') or '').title(), **par)
    elif rec['kind'] in _EVENTS and f.get('p_sur'):
        rec['structured'] = True
        rec['event'] = _EVENTS[rec['kind']]
        name, _ = _person(f.get('p_giv'), f.get('p_sur'))
        per = dict(name=name, surname=(f.get('p_sur') or '').title())
        for prole, pp in (('father', 'pf'), ('mother', 'pm'), ('spouse', 'ps')):
            pn, dead = _person(f.get(pp + '_giv'), f.get(pp + '_sur'))
            if pn:
                per[prole] = pn
                if dead:
                    per[prole + '_deceased'] = True
        rec['person'] = per
        if f.get('note'):
            rec['note'] = f['note']
    elif not rec['kind']:
        rec['warnings'].append('no record type found: not an index page?')
    else:
        rec['warnings'].append(f"record type {rec['kind']!r}  has no field map: kept as extra, not structured")
        kept = {label_of[k]: v for k, v in f.items() if k not in _TOP_FIELDS}
        if kept:
            rec['extra'] = {**kept, **extra}
    return rec


# ---------- match ----------

_CITED = re.compile(r'cercles/view/([a-z0-9]+)/(\d+)')


def _snapshot_time(d, path):
    """(epoch seconds the tree was read, where that comes from): the `read_started` a gwt-apply snapshot carries,
    else the file's own date."""
    started = d.get('read_started') if isinstance(d, dict) else None
    if isinstance(started, (int, float)) and started > 0:
        return float(started), 'read_started'
    return os.path.getmtime(path), 'file date'


class Live:
    """The live tree plus the Geneanet record ids its citations, notes and events already name."""

    def __init__(self, dump_path, quarantine=None):
        d = nov.load(dump_path)
        self.path = dump_path
        self.taken_at, self.taken_from = _snapshot_time(d, dump_path)
        objs = d.get('objects') if isinstance(d, dict) else None
        if not isinstance(objs, dict) or not (objs.get('people') or objs.get('Person')):
            raise SystemExit(f'{dump_path}: not a gwt-check dump (no objects.people); refusing to say "new" from nothing')
        # a `gwt-check dump` names the lists in lower case; a `gwt-apply --save-snapshot` file uses the Gramps type names
        names = {'people': 'Person', 'families': 'Family', 'citations': 'Citation', 'notes': 'Note', 'events': 'Event', 'sources': 'Source',
                 'places': 'Place'}
        g = lambda k: objs.get(k) or objs.get(names[k]) or []
        self.privacy = rules.Index(d)
        self.tree = nov.Tree(g('people'), g('families'), g('citations'), g('events'), g('notes'))
        self.families = g('families')
        places = g('places')
        self.places = dict(places) if isinstance(places, dict) else {o['handle']: o for o in places if o.get('handle')}
        self.cited = {}
        for kind in ('citations', 'notes', 'events', 'sources'):
            for r in g(kind):
                for m in _CITED.finditer(json.dumps(r, ensure_ascii=False)):
                    self.cited.setdefault(f'{m.group(1)}/{m.group(2)}', (kind[:-1], r.get('gramps_id', '')))
        self.quarantine = load_quarantine(quarantine) if quarantine else []


def quarantine_key(s):
    """A surname as the quarantine list compares it: case and accents folded, letters only, but no spelling swap
    (`Barela` and `Varela` stay two keys, where `nov.name_key` makes them one)."""
    return re.sub(r'[^a-z]', '', nov.strip_accents(str(s or '')).lower())


def load_quarantine(path):
    """Surname groups a near spelling must not join: one group per line, surnames split by commas or spaces,
    `#` starts a comment, case and accents folded (`quarantine_key`). Two surnames in one group are not one
    family by themselves."""
    groups = []
    with open(path, encoding='utf-8') as f:  # skipcq: PTC-W6004 - a file the user named
        for line in f:
            line = line.split('#', 1)[0]
            group = {quarantine_key(w) for w in re.split(r'[,\s]+', line) if quarantine_key(w)}
            if len(group) > 1:
                groups.append(group)
    return groups


def _quarantined(groups, a, b):
    """Two surnames are quarantined when they are different spellings and share a group."""
    ka, kb = quarantine_key(a), quarantine_key(b)
    return bool(ka and kb and ka != kb and any(ka in g and kb in g for g in groups))


def _surname_words(sur):
    """The forms of a stored surname a search matches: the whole field and its last word."""
    return [w for w in dict.fromkeys((sur, sur.split()[-1] if sur else '')) if w]


def _kept_apart(live, surname, p):
    """True when `p` matches `surname` only through spellings the quarantine list keeps apart from it: every
    stored surname of `p` that folds to `surname` is quarantined against it."""
    if not live.quarantine:
        return False
    key = nov.name_key(surname)
    near = [w for _, sur in person_names(p) for w in _surname_words(sur) if nov.name_key(w) == key]
    return bool(near) and all(_quarantined(live.quarantine, surname, w) for w in near)


def _namesakes(live, name, surname, lookup):
    """The people stored under `name`, in tree order: (those that match, those the quarantine list keeps apart)."""
    kept, apart = [], []
    for p in lookup(nov._cand_keys(name)):  # skipcq: PYL-W0212 - gwt-novelty's own name keys
        (apart if _kept_apart(live, surname, p) else kept).append(p)
    return kept, apart


def _judge(live, cand, surname, lookup):
    """gwt-novelty's verdict for one person of a record, then the relax. A namesake whose surname is only a
    spelling the quarantine list keeps apart from the record's is no match: when nobody else matches, the verdict
    is `different_surname`, never `new` and never a confirmation."""
    kept, apart = _namesakes(live, cand['name'], surname, lookup)
    res = _relax(live, cand, nov.judge(live.tree, cand, lookup=lambda _keys: kept), surname)
    named = [p['gramps_id'] for p in apart]
    if res['verdict'] == 'new' and named:
        return dict(res, verdict='different_surname', refs=named,
                    why=f"{', '.join(named)} carries the name only under a spelling the quarantine list keeps apart from {surname}")
    return res


def _children_by_first_name(live, f, fk, hit):
    """Children of a family whose given names carry the folded first name: (id, parents matched, surnames)."""
    out = []
    for c in f.get('child_ref_list', []) or []:
        q = live.tree.by_handle.get(c.get('ref'))
        if not q:
            continue
        names = nov._person_names(q)  # skipcq: PYL-W0212 - gwt-novelty's own row shape, it has no public reader
        if any(fk in {nov.name_key(w) for w in re.split(r'[\s-]+', giv)} for giv, _ in names):
            out.append((q['gramps_id'], sum(hit), [sur for _, sur in names if sur]))
    return out


def via_parents(live, cand):
    """People stored under another spelling of the name, found through their parents: a child of a family whose
    father or mother matches the candidate's, with the candidate's first given name. Returns (id, parents
    matched, the child's surnames)."""
    first = (cand['name'].split() or [''])[0]
    fk = nov.name_key(first)
    out = []
    if not fk:
        return out
    for f in live.families:
        pars = [live.tree.by_handle.get(f.get(k)) for k in ('father_handle', 'mother_handle')]
        hit = [bool(q and cand.get(role) and nov._parent_match(cand[role], q)) for role, q in zip(('father', 'mother'), pars)]
        if not any(hit):
            continue
        out += _children_by_first_name(live, f, fk, hit)
    return out


def _relax(live, cand, res, surname=''):
    """A `new` from gwt-novelty becomes `possible` when a child of the same parents carries the first given
    name, or `different_surname` when every such child is under a surname the quarantine list keeps apart."""
    if res['verdict'] != 'new':
        return res
    found = via_parents(live, cand)
    if not found:
        return res
    ok = [(i, n) for i, n, surs in found if not any(_quarantined(live.quarantine, surname, s) for s in surs)]
    if not ok:
        ids = [i for i, _, _ in found]
        bad = sorted({s for _, _, surs in found for s in surs})
        return dict(res, verdict='different_surname', refs=ids,
                    why=f"{surname} is quarantined against {', '.join(bad)}: near spellings the list keeps apart, not one family without a person reading")
    ids = [i for i, _ in ok]
    both = any(n == 2 for _, n in ok)
    return dict(res, verdict='possible', refs=ids,
                why=f"{', '.join(ids)} is a child of {'the same parents' if both else 'one of the same parents'} under another spelling of the name")


def _couples(live, hh, wh):
    """The families whose father is one of `hh` and mother one of `wh`: (family id, husband, wife)."""
    hs = {p['handle']: p for p in hh}
    ws = {p['handle']: p for p in wh}
    return [(f.get('gramps_id', ''), hs[f['father_handle']], ws[f['mother_handle']]) for f in live.families
            if f.get('father_handle') in hs and f.get('mother_handle') in ws]


def _member_verdict(live, cand, p):
    """gwt-novelty's verdict for one stored person alone: present, possible or conflict."""
    one = copy.copy(live.tree)
    one.people = [p]
    return nov.judge(one, cand)['verdict']


def _family_verdict(live, cands, people, fams):
    """The couple verdict when the spouses' names are a family in the tree, judged on that family's own members, so
    the family named and the spouses it rests on are the same people. A family with a member who disagrees is a
    conflict; a family whose member is not the namesake with the recorded parents is only possible. (verdict,
    why, per-spouse verdicts, refs) for the best family, or None when there is none."""
    best = None
    for fam, h, w in fams:
        vs = {'husband': _member_verdict(live, cands['husband'], h), 'wife': _member_verdict(live, cands['wife'], w)}
        ids = sorted({h['gramps_id'], w['gramps_id']})
        elsewhere = [r for r, q in (('husband', h), ('wife', w))
                     if vs[r] != 'present' and people[r]['verdict'] == 'present' and q['gramps_id'] not in people[r]['refs']]
        if 'conflict' in vs.values():
            out = (2, 'conflict', f'the couple is family {fam} but a spouse has other parents or dates')
        elif elsewhere:
            out = (1, 'possible', f"the names are family {fam}, but the {' and '.join(elsewhere)} with the recorded parents "
                                  f"is {', '.join(people[r]['refs'][0] for r in elsewhere)}, not the one in {fam}")
        else:
            out = (0, 'confirms', f'the couple is already a family in the tree ({fam}); the record can be attached as a citation')
        if best is None or out[0] < best[0][0]:
            best = (out, vs, ids)
    if best is None:
        return None
    (_, verdict, why), vs, ids = best
    return verdict, why, vs, ids


def _judge_person(live, rec, lookup):
    """A birth, baptism, death or burial record: one person, judged by gwt-novelty, plus a death-year check."""
    per, year = rec['person'], int((rec.get('date') or '0000')[:4]) or None
    cand = {'name': per['name']}
    for k in ('father', 'mother'):
        if per.get(k):
            cand[k] = per[k]
    if year and rec['event'] in ('birth', 'baptism'):
        cand['year'] = year
        if rec['event'] == 'baptism':
            cand['year_kind'] = 'baptism'  # a baptism is not the birth: gwt-novelty reads it as an approximation
    v = _judge(live, cand, per.get('surname', ''), lookup)
    verdict, why, refs = {'present': 'confirms'}.get(v['verdict'], v['verdict']), v['why'], v.get('refs', [])
    if year and rec['event'] in ('death', 'burial') and verdict in ('confirms', 'possible'):
        verdict, why, refs = _death_check(live, year, verdict, why, refs)
    return {'verdict': verdict, 'why': why, 'refs': refs, 'people': {rec['event']: v['verdict']}}


def _death_check(live, year, verdict, why, refs):
    """A death or burial record against each matched person's own death year, one person at a time: a person who
    agrees (within a year) is kept; failing that, a person with no known death year; only when every one of them
    died another year is it a conflict. (verdict, why, refs)."""
    agree, unknown, other = [], [], []
    for ref in refs:
        p = next((q for q in live.tree.people if q['gramps_id'] == ref), None)
        dy = live.tree.death_year(p) if p else None
        if dy is None:
            unknown.append(ref)
        elif abs(dy - year) > 1:
            other.append(f'{ref} died {dy}')
        else:
            agree.append(ref)
    keep = agree or unknown
    if not keep:
        return 'conflict', f"{'; '.join(other)} in the tree, the record says {year}", refs
    if other:
        why += f"; {', '.join(other)} in the tree, not {year}: left out"
    return verdict, why, keep


def _judge_marriage(live, rec, lookup):
    """A marriage record: each spouse judged by gwt-novelty plus the relax, then the couple verdict,
    (verdict, why, per-spouse verdicts, refs)."""
    people, hits, cands = {}, {}, {}
    for role in ('husband', 'wife'):
        s = rec[role]
        cand = {'name': s['name']}
        if s.get('father'):
            cand['father'] = s['father']
        if s.get('mother'):
            cand['mother'] = s['mother']
        cands[role] = cand
        people[role] = _judge(live, dict(cand), s.get('surname', ''), lookup)
        hits[role], _ = _namesakes(live, s['name'], s.get('surname', ''), lookup)
    family = _family_verdict(live, cands, people, _couples(live, hits['husband'], hits['wife']))
    if family:
        return family
    vs = {r: people[r]['verdict'] for r in people}
    if 'conflict' in vs.values():
        verdict, why = 'conflict', 'a spouse is in the tree and something disagrees'
    elif 'different_surname' in vs.values():
        verdict, why = 'different_surname', 'a spouse is in the tree only under a surname the quarantine list keeps apart'
    elif set(vs.values()) == {'new'}:
        verdict, why = 'new', 'neither spouse is in the tree'
    elif 'present' in vs.values():
        verdict, why = 'confirms', 'a spouse is in the tree with the same parents; the marriage is not a family yet'
    else:
        verdict, why = 'possible', 'a spouse has the same name in the tree but nothing proves it is the same person'
    refs = sorted({r for p in people.values() for r in p.get('refs', [])})
    return verdict, why, vs, refs


def judge_record(live, rec, *, lookup=None):
    """confirms / conflict / possible / new, per record; the per-person verdicts come from gwt-novelty. A batch passes
    one `nov.name_lookup(live.tree)` for all its records."""
    out = {'record_id': rec.get('record_id', ''), 'url': rec.get('url', '')}
    if rec.get('file'):
        out['file'] = rec['file']  # ties the verdict to its record in `export` when there is no Cercles id
    if rec.get('masked'):
        return dict(out, verdict='masked', why='index is masked, nothing to compare', people={})
    if not rec.get('structured'):
        return dict(out, verdict='unread', why='; '.join(rec.get('warnings', [])) or 'not structured', people={})
    cited = live.cited.get(rec['record_id'])
    if cited:
        return dict(out, verdict='confirms', why=f'record already cited ({cited[0]} {cited[1]})', refs=[cited[1]], people={})
    lookup = lookup or nov.name_lookup(live.tree)
    if rec.get('person'):
        return dict(out, **_judge_person(live, rec, lookup))
    verdict, why, vs, refs = _judge_marriage(live, rec, lookup)
    return dict(out, verdict=verdict, why=why, people=vs, refs=refs)


# ---------- spelling variants ----------

# Two-way swaps the registers show for one family name: y/i, b/v, c/k, ph/f, ou/u, silent h, a doubled consonant.
SWAPS = [('y', 'i'), ('b', 'v'), ('c', 'k'), ('ph', 'f'), ('ou', 'u'), ('ll', 'l'), ('nn', 'n'), ('rr', 'r'),
         ('tt', 't'), ('ss', 's'), ('z', 's'), ('h', '')]
MAX_VARIANTS = 40


def variants(surname, limit=MAX_VARIANTS):
    """The spellings worth searching for one surname, the name itself first: one swap at a time from SWAPS
    (both ways), then a trailing s or x added or dropped. Case and accents are folded; at most `limit`."""
    base = re.sub(r'[^a-z]', '', nov.strip_accents(str(surname or '')).lower())
    if not base:
        return []
    out = [base]
    seen = {base}

    def add(v):
        if v and v not in seen and len(out) < limit:
            seen.add(v)
            out.append(v)

    for a, b in SWAPS:
        for x, y in ((a, b), (b, a)):
            if not x:
                continue
            for m in re.finditer(re.escape(x), base):
                add(base[:m.start()] + y + base[m.end():])
    if base[-1] in 'sx' and len(base) > 3:
        add(base[:-1])
    elif len(base) > 2:
        add(base + 's')
    return out


# ---------- a saved tree page ----------

_MONTHS = {m: i for i, names in enumerate((
    'january janvier enero', 'february février fevrier febrero', 'march mars marzo', 'april avril abril',
    'may mai mayo', 'june juin junio', 'july juillet julio', 'august août aout agosto',
    'september septembre septiembre', 'october octobre octubre', 'november novembre noviembre',
    'december décembre decembre diciembre'), 1) for m in names.split()}
_TREE_EVENTS = {
    'born': 'birth', 'né': 'birth', 'née': 'birth', 'nacido': 'birth', 'nacida': 'birth', 'naissance': 'birth',
    'baptized': 'baptism', 'baptised': 'baptism', 'baptisé': 'baptism', 'baptisée': 'baptism', 'bautizado': 'baptism',
    'bautizada': 'baptism', 'married': 'marriage', 'marié': 'marriage', 'mariée': 'marriage', 'casado': 'marriage',
    'casada': 'marriage', 'died': 'death', 'décédé': 'death', 'décédée': 'death', 'fallecido': 'death',
    'fallecida': 'death', 'buried': 'burial', 'inhumé': 'burial', 'inhumée': 'burial', 'sepultado': 'burial',
    'sepultada': 'burial', 'birth': 'birth', 'baptism': 'baptism', 'marriage': 'marriage', 'death': 'death',
    'burial': 'burial', 'nacimiento': 'birth', 'bautismo': 'baptism', 'matrimonio': 'marriage',
    'defunción': 'death', 'defuncion': 'death', 'entierro': 'burial', 'mariage': 'marriage', 'décès': 'death',
    'baptême': 'baptism', 'inhumation': 'burial'}
_EVENT_LINE = re.compile(r'^(' + '|'.join(sorted(map(re.escape, _TREE_EVENTS), key=len, reverse=True)) + r')\b[\s:]*(.*)$', re.I)
_PARENTS = re.compile(r'^(?:son|daughter|child) of\s+(.+?)(?:\s+and\s+(.+))?$|^(?:fils|fille) de\s+(.+?)(?:\s+et\s+(.+))?$|'
                      r'^hij[oa] de\s+(.+?)(?:\s+y\s+(.+))?$', re.I)


def _labels(key):
    return [word for code in ('en', 'fr', 'es') for word in rules.load_locale(code)['geneanet']['geneanet_' + key]]


def _alternatives(key):
    return '(?:' + '|'.join(map(re.escape, _labels(key))) + ')'


_DATE_JOIN = _alternatives('date_join')
_DATE = re.compile(r'(?:(?P<day>\d{1,2})\s+' + _DATE_JOIN + r'\s+(?P<month>\d*[^\W\d_]+)\s+' + _DATE_JOIN +
                   r'\s+(?P<year>\d{4})(?!\d)'
                   r'|(?P<d1>\d{1,2})\s+(?P<m1>[^\W\d_]+)\.?,?\s+(?P<y1>\d{4})'
                   r'|(?P<m2>[^\W\d_]+)\.?\s+(?P<d2>\d{1,2}),?\s*(?P<y2>\d{4})'
                   r'|(?P<m3>[^\W\d_]+)\.?,?\s+(?P<y3>\d{4})|(?P<y4>\d{4}))(?:\s*\([^)]*\))?', re.I)
# "about 1711", "abt. 1711", "before March 3, 1700", "vers 1700", "hacia 1700": the date is approximate or a limit
_QUALIFIER = re.compile(r'^(about|abt\.?|approximately|around|circa|ca\.?|c\.|before|bef\.?|after|aft\.?|estimated|est\.?|'
                        r'calculated|cal\.?|vers|avant|après|apres|environ|estimé|estimée|hacia|antes de|'
                        r'después de|despues de|aprox\.?)\s+', re.I)
_BARE_EVENT = re.compile(r'^(' + '|'.join(sorted(map(re.escape, _TREE_EVENTS), key=len, reverse=True)) + r')\s*:?$', re.I)
_SECTIONS = {'parents': 'parents', 'spouses and children': 'children', 'spouses': 'children', 'siblings': 'siblings',
             **{label.lower(): 'sources' for label in _labels('sources')}}
_TREE_HEADINGS = tuple(label.lower() for label in _labels('tree_heading'))


def _month(word):
    """Month number for a name or a three-letter-or-longer abbreviation (`Feb`, `sept`), else 0."""
    w = word.lower()
    if w in _MONTHS:
        return _MONTHS[w]
    nums = {v for k, v in _MONTHS.items() if len(w) >= 3 and k.startswith(w)}
    return nums.pop() if len(nums) == 1 else 0


def _is_section_line(line):
    return _section(line) is not None


def _event_at(lines, i):
    """(event name, text, index of the next line) when lines[i] opens an event, else None. An event is an event
    word followed by something with a digit on the same line (`Born about 1711 - Place`), or the word alone on a
    line followed by a date line and maybe a place line (`Birth` / `Feb., 1922` / `Murcia`). `Married couples`
    is a menu entry: no digit, no event."""
    line = lines[i].strip()
    m = _EVENT_LINE.match(line)
    if m and re.search(r'\d', m.group(2)):
        return _TREE_EVENTS[m.group(1).lower()], m.group(2), i + 1
    m = _BARE_EVENT.match(line)
    return _stacked_event(lines, i, _TREE_EVENTS[m.group(1).lower()]) if m else None


def _stops_a_place(line):
    line = line.strip()
    return _is_section_line(line) or bool(_EVENT_LINE.match(line) or _BARE_EVENT.match(line) or _PARENTS.match(line))


def _stacked_event(lines, i, name):
    """The event word alone on lines[i]: the next line is the date, then maybe `with <spouse>`, then maybe the
    place. (name, text in the one-line shape, next index), or None when no date line follows."""
    idx = [j for j in range(i + 1, len(lines)) if lines[j].strip()][:3]
    if not idx or not re.search(r'\d', lines[idx[0]]):
        return None
    text, end, more, spouse = lines[idx[0]].strip(), idx[0] + 1, idx[1:], None
    if more and re.match(r'with\b', lines[more[0]].strip(), re.I):
        spouse, end, more = lines[more[0]].strip()[4:].strip(), more[0] + 1, more[1:]
    if more and not _stops_a_place(lines[more[0]]):
        text, end = text + ' - ' + lines[more[0]].strip(), more[0] + 1
    if spouse is not None:
        text += ', to ' + spouse + ' with'
    return name, text, end


def trim_menu(text):
    """A saved tree page starts with the site's menu and a few lines naming the person. Everything before the
    first event or sources block is dropped. (trimmed text, characters dropped)."""
    lines = text.splitlines(keepends=True)
    pos = 0
    for i, line in enumerate(lines):
        if _section(line) == 'sources' or _event_at(lines, i):
            return text[pos:], pos
        pos += len(line)
    return text, 0


def _read_date(text):
    """(iso date, date text as written, what follows, qualifier) for `12 March 1793`, `March 6, 1764 (Tuesday)`,
    `Feb., 1922` (ISO `1922-02`), `1793`, with an optional qualifier (`about 1711`). A date with a word that
    is not a month, or with no date shape at all, keeps only its text and no ISO date."""
    text = re.sub(r'^(?:le|la|el|on|in|en)\s+', '', text.strip(), flags=re.I)
    q = _QUALIFIER.match(text)
    body = text[q.end():] if q else text
    qual = q.group(1).lower() if q else ''
    m = _DATE.match(body)
    if not m:
        raw, _, rest = text.partition(' - ')
        return '', raw.strip(), rest, qual
    raw = (qual + ' ' if qual else '') + re.sub(r'\s*\([^)]*\)$', '', m.group(0))
    rest = body[m.end():]
    if m.group('y4'):
        return m.group('y4'), raw, rest, qual
    if m.group('day'):
        day, mon, year = m.group('day', 'month', 'year')
    elif m.group('d1'):
        day, mon, year = m.group('d1'), m.group('m1'), m.group('y1')
    elif m.group('d2'):
        day, mon, year = m.group('d2'), m.group('m2'), m.group('y2')
    else:
        day, mon, year = '', m.group('m3'), m.group('y3')
    num = rules.month(mon, 'es') if m.group('day') else _month(mon)
    if not num:
        return '', raw, rest, qual
    try:
        date = datetime.date(int(year), num, int(day or 1)).isoformat()
    except ValueError:
        return '', raw, rest, qual
    return date if day else date[:7], raw, rest, qual


def _listed_person(line):
    m = re.match(r'^(.*?)\s+(\d{4})$', line)
    return {'name': m.group(1), 'year': m.group(2)} if m else {'name': line, 'year': ''}


def _source(line):
    """A line of the Sources block. The page is a member's tree, so the citation is what the member typed
    (`Indexation fol 67v`), not an act anyone here has seen: `from_member_tree` says so."""
    kind, _, text = line.partition(':')
    m = re.search(r'\bfol(?:io)?\.?\s*(\w+)', text, re.I)
    m = m or re.search(r',\s*F\.?\s*(\d+[rv]?)\s*$', text, re.I)
    return {'for': kind.strip(), 'text': text.strip(), 'folio': m.group(1) if m else '', 'from_member_tree': True}


def _unknown(text):
    return not re.sub(r'[?\s]', '', text)


def _event(name, text):
    iso, raw, rest, qual = _read_date(text)
    parts = re.split(r'(?:^|,\s)to\s', re.sub(r'^[\s,\-]+', '', rest), maxsplit=1)
    place, spouse = parts[0], re.sub(r'\s+with$', '', parts[1].strip()) if len(parts) > 1 else ''
    tail = re.search(r'(?:^|,?\s+)with(?:\s+(.*))?$', place) if not spouse else None
    if tail and _unknown(tail.group(1) or ''):
        place, spouse = place[:tail.start()], '?'
    ev = {'event': name, 'date': iso, 'date_raw': raw, 'place': place.strip()}
    if qual:
        ev['qualifier'] = qual
    if spouse and _unknown(spouse):
        ev['spouse_unknown'] = True
    elif spouse:
        ev['spouse'] = spouse
    return ev


def _section(line):
    low = line.strip().lower().removesuffix(':').rstrip()
    return '' if low.startswith(_TREE_HEADINGS) else _SECTIONS.get(low)


_MENU_LINE = re.compile(r'^(edit individual|edit|browse using|contact the member|print|printable family tree|ancestry chart|descendancy chart|share|add a|modifier|editar)\b', re.I)
_MENU_EXACT = {'edit individual', 'edit', 'print', 'printable family tree', 'ancestry chart', 'descendancy chart', 'share', 'modifier', 'editar'}
_MENU_STARTS = ('add a ', 'browse using ', 'contact the member')


def _menu_known(line):
    """A menu entry the real pages show, skipped quietly; anything else that only looks like one is warned."""
    low = line.strip().lower()
    return low in _MENU_EXACT or any(low.startswith(s) for s in _MENU_STARTS)


def _menu_skip(rec, section, line):
    """Skip a menu-looking line: quietly when it is a known menu entry, with a warning otherwise (it may be a
    person the page shows that way)."""
    if section and not _menu_known(line):
        rec['warnings'].append(f"a line in {section} looks like a menu line and was skipped: {line!r}")


def _names_before(head):
    """(name, full name, warnings) from the lines before the first event: a name, then maybe `(full name)`. A block
    heading there is never the name, and a line there that starts with an event word may be an event that was
    not read, so both are warned."""
    lines = [l.strip() for l in head.splitlines() if l.strip()]
    warns = []
    if any(_is_section_line(l) for l in lines):
        warns.append('a block heading comes before the first event: the name may be wrong')
    if any(_EVENT_LINE.match(l) or _BARE_EVENT.match(l) for l in lines):
        warns.append('a line before the first event starts with an event word: an event may not have been read')
    lines = [l for l in lines if not _is_section_line(l) and not _MENU_LINE.match(l)]
    full = lines.pop().strip('()') if lines and lines[-1].startswith('(') else ''
    return (lines[-1] if lines else ''), full, warns


def _read_body(lines, rec):
    section, i = '', 0
    while i < len(lines):
        line = lines[i].strip()
        ev = None if section == 'sources' and ':' in line else _event_at(lines, i)
        pm = _PARENTS.match(line)
        if ev:
            if section == 'sources':
                section = ''
            rec['events'].append(_event(ev[0], ev[1]))
            i = ev[2]
            continue
        if _section(line) is not None:
            section = _section(line)
        elif _MENU_LINE.match(line):
            _menu_skip(rec, section, line)
        elif pm:
            rec['parents'] = [_listed_person(x.strip()) for x in pm.groups() if x and x.strip()]
        elif line and section == 'sources':
            rec['sources'].append(_source(line))
        elif line and section:
            rec[section].append(_listed_person(line))
        i += 1


def parse_tree(text, url=''):
    """A saved tree-person page (text) -> {'kind': 'tree', name, events, parents, children, siblings, sources,
    warnings}. Text before the first event or sources block is dropped. An event is `<Born|Baptized|Married|...> <date> -
    <place>` (a date may start with about, before, after, circa...; `Married ..., <place>, to <spouse> with`) or
    the same on separate lines (`Birth` / `Feb., 1922` / `Murcia`). The Parents, Spouses and children, Siblings
    and Sources blocks are read as lists. An event whose date is not read is kept with its text and a warning."""
    text = text.replace('\xa0', ' ')
    body, dropped = trim_menu(text)
    name, full, warns = _names_before(text[:dropped])
    rec = {'kind': 'tree', 'url': url, 'menu_dropped': dropped, 'name': name, 'full_name': full, 'events': [],
           'parents': [], 'children': [], 'siblings': [], 'sources': [], 'warnings': warns}
    _read_body(body.splitlines(), rec)
    for e in rec['events']:
        if not e['date']:
            rec['warnings'].append(f"{e['event']}: the date was not read ({e['date_raw']})")
    rec['structured'] = bool(rec['events'])
    if not rec['structured']:
        rec['warnings'].append('no event line read')
    return rec


# ---------- gaps ----------

person_names = nov._person_names  # skipcq: PYL-W0212 - the helper gwt_novelty shares with its sibling tools


def _public_names(p):
    """The (given, surname) forms of `p` that may be shown: none when the primary name is private (the summary
    fields of a dump are read from it), and never a private alternative name."""
    if _private(p.get('primary_name') or {}):
        return []
    public = dict(p, alternate_names=[a for a in p.get('alternate_names') or [] if isinstance(a, dict) and not _private(a)])
    return person_names(public)


def _listed_name(p, want, groups=()):
    """The (given, surname) of the first shown name of `p` whose surname, or last surname word, folds to a key of
    `want` (folded key -> the listed surnames), unless the quarantine `groups` keep it apart from every listed
    surname with that key."""
    for giv, sur in _public_names(p):
        for w in _surname_words(sur):
            listed = want.get(nov.name_key(w), ())
            if any(not _quarantined(groups, s, w) for s in listed):
                return giv, sur
    return None


def _place_name(place):
    """The name of a stored place in either dump shape: a string, {'value': ...}, or the title."""
    if not isinstance(place, dict):
        return ''
    name = place.get('name')
    name = name.get('value') if isinstance(name, dict) else name
    return str(name or place.get('title') or '')


def _birth_place(live, p):
    """The person's birth place: the dump's birth summary, else the place of their own birth event. `_held` has
    already withheld anyone whose events or places are private."""
    birth = p.get('birth')
    if isinstance(birth, dict) and birth.get('place'):
        return birth['place']
    for r in p.get('event_ref_list') or []:
        role = r.get('role')
        if (role.get('string') if isinstance(role, dict) else role) not in (None, '', 'Primary'):
            continue  # a birth the person only witnessed is not theirs
        e = live.tree.events.get(r.get('ref')) or {}
        kind = e.get('type')
        if (kind.get('string') if isinstance(kind, dict) else kind) == 'Birth' and e.get('place'):
            return _place_name(live.places.get(e['place']))
    return ''


def _spellings_for(live, surname):
    """The spellings worth searching for a surname, minus the ones the quarantine list keeps apart."""
    return [v for v in variants(surname) if not _quarantined(live.quarantine, surname, v)]


GENAE_PROVINCES = ('mu', 'ab', 'al', 'am', 'gr')


PARTICLES = ('de', 'del', 'la', 'las', 'los')


def surname_parts(surname):
    """The surnames of a surname field: a particle belongs to the word after it ("de la Rosa Soriano" is
    "de la Rosa" and "Soriano"), so a particle is never taken for a surname of its own. A bare "y" ("Ruiz y Castillo") only joins two surnames and is dropped."""
    parts, cur = [], []
    for w in (surname or '').split():
        if w.casefold() == 'y' and not cur:
            continue
        cur.append(w)
        if w.casefold() not in PARTICLES:
            parts.append(' '.join(cur))
            cur = []
    if cur:
        parts.append(' '.join(cur))
    return parts


def genae_url(surname, province, first, last):
    """The address of a Genae search for a person: first surname, second surname (if any), province, years.
    Only text: nothing here opens it. The person (or a signed-in tab at a person's pace) does."""
    parts = surname_parts(surname)
    q = [('a1', parts[0] if parts else ''), ('a2', parts[1] if len(parts) > 1 else ''), ('r', province), ('d', first), ('h', last)]
    return 'https://genae.org/buscar?' + urllib.parse.urlencode(q)


def _private(obj):
    """An object marked private. Anything that is not a plain object counts as private: unknown is withheld."""
    return not isinstance(obj, dict) or bool(obj.get('private'))


def _event_private(live, ref):
    """An event reference that is private, points at a private or missing event, or at a private or missing place."""
    if _private(ref):
        return True
    event = live.privacy.events.get(ref.get('ref'))
    if _private(event):
        return True
    place = event.get('place')
    return bool(place) and _private(live.places.get(place))


def _person_private(live, person):
    """A person who is private, or any of whose own events, or associations, is private or unknown."""
    if _private(person):
        return True
    if any(_event_private(live, r) for r in person.get('event_ref_list') or []):
        return True
    if any(_private(r) for r in person.get('person_ref_list') or []):
        return True
    return any(isinstance(person.get(k), dict) and person[k].get('private') for k in ('birth', 'death'))


def _family_private(live, handle):
    """A family that is private or missing, or whose events, child references or members are private or missing."""
    f = live.privacy.families.get(handle)
    if _private(f):
        return True
    if any(_event_private(live, r) for r in f.get('event_ref_list') or []):
        return True
    refs = f.get('child_ref_list') or []
    if any(_private(r) for r in refs):
        return True
    members = [f.get('father_handle'), f.get('mother_handle')] + [r.get('ref') for r in refs]
    return any(h and _person_private(live, live.privacy.people.get(h)) for h in members)


def _relies_on_private(live, person):
    """True when what `gaps` would show or decide for `person` (name, place, dates, living or not, having no parents)
    could rest on something private or missing from the dump: the person, the primary name, an own event or its
    place, a family they are a spouse or child in (its events, child references and members), or a child's family
    (the grandchildren). Unknown counts as private."""
    if _person_private(live, person) or _private(person.get('primary_name') or {}):
        return True
    own = list(person.get('family_list') or [])
    as_child = list(person.get('parent_family_list') or [])
    as_child += [f.get('handle') for f in live.tree.fam_of_child.get(person.get('handle'), [])]
    grand = []
    for fh in own:
        for r in (live.privacy.families.get(fh) or {}).get('child_ref_list') or []:
            child = live.privacy.people.get(r.get('ref')) if isinstance(r, dict) else None
            grand += (child or {}).get('family_list') or []
    return any(_family_private(live, fh) for fh in own + as_child + grand)


def _held(person, live):
    if _relies_on_private(live, person):
        return True
    index = live.privacy
    living, reason, _ = rules.possibly_living(person, index)
    if reason != 'no-dates':
        return living
    # Some exported summaries contain an ISO date instead of an event reference.
    # Never turn a partial date, range or "after" qualifier into a historical birth.
    for field in ('death', 'birth'):
        summary = person.get(field)
        if isinstance(summary, dict) and isinstance(summary.get('date'), str):
            try:
                day = datetime.date.fromisoformat(summary['date'])
            except ValueError:
                continue
            if field == 'death':
                return day > datetime.date.today()
            return day.year >= datetime.date.today().year - rules.LIVING_YEARS
    return True


def gaps(live, surnames, places=(), seen=(), spell=False, genae=None):
    """Closed queue: people with no parents in the tree whose surname is on the list. A place on the list also
    has to match the person's birth place when the dump gives one. Ids in `seen` are left out. With `spell`, every
    spelling `variants` gives for a listed surname counts, and a task carries them as `search` — except the
    spellings the tree's quarantine list keeps apart: those are another family, not a search task. With `genae`
    (a dict: province, margin, and optionally first and last year for people with no birth year), a task also
    carries `genae_urls`: the Genae search that should show the person's own baptism, whose row names the parents'
    first names, and `death_known`. Private and possibly living people never enter the queue, nor anyone whose
    name, place, dates, living status or missing parents could rest on a private or missing name, event, place,
    family or relationship reference (`_relies_on_private`).
    A person with no birth year and no fallback range gets no address
    and a `genae_note` saying why."""
    want = {}  # folded key -> the listed surnames it stands for, so the quarantine is checked against what was asked
    for s in surnames:
        for v in (_spellings_for(live, s) if spell else [s]):
            want.setdefault(nov.name_key(v), []).append(s)
    wplaces = {nov.name_key(p) for p in places}
    seen = set(seen)
    tasks = []
    for p in live.tree.people:
        if _held(p, live):
            continue
        found = None if live.tree.parents(p) else _listed_name(p, want, live.quarantine)
        place = _birth_place(live, p)
        if not found or (wplaces and place and nov.name_key(place) not in wplaces) or f"gap-{p['gramps_id']}" in seen:
            continue
        giv, sur = found
        task = {'id': f"gap-{p['gramps_id']}", 'gramps_id': p['gramps_id'], 'name': f'{giv} {sur}'.strip(),
                'need': 'parents', 'surname': sur, 'place': place, 'private': bool(p.get('private'))}
        if spell:
            last = sur.split()[-1] if sur else ''
            task['search'] = _spellings_for(live, last)
        if genae:
            task['death_known'] = live.tree.death_year(p) is not None
            by = live.tree.birth_year(p)
            if by is not None:
                first, last_year = by - genae['margin'], by + genae['margin']
            else:
                first, last_year = genae.get('first'), genae.get('last')
            if first is None or last_year is None:
                task['genae_urls'] = []
                task['genae_note'] = 'no birth year in the tree: give --genae-from and --genae-to'
            else:
                task['genae_urls'] = [genae_url(sur, genae['province'], first, last_year)]
        tasks.append(task)
    return tasks


# ---------- export ----------

COLUMNS = ['record_id', 'url', 'tipo', 'fecha', 'lugar', 'fuente', 'esposo', 'padres_esposo', 'esposa', 'padres_esposa', 'veredicto', 'motivo']


def _parents(spouse):
    return ' x '.join(x for x in (spouse.get('father'), spouse.get('mother')) if x)


def _record_key(x):
    """What ties a verdict to its record: the Cercles id, else the page file it was parsed from, else nothing."""
    if x.get('record_id'):
        return 'id', x['record_id']
    return ('file', x['file']) if x.get('file') else None


def export_rows(records, verdicts):
    """One CSV row per structured record, with its own verdict. A record with no Cercles id is tied to its verdict
    by the page file; when that is missing or shared by two records, the row stays without a verdict rather
    than take another record's."""
    byid = {_record_key(v): v for v in verdicts}
    shared = [k for k in byid if k and k[0] == 'file' and
              (sum(_record_key(v) == k for v in verdicts) > 1 or sum(_record_key(r) == k for r in records) > 1)]
    for k in shared + [None]:
        byid.pop(k, None)
    rows = []
    for r in records:
        if not r.get('structured'):
            continue
        v = byid.get(_record_key(r), {})
        if r.get('person'):
            p = r['person']
            rows.append({'record_id': r['record_id'], 'url': r['url'], 'tipo': r['kind'], 'fecha': r['date'] or r['date_raw'],
                         'lugar': r['place'], 'fuente': r['source'], 'esposo': p['name'], 'padres_esposo': _parents(p),
                         'esposa': p.get('spouse', ''), 'padres_esposa': '',
                         'veredicto': v.get('verdict', ''), 'motivo': v.get('why', '')})
            continue
        rows.append({'record_id': r['record_id'], 'url': r['url'], 'tipo': r['kind'], 'fecha': r['date'] or r['date_raw'],
                     'lugar': r['place'], 'fuente': r['source'], 'esposo': r['husband']['name'], 'padres_esposo': _parents(r['husband']),
                     'esposa': r['wife']['name'], 'padres_esposa': _parents(r['wife']),
                     'veredicto': v.get('verdict', ''), 'motivo': v.get('why', '')})
    return rows


_RESULTS_EVENT_RE = re.compile(r'\b(' + _alternatives('events') + r')\s+(\d{4})\b\s*(.*)')
_RESULTS_TREE_RE = re.compile(r'\b' + _alternatives('tree_owner') + r'\s+')
_RESULTS_ARCHIVES_RE = re.compile(r'\b' + _alternatives('archives') + r'\s*:\s*')
_RESULTS_SPOUSE_RE = re.compile(r'\s+' + _alternatives('spouse') + r'\s*:\s*(.*?)\s*$')


def parse_results_line(line, found_by):
    """One line of a saved search-results page -> a row: url, name, spouse/relationship, source, event,
    year, place, and `found_by` the file that held it. A line with no ` | url` tail or no source marker is
    kept as `raw` with structured=false and a warning, never dropped. Truncated page text stays as written."""
    row = {'url': '', 'name': '', 'source': '', 'found_by': [found_by], 'structured': False, 'warnings': []}
    text, sep, url = line.rpartition(' | ')
    if not sep or not url.strip().startswith('http'):
        row['raw'] = line
        row['warnings'].append('no "| <url>" tail: not a results line')
        return row
    row['url'] = url.strip()
    tree_m = _RESULTS_TREE_RE.search(text)
    arch_m = _RESULTS_ARCHIVES_RE.search(text)
    if tree_m and (not arch_m or tree_m.start() < arch_m.start()):
        marker, row['source'], key = tree_m, 'family tree', 'owner'
    elif arch_m:
        marker, row['source'], key = arch_m, 'archives', 'collection'
    else:
        row['raw'] = line
        row['warnings'].append('no family tree or archive marker: not a results line')
        return row
    rest = text[marker.end():]
    ev = _RESULTS_EVENT_RE.search(rest)
    row[key] = rest[:ev.start()].strip(' ,') if ev else rest.strip(' ,')
    if ev:
        row['event'] = ev.group(1)
        row['year'] = int(ev.group(2))
        place = ev.group(3).strip()
        second = _RESULTS_EVENT_RE.search(place)
        if second:
            row['extra'] = {'event': second.group(1), 'year': int(second.group(2))}
            if second.group(3).strip():
                row['extra']['place'] = second.group(3).strip()
            row['warnings'].append(f"a second event ({second.group(1)} {second.group(2)}) went to extra")
            place = place[:second.start()].strip(' ,')
        if place:
            row['place'] = place
    person = text[:marker.start()]
    year_m = re.search(r'\s*\((\d{4})\)\s*$', person)
    if year_m:
        person = person[:year_m.start()]
        row.setdefault('year', int(year_m.group(1)))
    rel_m = re.search(r'\s+Relationship\s*:\s*(.*?)\s*$', person)
    if rel_m:
        row['relationship'] = rel_m.group(1)
        person = person[:rel_m.start()]
    sp_m = _RESULTS_SPOUSE_RE.search(person)
    if sp_m:
        row['spouse'] = sp_m.group(1)
        person = person[:sp_m.start()]
    row['name'] = person.strip()
    row['structured'] = True
    return row


def _print_compare(paths):
    """Saved search-results pages -> one row per result, `found_by` the files (the searched spellings) that
    found it. The row's label is the file's name without the extension, so name one file per spelling."""
    rows, order = {}, []
    for path in paths:
        label = os.path.splitext(os.path.basename(path))[0]
        with open(path, encoding='utf-8') as f:  # skipcq: PTC-W6004 - a page the user saved and named
            lines = f.read().splitlines()
        for line in lines:
            if not line.strip():
                continue
            r = parse_results_line(line.strip(), label)
            key = r['url'] or 'raw:' + line.strip()
            if key in rows:
                if label not in rows[key]['found_by']:
                    rows[key]['found_by'].append(label)
                if r['structured'] and not rows[key]['structured']:
                    rows[key] = dict(r, found_by=rows[key]['found_by'])  # the readable copy wins, in the same place
                continue
            rows[key] = r
            order.append(key)
    for key in order:
        print(json.dumps(rows[key], ensure_ascii=False))


def _read_pages(paths):
    for p in paths:
        with open(p, encoding='utf-8') as f:
            rec = parse_record(f.read())
        rec['file'] = os.path.basename(p)
        yield rec


def _jsonl(path):
    with open(path, encoding='utf-8') as f:  # skipcq: PTC-W6004 - a file the user named
        return [json.loads(l) for l in f if l.strip()]


def _print_trees(paths):
    for path in paths:
        with open(path, encoding='utf-8') as f:  # skipcq: PTC-W6004 - a page the user saved and named
            rec = parse_tree(f.read())
        rec['file'] = os.path.basename(path)
        print(json.dumps(rec, ensure_ascii=False))


def _print_tree_list(list_path):
    """A batch list -> the `tree` records of the pages it names, one JSON line per page. Each line is
    `URL page` or just `page` (blank lines and `#` comments are skipped); a URL goes into the record."""
    with open(list_path, encoding='utf-8') as f:  # skipcq: PTC-W6004 - a file the user named
        lines = f.read().splitlines()
    for line in lines:
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        url, page = ('', line)
        parts = line.split(None, 1)
        if len(parts) == 2 and parts[0].startswith('http'):
            url, page = parts
        with open(page, encoding='utf-8') as f:  # skipcq: PTC-W6004 - a page the user saved and named
            rec = parse_tree(f.read())
        rec['file'] = os.path.basename(page)
        if url:
            rec['url'] = url
        print(json.dumps(rec, ensure_ascii=False))
def snapshot_age(live, max_hours, now=None):
    """How old the Gramps snapshot is: {hours, from, stale, warning}. `new` against an old snapshot may only mean
    the tree changed since."""
    age = ((now or time.time()) - live.taken_at) / 3600
    hours = round(age, 1)
    out = {'snapshot_age_hours': hours, 'snapshot_age_from': live.taken_from, 'stale': age > max_hours}
    if out['stale']:
        out['snapshot_warning'] = (f'the tree snapshot is {hours} hours old (by {live.taken_from}), more than the {max_hours} '
                                   'allowed: read the tree again before trusting "new"')
    return out


def _print_match(a):
    live = Live(a.dump, a.quarantine)
    lookup = nov.name_lookup(live.tree)
    res = [judge_record(live, r, lookup=lookup) for r in _jsonl(a.records)]
    vis = {'people_seen': len(live.tree.people), 'private_flagged_seen': live.tree.private,
           'warning': 'a dump holds only what the downloading account can see; "new" is not proof the writer tree lacks it'}
    vis.update(snapshot_age(live, a.max_age_hours))
    json.dump({'visibility': vis, 'results': res}, sys.stdout, ensure_ascii=False, indent=1)
    print()
    if vis['stale']:
        print(f"gwt-geneanet: {vis['snapshot_warning']}", file=sys.stderr)


def _genae_options_error(a):
    """The one-line reason the --genae-* options are wrong, or ''."""
    if not a.genae_urls:
        if a.genae_province != 'mu' or a.genae_margin != 5 or a.genae_from is not None or a.genae_to is not None:
            return 'the --genae-* options go with --genae-urls'
        return ''
    if a.genae_province not in GENAE_PROVINCES:
        return '--genae-province is one of ' + ', '.join(GENAE_PROVINCES)
    if not 0 <= a.genae_margin <= 50:
        return '--genae-margin is between 0 and 50 years'
    if (a.genae_from is None) != (a.genae_to is None):
        return '--genae-from and --genae-to go together'
    if a.genae_from is not None and a.genae_from > a.genae_to:
        return '--genae-from is after --genae-to'
    return ''


def _print_gaps(a):
    genae = {'province': a.genae_province, 'margin': a.genae_margin, 'first': a.genae_from, 'last': a.genae_to} if a.genae_urls else None
    live = Live(a.dump, a.quarantine)
    seen = [t.get('id') for t in _jsonl(a.seen)] if a.seen else []
    for t in gaps(live, [x for x in a.surnames.split(',') if x.strip()], [x for x in a.places.split(',') if x.strip()], seen, a.spellings, genae):
        print(json.dumps(t, ensure_ascii=False))


def main(argv=None):
    """Run a command. A file that is missing, unreadable, cut short or not JSON is one line on stderr and exit
    code 2."""
    try:
        return _main(argv)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        print(f'gwt-geneanet: {exc}', file=sys.stderr)
        return 2
    except (EOFError, zlib.error) as exc:  # a gzip file cut short (a full disk, a broken copy) or damaged inside
        print(f'gwt-geneanet: the gzip data is cut short or damaged ({exc})', file=sys.stderr)
        return 2


def _main(argv):
    ap = argparse.ArgumentParser(prog='gwt-geneanet', description=__doc__.split('\n\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('parse', help='pages -> JSON Lines')
    s.add_argument('pages', nargs='+')
    s = sub.add_parser('tree', help='saved tree-person pages -> JSON Lines (menu trimmed, events and parents)')
    s.add_argument('pages', nargs='*')
    s.add_argument('--list', help='a batch file: one `URL page` (or just `page`) per line, read like pages; a URL goes into the record')
    s = sub.add_parser('match', help='records + tree dump -> verdicts')
    s.add_argument('--dump', required=True)
    s.add_argument('--records', required=True, help='JSON Lines from parse')
    s.add_argument('--quarantine', help='surname groups kept apart: one group per line, comma or space separated; a near spelling in the same group lowers the verdict to different_surname')
    s.add_argument('--max-age-hours', type=float, default=24.0, help='warn when the tree snapshot is older than this (default 24)')
    s = sub.add_parser('gaps', help='tree dump -> closed queue')
    s.add_argument('--dump', required=True)
    s.add_argument('--surnames', required=True, help='comma list; only these surnames are queued')
    s.add_argument('--places', default='', help='comma list; limits by birth place when the dump has one')
    s.add_argument('--seen', help='JSON Lines of tasks already done (their id)')
    s.add_argument('--spellings', action='store_true', help='also match the spelling variants of each surname; tasks list them in `search`')
    s.add_argument('--quarantine', help='surname groups kept apart: with --spellings, a variant in the same group is not searched')
    s.add_argument('--genae-urls', action='store_true', help='each task also carries the Genae search address for the person own baptism (text only, nothing is fetched)')
    s.add_argument('--genae-province', default='mu', help='Genae province code for --genae-urls: ' + ', '.join(GENAE_PROVINCES) + ' (default mu)')
    s.add_argument('--genae-margin', type=int, default=5, help='years either side of the birth year for --genae-urls (default 5, at most 50)')
    s.add_argument('--genae-from', type=int, help='first year for people with no birth year (with --genae-to)')
    s.add_argument('--genae-to', type=int, help='last year for people with no birth year (with --genae-from)')
    s = sub.add_parser('variants', help='surname -> the spellings worth searching')
    s.add_argument('surnames', nargs='+')
    s = sub.add_parser('compare', help='saved search-results pages -> one row per result, `found_by` the files that found it')
    s.add_argument('pages', nargs='+')
    s = sub.add_parser('export', help='records + verdicts -> CSV')
    s.add_argument('--records', required=True)
    s.add_argument('--verdicts', required=True, help='the JSON `match` printed')
    a = ap.parse_args(argv)
    if a.cmd == 'parse':
        for r in _read_pages(a.pages):
            print(json.dumps(r, ensure_ascii=False))
    elif a.cmd == 'match':
        _print_match(a)
    elif a.cmd == 'tree':
        if a.list and a.pages:
            print('gwt-geneanet: tree takes pages or --list, not both', file=sys.stderr)
            return 2
        if a.list:
            _print_tree_list(a.list)
        elif a.pages:
            _print_trees(a.pages)
        else:
            print('gwt-geneanet: tree takes pages or --list', file=sys.stderr)
            return 2
    elif a.cmd == 'gaps':
        bad = _genae_options_error(a)
        if bad:
            print('gwt-geneanet: ' + bad, file=sys.stderr)
            return 2
        _print_gaps(a)
    elif a.cmd == 'variants':
        print('\n'.join(json.dumps({'surname': n, 'search': variants(n)}, ensure_ascii=False) for n in a.surnames))
    elif a.cmd == 'compare':
        _print_compare(a.pages)
    else:
        with open(a.verdicts, encoding='utf-8') as f:  # skipcq: PTC-W6004 - a file the user named
            v = json.load(f)
        if not isinstance(v, dict) or not isinstance(v.get('results'), list):
            print(f'gwt-geneanet: {a.verdicts}: not a verdicts file (no results list); `match` writes one', file=sys.stderr)
            return 2
        if not all(isinstance(result, dict) for result in v['results']):
            print(f'gwt-geneanet: {a.verdicts}: not a verdicts file (a result is not an object); `match` writes one',
                  file=sys.stderr)
            return 2
        try:  # every row before the header: files of another shape print nothing, not half a table
            rows = export_rows(_jsonl(a.records), v['results'])
        except (KeyError, TypeError, AttributeError) as exc:
            print(f'gwt-geneanet: {a.records} and {a.verdicts} are not the records `parse` writes and the verdicts '
                  f'`match` writes ({exc.__class__.__name__}: {exc})', file=sys.stderr)
            return 2
        w = csv.DictWriter(sys.stdout, COLUMNS, lineterminator='\n')
        w.writeheader()
        w.writerows(rows)
    return 0


if __name__ == '__main__':
    sys.exit(main())
