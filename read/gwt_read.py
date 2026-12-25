#!/usr/bin/env python3
"""gwt-read: run a record search or read one record on a record site, slowly, cached, and stopping on any block.

  gwt-read pares search [--given G] [--surname S [--surname S2]] [--words "W ..."] --out DIR
  gwt-read pares record ID --out DIR                  ID: a PARES description id or its URL
  gwt-read genae search [--given G] [--surname S [--surname S2]] [--province mu] [--locality L] [--from Y] [--to Y]
                        --out DIR
  gwt-read boe search --name "Given Surname1 [Surname2]" [--from Y] [--to Y] [--born Y] [--parents "F y M"]
                      [--pdf-context N] [--near W] [--pages N] --out DIR
  gwt-read insee search --files FILE [FILE ...] --surname S [--surname S2 ...] --out DIR
  gwt-read familysearch search [--given G] [--surname S [--surname S2]] [--by Y] [--dy Y] [--years N]
                               [--place P] [--father "G S"] [--mother "G S"] [--collection ID]
                               [--count N] --out DIR
  gwt-read familysearch record ARK --out DIR          ARK: 1:1:XXXX-XXX or its https://.../ark:/61903/ URL
  gwt-read saved search --input SEARCH.json [--near W] [--father "G S"] [--mother "G S"] [--parents-only] --out DIR
  gwt-read saved record ARK --input RECORD.json --out DIR
  gwt-read saved collections --input CATALOGUE.json [--name W] [--year Y] --out DIR
  gwt-read SOURCE control                             the source's canary searches, read without the cache
  gwt-read SOURCE search ... --controls before|after|both

PARES (the Spanish state archives' catalogue), Genae (a volunteer index of parish baptisms, marriages and
burials) and the BOE and Gaceta de Madrid search are public: no account and no token. Genae rows are an index, never
the record; a BOE hit is a mention of a name in an official act, never a record of a person. `insee` reads INSEE's
French deaths files the user downloaded from data.gouv.fr, offline: no request, no gate, no cache.

The FamilySearch session token is the one the signed-in browser already holds (its `fssessionid` cookie), read from
$GWT_FS_TOKEN or the file named in $GWT_FS_TOKEN_FILE. The tool never asks for a password and never logs in.

Every request is served from gwt-fscache when it can be, and otherwise waits for its slot in the site's or
account's gwt-gate (FamilySearch one request every 30 s at best, PARES one every 15 s, see docs/read.md), so a
search already run costs nothing.

`saved` converts FamilySearch JSON the user already saved (a records search, one GEDCOM X record or the collection
catalogue) from local files only: no request, no token, no gate, no cache.

Writes <out>/<key>.json (the answer) and <out>/<key>.candidates.json (what gwt-rank reads), and prints
`source`, `evidence`, `candidates` and `results` lines. It never writes the ledger.

Exit codes: 0 ok, 1 an error answer (nothing saved; insee: a file that cannot be read or holds no line), 2 no results
(insee: also a line out of INSEE's layout, with nothing written: no candidates file means it was not "none"), 3 rate limit, block, captcha or empty page
(HTTP 429: every lane on the account pauses; HTTP 403: the account's gate is blocked for 24 h; do other
work; also a canary that read less than its minimum: the run is void), 4 signed out or the token
expired (get a fresh token; never retry in a loop), 5 restricted (a FamilySearch record refused to this access
level, not a block; the gate is not told), 6 the account's gate is paused (nothing was requested), 7 unreadable
(pares: an empty page the source's control answered: this query's own problem, not a block; nothing saved, the
gate only logs it), 8 the site is down or did not answer (a 500, 502, 503 or 504, or no connection; nothing
saved or retried), 64 usage (no token).
"""
import argparse, contextlib, hashlib, http.client, io, json, os, re, shutil, sys, tempfile, urllib.error, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
try:                     # installed: the other tools are modules beside this one
    import gwt_reader
    import gwt_pares
    import gwt_genae
    import gwt_boe
    import gwt_insee
    from gwt_fscache import FSCache, FAMILYSEARCH_RULES, PARES_RULES, GENAE_RULES, BOE_RULES
    from gwt_gate import Gate, Paused
    import gwt_rank
except ImportError:      # a clone: they live in ../gate, ../fscache, ../rank
    for sub in ('read', 'gate', 'fscache', 'rank'):
        p = os.path.join(HERE, '..', sub)
        if p not in sys.path:
            sys.path.insert(0, p)
    import gwt_reader
    import gwt_pares
    import gwt_genae
    import gwt_boe
    import gwt_insee
    from gwt_fscache import FSCache, FAMILYSEARCH_RULES, PARES_RULES, GENAE_RULES, BOE_RULES
    from gwt_gate import Gate, Paused
    import gwt_rank

from gwt_reader import EXIT_OK, EXIT_ERROR, EXIT_EMPTY, EXIT_PAUSED  # noqa: E402

FS_HOST = 'https://www.familysearch.org'
SEARCH_PATH = '/service/search/hr/v2/personas'
ARK = re.compile(r'(?:ark:/61903/)?(1:1:[A-Z0-9]+(?:-[A-Z0-9]+)+)(?:[/?#]|$)')
ACCEPT_SEARCH = 'application/json'
ACCEPT_RECORD = 'application/x-gedcomx-v1+json'
# A slow pace for one account: at best one request every 30 s (120 an hour), never faster than one every
# 20 s, and after a hit one every 120 s. The gate defaults (15 s, floor 8 s) are for a machine-wide pace.
FS_PACE = {'start': 30.0, 'floor': 20.0, 'ceil': 120.0}
SOURCE = 'familysearch'
COLLECTIONS_COLUMNS = ('id', 'title', 'years', 'region', 'type', 'records', 'place_ids')
EXIT_USAGE = 64


def _split(full):
    w = (full or '').split()
    return (w[0], ' '.join(w[1:])) if w else ('', '')


def search_url(given='', surnames=(), by=None, dy=None, years=2, place='', father='', mother='', collection='',
               count=20, offset=0, host=FS_HOST):
    """The search the site's own records search runs, as JSON. Years become a from/to range of +-years."""
    q = []
    if given:
        q.append(('q.givenName', given))
    sur = ' '.join(s for s in surnames if s)
    if sur:
        q.append(('q.surname', sur))
    for key, y in (('birthLikeDate', by), ('deathLikeDate', dy)):
        if y:
            q += [('q.%s.from' % key, str(int(y) - years)), ('q.%s.to' % key, str(int(y) + years))]
    if place:
        q.append(('q.anyPlace', place))
    for role, name in (('father', father), ('mother', mother)):
        g, s = _split(name)
        if g:
            q.append(('q.%sGivenName' % role, g))
        if s:
            q.append(('q.%sSurname' % role, s))
    if collection:
        q.append(('f.collectionId', str(collection)))
    q += [('count', str(count)), ('offset', str(offset))]
    return host + SEARCH_PATH + '?' + urllib.parse.urlencode(q, quote_via=urllib.parse.quote)


def ark_id(arg):
    """'1:1:ABCD-123' from an ark id or URL, else None."""
    m = ARK.search((arg or '').strip())
    return m.group(1) if m else None


def record_url(ark, host=FS_HOST):
    return '%s/ark:/61903/%s' % (host, ark)


def is_search(doc):
    return isinstance(doc, dict) and isinstance(doc.get('entries', []), list) and ('entries' in doc or 'results' in doc)


IMAGE_ARK_ONLY = re.compile(r'3:1:[A-Z0-9]+(?:-[A-Z0-9]+)+')
IMAGE_ARK = re.compile(r'ark:/61903/(' + IMAGE_ARK_ONLY.pattern + ')')


def image_ark_of(doc):
    """The record's image ark (3:1:...), from the source descriptions first, then anywhere in the document."""
    for blob in (json.dumps(doc.get('sourceDescriptions') or []), json.dumps(doc)):
        m = IMAGE_ARK.search(blob)
        if m:
            return m.group(1)
    return ''


def is_record(doc):
    return isinstance(doc, dict) and isinstance(doc.get('persons'), list)


