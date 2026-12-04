#!/usr/bin/env python3
"""gwt-geneanet: read Geneanet archival-index pages (Cercles) as structured records, check them against the tree.

Offline and read-only. It never opens Geneanet, never logs in and never writes to the tree: it reads pages a
signed-in browser session has already saved (HTML, or the page text), so the one session per account stays
with whoever runs it. Four steps:

  parse    pages -> JSON Lines, one record per page: kind, date, place, source, record id, spouses, parents
  match    records + a live tree dump -> a verdict per record: new, confirms, conflict or possible
  gaps     tree dump -> a closed queue of search tasks, by surname and place, for people with no parents
  export   match output -> CSV rows ready to paste into the control workbook

A page whose index is masked (the "obfuscated" flag, or values that are only stars) is reported as masked and
yields no fields. A page type it has no field map for is kept as `extra` with structured=false, never guessed.
Marriage records (type M) are read in English and French; births, baptisms, deaths and burials (types N, B, D, S) in French labels, as the pages sampled show them.
"""
import argparse, csv, html, json, os, re, sys
from html.parser import HTMLParser

HERE = os.path.dirname(os.path.abspath(__file__))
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
    """The saved page text: `Label :<tab>` on one line, the value on the next non-empty line."""
    lines = [l.rstrip() for l in text.splitlines()]
    pairs, i = [], 0
    while i < len(lines):
        m = re.match(r'^(.{1,60}?)\s*:\s*$', lines[i].replace('\xa0', ' '))
        if m and _label(m.group(1)) in _LABELS:
            j = i + 1
            while j < len(lines) and not lines[j].strip():
                j += 1
            if j < len(lines):
                pairs.append([_label(m.group(1)), lines[j].strip()])
            i = j
        i += 1
    return pairs


def iso_date(s):
    m = re.fullmatch(r'\s*(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})\s*', s or '')
    if not m:
        return ''
    d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
    return f'{y:04d}-{mo:02d}-{d:02d}' if 1 <= mo <= 12 and 1 <= d <= 31 else ''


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
    f, extra = {}, {}
    for lab, val in pairs:
        key = _LABELS.get(lab)
        (f.__setitem__(key, val) if key and key not in f else extra.__setitem__(lab, val))
    if any(_only_stars(v) for v in f.values()):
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
    return rec


# ---------- match ----------

_CITED = re.compile(r'cercles/view/([a-z0-9]+)/(\d+)')


class Live:
    """The live tree plus the Geneanet record ids its citations, notes and events already name."""

    def __init__(self, dump_path):
        d = nov.load(dump_path)
        objs = d.get('objects') if isinstance(d, dict) else None
        if not isinstance(objs, dict) or not (objs.get('people') or objs.get('Person')):
            raise SystemExit(f'{dump_path}: not a gwt-check dump (no objects.people); refusing to say "new" from nothing')
        # a `gwt-check dump` names the lists in lower case; a `gwt-apply --save-snapshot` file uses the Gramps type names
        names = {'people': 'Person', 'families': 'Family', 'citations': 'Citation', 'notes': 'Note', 'events': 'Event', 'sources': 'Source'}
        g = lambda k: objs.get(k) or objs.get(names[k]) or []
        self.tree = nov.Tree(g('people'), g('families'), g('citations'), g('events'), g('notes'))
        self.families = g('families')
        self.cited = {}
        for kind in ('citations', 'notes', 'events', 'sources'):
            for r in g(kind):
                for m in _CITED.finditer(json.dumps(r, ensure_ascii=False)):
                    self.cited.setdefault(f'{m.group(1)}/{m.group(2)}', (kind[:-1], r.get('gramps_id', '')))


def via_parents(live, cand):
    """People stored under another spelling of the name, found through their parents: a child of a family whose
    father or mother matches the candidate's, with the candidate's first given name. Returns (id, parents matched)."""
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
        for c in f.get('child_ref_list', []) or []:
            q = live.tree.by_handle.get(c.get('ref'))
            if q and any(fk in {nov.name_key(w) for w in re.split(r'[\s-]+', giv)} for giv, _ in nov._person_names(q)):
                out.append((q['gramps_id'], sum(hit)))
    return out


def _relax(live, cand, res):
    """A `new` from gwt-novelty becomes `possible` when a child of the same parents carries the first given name."""
    if res['verdict'] != 'new':
        return res
    found = via_parents(live, cand)
    if not found:
        return res
    ids = [i for i, _ in found]
    both = any(n == 2 for _, n in found)
    return dict(res, verdict='possible', refs=ids,
                why=f"{', '.join(ids)} is a child of {'the same parents' if both else 'one of the same parents'} under another spelling of the name")


def _couple(live, hh, wh):
    hs = {p['handle'] for p in hh}
    ws = {p['handle'] for p in wh}
    for f in live.families:
        if f.get('father_handle') in hs and f.get('mother_handle') in ws:
            return f.get('gramps_id', '')
    return ''


