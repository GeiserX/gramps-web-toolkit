#!/usr/bin/env python3
"""gwt-read: run a record search or read one record on a record site, slowly, cached, and stopping on any block.

  gwt-read pares search [--given G] [--surname S [--surname S2]] [--words "W ..."] --out DIR
  gwt-read pares record ID --out DIR                  ID: a PARES description id or its URL
  gwt-read genae search [--given G] [--surname S [--surname S2]] [--province mu] [--locality L] [--from Y] [--to Y]
                        --out DIR
  gwt-read boe search --name "Given Surname1 [Surname2]" [--from Y] [--to Y] [--born Y] [--parents "F y M"]
                      [--pdf-context N] [--near W] [--pages N] --out DIR
  gwt-read insee search --files FILE [FILE ...] --surname S [--surname S2 ...] --out DIR
  gwt-read familysearch search [--given G] [--surname S [--surname S2]] [--by Y] [--dy Y] [--my Y] [--years N]
                               [--place P] [--father "G S"] [--mother "G S"] [--collection ID]
                               [--count N] [--pages N] [--near WORD] --out DIR
  gwt-read familysearch ledger [--person I-ID] --out DIR
  gwt-read familysearch collections [--name W] [--year Y] --out DIR
  gwt-read familysearch record ARK --out DIR          ARK: 1:1:XXXX-XXX or its https://.../ark:/61903/ URL
  gwt-read SOURCE control                             the source's canary searches, read without the cache
  gwt-read SOURCE search ... --controls before|after|both

PARES (the Spanish state archives' catalogue), Genae (a volunteer index of parish baptisms, marriages and
burials) and the BOE and Gaceta de Madrid search are public: no account and no token. Genae rows are an index, never
the record; a BOE hit is a mention of a name in an official act, never a record of a person. `insee` reads INSEE's
French deaths files the user downloaded from data.gouv.fr, offline: no request, no gate, no cache.

The FamilySearch session token is the one the signed-in browser already holds (its `fssessionid` cookie), read from
the file named in $GWT_FS_TOKEN_FILE (mode 600, written by the secret store; there is no variable and no
argument that holds the token itself). The token is sent only to https://www.familysearch.org, never on a redirect
to another host. The tool never asks for a password and never logs in.

Every request is served from gwt-fscache when it can be, and otherwise waits for its slot in the site's or
account's gwt-gate (FamilySearch one request every 30 s at best, PARES one every 15 s, see docs/read.md), so a
search already run costs nothing.

Writes <out>/<key>.json (the answer) and <out>/<key>.candidates.json (what gwt-rank reads), and prints
`source`, `evidence`, `candidates` and `results` lines. It never writes the ledger.

Exit codes: 0 ok, 1 an error answer (nothing saved; insee: a file that cannot be read or holds no line), 2 no results
(insee: also a line out of INSEE's layout, with nothing written: no candidates file means it was not "none"), 3 rate limit, block, captcha or empty page
(HTTP 429: every lane on the account pauses; HTTP 403: the account's gate is blocked for 24 h; do other
work; also a canary that read less than its minimum: the run is void), 4 signed out or the token
expired (a token file renewed under the run is retried once, strictly re-read; otherwise only this
account's lanes park until the file changes, up to the gate's auth ceiling of 2 h, then the run exits 4
all the same; never a retry loop), 5 restricted (a FamilySearch record refused to this access
level, not a block; the gate is not told), 6 the account's gate is paused (nothing was requested), 7 unreadable
(pares: an empty page the source's control answered: this query's own problem, not a block; nothing saved, the
gate only logs it), 8 the site is down or did not answer (a 500, 502, 503 or 504, or no connection: nothing saved,
nothing retried, the gate is not told; for FamilySearch a cut connection is a stop to tell the person), 64 usage (no usable token file).
"""
import argparse, contextlib, datetime, errno, fcntl, io, json, os, re, shutil, stat, sys, tempfile, urllib.error, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
try:                     # installed: the other tools are modules beside this one
    import gwt_reader
    import gwt_pares
    import gwt_genae
    import gwt_boe
    import gwt_insee
    from gwt_fscache import FSCache, FAMILYSEARCH_RULES, PARES_RULES, GENAE_RULES, BOE_RULES
    from gwt_gate import Gate, Paused, AuthDead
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
    from gwt_gate import Gate, Paused, AuthDead
    import gwt_rank

from gwt_reader import EXIT_OK, EXIT_ERROR, EXIT_EMPTY, EXIT_PAUSED, EXIT_DEAD  # noqa: E402

FS_HOST = 'https://www.familysearch.org'
SEARCH_PATH = '/service/search/hr/v2/personas'
ARK = re.compile(r'(?:ark:/61903/)?(1:1:[A-Z0-9]+(?:-[A-Z0-9]+)+)(?:[/?#]|$)')
ACCEPT_SEARCH = 'application/json'
ACCEPT_RECORD = 'application/x-gedcomx-v1+json'
# A slow pace for one account: at best one request every 30 s (120 an hour), never faster than one every
# 20 s, and after a hit one every 120 s. The gate defaults (15 s, floor 8 s) are for a machine-wide pace.
FS_PACE = {'start': 30.0, 'floor': 20.0, 'ceil': 120.0}
SOURCE = 'familysearch'
EXIT_USAGE = 64
COLLECTIONS_PATH = '/search/orchestration/collectionListData'
COLLECTIONS_COLUMNS = ('id', 'title', 'years', 'region', 'type', 'records', 'place_ids')


def _split(full):
    w = (full or '').split()
    return (w[0], ' '.join(w[1:])) if w else ('', '')


def search_url(given='', surnames=(), by=None, dy=None, my=None, years=2, place='', father='', mother='',
               collection='', count=20, offset=0, host=FS_HOST):
    """The search the site's own records search runs, as JSON. Years become a from/to range of +-years."""
    q = []
    if given:
        q.append(('q.givenName', given))
    sur = ' '.join(s for s in surnames if s)
    if sur:
        q.append(('q.surname', sur))
    for key, y in (('birthLikeDate', by), ('deathLikeDate', dy), ('marriageLikeDate', my)):
        if y:
            q += [(f'q.{key}.from', str(int(y) - years)), (f'q.{key}.to', str(int(y) + years))]
    if place:
        q.append(('q.anyPlace', place))
    for role, name in (('father', father), ('mother', mother)):
        g, s = _split(name)
        if g:
            q.append((f'q.{role}GivenName', g))
        if s:
            q.append((f'q.{role}Surname', s))
    if collection:
        q.append(('f.collectionId', str(collection)))
    q += [('count', str(count)), ('offset', str(offset))]
    return host + SEARCH_PATH + '?' + urllib.parse.urlencode(q, quote_via=urllib.parse.quote)


