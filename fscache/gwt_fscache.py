#!/usr/bin/env python3
"""gwt-fscache: a content-addressed HTTP response cache for rate-limited genealogy APIs.

A request already answered is served from disk with zero network calls. Each entry is keyed by
method + URL (+ request body for POST + the headers named in `vary`), and keeps status, headers,
body and fetch date. Only 2xx answers are stored: a 403, 429, 5xx or a failed connection never is,
so a block can never be replayed as if it were the answer. TTLs go by URL pattern; records and
images never expire.

As a module:

    from gwt_fscache import FSCache
    cache = FSCache('~/.cache/gwt-fscache')
    status, headers, body = cache.fetch('GET', url, {'accept': 'application/json'}, None, my_fetch)
    cached_fetch = cache.wrap(my_fetch)   # same signature: (method, url, headers, data) -> (status, headers, body)

As a CLI:

    gwt-fscache get <url> [-H 'Name: value'] [-o FILE] [--refresh] [--offline]
    gwt-fscache stats

The CLI sends no credential of its own and reads no token. The cache dir comes from $GWT_FSCACHE_DIR
(default ~/.cache/gwt-fscache). Standard library only.
"""
import argparse, hashlib, http.client, json, math, os, re, sys, tempfile, time, urllib.error, urllib.parse, urllib.request

