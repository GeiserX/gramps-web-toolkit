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
    gwt-fscache purge --older-than DAYS [--apply] [--json]

The CLI sends no credential of its own and reads no token. The cache dir comes from $GWT_FSCACHE_DIR
(default ~/.cache/gwt-fscache). Standard library only.
"""
import argparse, hashlib, json, math, os, re, sys, tempfile, time, urllib.error, urllib.parse, urllib.request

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
PRIVATE_HEADERS = ('set-cookie', 'authorization', 'www-authenticate')  # never written to disk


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
        """(status, headers, body) if a fresh entry exists, else None. Never touches the network."""
        ttl = self.ttl(url)
        if ttl == 0:
            return None
        key = self.key(method, url, headers, data)
        _, meta_path, body_path = self._paths(key)
        try:
            with open(meta_path, encoding='utf-8') as f:
                meta = json.load(f)
            if not isinstance(meta, dict) or meta.get('entry_key') != key:
                return None
            if meta.get('method') != method.upper() or meta.get('url') != url:
                return None
            status, resp_headers = meta.get('status'), meta.get('headers')
            fetched = meta.get('fetched')
            if type(status) is not int or status not in STORE_STATUSES:
                return None
            if not isinstance(resp_headers, dict) or any(
                    k.lower() in PRIVATE_HEADERS or not isinstance(v, str) for k, v in resp_headers.items()):
                return None
            if type(fetched) not in (int, float) or not math.isfinite(fetched):
                return None
            now = self.clock()
            if fetched > now or (ttl is not None and now - fetched > ttl):
                return None
            size = meta.get('body_size')
            if type(size) is not int or size < 0:
                return None
            with open(body_path, 'rb') as f:
                body = f.read()
            if len(body) != size or hashlib.sha256(body).hexdigest() != meta.get('body_sha256'):
                return None
        except (OSError, ValueError, OverflowError):
            return None
        return status, resp_headers, body

    def store(self, method, url, headers, data, status, resp_headers, body):
        if status not in STORE_STATUSES or self.ttl(url) == 0:
            return False
        key = self.key(method, url, headers, data)
        d, meta_path, body_path = self._paths(key)
        os.makedirs(d, mode=0o700, exist_ok=True)
        now = self.clock()
        kept = {k: v for k, v in (resp_headers or {}).items() if k.lower() not in PRIVATE_HEADERS}
        meta = {'method': method.upper(), 'url': url, 'status': status, 'headers': kept,
                'fetched': now, 'date': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(now)),
                'entry_key': key, 'body_size': len(body), 'body_sha256': hashlib.sha256(body).hexdigest(),
                'vary': {n: v for n, v in ((k.lower(), v) for k, v in (headers or {}).items()) if n in self.vary}}
        # Renames are atomic individually, not as a pair. Lookup rejects a mixed pair.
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

    def entries(self):
        """Every entry on disk, one dict per stored answer: key, url, when it was fetched, its bytes.

        An entry is a metadata file and its body. A pair that is missing one of the two can never be served
        (lookup rejects it), so it is reported too, with `fetched` None and `orphan` True: the purge removes
        an orphan by the age of the file it does have."""
        for d, _, files in os.walk(self.root):
            keys = sorted({name[:-5] for name in files if name.endswith(('.json', '.body'))})
            for key in keys:
                meta_path, body_path = os.path.join(d, key + '.json'), os.path.join(d, key + '.body')
                meta = {}
                try:
                    with open(meta_path, encoding='utf-8') as f:
                        meta = json.load(f)
                except (OSError, ValueError):
                    meta = {}
                if not isinstance(meta, dict):
                    meta = {}
                fetched = meta.get('fetched')
                url = meta.get('url')
                orphan = not (os.path.exists(meta_path) and os.path.exists(body_path))
                when = fetched if type(fetched) in (int, float) and math.isfinite(fetched) else None
                if when is None and orphan:  # no date in a damaged pair: the file's own age is the date
                    try:
                        when = os.path.getmtime(body_path if os.path.exists(body_path) else meta_path)
                    except OSError:
                        when = None
                size = 0
                for path in (body_path, meta_path):
                    try:
                        size += os.path.getsize(path)
                    except OSError:
                        pass
                yield {'key': key, 'url': url if isinstance(url, str) else '', 'fetched': when,
                       'bytes': size, 'orphan': orphan}

    def purge(self, older_than_days, apply=False):
        """Drop the entries fetched more than `older_than_days` days ago; a dry run unless `apply`.

        One row per entry: what it is, how old it is, what it weighs, and what the purge did with it. An entry
        with no date at all is kept: a purge that cannot say how old a thing is does not delete it."""
        limit = older_than_days * DAY
        now = self.clock()
        rows = []
        for entry in self.entries():
            age = None if entry['fetched'] is None else (now - entry['fetched']) / DAY
            row = {'key': entry['key'], 'url': entry['url'], 'age_days': '' if age is None else '%.1f' % age,
                   'bytes': entry['bytes'], 'outcome': ''}
            if age is None:
                row['outcome'] = 'kept: no date to judge it by'
            elif age * DAY < limit:
                row['outcome'] = 'kept: not old enough'
            elif not apply:
                row['outcome'] = 'would remove (dry run)'
            else:
                row['outcome'] = 'removed: its pair was incomplete' if entry['orphan'] else 'removed'
            if apply and row['outcome'].startswith('removed'):
                for path in self._paths(entry['key'])[1:]:
                    try:
                        os.remove(path)
                    except FileNotFoundError:
                        pass
            rows.append(row)
        return rows


def urllib_fetch(method, url, headers, data):
    """Plain stdlib fetcher. HTTP errors come back as their status, never raised."""
    if urllib.parse.urlsplit(url).scheme not in ('http', 'https'):
        return 0, {}, f'not an http(s) URL: {url}'.encode()  # never file: or ftp:
    req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers or {}), e.read()
    except (urllib.error.URLError, OSError) as e:
        return 0, {}, str(e).encode()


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
    u = sub.add_parser('purge', help='drop the entries older than a number of days; a dry run unless --apply')
    u.add_argument('--older-than', type=float, required=True, metavar='DAYS',
                   help='remove the entries fetched more than this many days ago')
    u.add_argument('--apply', action='store_true', help='remove them; without it, the run only declares them')
    u.add_argument('--json', action='store_true', help='one JSON array on stdout')
    args = p.parse_args(argv)
    cache = FSCache(args.dir)
    if args.cmd == 'stats':
        print(json.dumps(cache.stats()))
        return 0
    if args.cmd == 'purge':
        rows = cache.purge(args.older_than, apply=args.apply)
        if args.json:
            print(json.dumps(rows))
        else:
            print('\t'.join(['key', 'url', 'age_days', 'bytes', 'outcome']))
            for row in rows:
                print('\t'.join(str(row[c]) for c in ('key', 'url', 'age_days', 'bytes', 'outcome')))
        gone = [row for row in rows if row['outcome'].startswith('removed')]
        freed = sum(row['bytes'] for row in gone)
        verb = 'removed' if args.apply else 'would remove'
        print('gwt-fscache purge: %d entries, %d %s (%d bytes), %d kept; older than %g days'
              % (len(rows), len(gone), verb, freed, len(rows) - len(gone), args.older_than), file=sys.stderr)
        return 0

    if urllib.parse.urlsplit(args.url).scheme not in ('http', 'https'):
        print(f'not an http(s) URL: {args.url}', file=sys.stderr)
        return 2
    headers = {'accept': 'application/json'}
    for h in args.header:
        name, _, value = h.partition(':')
        headers[name.strip().lower()] = value.strip()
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