def ark_id(arg):
    """'1:1:ABCD-123' from an ark id or URL, else None."""
    m = ARK.search((arg or '').strip())
    return m.group(1) if m else None


def record_url(ark, host=FS_HOST):
    return f'{host}/ark:/61903/{ark}'


IMAGE_ARK_ONLY = re.compile(r'3:1:[A-Z0-9]+(?:-[A-Z0-9]+)+')
IMAGE_ARK = re.compile(r'ark:/61903/(' + IMAGE_ARK_ONLY.pattern + ')')


def image_ark_of(doc):
    """The record's image ark (3:1:...), from the source descriptions first, then anywhere in the document."""
    for blob in (json.dumps(doc.get('sourceDescriptions') or []), json.dumps(doc)):
        m = IMAGE_ARK.search(blob)
        if m:
            return m.group(1)
    return ''


def image_url(ark, host=FS_HOST):
    """The deepzoom descriptor of an image: a small XML, never the image itself."""
    return f'{host}/service/records/storage/deepzoomcloud/dz/v1/{ark}/image.xml'


def is_dzi(text):
    """The descriptor of an open image is XML with the Image and TileSize tags."""
    return '<Image' in text and 'TileSize' in text


def is_search(doc):
    return isinstance(doc, dict) and isinstance(doc.get('entries', []), list) and ('entries' in doc or 'results' in doc)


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


def urllib_fetcher(token, user_agent, urlopen=urllib.request.urlopen):
    """A gwt-fscache fetcher that adds the token itself (when there is one), so the headers the cache sees
    never carry it. HTTP errors come back as their status, never raised."""
    def fetch(method, url, headers, data):
        h = dict(headers or {})
        if token:
            h['authorization'] = 'Bearer ' + token
        h['user-agent'] = user_agent
        req = urllib.request.Request(url, data=data, headers=h, method=method)
        try:
            with urlopen(req, timeout=60) as r:
                rh, body = dict(r.headers), r.read()
                final = r.geturl()
                if final and final != url:
                    rh[FINAL_URL_HEADER] = final    # a redirect; the cache keeps it with the answer
                return r.status, rh, body
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers or {}), e.read()
        except OSError as e:
            return 0, {}, str(e).encode()
    return fetch


FS_HOSTNAME = 'www.familysearch.org'
TOKEN_MAX = 4096


def token_host_ok(url):
    """True only for an https URL whose host part is exactly www.familysearch.org: no user info, no other port,
    no lookalike host, no other case."""
    try:
        u = urllib.parse.urlsplit(url)
        return u.scheme == 'https' and u.netloc == FS_HOSTNAME
    except ValueError:
        return False