DAY = 86400
# First match wins; None = never expires. Defaults fit FamilySearch: records, persons-in-records and
# images are fixed once published; searches, trees and catalog listings change.
FAMILYSEARCH_RULES = (
    (r'/ark:/61903/1:', None),                 # indexed records
    (r'/ark:/61903/3:', None),                 # images
    (r'/service/records/storage/', None),      # image storage (das, rms)
    (r'/sls/image/records/', None),            # machine transcription of an image
    (r'\.(jpe?g|png|tiff?|gif|pdf)(\?|$)', None),
    (r'/search/filmdatainfo/', 30 * DAY),      # list of images in a film
    (r'/platform/tree/|/tree/', 1 * DAY),      # the shared tree changes every day
    (r'/search/|/service/search/', 7 * DAY),
)
# PARES (Spanish state archives, pares.cultura.gob.es): catalogue descriptions change rarely, searches weekly.
PARES_RULES = (
    (r'/catalogo/search(\?|$)', 0),            # the search form: fetched only for the session cookie, never served
    (r'/catalogo/description/', 90 * DAY),     # one archival description
    (r'/catalogo/find\?', 7 * DAY),            # a search
)
# Genae (genae.org, a volunteer index of parish records): the index grows by transcription, so a search is kept a week.
GENAE_RULES = (
    (r'/buscar/(resultados|bloque)\?', 7 * DAY),
)
# BOE and Gaceta de Madrid search (boe.es): the old Gaceta is closed, the BOE grows daily, so a search is kept a week.
BOE_RULES = (
    (r'/buscar/gazeta\.php\?', 7 * DAY),
    (r'/gazeta/dias/.+\.pdf$', 90 * DAY),     # a published act never changes
    (r'/datos/pdfs/', 90 * DAY),               # the same file, used only for a row without a date
)
DEFAULT_TTL = 7 * DAY
STORE_STATUSES = range(200, 300)
CLOCK_SLACK = 3600  # seconds an entry may be dated ahead of the clock (a corrected or shared clock) before it is a miss
PRIVATE_HEADERS = ('set-cookie', 'cookie', 'authorization', 'proxy-authorization', 'www-authenticate')
HEADER_NAME = re.compile(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+")  # an HTTP token


def _sendable(value):
    """True when http.client can send the value: Latin-1, and no control character but tab."""
    try:
        value.encode('latin-1')
    except UnicodeEncodeError:
        return False
    return not any((ord(c) < 32 and c != '\t') or ord(c) == 127 for c in value)


def _number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _sound(meta, body, method):
    """True when an entry on disk is one that store() could have written. Size and digest are checked when the entry
    has them. An entry from before they were kept is still good, unless its body is shorter than the site declared,
    or is an empty 200 the site never declared empty. The answer to a HEAD has no body, whatever length it declares."""
    if not (isinstance(meta, dict) and isinstance(meta.get('headers'), dict) and _number(meta.get('fetched'))
            and type(meta.get('status')) is int and meta['status'] in STORE_STATUSES):
        return False
    if 'sha256' in meta or 'size' in meta:
        return meta.get('size') == len(body) and meta.get('sha256') == hashlib.sha256(body).hexdigest()
    if method.upper() == 'HEAD':
        return True
    headers = {str(k).lower(): str(v).strip() for k, v in meta['headers'].items()}
    declared = headers.get('content-length', '')
    if declared.isdecimal() and 'content-encoding' not in headers:
        return len(body) >= int(declared)
    return bool(body) or meta['status'] != 200


class FSCache:
    def __init__(self, root, rules=FAMILYSEARCH_RULES, default_ttl=DEFAULT_TTL, vary=('accept',),
                 methods=('GET',), clock=time.time):
        self.root = os.path.expanduser(root)
        self.rules = [(re.compile(p), ttl) for p, ttl in rules]
        self.default_ttl, self.vary, self.methods, self.clock = default_ttl, tuple(h.lower() for h in vary), \
            tuple(m.upper() for m in methods), clock
        os.makedirs(self.root, mode=0o700, exist_ok=True)

    def key(self, method, url, headers=None, data=None):
        h = {k.lower(): v for k, v in (headers or {}).items()}
        parts = [method.upper(), url] + ['%s: %s' % (n, h.get(n, '')) for n in self.vary]
        if data is not None:
            parts.append(hashlib.sha256(data if isinstance(data, bytes) else data.encode()).hexdigest())
        return hashlib.sha256('\n'.join(parts).encode()).hexdigest()

    def ttl(self, url):
        for pattern, ttl in self.rules:
            if pattern.search(url):
                return ttl
        return self.default_ttl

    def _paths(self, k):
        d = os.path.join(self.root, k[:2])
        return d, os.path.join(d, k + '.json'), os.path.join(d, k + '.body')

    def lookup(self, method, url, headers=None, data=None):
        """(status, headers, body) if a fresh, undamaged entry exists, else None. Never touches the network."""
        ttl = self.ttl(url)
        if ttl is not None and ttl <= 0:  # never read: not even an entry left by an older configuration
            return None
        _, meta_path, body_path = self._paths(self.key(method, url, headers, data))
        try:
            with open(meta_path) as f:
                meta = json.load(f)
            with open(body_path, 'rb') as f:
                body = f.read()
            if not _sound(meta, body, method):
                return None
        except (OSError, ValueError, OverflowError):   # the last two also from a number too long to convert
            return None
        if ttl is not None and not -CLOCK_SLACK <= self.clock() - meta['fetched'] <= ttl:
            return None  # expired, or dated in the future: with no TTL the date decides nothing
        return meta['status'], meta['headers'], body

    def store(self, method, url, headers, data, status, resp_headers, body):
        if status not in STORE_STATUSES or self.ttl(url) == 0:
            return False
        d, meta_path, body_path = self._paths(self.key(method, url, headers, data))
        os.makedirs(d, mode=0o700, exist_ok=True)
        now = self.clock()
        kept = {k: v for k, v in (resp_headers or {}).items() if k.lower() not in PRIVATE_HEADERS}
        meta = {'method': method.upper(), 'url': url, 'status': status, 'headers': kept,
                'size': len(body), 'sha256': hashlib.sha256(body).hexdigest(),
                'fetched': now, 'date': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(now)),
                'vary': {n: v for n, v in ((k.lower(), v) for k, v in (headers or {}).items())
                         if n in self.vary and n not in PRIVATE_HEADERS}}
        # Body first, then metadata: a reader that finds the metadata always finds a complete body. A stop between the
        # two leaves a new body beside old metadata, which the digest turns into a miss.
        for path, payload in ((body_path, body), (meta_path, json.dumps(meta).encode())):
            fd, tmp = tempfile.mkstemp(dir=d)
            with os.fdopen(fd, 'wb') as f:
                f.write(payload)
            os.replace(tmp, path)
        return True

    def forget(self, method, url, headers=None, data=None):
        """Drop one stored answer, so the next fetch asks the site again. True when there was one."""
        gone = False
        for path in self._paths(self.key(method, url, headers, data))[1:]:
            try:
                os.remove(path)
                gone = True
            except FileNotFoundError:
                pass
        return gone

    def fetch(self, method, url, headers, data, fetcher, refresh=False):
        """Serve from cache if fresh, else call fetcher(method, url, headers, data) and store a 2xx answer."""
        cacheable = method.upper() in self.methods
        if cacheable and not refresh:
            hit = self.lookup(method, url, headers, data)
            if hit is not None:
                return hit
        status, resp_headers, body = fetcher(method, url, headers, data)
        if cacheable:
            self.store(method, url, headers, data, status, resp_headers, body)
        return status, resp_headers, body

    def wrap(self, fetcher):
        def cached(method, url, headers=None, data=None):
            return self.fetch(method, url, headers, data, fetcher)
        return cached

    def stats(self):
        n = size = 0
        for d, _, files in os.walk(self.root):
            for name in files:
                if name.endswith('.body'):
                    n += 1
                    size += os.path.getsize(os.path.join(d, name))
        return {'entries': n, 'bytes': size}