# Fields that hold a JSON object in their text, and the key in it that holds the event place as typed: some
# collections keep the typed place only there.
_PLACE_IN_JSON = {'EXT_DATA': 'EVENT_PLACE_ALT_ORIG', 'EXT_DATA_ORIG': 'EVENT_PLACE_ALT_ORIG',
                  'FS_UNSUPPORTED': 'EVENT_PLACE_SUP'}


def _typed_place(lab, t):
    """The typed place one field holds, or None."""
    if not isinstance(t, str) or not t:
        return None
    if lab in ('EVENT_PARISH_ORIG', 'CP_MAR_PLACE_ORIG') or (lab.startswith('EVENT_PLACE') and lab.endswith('_ORIG')):
        return t
    if lab in _PLACE_IN_JSON and t.lstrip().startswith('{'):
        try:
            v = json.loads(t).get(_PLACE_IN_JSON[lab])
        except (ValueError, AttributeError):
            return None
        return v if isinstance(v, str) and v else None
    return None


def place_orig(gedcomx):
    """The place of the record's event as the index typed it, in the order found: every EVENT_PLACE..._ORIG field
    (the parish and town as written, which the standard place often drops), EVENT_PARISH_ORIG and CP_MAR_PLACE_ORIG,
    and the typed place some collections keep inside the JSON text of EXT_DATA, EXT_DATA_ORIG or FS_UNSUPPORTED."""
    found = []

    def walk(o):
        if isinstance(o, dict):
            t = _typed_place(str(o.get('labelId', '')), o.get('text') or o.get('value'))
            if t and t not in found:
                found.append(t)
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(gedcomx)
    return found


def _with_place_orig(rows, doc):
    """Adds `place_orig` to each candidate whose record has one; rows without it are written as before."""
    by_id = {e.get('id', ''): place_orig((e.get('content') or {}).get('gedcomx') or {}) for e in doc.get('entries') or []}
    for c in rows:
        if by_id.get(c['id']):
            c['place_orig'] = by_id[c['id']]
    return rows


def search_candidates(doc):
    """The search JSON as gwt-rank candidate records, through gwt-rank's own GEDCOM X reader. Each keeps its role,
    its principal flag and the event place as typed (`place_orig`), which the evidence checks read."""
    return _with_place_orig(gwt_rank.gedcomx_rows(doc), doc)


def record_candidates(doc, ark):
    """One record's GEDCOM X as the candidate records gwt-rank reads: the record's principal person."""
    wrapped = {'entries': [{'id': ark.split(':')[-1], 'content': {'gedcomx': doc}}]}
    return _with_place_orig(gwt_rank.gedcomx_rows(wrapped), wrapped)


# A 403 for one record is not always a block: a record the custodian restricts answers 403 to every account of
# this access level. FamilySearch says so for one artifact in the 403 body ("Access to artifact denied"); when a
# body names Themis permissions instead, a set without ThemisPrmAnyone means the same. Both are best effort:
# --control-ark is the check that holds whatever the body says.
_THEMIS = re.compile(r'ThemisPrm[A-Za-z]+')
_ARTIFACT_DENIED = 'access to artifact denied'


def access_of(body):
    """'restricted' when a 403 body refuses this one artifact, or names its permissions and none is
    ThemisPrmAnyone; else None."""
    text = (body or b'').decode('utf-8', 'replace')
    if _ARTIFACT_DENIED in text.lower():
        return 'restricted'
    perms = set(_THEMIS.findall(text))
    return 'restricted' if perms and 'ThemisPrmAnyone' not in perms else None


# ---------------------------------------------------------------- network


FINAL_URL_HEADER = 'x-gwt-final-url'


def _origin(request):
    # A proxy can change request.host. Compare the actual URLs.
    parts = urllib.parse.urlsplit(request.full_url)
    try:
        port = parts.port
    except ValueError:
        return None
    if port is None:
        port = {"http": 80, "https": 443}.get(parts.scheme)
    return parts.scheme, parts.hostname, port


class _Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = super().redirect_request(req, fp, code, msg, headers, newurl)
        if target and _origin(req) != _origin(target):
            target.remove_header('Authorization')
            target.remove_header('X-api-key')
        return target


def urllib_fetcher(token, user_agent, urlopen=None):
    """A gwt-fscache fetcher that adds the token itself (when there is one), so the headers the cache sees
    never carry it. HTTP errors come back as their status, never raised."""
    urlopen = urlopen or urllib.request.build_opener(_Redirect()).open

    def fetch(method, url, headers, data):
        h = dict(headers or {})
        if token:
            h['authorization'] = 'Bearer ' + token
        h['user-agent'] = user_agent
        req = urllib.request.Request(url, data=data, headers=h, method=method)
        try:
            try:
                response = urlopen(req, timeout=60)
            except urllib.error.HTTPError as e:
                with e:
                    return e.code, dict(e.headers or {}), e.read()
            with response as r:
                rh, body = dict(r.headers), r.read()
                final = r.geturl()
                if final and final != url:
                    rh[FINAL_URL_HEADER] = final    # a redirect; the cache keeps it with the answer
                return r.status, rh, body
        except (OSError, http.client.HTTPException) as e:
            return 0, {}, str(e).encode()
    return fetch


def token_from_env():
    tok = os.environ.get('GWT_FS_TOKEN', '').strip()
    path = os.environ.get('GWT_FS_TOKEN_FILE')
    if not tok and path:
        try:
            with open(os.path.expanduser(path)) as f:
                tok = f.read().strip()
        except OSError:
            return ''
    return tok


# ---------------------------------------------------------------- commands


def out(msg):
    print(msg, flush=True)


def err(msg):
    print('gwt-read: ' + msg, file=sys.stderr, flush=True)


def _save(a, R, url, accept, expect, key, to_cands, total_of, on_403=None):
    status, rh, body, cached = R.get(url, {'accept': accept}, expect=expect, refresh=a.refresh, on_403=on_403)
    doc = json.loads(body)
    cands = to_cands(doc)
    env = gwt_reader.envelope(url, (rh or {}).get(FINAL_URL_HEADER), json_body=doc, status=status,
                              from_cache=cached)
    base = gwt_reader.write_search(a.out, key, env, cands)
    gwt_reader.print_paths(SOURCE, base, out)
    total = total_of(doc)
    out('results\t%s total, %d read%s' % ('?' if total is None else total, len(cands), ' (cache)' if cached else ''))
    return EXIT_OK if cands else EXIT_EMPTY


def cmd_search(a, R):
    if not (a.given or a.surname):
        err('give --given, --surname or both')
        return EXIT_USAGE
    url = search_url(a.given, a.surname, a.by, a.dy, a.years, a.place, a.father, a.mother, a.collection, a.count)
    key = gwt_reader.search_key(url, ['fs', a.given] + list(a.surname) + [a.by])
    return _save(a, R, url, ACCEPT_SEARCH, is_search, key, search_candidates, lambda d: d.get('results'))


def _fs_on_403(a, R, ark):
    """Is this record's 403 its own access? Its permissions first (no request); then, with --control-ark, the
    control record read again through the gate: only when it answers is the account fine and the record restricted.
    If the control read fails in any way (refused, a 5xx, the wrong shape, a paused gate), the first 403 stays a
    block."""
    def on_403(body):
        if access_of(body):
            return 'restricted'
        control = ark_id(getattr(a, 'control_ark', ''))
        if control:          # cmd_record has refused a control equal to the record
            try:
                R.get(record_url(control), {'accept': ACCEPT_RECORD}, expect=is_record, refresh=True)
            except gwt_reader.Stop as e:
                if e.verdict == 'blocked':
                    raise           # the control's own 403 has blocked the gate already: that is the block
                return None
            except Paused:
                return None
            return 'restricted'
        return None
    return on_403


