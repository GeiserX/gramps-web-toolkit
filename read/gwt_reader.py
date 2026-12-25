#!/usr/bin/env python3
"""gwt_reader: the shape every record-site reader in the toolkit writes, and the one path its requests take.

A reader (gwt-mh for MyHeritage, gwt-read for FamilySearch, PARES and the Genae index) turns one search or one record into files a
lane and the other tools can read without knowing the site:

    <out>/<key>.json             the envelope: what was asked and what came back
                                 {"url", "final_url", "captured_at", "text" and/or "json", site extras...}
    <out>/<key>.candidates.json  {"candidates": [...]}, the normalized records gwt-rank reads
    manifest.tsv                 one row per file saved beside a record (an original image, a page), in the
                                 columns of MANIFEST_COLUMNS, so gwt-rawstore can keep it

and prints, one per line on stdout, `source<TAB><ledger slug>`, `evidence<TAB><path>` and
`candidates<TAB><path>`. The lane writes the ledger row from those lines; a reader never writes the ledger.

Every network request goes through Reader.get: the answer is served from gwt-fscache when fresh, and only on
a miss does it ask gwt-gate for a slot and call the fetcher. An answer that is a block, a captcha, a login
wall or an empty frame is a STOP: it is never stored in the cache, the gate hears about it, and Stop is
raised with a non-zero exit code, so nothing is ever saved as if it were a result.

Session secrets never reach disk: write_search() scrubs every envelope, and the fetcher keeps the token out
of the headers the cache sees. Standard library only.
"""
import contextlib, datetime, hashlib, html, http.client, json, os, re, struct, sys, tempfile, unicodedata, urllib.error, urllib.parse, urllib.request
from contextvars import ContextVar

EXIT_OK, EXIT_ERROR, EXIT_EMPTY, EXIT_WALL, EXIT_DEAD, EXIT_PAUSED = 0, 1, 2, 3, 4, 6
EXIT_UNREADABLE = 7    # a query-specific unreadable answer whose live control succeeds
EXIT_TRANSIENT = 8
EXIT_RESTRICTED = 5      # the site refuses this one record to every account of this access level: a result, not a block

# ---------------------------------------------------------------- small helpers


def strip_tags(fragment):
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', fragment or ''))).strip()


def count(n):
    """A JSON integer count excludes booleans, even though bool subclasses int."""
    return isinstance(n, int) and not isinstance(n, bool)


def norm_words(text):
    t = unicodedata.normalize('NFKD', text or '')
    t = ''.join(c for c in t if not unicodedata.combining(c)).lower()
    return re.sub(r'[^a-z0-9 ]+', ' ', t).split()


def slug(text, limit=60):
    return '-'.join(norm_words(text))[:limit].strip('-') or 'x'


def now_iso():
    return datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


_pending = ContextVar('pending_writes', default=None)


@contextlib.contextmanager
def stage_writes():
    """Keep the search files beside their destinations until its after-control passes."""
    files = []
    token = _pending.set(files)
    try:
        yield files
    except BaseException:
        for tmp, _ in files:
            os.remove(tmp)
        raise
    finally:
        _pending.reset(token)


def _output_mode(tmp):
    """Read the normal creation mode without changing the process-wide umask during concurrent writes."""
    probe = tmp + '.mode'
    with open(probe, 'xb') as f:
        os.unlink(probe)
        return os.fstat(f.fileno()).st_mode & 0o666


def write_atomic(path, data):
    """Each writer gets a unique temporary file on the destination filesystem."""
    d = os.path.dirname(os.path.abspath(path))
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=d, suffix='.part')
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data if isinstance(data, bytes) else data.encode('utf-8'))
            if hasattr(os, 'fchmod'):
                os.fchmod(fd, _output_mode(tmp))
        pending = _pending.get()
        if pending is None:
            os.replace(tmp, path)
        else:
            pending.append((tmp, path))
    except BaseException:
        os.remove(tmp)
        raise


def write_json(path, obj):
    write_atomic(path, json.dumps(obj, ensure_ascii=False, indent=1) + '\n')


# ---------------------------------------------------------------- secrets never reach disk