def _http_url(url):
    if not isinstance(url, str) or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in url):
        return False
    try:
        parts = urllib.parse.urlsplit(url)
        _ = parts.port  # also validates the port number
        return parts.scheme in ('http', 'https') and bool(parts.hostname) and parts.username is None
    except ValueError:
        return False


class _HTTPRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _http_url(newurl):
            return None
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _error_body(e):
    """The body of an HTTP error, or why it could not be read: the status is the answer either way."""
    try:
        return e.read()
    except (http.client.HTTPException, OSError) as exc:
        return repr(exc).encode()


def urllib_fetch(method, url, headers, data):
    """Plain stdlib fetcher. HTTP errors come back as their status, never raised."""
    if not _http_url(url):
        return 0, {}, b'not an http(s) URL'  # never file: or ftp:
    req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    try:
        with urllib.request.build_opener(_HTTPRedirect).open(req, timeout=60) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers or {}), _error_body(e)
    except (urllib.error.URLError, http.client.HTTPException, OSError) as e:  # HTTPException: cut or garbled answer
        return 0, {}, (str(e) or repr(e)).encode()


def main(argv=None, fetcher=urllib_fetch):
    p = argparse.ArgumentParser(prog='gwt-fscache', description=__doc__.split('\n')[0])
    p.add_argument('--dir', default=os.environ.get('GWT_FSCACHE_DIR', '~/.cache/gwt-fscache'))
    sub = p.add_subparsers(dest='cmd', required=True)
    g = sub.add_parser('get', help='print the body of a GET, from cache when fresh')
    g.add_argument('url')
    g.add_argument('-H', '--header', action='append', default=[], help="extra header, 'Name: value'")
    g.add_argument('-o', '--output', help='write the body here instead of stdout')
    g.add_argument('--refresh', action='store_true', help='skip the cache and fetch again')
    g.add_argument('--offline', action='store_true', help='cache only; exit 4 on a miss')
    sub.add_parser('stats', help='entries and bytes on disk')
    args = p.parse_args(argv)
    if args.cmd == 'get' and not _http_url(args.url):
        print('not an http(s) URL with a valid host and no embedded credentials', file=sys.stderr)
        return 2
    headers = {'accept': 'application/json'}
    for header in getattr(args, 'header', []):
        name, sep, value = header.partition(':')
        name = name.strip().lower()
        if (not sep or not HEADER_NAME.fullmatch(name) or name in PRIVATE_HEADERS
                or not _sendable(value)):  # refused here, before the cache: a miss would crash in http.client
            print('expected a public request header in Name: value form', file=sys.stderr)
            return 2
        headers[name] = value.strip()
    cache = FSCache(args.dir)
    if args.cmd == 'stats':
        print(json.dumps(cache.stats()))
        return 0

    hit = None if args.refresh else cache.lookup('GET', args.url, headers)
    if hit is None and args.offline:
        print('MISS (offline)', file=sys.stderr)
        return 4
    if hit is None:
        status, _, body = cache.fetch('GET', args.url, headers, None, fetcher, refresh=True)
    else:
        status, _, body = hit
    print('HTTP %d %s' % (status, 'HIT' if hit is not None else 'MISS'), file=sys.stderr)
    if args.output:
        with open(args.output, 'wb') as f:
            f.write(body)
    else:
        sys.stdout.buffer.write(body)
    return 0 if 200 <= status < 300 else 1


if __name__ == '__main__':
    sys.exit(main())