def cmd_record(a, R):
    ark = ark_id(a.ark)
    if not ark:
        err('%r is not a FamilySearch record ark (1:1:XXXX-XXX)' % a.ark)
        return EXIT_USAGE
    control = getattr(a, 'control_ark', '')
    if control and ark_id(control) in (None, ark):
        err('--control-ark %r must be a FamilySearch record ark (1:1:XXXX-XXX) other than the one you read' % control)
        return EXIT_USAGE
    key = 'fs-record-' + ark.replace(':', '-')
    try:
        return _save(a, R, record_url(ark), ACCEPT_RECORD, is_record, key, lambda d: record_candidates(d, ark),
                     lambda d: None, on_403=_fs_on_403(a, R, ark))
    except gwt_reader.Restricted as e:
        err(str(e))
        perms = sorted(set(_THEMIS.findall(e.body.decode('utf-8', 'replace'))))
        env = gwt_reader.envelope(record_url(ark), None, status=e.status, access='restricted', permissions=perms)
        base = gwt_reader.write_search(a.out, key, env, [])
        gwt_reader.print_paths(SOURCE, base, out)
        out('results\trestricted (HTTP 403 for this record only; no gate hit)')
        return gwt_reader.EXIT_RESTRICTED


# ---------------------------------------------------------------- saved files (offline)


_BIRTH_KINDS = ('birth', 'christening', 'baptism')
_DEATH_KINDS = ('death', 'burial', 'cremation')


def _event_field(events, kinds, field):
    """(kind, value) from the first event in `kinds` that supplies `field`, else (kinds[0], None)."""
    for source in kinds:
        ev = events.get(source) or {}
        val = ev.get(field)
        if val not in (None, ''):
            return source, val
    return kinds[0], None


def _birth_death_events(events):
    """((year_kind, year), (place_kind, place)) for birth and death: literal first, per field."""
    return ((_event_field(events, _BIRTH_KINDS, 'year'), _event_field(events, _BIRTH_KINDS, 'place')),
            (_event_field(events, _DEATH_KINDS, 'year'), _event_field(events, _DEATH_KINDS, 'place')))


def novelty_rows(cands, near=()):
    """One JSON Lines row per candidate, in the fields gwt-novelty reads (name, father, mother, year, ark, place,
    death_year, note). `near` words are looked for in the places, case and accents aside, and the note says whether
    one was found: a mark on the row, never a filter."""
    words = [' '.join(gwt_reader.norm_words(w)) for w in near]
    words = [w for w in words if w]
    rows = []
    for c in cands:
        ev = c.get('events') or {}
        ((birth_year_kind, birth_year), (birth_place_kind, birth_place)), (
            (death_year_kind, death_year), (death_place_kind, death_place)) = _birth_death_events(ev)
        rel = {}
        for r in c.get('relatives') or []:
            if r.get('role') in ('father', 'mother') and r.get('name') and r['role'] not in rel:
                rel[r['role']] = r['name']
        typed = c.get('place_orig') or ''
        if not isinstance(typed, str):          # the index typed places come as a list: one string, in the order found
            typed = ' / '.join(str(t) for t in typed if t)
        place = birth_place or typed or death_place or ''
        note = 'role ' + (c.get('role') or 'unknown')
        if words:
            hay = ' ' + ' '.join(gwt_reader.norm_words(' '.join([place, typed]))) + ' '
            hits = [w for w in words if ' ' + w + ' ' in hay]      # whole words: 'ana' is not in 'Montana'
            note += '; near ' + (','.join(hits) if hits else 'none')
        note += '' if c.get('name') else '; NO NAME: a gwt-novelty verdict on this row means nothing'
        place_kind = birth_place_kind if birth_place else ('place_orig' if typed else death_place_kind)
        row = {'name': c.get('name') or '', 'father': rel.get('father', ''), 'mother': rel.get('mother', ''),
               'year': birth_year, 'year_kind': birth_year_kind if birth_year is not None else None,
               'ark': c.get('id') or '', 'place': place,
               'place_kind': place_kind if place else None,
               'death_year': death_year,
               'death_year_kind': death_year_kind if death_year is not None else None,
               'note': note}
        rows.append({k: v for k, v in row.items() if v not in ('', None)})
    return rows


def _typed_places(c):
    ev = c.get('events') or {}
    typed = c.get('place_orig') or ''
    if not isinstance(typed, str):
        typed = ' / '.join([str(t) for t in typed if t])
    (_, (_, birth_place)), (_, (_, death_place)) = _birth_death_events(ev)
    return [p for p in (birth_place, typed, death_place) if p]


def _unsexed_parents_ok(rel, both, g_rel, g_both):
    """True when unsexed parent lists are compatible with each other and with role-specific parents."""
    if not both and not g_both:
        return True
    father = rel.get('father') or g_rel.get('father')
    mother = rel.get('mother') or g_rel.get('mother')
    filled = bool(father) + bool(mother)
    extra = {p for p in both + g_both if p not in (father, mother)}
    if filled + len(extra) > 2:
        return False
    if both and g_both:
        all1 = set(rel.values()) | set(both)
        all2 = set(g_rel.values()) | set(g_both)
        return all1 <= all2 or all2 <= all1
    return True


def person_rows(cands, year_gap=2):
    """The records grouped by person. Two records are the same person when the names agree (accents and case
    aside), the parents do not disagree (a parent one record does not give is no disagreement) and the years are
    within `year_gap` (a record without a year fits any). A grouping to read, never a merge: the arks of every record
    are kept, and two people of one name and one family stay apart only when their years or parents say so. A record
    that fits two or more groups joins none and gets its own line, because the first match would be a guess. The
    groups depend on the order of the records."""
    groups = []
    for c in cands:
        ev = c.get('events') or {}
        year_kind, year = _birth_death_events(ev)[0][0]
        rel = {r.get('role'): ' '.join(gwt_reader.norm_words(r.get('name'))) for r in c.get('relatives') or []
               if r.get('role') in ('father', 'mother') and r.get('name')}
        both = [' '.join(gwt_reader.norm_words(r.get('name'))) for r in c.get('relatives') or []
                if r.get('role') == 'parent' and r.get('name')]
        name = ' '.join(gwt_reader.norm_words(c.get('name')))
        fits = []
        for g in groups:
            ok_years = year is None or all(abs(year - y) <= year_gap for y in g['years']) or not g['years']
            ok_parents = all(not rel.get(k) or not g['rel'].get(k) or rel[k] == g['rel'][k] for k in ('father', 'mother'))
            ok_both = _unsexed_parents_ok(rel, both, g['rel'], g['both'])
            if g['key'] == name and name and ok_years and ok_parents and ok_both:
                fits.append(g)
        home = fits[0] if len(fits) == 1 else None
        if home is None:
            home = {'key': name, 'name': c.get('name') or '', 'years': [], 'year_kinds': [], 'rel': {}, 'both': [],
                    'places': [], 'arks': [], 'roles': []}
            groups.append(home)
        if year is not None:
            home['years'].append(year)
            if year_kind and year_kind not in home['year_kinds']:
                home['year_kinds'].append(year_kind)
        for k, v in rel.items():
            home['rel'].setdefault(k, v)
        home['both'] += [v for v in both if v not in home['both']]
        for pl in _typed_places(c):
            if pl not in home['places']:
                home['places'].append(pl)
        if c.get('id') and c['id'] not in home['arks']:
            home['arks'].append(c['id'])
        if c.get('role') and c['role'] not in home['roles']:
            home['roles'].append(c['role'])
    return [{'name': g['name'], 'years': ('%d-%d' % (min(g['years']), max(g['years'])) if min(g['years']) != max(g['years'])
                                         else str(g['years'][0])) if g['years'] else '',
             'father': g['rel'].get('father', ''), 'mother': g['rel'].get('mother', ''), 'records': len(g['arks']),
             'places': ' / '.join(g['places']), 'roles': ' / '.join(g['roles']), 'arks': ','.join(g['arks']),
             'parents': ' / '.join(g['both']),
             'year_kinds': ' / '.join(g['year_kinds'])}
            for g in groups]


PERSON_COLUMNS = ('name', 'years', 'father', 'mother', 'records', 'places', 'roles', 'arks', 'parents', 'year_kinds')