class _SameHostRedirect(urllib.request.HTTPRedirectHandler):
    """Follows a redirect only to the same host: urllib copies every header, the token included, to the target."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not token_host_ok(urllib.parse.urljoin(req.full_url, newurl)):
            return None             # the 3xx comes back as its status; the token goes nowhere else
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fs_fetcher(token, user_agent, urlopen=None):
    """The fetcher of the FamilySearch reader. It adds the token (the cache never sees it) only to
    https://www.familysearch.org; a URL anywhere else is refused before any request, a redirect to another host
    is not followed, and an answer that ended on another host is dropped."""
    # No proxy from HTTPS_PROXY and friends: the token goes straight to familysearch.org, not through another hop.
    urlopen = urlopen or urllib.request.build_opener(urllib.request.ProxyHandler({}), _SameHostRedirect).open

    def fetch(method, url, headers, data):
        if not token_host_ok(url):
            return 0, {}, b'refused: the session token is only sent to https://' + FS_HOSTNAME.encode()
        h = dict(headers or {})
        h['authorization'] = 'Bearer ' + token
        h['user-agent'] = user_agent
        req = urllib.request.Request(url, data=data, headers=h, method=method)
        try:
            with urlopen(req, timeout=60) as r:
                rh, body = dict(r.headers), r.read()
                final = r.geturl()
                if final and final != url:
                    if not token_host_ok(final):
                        return 0, {}, b'refused: the answer came from another host'
                    rh[FINAL_URL_HEADER] = final
                return r.status, rh, body
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers or {}), e.read()
        except OSError as e:
            return 0, {}, str(e).encode()
    return fetch


def token_path(account, explicit=''):
    """The file that holds this account's token: --token-file, else $GWT_FS_TOKEN_FILE_<ACCOUNT> (a second account),
    else $GWT_FS_TOKEN_FILE for the default account."""
    if explicit:
        return explicit
    slug = re.sub(r'[^A-Z0-9]+', '_', (account or 'default').upper()).strip('_')
    path = os.environ.get('GWT_FS_TOKEN_FILE_' + slug)
    if not path and (account or 'default') == 'default':
        path = os.environ.get('GWT_FS_TOKEN_FILE')
    return path or ''


def token_from_file(path):
    """(token, problem): the one-line token in `path`, or '' and why not. Refused when another user can read the
    file, when it is empty, long or has anything but printable ASCII on one line. The text of the token is never
    in the problem."""
    if not path:
        return '', 'no token file: set GWT_FS_TOKEN_FILE (or --token-file) to a file the secret store wrote, mode 600'
    path = os.path.expanduser(path)
    try:
        # Open first, then look at the open descriptor: no gap between the check and the read. A symlink is refused
        # and a FIFO does not block the open (O_NONBLOCK), then it fails the regular-file check.
        fd = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0))
        with os.fdopen(fd, encoding='ascii') as f:
            st = os.fstat(f.fileno())
            if not stat.S_ISREG(st.st_mode):
                return '', f'{path} is not a regular file'
            if os.name != 'nt' and st.st_mode & 0o077:
                return '', f'{path} can be read by other users: chmod 600 it first'
            raw = f.read()
    except OSError as e:
        if e.errno == errno.ELOOP:
            return '', f'{path} is a symlink: point the setting at the real file'
        return '', f'cannot read the token file {path}'
    except UnicodeDecodeError:
        return '', f'{path} is not ASCII text'
    tok = raw.strip()
    if not tok or len(tok) > TOKEN_MAX or not tok.isprintable() or ' ' in tok:
        return '', f'{path} must hold one token on one line (printable ASCII, no spaces, up to {TOKEN_MAX} characters)'
    return tok, ''


# ---------------------------------------------------------------- commands


def out(msg):
    print(msg, flush=True)


def err(msg):
    print('gwt-read: ' + msg, file=sys.stderr, flush=True)


def _birth_death_events(events):
    """(kind, event) for read-side output: literal first, then the established person-row substitute order."""
    def pick(kind, substitutes):
        for source in (kind,) + substitutes:
            if events.get(source):
                return source, events[source]
        return kind, {}
    return (pick('birth', ('christening', 'baptism')), pick('death', ('burial', 'cremation')))


def novelty_rows(cands, near=()):
    """One JSON Lines row per candidate, in the fields gwt-novelty reads (name, father, mother, year, ark, place,
    death_year, note). `near` words are looked for in the places, case and accents aside, and the note says whether
    one was found: a mark on the row, never a filter."""
    words = [' '.join(gwt_reader.norm_words(w)) for w in near]
    words = [w for w in words if w]
    rows = []
    for c in cands:
        ev = c.get('events') or {}
        (birth_kind, birth), (death_kind, death) = _birth_death_events(ev)
        rel = {}
        for r in c.get('relatives') or []:
            if r.get('role') in ('father', 'mother') and r.get('name') and r['role'] not in rel:
                rel[r['role']] = r['name']
        typed = c.get('place_orig') or ''
        if not isinstance(typed, str):          # the index typed places come as a list: one string, in the order found
            typed = ' / '.join(str(t) for t in typed if t)
        place = birth.get('place') or typed or death.get('place') or ''
        note = 'role ' + (c.get('role') or 'unknown')
        if words:
            hay = ' ' + ' '.join(gwt_reader.norm_words(' '.join([place, typed]))) + ' '
            hits = [w for w in words if ' ' + w + ' ' in hay]      # whole words: 'ana' is not in 'Montana'
            note += '; near ' + (','.join(hits) if hits else 'none')
        note += '' if c.get('name') else '; NO NAME: a gwt-novelty verdict on this row means nothing'
        place_kind = birth_kind if birth.get('place') else ('place_orig' if typed else death_kind)
        row = {'name': c.get('name') or '', 'father': rel.get('father', ''), 'mother': rel.get('mother', ''),
               'year': birth.get('year'), 'year_kind': birth_kind if birth.get('year') is not None else None,
               'ark': c.get('id') or '', 'place': place,
               'place_kind': place_kind if place else None,
               'death_year': death.get('year'),
               'death_year_kind': death_kind if death.get('year') is not None else None,
               'note': note}
        rows.append({k: v for k, v in row.items() if v not in ('', None)})
    return rows


def _typed_places(c):
    ev = c.get('events') or {}
    typed = c.get('place_orig') or ''
    if not isinstance(typed, str):
        typed = ' / '.join([str(t) for t in typed if t])
    (_, birth), (_, death) = _birth_death_events(ev)
    return [p for p in (birth.get('place'), typed, death.get('place')) if p]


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
        year = _birth_death_events(ev)[0][1].get('year')
        rel = {r.get('role'): ' '.join(gwt_reader.norm_words(r.get('name'))) for r in c.get('relatives') or []
               if r.get('role') in ('father', 'mother') and r.get('name')}
        both = [' '.join(gwt_reader.norm_words(r.get('name'))) for r in c.get('relatives') or []
                if r.get('role') == 'parent' and r.get('name')]
        name = ' '.join(gwt_reader.norm_words(c.get('name')))
        fits = []
        for g in groups:
            ok_years = year is None or all(abs(year - y) <= year_gap for y in g['years']) or not g['years']
            ok_parents = all(not rel.get(k) or not g['rel'].get(k) or rel[k] == g['rel'][k] for k in ('father', 'mother'))
            ok_both = not both or not g['both'] or bool(set(both) & set(g['both']))
            if g['key'] == name and name and ok_years and ok_parents and ok_both:
                fits.append(g)
        home = fits[0] if len(fits) == 1 else None
        if home is None:
            home = {'key': name, 'name': c.get('name') or '', 'years': [], 'rel': {}, 'both': [], 'places': [],
                    'arks': [], 'roles': []}
            groups.append(home)
        if year is not None:
            home['years'].append(year)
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
             'parents': ' / '.join(g['both'])}
            for g in groups]


PERSON_COLUMNS = ('name', 'years', 'father', 'mother', 'records', 'places', 'roles', 'arks', 'parents')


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


def _persons(base, cands):
    rows = person_rows(cands)
    out(f'persons\t{write_persons(base, rows)}')
    out(f'people\t{len(rows)} in {len(cands)} records')


def _save(a, R, url, accept, expect, key, to_cands, total_of, on_403=None, stats=None, mark=None):
    status, rh, body, cached = R.get(url, {'accept': accept}, expect=expect, refresh=a.refresh, on_403=on_403)
    doc = json.loads(body)
    cands = to_cands(doc)
    kept = _marked(mark, cands)
    env = gwt_reader.envelope(url, (rh or {}).get(FINAL_URL_HEADER), json_body=doc, status=status,
                              from_cache=cached)
    base = gwt_reader.write_search(a.out, key, env, cands)
    gwt_reader.print_paths(SOURCE, base, out)
    if mark:
        out(f'parents-only\t{len(kept)} of {len(cands)} records kept')
    out(f'novelty\t{write_novelty(base, novelty_rows(kept, getattr(a, "near", ())))}')
    _persons(base, kept)
    total = total_of(doc)
    if stats is not None:
        stats.update(total=total, cands=cands, base=base)
    out(f"results\t{'?' if total is None else total} total, {len(cands)} read{' (cache)' if cached else ''}")
    return EXIT_OK if cands else EXIT_EMPTY


LEDGER_NAME = 'queries.tsv'
LEDGER_COLUMNS = ('day', 'account', 'lane', 'key', 'total', 'read', 'person')


def _clean(v):
    return re.sub(r'[\t\r\n]+', ' ', str(v))


def ledger_find(out_dir, key):
    """The last row of <out>/queries.tsv for this search whose candidates file is still there, else None."""
    try:
        with open(os.path.join(out_dir, LEDGER_NAME), encoding='utf-8') as fh:
            lines = fh.read().splitlines()
    except OSError:
        return None
    found = None
    for line in lines[1:]:
        cols = line.split('\t')
        if len(cols) in (len(LEDGER_COLUMNS) - 1, len(LEDGER_COLUMNS)) and cols[3] == key:  # a row without person predates it
            cols += [''] * (len(LEDGER_COLUMNS) - len(cols))
            found = dict(zip(LEDGER_COLUMNS, cols))
    if found and os.path.exists(os.path.join(out_dir, key + '.candidates.json')):
        return found
    return None


def ledger_add(out_dir, key, account, lane, total, nread, person=''):
    """One row after a search that was read: the day, who asked, which search, how many results, whose person."""
    path = os.path.join(out_dir, LEDGER_NAME)
    new = not os.path.exists(path)
    nofollow = os.O_NOFOLLOW if hasattr(os, 'O_NOFOLLOW') else 0
    flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | nofollow
    led = os.open(path, flags, 0o600)
    with os.fdopen(led, 'a', encoding='utf-8') as fh:
        if new:
            fh.write('\t'.join(LEDGER_COLUMNS) + '\n')
        fh.write('\t'.join(_clean(v) for v in (datetime.date.today().isoformat(), account, lane, key,
                                               '?' if total is None else total, nread, person)) + '\n')


def _replay(a, key, prev, mark=None):
    """The saved answer of a search read before: no request, no gate slot."""
    base = os.path.join(a.out, key)
    with open(base + '.candidates.json', encoding='utf-8') as fh:
        cands = json.load(fh).get('candidates') or []
    kept = _marked(mark, cands)
    out(f"done\t{prev['day']}\t{prev['account']}\t{prev['lane']}\talready read, no request made (--refresh asks again)")
    gwt_reader.print_paths(SOURCE, base, out)
    if mark:
        out(f'parents-only\t{len(kept)} of {len(cands)} records kept')
    out(f'novelty\t{write_novelty(base, novelty_rows(kept, getattr(a, "near", ())))}')
    _persons(base, kept)
    total = int(prev['total']) if prev['total'].isdigit() else None
    out(f"results\t{'?' if total is None else total} total, {len(cands)} read (cache)")
    return {'total': total, 'cands': cands, 'base': base}


def cmd_ledger(a):
    """The rows of <out>/queries.tsv, all of them or only the ones of --person. A row without the person column
    (written before it existed) reads as ''."""
    try:
        with open(os.path.join(a.out, LEDGER_NAME), encoding='utf-8') as fh:
            lines = fh.read().splitlines()
    except OSError:
        print('gwt-read: no ' + LEDGER_NAME + ' in ' + a.out + ': no search read into that folder yet', file=sys.stderr)
        lines = []
    rows = []
    for line in lines[1:]:
        cols = line.split('\t')
        if len(cols) in (len(LEDGER_COLUMNS) - 1, len(LEDGER_COLUMNS)):
            cols += [''] * (len(LEDGER_COLUMNS) - len(cols))
            row = dict(zip(LEDGER_COLUMNS, cols))
            if not a.person or row['person'] == a.person:
                rows.append(cols)
    writer = sys.stdout
    writer.write('\t'.join(LEDGER_COLUMNS) + '\n')
    for cols in rows:
        writer.write('\t'.join(cols) + '\n')
    print('gwt-read: ' + str(len(rows)) + ' rows' + (' for ' + a.person if a.person else ''), file=sys.stderr)
    return 0



def _marked(mark, cands):
    """The filter's kept records; the candidates file still gets them all, with the marks."""
    return mark(cands) if mark else cands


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