def _judge_person(live, rec):
    """A birth, baptism, death or burial record: one person, judged by gwt-novelty, plus a death-year check."""
    per, year = rec['person'], int((rec.get('date') or '0000')[:4]) or None
    cand = {'name': per['name']}
    for k in ('father', 'mother'):
        if per.get(k):
            cand[k] = per[k]
    if year and rec['event'] in ('birth', 'baptism'):
        cand['year'] = year
    v = _relax(live, cand, nov.judge(live.tree, cand))
    verdict, why = {'present': 'confirms'}.get(v['verdict'], v['verdict']), v['why']
    if year and rec['event'] in ('death', 'burial') and verdict in ('confirms', 'possible'):
        for ref in v.get('refs', []):
            p = next((q for q in live.tree.people if q['gramps_id'] == ref), None)
            dy = live.tree.death_year(p) if p else None
            if dy and abs(dy - year) > 1:
                verdict, why = 'conflict', f'{ref} died {dy} in the tree, the record says {year}'
    return {'verdict': verdict, 'why': why, 'refs': v.get('refs', []), 'people': {rec['event']: v['verdict']}}


def judge_record(live, rec):
    """confirms / conflict / possible / new, per record; the per-person verdicts come from gwt-novelty."""
    out = {'record_id': rec.get('record_id', ''), 'url': rec.get('url', '')}
    if rec.get('masked'):
        return dict(out, verdict='masked', why='index is masked, nothing to compare', people={})
    if not rec.get('structured'):
        return dict(out, verdict='unread', why='; '.join(rec.get('warnings', [])) or 'not structured', people={})
    cited = live.cited.get(rec['record_id'])
    if cited:
        return dict(out, verdict='confirms', why=f'record already cited ({cited[0]} {cited[1]})', refs=[cited[1]], people={})
    if rec.get('person'):
        return dict(out, **_judge_person(live, rec))
    people, hits = {}, {}
    for role in ('husband', 'wife'):
        s = rec[role]
        cand = {'name': s['name']}
        if s.get('father'):
            cand['father'] = s['father']
        if s.get('mother'):
            cand['mother'] = s['mother']
        people[role] = _relax(live, dict(cand), nov.judge(live.tree, cand))
        keys = nov._cand_keys(s['name'])
        hits[role] = [p for p in live.tree.people if keys & nov._full_keys(p)]
    vs = {r: people[r]['verdict'] for r in people}
    fam = _couple(live, hits['husband'], hits['wife'])
    if fam:
        verdict, why = 'confirms', f'the couple is already a family in the tree ({fam}); the record can be attached as a citation'
        if 'conflict' in vs.values():
            verdict, why = 'conflict', f'the couple is family {fam} but a spouse has other parents or dates'
    elif 'conflict' in vs.values():
        verdict, why = 'conflict', 'a spouse is in the tree and something disagrees'
    elif set(vs.values()) == {'new'}:
        verdict, why = 'new', 'neither spouse is in the tree'
    elif 'present' in vs.values():
        verdict, why = 'confirms', 'a spouse is in the tree with the same parents; the marriage is not a family yet'
    else:
        verdict, why = 'possible', 'a spouse has the same name in the tree but nothing proves it is the same person'
    return dict(out, verdict=verdict, why=why, people=vs, refs=sorted({r for p in people.values() for r in p.get('refs', [])}))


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


# ---------- gaps ----------

person_names = nov._person_names  # skipcq: PYL-W0212 - the helper gwt_novelty shares with its sibling tools


def _listed_name(p, want):
    """The (given, surname) of the first name of `p` whose surname, or last surname word, is in `want`."""
    for giv, sur in person_names(p):
        if nov.name_key(sur.split()[-1] if sur else '') in want or nov.name_key(sur) in want:
            return giv, sur
    return None


def _birth_place(p):
    birth = p.get('birth')
    return (birth.get('place') or '') if isinstance(birth, dict) else ''


def gaps(live, surnames, places=(), seen=(), spell=False):
    """Closed queue: people with no parents in the tree whose surname is on the list. A place on the list also
    has to match the person's birth place when the dump gives one. Ids in `seen` are left out. With `spell`, every
    spelling `variants` gives for a listed surname counts, and a task carries them as `search`."""
    names = [v for s in surnames for v in variants(s)] if spell else surnames
    want = {nov.name_key(s) for s in names}
    wplaces = {nov.name_key(p) for p in places}
    seen = set(seen)
    tasks = []
    for p in live.tree.people:
        found = None if live.tree.parents(p) else _listed_name(p, want)
        place = _birth_place(p)
        if not found or (wplaces and place and nov.name_key(place) not in wplaces) or f"gap-{p['gramps_id']}" in seen:
            continue
        giv, sur = found
        task = {'id': f"gap-{p['gramps_id']}", 'gramps_id': p['gramps_id'], 'name': f'{giv} {sur}'.strip(),
                'need': 'parents', 'surname': sur, 'place': place, 'private': bool(p.get('private'))}
        if spell:
            task['search'] = variants(sur.split()[-1] if sur else '')
        tasks.append(task)
    return tasks