def write_persons(base, rows):
    """<base>.persons.tsv: one line per person, tabs and line breaks inside a value turned into spaces."""
    path = base + '.persons.tsv'
    clean = lambda v: re.sub(r'[\t\r\n]+', ' ', str(v))
    with open(path, 'w', encoding='utf-8') as f:
        f.write('\t'.join(PERSON_COLUMNS) + '\n')
        for r in rows:
            f.write('\t'.join(clean(r[k]) for k in PERSON_COLUMNS) + '\n')
    return path


def write_novelty(base, rows):
    path = base + '.novelty.jsonl'
    with open(path, 'w', encoding='utf-8') as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=True, sort_keys=True) + '\n')
    return path


def _clean(v):
    return re.sub(r'[\t\r\n]+', ' ', str(v))


def parents_only_kept(cands, father, mother):
    """--parents-only: keep the records whose relatives name the father or the mother asked for, exactly after
    normalization (case, accents and extra spaces aside). A record without that relative is kept in the files but
    marked "parents_only": "out", never deleted, so the replay and the audit still see it. A relative whose role is
    only "parent" (the index gives no sex) satisfies --father or --mother by name."""
    want = [('father', father), ('mother', mother)]
    want = [(role, ' '.join(gwt_reader.norm_words(name))) for role, name in want if name]
    for c in cands:
        rels = c.get('relatives') or []
        have = {'father': [], 'mother': [], 'parent': []}
        for r in rels:
            role = r.get('role')
            if role in have:
                nm = ' '.join(gwt_reader.norm_words(r.get('name')))
                if nm:
                    have[role].append(nm)
        ok = True
        for role, nm in want:
            if nm not in have[role] and nm not in have['parent']:
                ok = False
                break
        if not ok:
            c['parents_only'] = 'out'
    return [c for c in cands if c.get('parents_only') != 'out']


def is_collection_list(doc):
    return isinstance(doc, dict) and isinstance(doc.get('collectionList'), list)


def collection_rows(doc, name='', year=None):
    """One row per collection of the catalogue, only the ones whose title carries the --name words (case, accents
    and spaces aside) and whose years cover --year. Place ids are opaque and are kept as given."""
    want = ' '.join(gwt_reader.norm_words(name))
    rows = []
    for c in doc.get('collectionList') or []:
        title = c.get('title') or ''
        hay = ' ' + ' '.join(gwt_reader.norm_words(title)) + ' '
        if want and ' ' + want + ' ' not in hay:
            continue
        start, end = c.get('startYear'), c.get('endYear')
        if year is not None and not (isinstance(start, int) and isinstance(end, int) and start <= year <= end):
            continue
        years = f'{start}-{end}' if isinstance(start, int) and isinstance(end, int) else ''
        rows.append({'id': c.get('collectionId') or '', 'title': title, 'years': years,
                     'region': c.get('region') or '', 'type': c.get('recordType') or '',
                     'records': c.get('recordCount'), 'place_ids': c.get('placeIds') or []})
    return rows


def write_collections(out_dir, rows):
    """<out>/fs-collections.tsv: one line per collection, with its catalogue id."""
    path = os.path.join(out_dir, 'fs-collections.tsv')
    lines = ['\t'.join(COLLECTIONS_COLUMNS)]
    for r in rows:
        lines.append('\t'.join(_clean(v) for v in (r['id'], r['title'], r['years'], r['region'], r['type'],
                                                  '' if r['records'] is None else r['records'],
                                                  ','.join(str(p) for p in r['place_ids']))))
    gwt_reader.write_atomic(path, '\n'.join(lines) + '\n')
    return path


RECORD_PERSONS_COLUMNS = ('role', 'name', 'birth', 'death', 'image_ark', 'image')


def write_record_persons(base, persons, image_ark):
    """Report the image reference as unchecked. No image is requested."""
    path = base + '.record-persons.tsv'
    with open(path, 'w', encoding='utf-8') as fh:
        fh.write('\t'.join(RECORD_PERSONS_COLUMNS) + '\n')
        for p in persons:
            fh.write('\t'.join(_clean(v) for v in (p['role'], p['name'], p['birth'] or '', p['death'] or '',
                                                   image_ark, 'unchecked')) + '\n')
    return path


def _saved_json(path):
    with open(path, encoding='utf-8-sig') as fh:
        doc = json.load(fh)
    if not isinstance(doc, dict):
        raise ValueError('expected a JSON object')
    # Accept a saved reader envelope as well as a raw export.
    return gwt_reader.scrub(doc.get('json', doc))


def _persistent_ark(value):
    """ARK id at the end of a persistent identifier's URL path, matching gedcomx_rows persona selection."""
    if not isinstance(value, str):
        return None
    try:
        path = urllib.parse.urlsplit(value.strip()).path.rstrip('/')
    except ValueError:
        return None
    m = ARK.search(path)
    return m.group(1) if m and path.endswith(m.group(1)) else None


def _saved_candidates(doc, ark):
    if ark:
        if not is_record(doc) or not doc['persons']:
            raise ValueError('expected a GEDCOM X record with people')
        # A fallback to the principal must not attach a different record's citation.
        identifiers = {_persistent_ark(value) for person in doc['persons']
                       for value in (person.get('identifiers') or {}).get('http://gedcomx.org/Persistent', [])}
        identifiers.discard(None)
        if identifiers and ark not in identifiers:
            raise ValueError('the supplied ark does not match the saved record')
        rows = record_candidates(doc, ark)
        if not rows:
            raise ValueError('no matching or principal person in the record')
        return rows
    if not isinstance(doc, dict) or not isinstance(doc.get('entries'), list):
        raise ValueError('expected a saved search with entries')
    total = doc.get('results')
    if 'results' in doc and (type(total) is not int or total < len(doc['entries'])):
        raise ValueError('invalid search result count')
    if not doc['entries'] and total != 0:
        raise ValueError('an empty page needs an explicit zero result count')
    rows = []
    for entry in doc['entries']:
        # Validate each entry separately so two principals cannot hide a missing entry.
        matches = search_candidates({'entries': [entry]})
        if not matches:
            raise ValueError('an entry has no readable GEDCOM X person')
        rows.extend(matches)
    return rows


def cmd_saved(a, _reader):
    """gwt-read saved: convert a FamilySearch export the user saved. Local files only: this source has no
    transport, no credentials, no cache and no gate."""
    ark = ''
    if a.cmd == 'record':
        ark = ark_id(a.ark)
        if not ark:
            err('expected a record ark (1:1:XXXX-XXX)')
            return EXIT_USAGE
    elif a.cmd == 'search' and a.parents_only and not (a.father.strip() or a.mother.strip()):
        err('--parents-only needs --father or --mother')
        return EXIT_USAGE
    try:
        doc = _saved_json(a.input)
        if a.cmd == 'collections':
            if not is_collection_list(doc):
                raise ValueError('expected a catalogue with collectionList')
            rows = collection_rows(doc, a.name, a.year)
            out(f'source\t{SOURCE}')
            out(f'collections\t{write_collections(a.out, rows)}')
            out(f"results\t{len(rows)} of {len(doc['collectionList'])} collections")
            return EXIT_OK if rows else EXIT_EMPTY
        cands = _saved_candidates(doc, ark)
        if ark:
            persons = gwt_rank.gedcomx_persons(doc)
        kept = cands
        if getattr(a, 'parents_only', False):
            kept = parents_only_kept(cands, a.father, a.mother)
            out(f'parents-only\t{len(kept)} of {len(cands)} records kept')
        near = getattr(a, 'near', ())
        novelty = novelty_rows(kept, near)
        groups = person_rows(kept)
        digest = hashlib.sha256(json.dumps(doc, sort_keys=True).encode()).hexdigest()
        source = record_url(ark) if ark else 'urn:sha256:' + digest
        options = [source, digest, near, getattr(a, 'parents_only', False), getattr(a, 'father', ''), getattr(a, 'mother', '')]
        key = gwt_reader.search_key(json.dumps(options), ['fs', a.cmd, ark])
        env = gwt_reader.envelope(source, json_body=doc, offline=True, sha256_json=digest)
        base = gwt_reader.write_search(a.out, key, env, cands)
        gwt_reader.print_paths(SOURCE, base, out)
        out(f'novelty\t{write_novelty(base, novelty)}')
        out(f'persons\t{write_persons(base, groups)}')
        out(f'people\t{len(groups)} in {len(kept)} records')
        if ark:
            path = write_record_persons(base, persons, image_ark_of(doc))
            out(f'record-persons\t{path}')
        out(f'results\t{len(cands)} read')
        return EXIT_OK if kept else EXIT_EMPTY
    except (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError) as exc:
        err(f'cannot convert saved {a.cmd}: {exc}')
        return EXIT_ERROR