def collections_url(host=FS_HOST):
    """The catalogue of the historical record collections, the JSON the site's own collections page loads."""
    return host + COLLECTIONS_PATH


def is_collection_list(doc):
    return isinstance(doc, dict) and isinstance(doc.get('collectionList'), list)


def collection_rows(doc, name='', year=None):
    """One row per collection of the catalogue, only the ones whose title carries the --name words (case, accents
    and spaces aside) and whose years cover --year. place_ids stay raw numbers: they are not place-rep ids (a
    probe resolved 33, of an Alabama marriages collection, to Italy), so no place name is read from them."""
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


def pick_collection(rows, name):
    """The catalogue row --collection-name picks: the exact title (words, case and accents aside) when one
    collection has it, else the only title that carries the words. (row, []) when one is picked, else (None,
    the candidate rows)."""
    want = ' '.join(gwt_reader.norm_words(name))
    exact = [r for r in rows if ' '.join(gwt_reader.norm_words(r['title'])) == want]
    if len(exact) == 1:
        return exact[0], []
    if len(exact) > 1:
        return None, exact
    carry = [r for r in rows if want and ' ' + want + ' ' in ' ' + ' '.join(gwt_reader.norm_words(r['title'])) + ' ']
    if len(carry) == 1:
        return carry[0], []
    return None, carry


def years_span(years):
    """The first and last year of a collection row's years: 'A-B', or a lone 'A'."""
    first, _, last = years.partition('-')
    return int(first), int(last or first)


def coverage_gap(row, asked, window):
    """The asked years (each +-window) the collection's years do not cover, as 'A-B' spans clipped to the
    asked range; [] when it covers them all or its years are unknown. The gap is printed before the search, so
    an empty answer is never read as 'no results' when the collection does not hold those years at all."""
    if not asked or not row['years']:
        return []
    start, end = years_span(row['years'])
    lo, hi = min(asked) - window, max(asked) + window
    gaps = []
    if lo < start:
        gaps.append(f'{lo}-{min(hi, start - 1)}')
    if hi > end:
        gaps.append(f'{max(lo, end + 1)}-{hi}')
    return gaps


COVERAGE_STATES = ('covered', 'partial', 'outside', 'unknown', 'not-asked')


def coverage_state(row, asked, window):
    """How the collection's years sit against the asked years, as one word a consumer can branch on: 'covered'
    when it holds them all, 'partial' when some fall outside, 'outside' when none fall inside, 'unknown' when
    the collection does not say its years (or was picked by id, so the catalogue was never read), and
    'not-asked' when no year was asked. `coverage_gap` prints the spans; this is the word that keeps an empty
    answer from being read as 'no such record' when the collection does not hold those years at all."""
    if not asked:
        return 'not-asked'
    if not row or not row.get('years'):
        return 'unknown'
    if not coverage_gap(row, asked, window):
        return 'covered'
    start, end = years_span(row['years'])
    lo, hi = min(asked) - window, max(asked) + window
    return 'outside' if hi < start or lo > end else 'partial'