# ---------- export ----------

COLUMNS = ['record_id', 'url', 'tipo', 'fecha', 'lugar', 'fuente', 'esposo', 'padres_esposo', 'esposa', 'padres_esposa', 'veredicto', 'motivo']


def export_rows(records, verdicts):
    byid = {v['record_id']: v for v in verdicts}
    rows = []
    for r in records:
        if not r.get('structured'):
            continue
        v = byid.get(r['record_id'], {})
        par = lambda s: ' x '.join(x for x in (s.get('father'), s.get('mother')) if x)
        if r.get('person'):
            p = r['person']
            rows.append({'record_id': r['record_id'], 'url': r['url'], 'tipo': r['kind'], 'fecha': r['date'] or r['date_raw'],
                         'lugar': r['place'], 'fuente': r['source'], 'esposo': p['name'], 'padres_esposo': par(p),
                         'esposa': p.get('spouse', ''), 'padres_esposa': '',
                         'veredicto': v.get('verdict', ''), 'motivo': v.get('why', '')})
            continue
        rows.append({'record_id': r['record_id'], 'url': r['url'], 'tipo': r['kind'], 'fecha': r['date'] or r['date_raw'],
                     'lugar': r['place'], 'fuente': r['source'], 'esposo': r['husband']['name'], 'padres_esposo': par(r['husband']),
                     'esposa': r['wife']['name'], 'padres_esposa': par(r['wife']),
                     'veredicto': v.get('verdict', ''), 'motivo': v.get('why', '')})
    return rows


def _read_pages(paths):
    for p in paths:
        with open(p, encoding='utf-8') as f:
            rec = parse_record(f.read())
        rec['file'] = os.path.basename(p)
        yield rec


def _jsonl(path):
    return [json.loads(l) for l in open(path, encoding='utf-8') if l.strip()]


def main(argv=None):
    ap = argparse.ArgumentParser(prog='gwt-geneanet', description=__doc__.split('\n\n')[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('parse', help='pages -> JSON Lines')
    s.add_argument('pages', nargs='+')
    s = sub.add_parser('match', help='records + tree dump -> verdicts')
    s.add_argument('--dump', required=True)
    s.add_argument('--records', required=True, help='JSON Lines from parse')
    s = sub.add_parser('gaps', help='tree dump -> closed queue')
    s.add_argument('--dump', required=True)
    s.add_argument('--surnames', required=True, help='comma list; only these surnames are queued')
    s.add_argument('--places', default='', help='comma list; limits by birth place when the dump has one')
    s.add_argument('--seen', help='JSON Lines of tasks already done (their id)')
    s.add_argument('--spellings', action='store_true', help='also match the spelling variants of each surname; tasks list them in `search`')
    s = sub.add_parser('variants', help='surname -> the spellings worth searching')
    s.add_argument('surnames', nargs='+')
    s = sub.add_parser('export', help='records + verdicts -> CSV')
    s.add_argument('--records', required=True)
    s.add_argument('--verdicts', required=True, help='the JSON `match` printed')
    a = ap.parse_args(argv)
    if a.cmd == 'parse':
        for r in _read_pages(a.pages):
            print(json.dumps(r, ensure_ascii=False))
    elif a.cmd == 'match':
        live = Live(a.dump)
        res = [judge_record(live, r) for r in _jsonl(a.records)]
        json.dump({'visibility': {'people_seen': len(live.tree.people), 'private_flagged_seen': live.tree.private,
                                  'warning': 'a dump holds only what the downloading account can see; "new" is not proof the writer tree lacks it'},
                   'results': res}, sys.stdout, ensure_ascii=False, indent=1)
        print()
    elif a.cmd == 'gaps':
        live = Live(a.dump)
        seen = [t.get('id') for t in _jsonl(a.seen)] if a.seen else []
        for t in gaps(live, [x for x in a.surnames.split(',') if x.strip()], [x for x in a.places.split(',') if x.strip()], seen, a.spellings):
            print(json.dumps(t, ensure_ascii=False))
    elif a.cmd == 'variants':
        for name in a.surnames:
            print(json.dumps({'surname': name, 'search': variants(name)}, ensure_ascii=False))
    else:
        v = json.load(open(a.verdicts, encoding='utf-8'))
        w = csv.DictWriter(sys.stdout, COLUMNS, lineterminator='\n')
        w.writeheader()
        w.writerows(export_rows(_jsonl(a.records), v['results']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