def _pares_control_probe(R, url, h):
    """The on_empty check for a pares search: the source's declared canary, read live through the gate at
    its normal pace. True only when the canary answers with at least its minimum: the site is fine, so the empty
    page is that query's own problem. A canary that reads short, cannot be reached (a 5xx, a dropped connection)
    or meets a paused gate keeps the wall; one that meets a wall itself raises that Stop, with its own gate signal.
    None when `url` is the canary: a canary never proves itself."""
    ctl = next(s['controls'][0] for s in LEGACY if s['id'] == 'pares')
    args = argparse.ArgumentParser()
    _pares_search_args(args)
    ns = args.parse_args(list(ctl['argv']))
    probe = gwt_pares.search_url(ns.given, ns.surname, ns.words)
    if url == probe:
        return None

    def on_empty():
        try:
            _st, _rh, body, _cached = R.get(probe, h, refresh=True, page=gwt_pares.is_results)
        except gwt_reader.Stop as e:
            if e.verdict in ('http', 'unexpected', 'transient'):
                return False    # no proof the site is fine: the empty page keeps its wall
            raise
        except Paused as _paused:   # another lane paused the gate: no proof either
            return False
        return len(gwt_pares.search_candidates(body.decode('utf-8', 'replace'))) >= ctl['min_count']
    return on_empty


def cmd_pares_search(a, R):
    if not (a.given or a.surname or a.words):
        err('give --given, --surname, --words or any of them')
        return EXIT_USAGE
    url = gwt_pares.search_url(a.given, a.surname, a.words)
    h = {'accept': gwt_pares.ACCEPT, 'accept-language': gwt_pares.LANGUAGE}
    # the site answers a search only inside a session: unless the answer is already cached, fetch the search
    # form first (through the gate like any request) so the cookie jar holds the session cookie
    if a.refresh or R.cache.lookup('GET', url, h) is None:
        R.get(gwt_pares.FORM_URL, h, refresh=True, page=gwt_pares.is_form)
    key = gwt_reader.search_key(url, ['pares', a.given] + list(a.surname) + [a.words])
    try:
        return _save_page(a, R, url, h, gwt_pares.is_results, key, gwt_pares.search_candidates, gwt_pares.total,
                          on_empty=_pares_control_probe(R, url, h))
    except gwt_reader.Unreadable as e:
        err(str(e))
        out("results\tunreadable: the page came back empty, but the source's control answered; this query, "
            "not the site (nothing saved, no gate hit; log it as unproven)")
        return gwt_reader.EXIT_UNREADABLE


def cmd_pares_record(a, R):
    did = gwt_pares.description_id(a.id)
    if not did:
        err('%r is not a PARES description id (digits) or its URL' % a.id)
        return EXIT_USAGE
    h = {'accept': gwt_pares.ACCEPT, 'accept-language': gwt_pares.LANGUAGE}
    return _save_page(a, R, gwt_pares.description_url(did), h, gwt_pares.is_description, 'pares-record-' + did,
                      lambda p: gwt_pares.record_candidates(p, did), lambda p: None)


def cmd_genae_search(a, R):
    if not (a.given or a.surname):
        err('give --given, --surname or both')
        return EXIT_USAGE
    if a.year_from > a.year_to:
        err(f'--from {a.year_from} is after --to {a.year_to}: the range is empty')
        return EXIT_USAGE
    if a.locality is not None and not a.locality.strip():
        err("--locality is blank: give the site's numeric locality id or a listed name, or leave the flag out for a regional search")
        return EXIT_USAGE
    if a.locality:   # an id too: the site ignores an l it does not know, and an id belongs to one province
        # the form lists the localities and rarely changes: the cache's own age, never --refresh
        _st, _rh, mbody, _cached = R.get(gwt_genae.LOCALITIES_URL, {'accept': gwt_genae.ACCEPT,
                                         'accept-language': gwt_genae.LANGUAGE}, page=gwt_genae.is_locality_list,
                                         parse_error=gwt_genae.is_search_form)
        try:
            a.locality, label = gwt_genae.resolve_locality(a.locality, a.province,
                                                           gwt_genae.locality_map(mbody.decode('utf-8', 'replace')))
        except gwt_genae.LocalityFormError as exc:
            err(str(exc))
            return EXIT_ERROR
        except gwt_genae.LocalityError as exc:
            err(str(exc))
            return EXIT_USAGE
        out('locality\t%s\t%s' % (a.locality, label))
    sur = (list(a.surname) + ['', ''])[:2]
    query = gwt_genae.params(a.given, sur[0], sur[1], a.province, a.locality, a.year_from, a.year_to)
    h = {'accept': gwt_genae.ACCEPT, 'accept-language': gwt_genae.LANGUAGE, 'hx-request': 'true'}
    cands, pages, seen = [], {}, set()
    for block in gwt_genae.BLOCKS:
        url = gwt_genae.block_url(block, query)
        status, rh, body, cached = R.get(url, h, refresh=a.refresh, page=lambda p, b=block: gwt_genae.is_block(p, b))
        page = body.decode('utf-8', 'replace')
        n = len(gwt_genae.rows(page))
        pages[block] = {'url': url, 'html': page, 'rows': n, 'cut': gwt_genae.is_cut(n), 'from_cache': cached}
        for c in gwt_genae.candidates(page, block, url):
            if c['id'] not in seen:   # a marriage both spouses match is in the groom and the bride blocks
                seen.add(c['id'])
                cands.append(c)
    if a.locality:   # a filtered table can omit the Localidad column: mark the filter, never fill the place
        for c in cands:
            if not c.get('locality'):
                c['place_filter'] = label
    key = gwt_reader.search_key(gwt_genae.block_url('bautismos', query), ['genae', a.given] + list(a.surname))
    cached = all(p['from_cache'] for p in pages.values())
    env = gwt_reader.envelope(gwt_genae.block_url('bautismos', query), None,
                              text=' '.join(gwt_genae.text(p['html']) for p in pages.values()), blocks=pages,
                              from_cache=cached)
    base = gwt_reader.write_search(a.out, key, env, cands)
    gwt_reader.print_paths(gwt_genae.SOURCE, base, out)
    out('results\t%s%s' % (', '.join('%s %d%s' % (b, pages[b]['rows'], '+ (cut: narrow the search)' if pages[b]['cut'] else '')
                                     for b in gwt_genae.BLOCKS), ' (cache)' if cached else ''))
    return EXIT_OK if cands else EXIT_EMPTY


def _boe_phrase(name):
    return ' '.join((name or '').split())


def _boe_read(a, R, phrase, pages, born=None):
    """The candidates of one phrase over up to `pages` pages of results, how many rows the site found, and whether
    every page read came from the cache rather than the site."""
    h = {'accept': gwt_boe.ACCEPT, 'accept-language': gwt_boe.LANGUAGE}
    url = gwt_boe.search_url(phrase, a.year_from, a.year_to)
    cands, found, first, cached_all = [], 0, url, True
    for n in range(pages):
        status, rh, body, cached = R.get(url, h, refresh=a.refresh, page=gwt_boe.is_results)
        cached_all = cached_all and cached
        page = body.decode('utf-8', 'replace')
        if n == 0:
            found = gwt_boe.total(page)
        cands += gwt_boe.candidates(page, phrase, a.near, born)
        url = gwt_boe.next_url(page)
        if not url or len(cands) >= found:
            break
    return first, cands, found, page, cached_all