def write_collections(out_dir, rows):
    """<out>/fs-collections.tsv: one line per collection, with the id --collection takes."""
    path = os.path.join(out_dir, 'fs-collections.tsv')
    lines = ['\t'.join(COLLECTIONS_COLUMNS)]
    for r in rows:
        lines.append('\t'.join(_clean(v) for v in (r['id'], r['title'], r['years'], r['region'], r['type'],
                                                  '' if r['records'] is None else r['records'],
                                                  ','.join(str(p) for p in r['place_ids']))))
    gwt_reader.write_atomic(path, '\n'.join(lines) + '\n')
    return path


def cmd_collections(a, R):
    """The catalogue of the collections, one request through the account's gate, then fs-collections.tsv."""
    status, rh, body, cached = R.get(collections_url(), {'accept': ACCEPT_SEARCH}, expect=is_collection_list,
                                     refresh=a.refresh)
    doc = json.loads(body)
    rows = collection_rows(doc, getattr(a, 'name', ''), getattr(a, 'year', None))
    out(f'source\t{SOURCE}')
    out(f'collections\t{write_collections(a.out, rows)}')
    total = len(doc.get('collectionList') or [])
    out(f"results\t{len(rows)} of {total} collections{' (cache)' if cached else ''}")
    return EXIT_OK if rows else EXIT_EMPTY


def cmd_search(a, R):
    if not (a.given or a.surname):
        err('give --given, --surname or both')
        return EXIT_USAGE
    cname = getattr(a, 'collection_name', '')
    if cname and a.collection:
        err('give --collection or --collection-name, not both')
        return EXIT_USAGE
    asked = [y for y in (a.by, a.dy, a.my) if y]
    coverage = coverage_state(None, asked, a.years)
    if cname:
        st, rh, body, cached = R.get(collections_url(), {'accept': ACCEPT_SEARCH}, expect=is_collection_list,
                                     refresh=a.refresh)
        row, matches = pick_collection(collection_rows(json.loads(body)), cname)
        if row is None:
            err(f'--collection-name {cname!r} picks no one collection' +
                (':' if matches else '; no title carries those words'))
            for m in matches[:10]:
                err(f"  {m['id']}\t{m['title']}")
            return EXIT_USAGE
        a.collection = row['id']
        out(f"collection\t{row['id']}\t{row['title']}")
        coverage = coverage_state(row, asked, a.years)
        gaps = coverage_gap(row, asked, a.years)
        if gaps:
            out(f"coverage\t{row['id']} covers {row['years']}; not covered: {', '.join(gaps)}")
    if getattr(a, 'parents_only', False) and not (a.father or a.mother):
        err('--parents-only needs --father or --mother')
        return EXIT_USAGE
    pages = getattr(a, 'pages', 1)
    mark = (lambda cs: parents_only_kept(cs, a.father, a.mother)) if getattr(a, 'parents_only', False) else None
    merged, first_base, code = [], None, EXIT_EMPTY
    for page in range(pages):
        offset = page * a.count
        url = search_url(a.given, a.surname, a.by, a.dy, a.my, a.years, a.place, a.father, a.mother, a.collection,
                         a.count, offset)
        key = gwt_reader.search_key(url, ['fs', a.given] + list(a.surname) + [a.by])
        if pages > 1:
            out(f'page\t{page + 1} of {pages} (offset {offset})')
        prev = None if a.refresh else ledger_find(a.out, key)
        if prev:
            stats = _replay(a, key, prev, mark=mark)
            code = EXIT_OK if stats['cands'] else EXIT_EMPTY
        else:
            stats = {}
            code = _save(a, R, url, ACCEPT_SEARCH, is_search, key, search_candidates, lambda d: d.get('results'),
                         stats=stats, mark=mark)
            try:
                ledger_add(a.out, key, a.account, a.lane, stats.get('total'), len(stats.get('cands') or []),
                           getattr(a, 'person', ''))
            except OSError as e:
                err(f'{LEDGER_NAME} not written: {e.strerror or e}')
        first_base = first_base or stats.get('base')
        merged += stats.get('cands') or []
        total = stats.get('total')
        # A page that is empty, short, or the last one the index says it has ends the loop: no request is wasted.
        if len(stats['cands']) < a.count or (isinstance(total, int) and offset + a.count >= total):
            break
    if pages > 1 and merged:
        _write_all(first_base, merged, getattr(a, 'near', ()), mark=mark)
    if mark:
        code = EXIT_OK if [c for c in merged if c.get('parents_only') != 'out'] else EXIT_EMPTY
    else:
        code = code if not merged else EXIT_OK
    if code == EXIT_EMPTY:
        out(f'conclusion\tempty\t{coverage}')
    return code


def _write_all(base, cands, near, mark=None):
    """One candidates file and one novelty file for all the pages read: a record found on two pages once."""
    seen, rows = set(), []
    for c in cands:
        if c.get('id') in seen:
            continue
        seen.add(c.get('id'))
        rows.append(c)
    kept = _marked(mark, rows)
    gwt_reader.write_json(base + '-all.candidates.json', {'candidates': rows})
    out(f'candidates_all\t{base}-all.candidates.json')
    out(f'novelty_all\t{write_novelty(base + "-all", novelty_rows(kept, near))}')
    _persons(base + '-all', kept)


def _fs_on_403(a, R, _ark):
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


def _image_on_403(a, R, image_ark):
    """A 403 of the image descriptor carries an empty body, so only the control probe tells a restricted image
    from a blocked account: with --control-image-ark, that known-open descriptor is probed again through the
    gate (no cache); when it answers, the 403 is this image's access. Any other case keeps the block."""
    def on_403(_body):
        control = getattr(a, 'control_image_ark', '')
        if control and control != image_ark:
            try:
                R.get(image_url(control), page=is_dzi, refresh=True)
            except (gwt_reader.Stop, Paused) as e:
                if isinstance(e, gwt_reader.Stop) and e.verdict == 'blocked':
                    raise       # the control's own 403 has blocked the gate already: that is the block
                return None
            return 'restricted'
        return None
    return on_403


RECORD_PERSONS_COLUMNS = ('role', 'name', 'birth', 'death', 'image_ark', 'image')


def write_record_persons(base, persons, image_ark, state):
    """<base>.record-persons.tsv: one line per person of the record, with its role, its years and the state of
    the record's image. The state is 'open' or 'restricted' only when --probe-image asked (a single probe,
    never the image itself); without it the row says 'unchecked'."""
    path = base + '.record-persons.tsv'
    with open(path, 'w', encoding='utf-8') as fh:
        fh.write('\t'.join(RECORD_PERSONS_COLUMNS) + '\n')
        for p in persons:
            fh.write('\t'.join(_clean(v) for v in (p['role'], p['name'], p['birth'] or '', p['death'] or '',
                                                   image_ark, state)) + '\n')
    return path