# Session secrets a page or a search carries: bearer tokens, the FamilyGraph tokens a MyHeritage page embeds
# (fgToken, webClientFgToken, ...), session ids, XSRF and CSRF tokens, and Authorization headers.
_SECRET_NAME = r'\w*(?:fgtoken|xsrftoken|csrftoken|csrf_token|bearer_token|bearertoken|access_token|accesstoken)'
_SECRET_KEY = re.compile(r'^%s$|^authorization$' % _SECRET_NAME, re.I)
_SECRET_RES = (
    re.compile(r'(%s(?:\\*["\'])?\s*[:=]\s*(?:\\*["\'])?)([^"\'&\s,;}\\<]+)' % _SECRET_NAME, re.I),
    re.compile(r'(name="bearer_token"\r?\n\r?\n)([^\r\n]+)'),
    re.compile(r'(\b[Bb]earer\s+)([A-Za-z0-9._~+/=-]{16,})'),
    re.compile(r'((?:[Aa]uthorization)["\']?\s*[:=]\s*["\']?)([^"\'\r\n,}]+)'),
)


def scrub(obj):
    """A copy with every session token (bearer, FamilyGraph, XSRF, CSRF) and Authorization value replaced by REDACTED."""
    if isinstance(obj, dict):
        return {k: ('REDACTED' if _SECRET_KEY.match(k) else scrub(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [scrub(v) for v in obj]
    if isinstance(obj, str):
        for rx in _SECRET_RES:
            obj = rx.sub(lambda m: m.group(1) + 'REDACTED', obj)
        return obj
    return obj


# ---------------------------------------------------------------- the search files and the lines a lane reads


def envelope(url, final_url=None, text='', json_body=None, **extra):
    """The envelope of one answer. `text` is the visible page text, `json_body` a parsed JSON answer; a site
    adds its own keys (gwt-mh: html, graphql, plan)."""
    env = {'url': url, 'final_url': final_url or url, 'captured_at': now_iso()}
    if text:
        env['text'] = text
    if json_body is not None:
        env['json'] = json_body
    env.update(extra)
    return env


def search_key(normalized_url, words):
    """<slug of the words>-<10 hex of the URL>: readable, and two different searches never collide."""
    h = hashlib.sha256(normalized_url.encode()).hexdigest()[:10]
    return '%s-%s' % (slug(' '.join(str(w) for w in words if w)), h)


def write_search(out_dir, key, env, candidates):
    """Write <out>/<key>.json (the envelope, scrubbed) and <out>/<key>.candidates.json; returns the base path."""
    base = os.path.join(out_dir, key)
    write_json(base + '.json', scrub(env))
    write_json(base + '.candidates.json', {'candidates': candidates})
    return base


def print_paths(source, base, out=print):
    """The three lines a lane copies into its ledger row: the source slug, the evidence and the candidates."""
    out('source\t%s' % source)
    out('evidence\t%s.json' % base)
    out('candidates\t%s.candidates.json' % base)


# ---------------------------------------------------------------- manifest of saved files (gwt-rawstore)

MANIFEST_COLUMNS = ('file', 'kind', 'url', 'sha256', 'size', 'width', 'height', 'plan', 'original', 'fetched_at',
                    'collection_id', 'item_id')


def image_size(data):
    """(width, height) from a PNG, JPEG, GIF or WebP header, else (None, None)."""
    if data[:8] == b'\x89PNG\r\n\x1a\n' and len(data) >= 24:
        return struct.unpack('>II', data[16:24])
    if data[:6] in (b'GIF87a', b'GIF89a') and len(data) >= 10:
        return struct.unpack('<HH', data[6:10])
    if data[:4] == b'RIFF' and data[8:12] == b'WEBP' and data[12:16] == b'VP8 ' and len(data) >= 30:
        w, h = struct.unpack('<HH', data[26:30])
        return w & 0x3fff, h & 0x3fff
    if data[:2] == b'\xff\xd8':
        i = 2
        while i + 9 < len(data):
            if data[i] != 0xff:
                i += 1
                continue
            marker = data[i + 1]
            if marker in (0xd8, 0x01) or 0xd0 <= marker <= 0xd7:
                i += 2
                continue
            seg = struct.unpack('>H', data[i + 2:i + 4])[0]
            if marker in (0xc0, 0xc1, 0xc2, 0xc3, 0xc5, 0xc6, 0xc7, 0xc9, 0xca, 0xcb, 0xcd, 0xce, 0xcf):
                h, w = struct.unpack('>HH', data[i + 5:i + 9])
                return w, h
            i += 2 + seg
    return None, None


def manifest_row(path, kind, url, plan, collection_id, item_id, fetched_at=None, original=True, image=False):
    """One manifest row for a saved file. `image` reads width and height from its header; `original` is False
    for a stand-in (a thumbnail, a screenshot) so nobody cites it as the source."""
    with open(path, 'rb') as f:
        data = f.read()
    w, h = image_size(data) if image else (None, None)
    return {'file': os.path.basename(path), 'kind': kind, 'url': url or '', 'sha256': hashlib.sha256(data).hexdigest(),
            'size': len(data), 'width': w or '', 'height': h or '', 'plan': plan, 'original': 'yes' if original else 'no',
            'fetched_at': fetched_at or now_iso(), 'collection_id': collection_id, 'item_id': item_id}


def read_manifest(path):
    try:
        with open(path, encoding='utf-8') as f:
            lines = f.read().splitlines()
    except OSError:
        return []
    return [dict(zip(MANIFEST_COLUMNS, l.split('\t'))) for l in lines[1:] if l]


def write_manifest(path, rows):
    """Merge by file name (a re-fetch replaces its row) and write sorted, so the file diffs cleanly."""
    # Lock the directory, since the manifest inode changes with each replacement.
    import fcntl
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    fd = os.open(folder, os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        _merge_manifest(path, rows)
    finally:
        os.close(fd)


def _merge_manifest(path, rows):
    by_file = {r['file']: r for r in read_manifest(path)}
    for r in rows:
        by_file[r['file']] = r
    out = ['\t'.join(MANIFEST_COLUMNS)]
    for name in sorted(by_file):
        out.append('\t'.join(re.sub(r'[\t\r\n]+', ' ', str(by_file[name].get(c, ''))) for c in MANIFEST_COLUMNS))
    write_atomic(path, '\n'.join(out) + '\n')


# ---------------------------------------------------------------- STOP: blocks, captchas, login walls, empty frames


class Stop(Exception):
    """An answer that must end the run: nothing is saved as a result. exit_code is the process exit."""

    def __init__(self, msg, exit_code=EXIT_ERROR, verdict=None, status=None, body=b''):
        super().__init__(msg)
        self.exit_code, self.verdict, self.status, self.body = exit_code, verdict, status, body


# Bot walls, rate pages and captchas (Imperva/Incapsula, Cloudflare, Akamai, hCaptcha, reCAPTCHA), and the
# signs of a sign-in page. Matched case-insensitively on the first 64 KB of a page, even when its body happens to be JSON.
WALL_MARKERS = ('_incapsula_resource', 'incapsula incident', 'captcha', 'cf-chl', 'challenge-platform',
                'access denied', 'too many requests', 'unusual traffic', 'unusual activity', 'are you a robot',
                'request unsuccessful', 'security check')
LOGIN_MARKERS = ('type="password"', "type='password'", 'sign in to familysearch', 'iniciar sesión', 'log in',
                 'sign in', '/auth/', 'ident.familysearch.org')
# Cloudflare adds a small script to ordinary pages it serves (its JavaScript detections beacon), and the script's path
# holds 'challenge-platform'. It is not a challenge: a real one loads /cdn-cgi/challenge-platform/h/..., so only the
# beacon's own <script> element is left out before the wall markers are read.
_CF_BEACON = '/cdn-cgi/challenge-platform/scripts/jsd/main.js'


def _drop_beacon(low):
    """`low` (a lowercased page) without each <script> element that holds Cloudflare's beacon path. String finds, not a
    regex: a page of many unclosed <script> tags stays linear."""
    out, pos = [], 0
    while True:
        i = low.find(_CF_BEACON, pos)
        if i < 0:
            break
        start, end = low.rfind('<script', pos, i), low.find('</script>', i)
        if start < 0 or end < 0 or low.find('</script>', start, i) >= 0:     # the path is not inside a <script>
            out.append(low[pos:i + len(_CF_BEACON)])
            pos = i + len(_CF_BEACON)
            continue
        out.append(low[pos:start])
        pos = end + len('</script>')
    return ''.join(out) + low[pos:]


def header_of(headers, name):
    """The value of one response header, found without regard to case; None when it is not there."""
    for k, v in (headers or {}).items():
        if str(k).lower() == name:
            return v
    return None


def _is_transient(status, body):
    """A 500, 502, 503 or 504, or no answer at all (status 0: a timeout, a refused connection). Status 0 with a body
    that starts 'refused:' is the program refusing an answer (another host), not the site being down."""
    if status == 0:
        return not (body or b'').startswith(b'refused:')
    return status in (500, 502, 503, 504)


def classify_answer(status, body, expect=None, page=None, parse_error=False):
    """'ok', 'blocked' (HTTP 403: the site refused the account or the IP), 'wall' (HTTP 429, a rate page or a
    captcha), 'dead' (signed out), 'empty' (an empty frame: no body or a page with no readable answer, read as
    a block), 'parse' (when `parse_error` is true, or a predicate `parse_error(html)` that holds for the page,
    and a non-empty 2xx HTML page fails `page(html)` without wall or login markers: a parser error, never a gate
    hit; a predicate keeps any other page, such as an empty frame, a block), 'unexpected' (JSON of the wrong shape),
    'transient' (an outage) or 'http' (any other non-2xx). A JSON reader passes `expect(parsed) -> bool`; a page reader passes `page(html) -> bool`,
    true only when the page carries the record text it asked for, so any other page (an empty frame, an error
    page) is a STOP."""
    if status == 403:
        return 'blocked'
    if status == 429:
        return 'wall'
    if status == 401:
        return 'dead'
    if _is_transient(status, body):
        return 'transient'
    if not 200 <= status < 300:
        return 'http'
    data = body or b''
    if not data.strip():
        return 'empty'
    if page is None or expect is not None:
        try:
            doc = json.loads(data)
        except ValueError:
            pass
        else:
            if expect is not None and not expect(doc):
                return 'unexpected'
            return 'ok'
    html = data.decode('utf-8', 'replace')
    low = _drop_beacon(data[:65536].decode('utf-8', 'replace').lower())
    if any(m in low for m in WALL_MARKERS):
        return 'wall'
    if page is not None and page(html):
        return 'ok'
    if any(m in low for m in LOGIN_MARKERS):
        return 'dead'
    real = parse_error(html) if callable(parse_error) else parse_error
    return 'parse' if real else 'empty'


STOP_FOR = {  # verdict: (exit code, what the lane reads, what the gate hears: block, hit, dead or nothing)
    'blocked': (EXIT_WALL, 'the site refused this account or IP (HTTP 403); every lane on this account stops for '
                '24 h; do not move to another account or IP to dodge it', 'block'),
    'wall': (EXIT_WALL, 'rate limit, block or captcha; every lane on this account pauses; do other work', 'hit'),
    'empty': (EXIT_WALL, 'empty or unreadable page, read as a block; every lane on this account pauses', 'hit'),
    'dead': (EXIT_DEAD, 'signed out or the token expired; get a fresh session token, never retry in a loop', 'dead'),
    'unexpected': (EXIT_ERROR, 'the answer is JSON of an unexpected shape; nothing saved', None),
    'parse': (EXIT_ERROR, 'parser error: the page did not match the expected markup; nothing saved, no gate hit', None),
    'transient': (EXIT_TRANSIENT, 'the site is down or did not answer; nothing saved or retried', None),
    'http': (EXIT_ERROR, 'the site answered an error; nothing saved', None),
}
NOT_STORED = 599     # the status the cache sees for a 2xx that is a STOP, so it is never stored


class Restricted(Stop):
    """A 403 the source has shown is about one record's access, not about the account or the IP: a result
    (`restricted`), never a gate hit."""

    def __init__(self, msg, status=403, body=b''):
        super().__init__(msg, EXIT_RESTRICTED)
        self.status, self.body = status, body


class Unreadable(Stop):
    """An unreadable query with a successful live control: a result, not a gate hit."""

    def __init__(self, msg):
        super().__init__(msg, EXIT_UNREADABLE, verdict='unreadable')


class Reader:
    """GET through gwt-fscache and gwt-gate. fetcher(method, url, headers, data) -> (status, headers, body)
    is gwt-fscache's fetcher signature; the token belongs inside it, never in `headers`, which the cache sees."""

    BLOCK_HOURS = 24     # a refusal parks the account's gate this long (docs/hard-won.md, lesson 2)

    def __init__(self, cache, gate, lane, fetcher, log=None):
        self.cache, self.gate, self.lane, self.fetcher = cache, gate, lane, fetcher
        self.log = log or (lambda m: None)

    def get(self, url, headers=None, expect=None, refresh=False, page=None, on_403=None, data=None, on_empty=None,
            parse_error=False):
        """(status, headers, body, from_cache) for a 2xx answer the site really gave; raises Stop otherwise.
        `expect` checks a JSON answer, `page` an HTML one (see classify_answer). `on_403(body)` is asked about a
        403 before the gate blocks: 'restricted' only logs it as a denial (gate.denied: no pause, no block) and raises
        Restricted; anything else is a block, as without it. `data` (bytes) makes it a POST, for a site whose search
        is a form or a JSON body; the cache keeps a POST only when it was built with methods=('GET', 'POST').
        `on_empty()` is asked about an empty answer before the gate hears it: true (a live source control answered)
        only logs it to the gate (gate.denied: no pause) and raises Unreadable; false or absent keeps the wall.
        `parse_error=True` reports a non-empty 2xx HTML page that fails `page(html)` (without wall or login
        markers) as a parser error (exit 1, no gate hit, not cached) instead of a block. A predicate
        `parse_error(html)` does so only for a page it recognises as the real one; any other page stays a block."""
        state = {}

        def gated(method, u, h, data):
            self.gate.wait(self.lane)       # raises gwt_gate.Paused: the caller exits without a request
            st, rh, body = self.fetcher(method, u, h, data)
            verdict = classify_answer(st, body, expect, page, parse_error=parse_error)
            state.update(status=st, verdict=verdict, body=body)
            state['headers'] = rh
            self.log('%s %s -> HTTP %s %s' % (method, u, st, verdict))
            return (st if verdict == 'ok' or not 200 <= st < 300 else NOT_STORED), rh, body

        method = 'GET' if data is None else 'POST'
        status, rh, body = self.cache.fetch(method, url, headers or {}, data, gated, refresh=refresh)
        cached = not state
        if cached and page is not None and expect is None:
            verdict = classify_answer(status, body, page=page, parse_error=parse_error)
            if verdict != 'ok':
                self.cache.forget(method, url, headers or {}, data)
                state.update(status=status, headers=rh, body=body, verdict=verdict)
        verdict = state.get('verdict', 'ok')
        if verdict == 'blocked' and on_403 is not None and on_403(state['body']) == 'restricted':
            self.gate.denied(self.lane, 'HTTP 403 %s' % url[:120])     # logged; no pause, no block
            raise Restricted('restricted: HTTP 403 at %s is about this record\'s access, not a block; no gate hit' % url,
                             state['status'], state['body'])
        if verdict != 'ok':
            if verdict == 'empty' and on_empty is not None and on_empty():
                self.gate.denied(self.lane, 'UNREADABLE HTTP %s %s' % (state['status'], url[:120]))
                raise Unreadable(f"empty or unreadable page, but the source's control answered: this query's own "
                                 f"problem, not a block; nothing saved, no gate hit (HTTP {state['status']} "
                                 f"at {url[:120]})")
            code, why, tell = STOP_FOR[verdict]
            what = 'HTTP %s %s' % (state['status'], url[:120])
            if tell == 'block':
                self.gate.hit(self.lane, what)
                self.gate.block(self.BLOCK_HOURS, what)
            elif tell == 'hit':
                asked = header_of(state.get('headers'), 'retry-after') if state['status'] == 429 else None
                if asked is None:
                    self.gate.hit(self.lane, what)
                else:       # the site said how long: the gate may pause longer, never shorter
                    self.gate.hit(self.lane, what, retry_after=asked, server_date=header_of(state['headers'], 'date'))
            elif tell == 'dead':
                self.gate.dead(self.lane, what)
            raise Stop('%s (HTTP %s at %s)' % (why, state['status'], url), code, verdict, state['status'],
                       state['body'])
        return status, rh, body, cached


# ---------------------------------------------------------------- the source registry and its contract
#
# A source is one record site gwt-read can search. A source module (read/gwt_<id>.py, copy read/_template.py)
# declares itself in SPEC and gives the commands; gwt-read builds its subcommands, cache rules, gate and canary
# controls from that, so a new source touches its own module, its tests and docs/sources/<id>.md, plus one line in
# SOURCE_MODULES below and its line in pyproject.toml's force-include.

# Every module beside gwt_read that holds a source, in the order `gwt-read --help` lists them. A module with a
# SPEC is a source by itself; the older ones (pares, genae, boe, insee) are declared in gwt_read.LEGACY.
SOURCE_MODULES = ('gwt_pares', 'gwt_genae', 'gwt_boe', 'gwt_insee',
                  'gwt_openarch', 'gwt_wikitree', 'gwt_archiveorg', 'gwt_matchid',
                  'gwt_riksarkivet',
                  'gwt_tna',
                  'gwt_census1950',
                  'gwt_digitalnz',
                  'gwt_dokuklik',
                  'gwt_hiski',
                  'gwt_digitalarkivet',
                  'gwt_geneteka',
                  'gwt_freeukgen',
                  'gwt_bvph',
                  'gwt_delpher',
                  'gwt_trove',
                  'gwt_kramerius')

SPEC_KEYS = {'id': str, 'help': str, 'pace': dict, 'cache_rules': tuple, 'controls': list,
             'result_markers': list, 'negative_markers': list}


def spec_problems(spec):
    """Why a SPEC does not have the shape gwt-read builds from, as a list of strings; empty when it does."""
    bad = []
    for key, kind in SPEC_KEYS.items():
        if not isinstance(spec.get(key), kind):
            bad.append('%s must be a %s' % (key, kind.__name__))
    if not re.fullmatch(r'[a-z][a-z0-9-]*', str(spec.get('id', ''))):
        bad.append('id must be a lowercase slug')
    if isinstance(spec.get('pace'), dict) and set(spec['pace']) != {'start', 'floor', 'ceil'}:
        bad.append('pace must be {start, floor, ceil} seconds')
    for c in spec.get('controls') or []:
        if not (isinstance(c, dict) and isinstance(c.get('argv'), list) and c['argv']
                and isinstance(c.get('min_count'), int) and c['min_count'] > 0):
            bad.append('each control is {argv: [search options], min_count: an int above 0}')
    return bad


def _matches(markers, page):
    return any(re.search(m, page) for m in markers or ())


def classify(page, spec):
    """'hits' (a row of results is on the page), 'none' (the site says in its own words that nothing matched) or
    'unknown' (anything else: a skeleton with no rows, a block page, new wording). 'unknown' is never zero results:
    page_check() makes it a STOP, exit 3."""
    page = page or ''
    if _matches(spec.get('result_markers'), page):
        return 'hits'
    if _matches(spec.get('negative_markers'), page):
        return 'none'
    return 'unknown'


def page_check(spec):
    """The `page` predicate for Reader.get: true for 'hits' and 'none', false for 'unknown'."""
    return lambda page: classify(page, spec) != 'unknown'


def rows_check(spec, rows, parse):
    """page_check(spec), and on a page with results every row it shows read: `rows` (a regex) counts the rows the page
    shows, `parse(page)` reads them. A row the parser cannot read (new markup, a new id form) makes the page a STOP,
    never a page with fewer results or "none"."""
    check = page_check(spec)
    return lambda page: check(page) and (classify(page, spec) != 'hits'
                                         or 0 < len(parse(page)) == len(re.findall(rows, page)))


# ---------------------------------------------------------------- open APIs: a server error is the service down


def api_reason(body):
    """The reason a JSON API gives with an error answer ({"msg": ...}, {"message": ...} or {"error": ...}), short; ''
    when there is none."""
    try:
        d = json.loads(body.decode('utf-8', 'replace') if isinstance(body, bytes) else body or '')
    except ValueError:
        return ''
    why = next((d[k] for k in ('msg', 'message', 'error', 'detail') if d.get(k)), '') if isinstance(d, dict) else ''
    why = '; '.join(str(x) for x in why) if isinstance(why, list) else str(why)
    return ' '.join(why.split())[:300]


def get_api(R, url, headers=None, expect=None, refresh=False, page=None, wall=None, data=None):
    """R.get for an open JSON API. A 5xx or no answer at all (a timeout, a refused connection) is the service down,
    not an error in this one request: it becomes a wall (exit 3, the gate hears a hit), so a lane pauses and never
    logs the search as "none" or moves on as if it had been read. `wall(status, body)` names a source's own
    refusals that mean the same (matchID's spent anonymous quota, a 422). Any other error answer stays as R.get
    gives it, with the API's own reason added to its text."""
    try:
        return R.get(url, headers, expect=expect, refresh=refresh, page=page, data=data)
    except Stop as e:
        if e.verdict not in ('http', 'transient'):
            raise
        why = api_reason(e.body)
        why = ': %s' % why if why else ''
        if e.status == 0 or 500 <= (e.status or 0) < 600 or (wall is not None and wall(e.status, e.body or b'')):
            what = 'HTTP %s %s' % (e.status, url[:120])
            R.gate.hit(R.lane, what)
            raise Stop('the service is down, not answering or refusing more requests, read as a block, never as no '
                       'results; every lane on this source pauses (HTTP %s at %s)%s' % (e.status, url, why),
                       EXIT_WALL, 'wall', e.status, e.body) from None
        if why:
            raise Stop('%s%s' % (e, why), e.exit_code, e.verdict, e.status, e.body) from None
        raise


def past_end(cands, offset):
    """The note a search's results line carries when a page past the last row came back empty."""
    return ' (past the end)' if not cands and offset else ''


# Reader construction shared by the CLI and individual sources.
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


def err(msg):
    print('gwt-read: ' + msg, file=sys.stderr, flush=True)


def _common(sp, ua_env):
    sp.add_argument('--lane', default=os.environ.get('GWT_AGENT', 'gwt-read'), help='who is asking, for the gate log')
    sp.add_argument('--cache-dir', default=os.environ.get('GWT_FSCACHE_DIR', '~/.cache/gwt-fscache'))
    sp.add_argument('--user-agent', default=os.environ.get(ua_env, 'gramps-web-toolkit (+https://github.com/GeiserX/gramps-web-toolkit)'))
    sp.add_argument('--refresh', action='store_true', help='skip the cache (the request still waits for the gate)')


def _site_args(ua_env, gate_dir):
    def add(sp):
        _common(sp, ua_env)
        sp.add_argument('--gate-dir', help='default ' + gate_dir)
    return add


def _default_build(src, a, urlopen, gate, *, methods=('GET',)):
    """The Reader of a public source: its own gate and cache rules, no token."""
    # Offline readers can use the file helpers without importing the network tools.
    try:
        from gwt_gate import Gate
        from gwt_fscache import FSCache
    except ModuleNotFoundError:  # Running directly from a checkout.
        for folder in ('gate', 'fscache'):
            sys.path.insert(0, os.path.join(os.path.dirname(os.path.realpath(__file__)), '..', folder))
        from gwt_gate import Gate
        from gwt_fscache import FSCache
    gate = gate or Gate(a.gate_dir or '~/.cache/gwt-gate-%s' % src['id'], **src['pace'])
    cache = FSCache(a.cache_dir, rules=src['cache_rules'], methods=methods)
    return Reader(cache, gate, a.lane, urllib_fetcher(None, a.user_agent, urlopen), log=err)


def _pares_build(src, a, urlopen, gate):
    # cookies live in memory for this run only: the session cookie never reaches the cache or a file
    urlopen = urlopen or urllib.request.build_opener(_Redirect(), urllib.request.HTTPCookieProcessor()).open
    return _default_build(src, a, urlopen, gate)