def _boe_pdf_context(a, R, cands, phrase):
    """The words around the name in the PDF of the first `--pdf-context` acts that `--born` has not ruled out, one
    request each at the gate's pace. Without `pdftotext` nothing is fetched."""
    n = max(0, min(getattr(a, 'pdf_context', 0), 10))
    if not n:
        return
    if not shutil.which('pdftotext'):
        err('--pdf-context needs pdftotext (poppler-utils); nothing was fetched')
        return
    h = {'accept': 'application/pdf', 'accept-language': gwt_boe.LANGUAGE}
    for c in [c for c in cands if c['url'].endswith('.pdf') and not c.get('implausible')][:n]:
        # an HTML page served with 200 at a PDF URL is not the act: a STOP, never cached for 90 days
        status, rh, body, cached = R.get(c['url'], h, refresh=a.refresh, page=lambda p: p.startswith('%PDF'))
        txt = gwt_boe.pdf_text(body)
        ctx = gwt_boe.context(txt, phrase)
        c['context'] = ctx
        if ctx:
            c['note'] += ' | in the act: ...%s...' % ctx
        else:
            c['note'] += ' [name not whole in the text layer: open the PDF]'
        every = gwt_boe.parents_after(txt, phrase)    # one (father, mother) or None per occurrence of the name
        found = [p for p in every if p]
        if found:
            c['parents_in_act'] = [list(p) for p in found]
            same = gwt_boe.act_parents(every, getattr(a, 'parents', None))
            c['same_parents'] = same
            c['note'] = '[parents in the act: %s%s] ' % ('; '.join('%s y %s' % p for p in found), '' if same is None else
                                                        ', as in the tree' if same else ', NOT the tree\'s: another person?') + c['note']


def _boe_verdicts(cands):
    for c in cands:
        c['verdict'] = gwt_boe.verdict(c)
        c['note'] = '[%s] %s' % (c['verdict'], c['note'])


def cmd_boe_search(a, R):
    phrase = _boe_phrase(a.name)
    if len(phrase.split()) < 2:
        err('give --name with at least a given name and a surname')
        return EXIT_USAGE
    try:
        gwt_boe.check_search_options(a.year_from, a.year_to, a.pdf_context)
    except ValueError as exc:
        err(str(exc))
        return EXIT_USAGE
    first, cands, found, page, cached = _boe_read(a, R, phrase, max(1, min(a.pages, 5)), a.born)
    _boe_pdf_context(a, R, cands, phrase)
    _boe_verdicts(cands)
    words = ['boe', phrase, str(a.pages), str(a.pdf_context), str(a.born), str(a.parents)] + sorted(a.near)
    # the readable part is cut at 60 characters, so the options go into the hash too: a long name rerun with other
    # --born, --parents or --near still gets its own file
    key = gwt_reader.search_key('\n'.join([first] + words), words)
    env = gwt_reader.envelope(first, None, text=gwt_boe.text(page), total=found, from_cache=cached)
    base = gwt_reader.write_search(a.out, key, env, cands)
    gwt_reader.print_paths(gwt_boe.SOURCE, base, out)
    out('results\t%d of %d%s' % (len(cands), found, ' (cache)' if cached else ''))
    for v in ('consistent', 'open', 'excluded'):
        out('%s\t%d' % (v, sum(1 for c in cands if c['verdict'] == v)))
    return EXIT_OK if cands else EXIT_EMPTY


def cmd_insee_search(a, R=None):
    """Every line of the deaths files whose surname matches one --surname, as candidates. Offline: the files are a
    download the user made; nothing here touches the network."""
    surnames = [s for s in a.surname if gwt_insee.fold(s)]
    if not surnames:
        err('give at least one --surname')
        return EXIT_USAGE
    try:
        cands, files = gwt_insee.read_files(a.files, surnames)
    except gwt_insee.LayoutError as e:
        err('%s; nothing was written' % e)
        return EXIT_EMPTY
    except gwt_insee.EmptyFile as e:
        err('%s; nothing was written' % e)
        return EXIT_ERROR
    except OSError as e:
        err('cannot read %s: %s; nothing was written' % (e.filename or 'a file', e.strerror or e))
        return EXIT_ERROR      # a file that cannot be read is an error, never "no results"
    for f in files:
        if f['malformed']:
            err('%s: %d line%s %s a value out of INSEE\'s own rules (month over 12, day over 31, or a name with no '
                '"*"), kept as written and marked "malformed"' % (f['file'], f['malformed'],
                                                                  '' if f['malformed'] == 1 else 's',
                                                                  'keeps' if f['malformed'] == 1 else 'keep'))
    sums = sorted(f['sha256'] for f in files)
    words = ['insee'] + sorted(gwt_insee.fold(' '.join(surnames)))
    key = gwt_reader.search_key('\n'.join(['insee'] + sums + sorted(' '.join(gwt_insee.fold(s)) for s in surnames)),
                                words)
    env = gwt_reader.envelope('insee:' + ' '.join(f['file'] for f in files), None, files=files, surnames=surnames,
                              text='\n'.join('%s:%d %s' % (c['file'], c['line'], c['name']) for c in cands))
    base = gwt_reader.write_search(a.out, key, env, cands)
    gwt_reader.print_paths(gwt_insee.SOURCE, base, out)
    out('results\t%d of %d lines in %d file%s' % (len(cands), sum(f['lines'] for f in files), len(files),
                                                  '' if len(files) == 1 else 's'))
    return EXIT_OK if cands else EXIT_EMPTY


def _save_page(a, R, url, h, page_ok, key, to_cands, total_of, on_empty=None):
    status, rh, body, cached = R.get(url, h, refresh=a.refresh, page=page_ok, on_empty=on_empty)
    page = body.decode('utf-8', 'replace')
    cands = to_cands(page)
    env = gwt_reader.envelope(url, (rh or {}).get(FINAL_URL_HEADER), text=gwt_pares.text(page), html=page,
                              status=status, from_cache=cached)
    base = gwt_reader.write_search(a.out, key, env, cands)
    gwt_reader.print_paths(gwt_pares.SOURCE, base, out)
    total = total_of(page)
    out('results\t%s total, %d read%s' % ('?' if total is None else total, len(cands), ' (cache)' if cached else ''))
    return EXIT_OK if cands else EXIT_EMPTY


def _common(sp, ua_env):
    sp.add_argument('--lane', default=os.environ.get('GWT_AGENT', 'gwt-read'), help='who is asking, for the gate log')
    sp.add_argument('--cache-dir', default=os.environ.get('GWT_FSCACHE_DIR', '~/.cache/gwt-fscache'))
    sp.add_argument('--user-agent', default=os.environ.get(ua_env, 'gramps-web-toolkit (+https://github.com/GeiserX/gramps-web-toolkit)'))
    sp.add_argument('--refresh', action='store_true', help='skip the cache (the request still waits for the gate)')


def _boe_filters(sp):
    sp.add_argument('--from', dest='year_from', help='first publication year or yyyy-mm-dd (text search covers 1836 to 1959)')
    sp.add_argument('--to', dest='year_to', help='last publication year or yyyy-mm-dd (text search ends in 1959)')
    sp.add_argument('--pdf-context', type=int, default=0, help='read the PDF of the first N acts (0 to 10, default 0) and add the words '
                    'around the name to the note; one request each, needs pdftotext')
    sp.add_argument('--near', action='append', default=[], help='a word to look for in the title and department, '
                    'marked on the row, never a filter (a place, a trade); repeat for more')


# ---------------------------------------------------------------- the sources gwt-read knows
# Each source is a SPEC (see gwt_reader.spec_problems and read/_template.py) plus the functions that add its
# options and run its commands. The older sources are declared here; a new one lives in its own module, which
# gwt_reader.SOURCE_MODULES names, with the same keys at module level.


def _site_args(ua_env, gate_dir):
    def add(sp):
        _common(sp, ua_env)
        sp.add_argument('--gate-dir', help='default ' + gate_dir)
    return add


def _fs_site_args(sp):
    sp.add_argument('--account', default=os.environ.get('GWT_FS_ACCOUNT', 'default'),
                    help='names the account; each account gets its own gate (pace)')
    _common(sp, 'GWT_FS_USER_AGENT')
    sp.add_argument('--gate-dir', help='default ~/.cache/gwt-gate-fs-<account>')
    sp.add_argument('--control-ark', default=os.environ.get('GWT_FS_CONTROL_ARK', ''),
                    help='a record your account can read; on a 403 for a record, it is read again (no cache) and, '
                    'when it answers, the 403 is that record\'s access ("restricted", exit 5), not a block')