def cmd_record(a, R):
    ark = ark_id(a.ark)
    if not ark:
        err(f'{a.ark!r} is not a FamilySearch record ark (1:1:XXXX-XXX)')
        return EXIT_USAGE
    control = getattr(a, 'control_ark', '')
    if control and ark_id(control) in (None, ark):
        err(f'--control-ark {control!r} must be a FamilySearch record ark (1:1:XXXX-XXX) other than the one you read')
        return EXIT_USAGE
    probe = getattr(a, 'probe_image', False)
    control_image = getattr(a, 'control_image_ark', '')
    if control_image and not probe:
        err('--control-image-ark only makes sense with --probe-image')
        return EXIT_USAGE
    if control_image and not IMAGE_ARK_ONLY.fullmatch(control_image):
        err(f'--control-image-ark {control_image!r} must be a FamilySearch image ark (3:1:XXXX-XXX)')
        return EXIT_USAGE
    key = 'fs-record-' + ark.replace(':', '-')
    try:
        code = _save(a, R, record_url(ark), ACCEPT_RECORD, is_record, key, lambda d: record_candidates(d, ark),
                     lambda d: None, on_403=_fs_on_403(a, R, ark))
    except gwt_reader.Restricted as e:
        err(str(e))
        perms = sorted(set(_THEMIS.findall(e.body.decode('utf-8', 'replace'))))
        env = gwt_reader.envelope(record_url(ark), None, status=e.status, access='restricted', permissions=perms)
        base = gwt_reader.write_search(a.out, key, env, [])
        gwt_reader.print_paths(SOURCE, base, out)
        out('results\trestricted (HTTP 403 for this record only; no gate hit)')
        return gwt_reader.EXIT_RESTRICTED
    base = os.path.join(a.out, key)
    with open(base + '.json', encoding='utf-8') as fh:
        doc = json.load(fh).get('json') or {}
    image_ark = image_ark_of(doc)
    persons = gwt_rank.gedcomx_persons(doc)
    path = write_record_persons(base, persons, image_ark, 'unchecked')    # the record is read: its rows survive a blocked probe
    state = 'unchecked'
    if probe and image_ark:
        try:
            R.get(image_url(image_ark), page=is_dzi, on_403=_image_on_403(a, R, image_ark))
            state = 'open'
        except gwt_reader.Restricted:
            state = 'restricted'
        write_record_persons(base, persons, image_ark, state)
        out(f'image\t{state}\t{image_ark}')
    elif probe:
        err(f'{key}: the record names no image ark; nothing to probe')
    out(f'record-persons\t{path}')
    return code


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
        err(f'{a.id!r} is not a PARES description id (digits) or its URL')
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
    h = {'accept': gwt_genae.ACCEPT, 'accept-language': gwt_genae.LANGUAGE, 'hx-request': 'true'}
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
    cands, pages, seen = [], {}, set()
    for block in gwt_genae.BLOCKS:
        url = gwt_genae.block_url(block, query)
        _status, _rh, body, cached = R.get(url, h, refresh=a.refresh, page=lambda p, b=block: gwt_genae.is_block(p, b))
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
        _status, _rh, body, _cached = R.get(c['url'], h, refresh=a.refresh, page=lambda p: p.startswith('%PDF'))
        txt = gwt_boe.pdf_text(body)
        ctx = gwt_boe.context(txt, phrase)
        c['context'] = ctx
        if ctx:
            c['note'] += f' | in the act: ...{ctx}...'
        else:
            c['note'] += ' [name not whole in the text layer: open the PDF]'
        every = gwt_boe.parents_after(txt, phrase)    # one (father, mother) or None per occurrence of the name
        found = [p for p in every if p]
        if found:
            c['parents_in_act'] = [list(p) for p in found]
            same = gwt_boe.act_parents(every, getattr(a, 'parents', None))
            c['same_parents'] = same
            parents = '; '.join(f'{father} y {mother}' for father, mother in found)
            comparison = '' if same is None else ', as in the tree' if same else ", NOT the tree's: another person?"
            c['note'] = f"[parents in the act: {parents}{comparison}] " + c['note']


def _boe_verdicts(cands):
    for c in cands:
        c['verdict'] = gwt_boe.verdict(c)
        c['note'] = f"[{c['verdict']}] {c['note']}"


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
        out(f"{v}\t{int(sum((1 for c in cands if c['verdict'] == v)))}")
    return EXIT_OK if cands else EXIT_EMPTY


def cmd_insee_search(a, _reader=None):
    """Every line of the deaths files whose surname matches one --surname, as candidates. Offline: the files are a
    download the user made; nothing here touches the network."""
    surnames = [s for s in a.surname if gwt_insee.fold(s)]
    if not surnames:
        err('give at least one --surname')
        return EXIT_USAGE
    try:
        cands, files = gwt_insee.read_files(a.files, surnames)
    except gwt_insee.LayoutError as e:
        err(f'{e}; nothing was written')
        return EXIT_EMPTY
    except gwt_insee.EmptyFile as e:
        err(f'{e}; nothing was written')
        return EXIT_ERROR
    except OSError as e:
        err(f"cannot read {e.filename or 'a file'}: {e.strerror or e}; nothing was written")
        return EXIT_ERROR      # a file that cannot be read is an error, never "no results"
    return _write_insee_search(a, surnames, cands, files)


def _insee_warnings(files):
    for f in files:
        if f['malformed']:
            plural = '' if f['malformed'] == 1 else 's'
            verb = 'keeps' if f['malformed'] == 1 else 'keep'
            err(f"{f['file']}: {f['malformed']} line{plural} {verb} a value out of INSEE's own rules "
                '(month over 12, day over 31, or a name with no "*"), kept as written and marked "malformed"')