def _pares_search_args(s):
    s.add_argument('--given', default='')
    s.add_argument('--surname', action='append', default=[], help='first surname, then again for the second')
    s.add_argument('--words', default='', help='more words to find anywhere in a description')


def _pares_record_args(r):
    r.add_argument('id')


def _genae_search_args(s):
    s.add_argument('--given', default='')
    s.add_argument('--surname', action='append', default=[], help='first surname, then again for the second')
    s.add_argument('--province', default='mu', choices=gwt_genae.PROVINCES)
    s.add_argument('--locality', default=None, help="the site's numeric locality id, or its listed name: resolved against the search form first; an unknown, blank or ambiguous value stops the search")
    s.add_argument('--from', dest='year_from', type=int, default=1503)
    s.add_argument('--to', dest='year_to', type=int, default=1986)


def _boe_search_args(s):
    s.add_argument('--name', required=True, help='given name and surname(s), read as one phrase')
    s.add_argument('--parents', help='the parents\' first names the tree holds, "Father y Mother": with --pdf-context, an act that writes other parents is marked')
    s.add_argument('--born', type=int, help='birth year of the person: an act published before it or over 100 years after it is marked IMPLAUSIBLE, never hidden')
    s.add_argument('--pages', type=int, default=1, help='pages of 50 results to read, 1 to 5 (default 1)')
    _boe_filters(s)


def _insee_search_args(s):
    s.add_argument('--files', nargs='+', required=True, help="INSEE deaths files (deces-YYYY.txt), downloaded once")
    s.add_argument('--surname', action='append', default=[], help='a surname to keep; repeat for more, a line '
                   'matching any of them is kept, so one pass serves a branch')


def _fs_search_args(s):
    s.add_argument('--given', default='')
    s.add_argument('--surname', action='append', default=[], help='first surname, then again for the second')
    s.add_argument('--by', type=int, help='birth or baptism year')
    s.add_argument('--dy', type=int, help='death or burial year')
    s.add_argument('--years', type=int, default=2, help='search each year +-N (default 2)')
    s.add_argument('--place', default='', help='any place in the record')
    s.add_argument('--father', default='', help='"Given Surname"')
    s.add_argument('--mother', default='', help='"Given Surname"')
    s.add_argument('--collection', default='', help='a FamilySearch collection id')
    s.add_argument('--count', type=int, default=20, choices=range(1, 101), metavar='1-100')


def _fs_record_args(r):
    r.add_argument('ark')


def _saved_search_args(s):
    s.add_argument('--input', required=True, help='a records search saved as JSON (or a gwt-read answer file)')
    s.add_argument('--near', action='append', default=[], help='mark rows whose place holds this word; never a filter')
    s.add_argument('--father', default='', help='"Given Surname", for --parents-only')
    s.add_argument('--mother', default='', help='"Given Surname", for --parents-only')
    s.add_argument('--parents-only', action='store_true',
                   help='mark records whose relatives do not name --father or --mother as out')


def _saved_record_args(r):
    r.add_argument('ark', help='1:1:XXXX-XXX or its https://.../ark:/61903/ URL')
    r.add_argument('--input', required=True, help='the GEDCOM X record saved as JSON')


def _saved_collections_args(c):
    c.add_argument('--input', required=True, help='the collection catalogue saved as JSON')
    c.add_argument('--name', default='', help='keep collections whose title carries these words')
    c.add_argument('--year', type=int, help='keep collections whose years cover this year')


def _default_build(src, a, urlopen, gate):
    """The Reader of a public source: its own gate and cache rules, no token."""
    gate = gate or Gate(a.gate_dir or '~/.cache/gwt-gate-%s' % src['id'], **src['pace'])
    return gwt_reader.Reader(FSCache(a.cache_dir, rules=src['cache_rules']), gate, a.lane,
                             urllib_fetcher(None, a.user_agent, urlopen), log=err)


def _pares_build(src, a, urlopen, gate):
    # cookies live in memory for this run only: the session cookie never reaches the cache or a file
    urlopen = urlopen or urllib.request.build_opener(_Redirect(), urllib.request.HTTPCookieProcessor()).open
    return _default_build(src, a, urlopen, gate)


def _fs_build(src, a, urlopen, gate):
    token = token_from_env()
    if not token:
        err('no session token: set GWT_FS_TOKEN, or GWT_FS_TOKEN_FILE to a file holding it (mode 600)')
        return EXIT_USAGE
    acct = gwt_reader.slug(a.account)
    gate = gate or Gate(a.gate_dir or '~/.cache/gwt-gate-fs-%s' % acct, **FS_PACE)
    cache = FSCache(a.cache_dir, rules=FAMILYSEARCH_RULES)
    return gwt_reader.Reader(cache, gate, a.lane, urllib_fetcher(token, a.user_agent, urlopen), log=err)


# Canaries: a search any working copy of the site answers with at least min_count rows, read without the cache.
# Public and neutral on purpose: very common names, never a family's own surname. The older sources leave the page
# markers empty: they check their pages with their own functions (gwt_pares.is_results, gwt_genae.is_block,
# gwt_boe.is_results), so the markers would be a second copy of the same rule.
LEGACY = (
    {'id': 'pares', 'help': "PARES, the Spanish state archives' catalogue; public, no account",
     'pace': gwt_pares.PACE, 'cache_rules': PARES_RULES,
     # one surname alone is too broad: the site answers "too many results" (a page with no rows) instead
     'controls': [{'argv': ['--given', 'Cristóbal', '--surname', 'Colón'], 'min_count': 10}],
     'result_markers': [], 'negative_markers': [],
     'site_args': _site_args('GWT_PARES_USER_AGENT', '~/.cache/gwt-gate-pares'), 'build': _pares_build,
     'search_help': 'a catalogue search; writes the page and its candidates', 'add_search_args': _pares_search_args,
     'search': cmd_pares_search,
     'record_help': 'one archival description by its id', 'add_record_args': _pares_record_args,
     'record': cmd_pares_record},
    {'id': 'genae', 'help': 'Genae, a volunteer index of parish baptisms, marriages and burials; public',
     'pace': gwt_genae.PACE, 'cache_rules': GENAE_RULES,
     # the site's robots.txt disallows its search pages for every robot: no automated searches beyond the user's own
     'controls': [],      # no canary on genae
     'result_markers': [], 'negative_markers': [],
     'site_args': _site_args('GWT_GENAE_USER_AGENT', '~/.cache/gwt-gate-genae'), 'build': _default_build,
     'search_help': 'a search over baptisms, marriages and burials; first page of each',
     'add_search_args': _genae_search_args, 'search': cmd_genae_search},
    {'id': 'boe', 'help': 'BOE and Gaceta de Madrid, a name in the text of official acts; public',
     'pace': gwt_boe.PACE, 'cache_rules': BOE_RULES,
     'controls': [{'argv': ['--name', 'Manuel Rodríguez'], 'min_count': 10}],
     'result_markers': [], 'negative_markers': [],
     'site_args': _site_args('GWT_BOE_USER_AGENT', '~/.cache/gwt-gate-boe'), 'build': _default_build,
     'search_help': 'one phrase in quotes, the first page of results', 'add_search_args': _boe_search_args,
     'search': cmd_boe_search},
    {'id': 'insee', 'help': "INSEE's French deaths files from data.gouv.fr, read offline; no request",
     'pace': {'start': 0.0, 'floor': 0.0, 'ceil': 0.0}, 'cache_rules': (), 'controls': [],
     'result_markers': [], 'negative_markers': [], 'offline': True,
     'search_help': 'every line of the files whose surname matches, as candidates',
     'add_search_args': _insee_search_args, 'search': cmd_insee_search},
    {'id': 'familysearch', 'help': 'FamilySearch historical records, with your own session token',
     'pace': FS_PACE, 'cache_rules': FAMILYSEARCH_RULES,
     'controls': [{'argv': ['--surname', 'Smith'], 'min_count': 10}],
     'result_markers': [], 'negative_markers': [],
     'site_args': _fs_site_args, 'build': _fs_build,
     'search_help': 'a records search; writes the answer and its candidates', 'add_search_args': _fs_search_args,
     'search': cmd_search,
     'record_help': 'one indexed record by its ark', 'add_record_args': _fs_record_args, 'record': cmd_record},
)
_MODULE_KEYS = ('add_search_args', 'search', 'add_record_args', 'record')


def module_source(mod):
    """A source module as a registry entry: its SPEC plus its command functions."""
    src = dict(mod.SPEC)
    for k in _MODULE_KEYS:
        if hasattr(mod, k):
            src[k] = getattr(mod, k)
    src.setdefault('site_args', _site_args('GWT_%s_USER_AGENT' % src['id'].upper().replace('-', '_'),
                                           '~/.cache/gwt-gate-%s' % src['id']))
    src.setdefault('build', _default_build)
    src.setdefault('search_help', 'a search; writes the answer and its candidates')
    src.setdefault('record_help', 'one record by its id')
    return src


def sources(modules=None):
    """{id: entry} of every source, in the order --help lists them: the older ones, then each module in
    gwt_reader.SOURCE_MODULES that has a SPEC."""
    out = {s['id']: s for s in LEGACY}
    for name in gwt_reader.SOURCE_MODULES if modules is None else modules:
        mod = name if not isinstance(name, str) else __import__(name)
        if hasattr(mod, 'SPEC'):
            src = module_source(mod)
            bad = gwt_reader.spec_problems(src)
            if bad or src['id'] in out:
                raise ValueError('%s: %s' % (getattr(mod, '__name__', mod), '; '.join(bad) or 'id already taken'))
            out[src['id']] = src
    return out


# ---------------------------------------------------------------- canary controls


def _canary(src, sp, ctl, a, R):
    """(rows read, exit code) of one canary search, read without the cache into a scratch folder."""
    with tempfile.TemporaryDirectory() as tmp:
        ns = sp.parse_args(list(ctl['argv']) + ['--out', tmp])
        for k, v in vars(a).items():
            if not hasattr(ns, k):
                setattr(ns, k, v)
        ns.refresh, ns.out = True, tmp
        with contextlib.redirect_stdout(io.StringIO()):
            code = src['search'](ns, R)
        n = 0
        for name in os.listdir(tmp):
            if name.endswith('.candidates.json'):
                with open(os.path.join(tmp, name), encoding='utf-8') as f:
                    n += len(json.load(f)['candidates'])
    return n, code


def run_controls(src, sp, a, R, when='control', undo=None):
    """Run every canary of the source. Prints one `control` line each; EXIT_OK when every one reads at least its
    minimum, else EXIT_WALL with a `void` line (after `undo()`, which removes what the bracketed search left): a run
    bracketed by a short canary proves nothing."""
    short = 0
    for ctl in src['controls']:
        n, code = _canary(src, sp, ctl, a, R)
        ok = code in (EXIT_OK, EXIT_EMPTY) and n >= ctl['min_count']
        short += not ok
        out('control\t%s\t%s\t%d read, want at least %d\t%s' % (when, ' '.join(ctl['argv']), n, ctl['min_count'],
                                                               'ok' if ok else 'SHORT'))
    if short:
        if undo:
            undo()
        out('void\t%s: %d of %d canaries read less than their minimum; read nothing here as "no results"'
            % (src['id'], short, len(src['controls'])))
        return gwt_reader.EXIT_WALL
    return EXIT_OK


def parser(srcs=None):
    srcs = sources() if srcs is None else srcs
    p = argparse.ArgumentParser(prog='gwt-read', description=__doc__.split('\n')[0],
                                epilog=__doc__[__doc__.index('Exit codes:'):],
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sites = p.add_subparsers(dest='site', required=True)
    for src in srcs.values():
        sp = sites.add_parser(src['id'], help=src['help'])
        if src.get('site_args'):
            src['site_args'](sp)
        sub = sp.add_subparsers(dest='cmd', required=True)
        s = sub.add_parser('search', help=src['search_help'])
        src['add_search_args'](s)
        if src['controls']:
            s.add_argument('--controls', choices=('before', 'after', 'both'),
                           help='run the source\'s canary searches (no cache) before, after or around this one; '
                           'a short canary makes the run void (exit 3)')
        s.add_argument('--out', required=True)
        if src.get('record'):
            r = sub.add_parser('record', help=src['record_help'])
            src['add_record_args'](r)
            r.add_argument('--out', required=True)
        if src['controls']:
            sub.add_parser('control', help='run the canary searches (no cache): exit 0 when each reads at least its '
                           'minimum, 3 (void) otherwise')
        src['_search_parser'] = s
    _saved_parser(sites)
    return p


def _saved_parser(sites):
    """gwt-read saved: a path of its own, outside the source registry. It reads only the files it is given, so it
    takes no cache, gate, lane, account or user-agent option, and has no canary."""
    sp = sites.add_parser('saved', help='FamilySearch JSON you already saved, converted offline; no request, no token')
    sub = sp.add_subparsers(dest='cmd', required=True)
    for cmd, add, what in (('search', _saved_search_args, 'a saved records search'),
                           ('record', _saved_record_args, 'a saved GEDCOM X record'),
                           ('collections', _saved_collections_args, 'a saved collection catalogue')):
        c = sub.add_parser(cmd, help=what)
        add(c)
        c.add_argument('--out', required=True)


def main(argv=None, urlopen=None, gate=None, srcs=None):
    srcs = sources() if srcs is None else srcs
    a = parser(srcs).parse_args(argv)
    if a.site == 'saved':
        return cmd_saved(a, None)           # local files only: no gate, no cache, no fetcher
    src = srcs[a.site]
    if src.get('offline'):
        return src['search'](a, None)       # offline: no gate, no cache, no fetcher
    R = src['build'](src, a, urlopen, gate)
    if isinstance(R, int):
        return R
    if a.cmd == 'control':
        return _run(R, lambda a, R: run_controls(src, src['_search_parser'], a, R), a)
    cmd = src[a.cmd]
    when = getattr(a, 'controls', None)
    if not when:
        return _run(R, cmd, a)

    def bracketed(a, R):
        a.refresh = True    # the canaries prove the site works now, so the search they bracket is read now too
        if when in ('before', 'both'):
            c = run_controls(src, src['_search_parser'], a, R, 'before')
            if c:
                return c
        if when == 'before':
            return cmd(a, R)
        stored = []
        store = R.cache.store

        def track_store(*args):
            saved = store(*args)
            if saved:
                stored.append(args[:4])
            return saved

        R.cache.store = track_store
        try:
            with gwt_reader.stage_writes() as files:
                code = cmd(a, R)
        finally:
            R.cache.store = store
        if when in ('after', 'both') and code in (EXIT_OK, EXIT_EMPTY):
            undo = lambda: _undo(files, R.cache, stored)
            try:
                c = run_controls(src, src['_search_parser'], a, R, 'after', undo)
            except BaseException:
                undo()      # a canary that was stopped proved nothing either: the run is void all the same
                raise
            if c:
                return c
        try:
            for tmp, path in files:
                os.replace(tmp, path)
        finally:
            for tmp, _ in files:
                with contextlib.suppress(FileNotFoundError):
                    os.unlink(tmp)
        return code
    return _run(R, bracketed, a)


def _undo(files, cache, stored):
    """Discard only this run's staged files, even if another lane wrote the same final path."""
    for tmp, path in files:
        try:
            os.remove(tmp)
        except FileNotFoundError:
            continue
        out('removed\t%s' % path)
    for method, url, headers, data in stored:
        cache.forget(method, url, headers, data)


def _run(R, cmd, a):
    try:
        return cmd(a, R)
    except gwt_reader.Stop as e:
        err(str(e))
        return e.exit_code
    except Paused as e:
        err('%s; do other work' % e)
        return EXIT_PAUSED


if __name__ == '__main__':
    sys.exit(main())