def _write_insee_search(a, surnames, cands, files):
    _insee_warnings(files)
    sums = sorted(f['sha256'] for f in files)
    words = ['insee'] + sorted(gwt_insee.fold(' '.join(surnames)))
    key = gwt_reader.search_key('\n'.join(['insee'] + sums + sorted(' '.join(gwt_insee.fold(s)) for s in surnames)),
                                words)
    env = gwt_reader.envelope('insee:' + ' '.join(f['file'] for f in files), None, files=files, surnames=surnames,
                              text='\n'.join(f"{c['file']}:{c['line']} {c['name']}" for c in cands))
    base = gwt_reader.write_search(a.out, key, env, cands)
    gwt_reader.print_paths(gwt_insee.SOURCE, base, out)
    plural = '' if len(files) == 1 else 's'
    out(f"results\t{len(cands)} of {sum(f['lines'] for f in files)} lines in {len(files)} file{plural}")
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
    out(f"results\t{'?' if total is None else total} total, {len(cands)} read{' (cache)' if cached else ''}")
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
    sp.add_argument('--token-file', default='', help='the file that holds this account\'s token (mode 600); default '
                    '$GWT_FS_TOKEN_FILE_<ACCOUNT>, or $GWT_FS_TOKEN_FILE for the default account')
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
    s.add_argument('--my', type=int, help='marriage year')
    s.add_argument('--years', type=int, default=2, help='search each year +-N (default 2)')
    s.add_argument('--place', default='', help='any place in the record')
    s.add_argument('--father', default='', help='"Given Surname"')
    s.add_argument('--mother', default='', help='"Given Surname"')
    s.add_argument('--collection', default='', help='a FamilySearch collection id')
    s.add_argument('--collection-name', default='', help='the title of a collection of the catalogue, exact or '
                   'the only one carrying these words (see `gwt-read familysearch collections`); the search says '
                   'which years of your range the collection does not cover')
    s.add_argument('--count', type=int, default=20, choices=range(1, 101), metavar='1-100')
    s.add_argument('--pages', type=int, default=1, choices=range(1, 6), metavar='1-5',
                   help='pages of --count rows to read, one request at a time through the account\'s gate (default 1); '
                   'it stops early on a short or last page, and on any block; the pages are also written merged, '
                   'without a record that came twice')
    s.add_argument('--near', action='append', default=[], help='a word to look for in the places of each hit, marked in the '
                   'note of the .novelty.jsonl row, never a filter (the index cannot filter by parish); repeat for more')
    s.add_argument('--person', default='', help='the tree id of the person the search is for (I...), only written in the '
                   'ledger row so `gwt-read familysearch ledger --person` lists the searches already made for them')
    s.add_argument('--parents-only', action='store_true', help='hard post-filter: keep only the records whose '
                   'relatives name --father and --mother exactly (case, accents and spaces aside; a relative with '
                   'role parent and no sex counts for either). The other records stay in the candidates files marked '
                   '"parents_only": "out", never deleted; persons and novelty list only the kept ones')


def _fs_collections_args(c):
    c.add_argument('--name', default='', help='only the collections whose title carries these words (case, '
                   'accents and spaces aside)')
    c.add_argument('--year', type=int, help='only the collections whose years cover this one')


def _fs_record_args(r):
    r.add_argument('ark')
    r.add_argument('--probe-image', action='store_true', help='after the record is read, probe its image '
                   'descriptor once (the deepzoom image.xml, through the gate, one probe, no retry): the '
                   'record-persons rows say whether the image is open or restricted. Off by default: it costs '
                   'a request. On a 403 without --control-image-ark the account is read as blocked, never as '
                   'restricted')
    r.add_argument('--control-image-ark', default=os.environ.get('GWT_FS_CONTROL_IMAGE_ARK', ''),
                   help='an image ark (3:1:XXXX-XXX) your account can open; on a 403 of the probe it is probed '
                   'again (no cache) and, when it answers, the 403 is that image\'s access, not a block. Only '
                   'with --probe-image')


def _default_build(src, a, urlopen, gate):
    """The Reader of a public source: its own gate and cache rules, no token."""
    urlopen = urlopen or urllib.request.urlopen
    gate = gate or Gate(a.gate_dir or f"~/.cache/gwt-gate-{src['id']}", **src['pace'])
    return gwt_reader.Reader(FSCache(a.cache_dir, rules=src['cache_rules']), gate, a.lane,
                             urllib_fetcher(None, a.user_agent, urlopen), log=err)


def _pares_build(src, a, urlopen, gate):
    # cookies live in memory for this run only: the session cookie never reaches the cache or a file
    urlopen = urlopen or urllib.request.build_opener(urllib.request.HTTPCookieProcessor()).open
    return _default_build(src, a, urlopen, gate)


def take_account_lock(gate_dir):
    """One FamilySearch command at a time per account, across processes. The lock is a flock on `search.lock` in the
    account's gate folder, held while the command runs: a second command on the same account asks nothing and
    exits 6, and a command that dies leaves no stale lock (the system frees it). Returns the open file, or an exit
    code after saying why on stderr."""
    folder = os.path.expanduser(gate_dir)
    path = os.path.join(folder, 'search.lock')
    try:
        os.makedirs(folder, exist_ok=True)
        flags = os.O_RDWR
        flags |= os.O_CREAT
        flags |= os.O_NOFOLLOW      # a planted symlink is never followed
        fd = os.open(path, flags, 0o600)
    except OSError as e:
        err(f'cannot open the account lock {path}: {e.strerror or e}; nothing was requested')
        return EXIT_ERROR
    lock = os.fdopen(fd, 'r+')
    try:
        op = fcntl.LOCK_EX
        op |= fcntl.LOCK_NB         # never wait: a busy account is an answer, not a queue
        fcntl.flock(lock, op)
    except OSError:
        lock.close()
        err(f'another command is using this account right now (lock {path}); nothing was requested. '
            'Wait for it to end: one request at a time per account')
        return EXIT_PAUSED
    return lock


def _fs_build(_src, a, urlopen, gate):
    tfile = token_path(a.account, a.token_file)
    token, problem = token_from_file(tfile)
    if not token:
        err(problem)
        return EXIT_USAGE
    acct = gwt_reader.slug(a.account)
    gate = gate or Gate(a.gate_dir or f'~/.cache/gwt-gate-fs-{acct}', **FS_PACE)
    cache = FSCache(a.cache_dir, rules=FAMILYSEARCH_RULES)
    lock = take_account_lock(a.gate_dir or f'~/.cache/gwt-gate-fs-{acct}')
    if isinstance(lock, int):
        return lock

    current = [token]      # the token the last request carried: a renewal is retried once per run

    def reauth():
        """A fresh fetcher when the token file was renewed under this run (the same strict re-read as at
        the start: mode 600, one line), else None. Compared with the token last sent, so a 401 on a later
        page reads the same renewed file and stops: one retry per run, never one per page."""
        fresh, _ = token_from_file(tfile)
        if not fresh or fresh == current[0]:
            return None
        current[0] = fresh
        return fs_fetcher(fresh, a.user_agent, urlopen)

    R = gwt_reader.Reader(cache, gate, a.lane, fs_fetcher(token, a.user_agent, urlopen), log=err,
                          account=a.account, session=tfile, reauth=reauth)
    R.account_lock = lock
    return R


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
     'search': cmd_search, 'ledger': True,
     'record_help': 'one indexed record by its ark', 'add_record_args': _fs_record_args, 'record': cmd_record,
     'collections_help': 'the catalogue of the historical record collections (one request): fs-collections.tsv, '
     'with the id --collection takes, its years and its size', 'add_collections_args': _fs_collections_args,
     'collections': cmd_collections},
)
_MODULE_KEYS = ('add_search_args', 'search', 'add_record_args', 'record')


def module_source(mod):
    """A source module as a registry entry: its SPEC plus its command functions."""
    src = dict(mod.SPEC)
    for k in _MODULE_KEYS:
        if hasattr(mod, k):
            src[k] = getattr(mod, k)
    src.setdefault('site_args', _site_args(f"GWT_{src['id'].upper().replace('-', '_')}_USER_AGENT",
                                           f"~/.cache/gwt-gate-{src['id']}"))
    src.setdefault('build', _default_build)
    src.setdefault('search_help', 'a search; writes the answer and its candidates')
    src.setdefault('record_help', 'one record by its id')
    return src


def sources(modules=None):
    """{id: entry} of every source, in the order --help lists them: the older ones, then each module in
    gwt_reader.SOURCE_MODULES that has a SPEC."""
    registry = {s['id']: s for s in LEGACY}
    for name in gwt_reader.SOURCE_MODULES if modules is None else modules:
        mod = name if not isinstance(name, str) else __import__(name)
        if hasattr(mod, 'SPEC'):
            src = module_source(mod)
            bad = gwt_reader.spec_problems(src)
            if bad or src['id'] in registry:
                raise ValueError(f"{getattr(mod, '__name__', mod)}: {'; '.join(bad) or 'id already taken'}")
            registry[src['id']] = src
    return registry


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
        out(f"control\t{when}\t{' '.join(ctl['argv'])}\t{int(n)} read, want at least {int(ctl['min_count'])}\t{'ok' if ok else 'SHORT'}")
    if short:
        if undo:
            undo()
        out(f"void\t{src['id']}: {int(short)} of {len(src['controls'])} canaries read less than their minimum; read nothing here as \"no results\"")
        return gwt_reader.EXIT_WALL
    return EXIT_OK


def parser(srcs=None):
    srcs = sources() if srcs is None else srcs
    argument_parser = argparse.ArgumentParser(prog='gwt-read', description=__doc__.split('\n')[0],
                                epilog=__doc__[__doc__.index('Exit codes:'):],
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sites = argument_parser.add_subparsers(dest='site', required=True)
    for src in srcs.values():
        sp = sites.add_parser(src['id'], help=src['help'])
        if src.get('site_args'):
            src['site_args'](sp)
        commands = sp.add_subparsers(dest='cmd', required=True)
        s = commands.add_parser('search', help=src['search_help'])
        src['add_search_args'](s)
        if src['controls']:
            s.add_argument('--controls', choices=('before', 'after', 'both'),
                           help='run the source\'s canary searches (no cache) before, after or around this one; '
                           'a short canary makes the run void (exit 3)')
        s.add_argument('--out', required=True)
        if src.get('record'):
            r = commands.add_parser('record', help=src['record_help'])
            src['add_record_args'](r)
            r.add_argument('--out', required=True)
        if src.get('collections'):
            co = commands.add_parser('collections', help=src['collections_help'])
            src['add_collections_args'](co)
            co.add_argument('--out', required=True)
        if src.get('ledger'):
            lg = commands.add_parser('ledger', help='the searches already read into a folder (queries.tsv), all of them '
                                    'or only the ones of one --person; offline')
            lg.add_argument('--out', required=True)
            lg.add_argument('--person', default='', help='only the rows of this tree id (I...)')
        if src['controls']:
            commands.add_parser('control', help='run the canary searches (no cache): exit 0 when each reads at least its '
                           'minimum, 3 (void) otherwise')
        src['_search_parser'] = s
    return argument_parser


def main(argv=None, urlopen=None, gate=None, srcs=None):
    srcs = sources() if srcs is None else srcs
    a = parser(srcs).parse_args(argv)
    src = srcs[a.site]
    if src.get('offline'):
        return src['search'](a, None)       # offline: no gate, no cache, no fetcher
    if a.cmd == 'ledger':
        return cmd_ledger(a)                # offline: the folder's own file, no token, no gate, no account
    R = src['build'](src, a, urlopen, gate)
    if isinstance(R, int):
        return R
    try:
        return _go(src, a, R)
    finally:
        if getattr(R, 'account_lock', None):
            R.account_lock.close()      # the lock is the open file: closing it (or dying) frees the account


def _go(src, a, R):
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
        files, stored = _listing(a.out), []
        store = R.cache.store
        R.cache.store = lambda *s: stored.append(s[:4]) or store(*s)
        try:
            code = cmd(a, R)
        finally:
            R.cache.store = store
        if when in ('after', 'both') and code in (EXIT_OK, EXIT_EMPTY):
            def undo():
                _undo(a.out, files, R.cache, stored)
            try:
                c = run_controls(src, src['_search_parser'], a, R, 'after', undo)
            except (gwt_reader.Stop, Paused):
                undo()      # a canary that was stopped proved nothing either: the run is void all the same
                raise
            if c:
                return c
        return code
    return _run(R, bracketed, a)


def _listing(folder):
    """{file name: mtime} of a folder, empty when it does not exist yet."""
    try:
        return {e.name: e.stat().st_mtime_ns for e in os.scandir(folder) if e.is_file()}
    except OSError:
        return {}


def _undo(folder, before, cache, stored):
    """A void run leaves nothing that reads as "none": the files the search wrote and the answers it cached go."""
    for name, mtime in _listing(folder).items():
        if before.get(name) != mtime:
            os.remove(os.path.join(folder, name))
            out(f'removed\t{os.path.join(folder, name)}')
    for method, url, headers, data in stored:
        cache.forget(method, url, headers, data)


def _run(R, cmd, a):
    try:
        return cmd(a, R)
    except gwt_reader.Stop as e:
        err(str(e))
        return e.exit_code
    except AuthDead as e:
        err(str(e))
        return EXIT_DEAD
    except Paused as e:
        err(f'{e}; do other work')
        return EXIT_PAUSED


if __name__ == '__main__':
    sys.exit(main())
