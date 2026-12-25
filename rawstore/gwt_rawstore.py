#!/usr/bin/env python3
"""gwt-rawstore: keep source images out of git, in S3-compatible storage, with a manifest in git.

Each file is uploaded under a content-addressed key, `<prefix><sha[:2]>/<sha256>/<name>`, and gets a
row in `rawstore.tsv` beside it (sha256, size, key, path relative to that folder). The manifest is
the record; the bytes live in the bucket and can be fetched back and checked at any time.

    gwt-rawstore put <files or dirs> [--remove]       upload, write the manifest, optionally delete local copies
    gwt-rawstore get <path|sha> [...] [-o TARGET]      fetch into the cache (or TARGET) and verify the sha256
    gwt-rawstore verify [dirs] [--deep]                every manifest row is in the bucket with the right size and hash
    gwt-rawstore migrate <dir> [--remove|--evict]      upload files already committed; --remove untracks and ignores them,
                 [--dry-run]                           --evict also deletes the local copies the store confirms;
                                                       --dry-run only reports what it would do
    gwt-rawstore check-staged                          pre-commit check: refuse big binaries outside allowed paths
    gwt-rawstore doctor [--repo PATH] [--json]          read-only repo health: packs, lazy fetch, binaries, scratch, backups

Configuration comes from the environment, then from the file in $GWT_RAWSTORE_CONFIG (default
~/.config/gwt-rawstore/config, KEY=value lines): GWT_RAWSTORE_ENDPOINT, GWT_RAWSTORE_BUCKET,
GWT_RAWSTORE_REGION (default us-east-1), GWT_RAWSTORE_PREFIX (default empty), GWT_RAWSTORE_ACCESS_KEY,
GWT_RAWSTORE_SECRET_KEY, GWT_RAWSTORE_CACHE (default ~/.cache/gwt-rawstore). Requests are signed with
AWS SigV4 and use path-style addressing, which Garage and MinIO need. Standard library only.
"""
import argparse, concurrent.futures, datetime, fnmatch, hashlib, hmac, http.client, os, re, shutil, subprocess, \
    sys, tempfile, time, urllib.error, urllib.parse, urllib.request, xml.etree.ElementTree as ET
import gwt_rawstore_kinds
from gwt_rawstore_kinds import is_binary_name
import gwt_rawstore_doctor   # imported here so a wheel without it fails on any run, not only on `doctor`

BINARY_EXT = gwt_rawstore_kinds.BINARY_EXT
MANIFEST = 'rawstore.tsv'
COLUMNS = ('sha256', 'size', 'key', 'path')
EMPTY_SHA = hashlib.sha256(b'').hexdigest()
CHUNK = 1 << 20
TRIES, WAIT = 3, 2.0   # put: attempts per file, and seconds before the first retry (doubled each time)
GIT_BATCH = 1000   # migrate: names per git rm call; tens of thousands of names pass the argument limit


def sha256_file(path):
    h, n = hashlib.sha256(), 0
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(CHUNK), b''):
            h.update(b)
            n += len(b)
    return h.hexdigest(), n


def object_key(sha, name, prefix=''):
    return '%s%s/%s/%s' % (prefix, sha[:2], sha, name)




# ---------------------------------------------------------------- config


def load_config(env=None):
    env = dict(os.environ if env is None else env)
    path = os.path.expanduser(env.get('GWT_RAWSTORE_CONFIG', '~/.config/gwt-rawstore/config'))
    cfg = {}
    if os.path.isfile(path):
        with open(path) as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith('#') and '=' in line:
                    k, v = line.split('=', 1)
                    cfg[k.strip().removeprefix('export ')] = v.strip().strip('"\'')
    cfg.update({k: v for k, v in env.items() if k.startswith('GWT_RAWSTORE_')})
    return cfg


def store_from_config(cfg):
    missing = [k for k in ('ENDPOINT', 'BUCKET', 'ACCESS_KEY', 'SECRET_KEY') if not cfg.get('GWT_RAWSTORE_' + k)]
    if missing:
        raise SystemExit('gwt-rawstore: missing config: ' + ', '.join('GWT_RAWSTORE_' + k for k in missing))
    return S3(cfg['GWT_RAWSTORE_ENDPOINT'], cfg['GWT_RAWSTORE_BUCKET'], cfg['GWT_RAWSTORE_ACCESS_KEY'],
              cfg['GWT_RAWSTORE_SECRET_KEY'], cfg.get('GWT_RAWSTORE_REGION', 'us-east-1'))


# ---------------------------------------------------------------- S3 with SigV4, path-style


class S3Error(Exception):
    def __init__(self, status, body=b''):
        super().__init__('S3 answered %s: %s' % (status, body[:300].decode('utf-8', 'replace')))
        self.status = status
        # the error code from the whole body: the message above keeps only its first 300 bytes
        m = re.search(rb'<Code>([^<]*)</Code>', body or b'')
        self.code = m.group(1).decode('utf-8', 'replace') if m else ''


class S3:
    def __init__(self, endpoint, bucket, access_key, secret_key, region='us-east-1', clock=None):
        self.endpoint, self.bucket = endpoint.rstrip('/'), bucket
        self.access_key, self.secret_key, self.region = access_key, secret_key, region
        self.host = urllib.parse.urlsplit(self.endpoint).netloc
        self.clock = clock or (lambda: datetime.datetime.now(datetime.timezone.utc))

    def _sign(self, method, path, query, headers, payload_sha):
        now = self.clock()
        amz_date, day = now.strftime('%Y%m%dT%H%M%SZ'), now.strftime('%Y%m%d')
        headers = dict(headers, host=self.host, **{'x-amz-date': amz_date, 'x-amz-content-sha256': payload_sha})
        signed = sorted(k.lower() for k in headers)
        lower = {k.lower(): str(v).strip() for k, v in headers.items()}
        canonical_query = '&'.join('%s=%s' % (urllib.parse.quote(k, safe='-_.~'), urllib.parse.quote(v, safe='-_.~'))
                                   for k, v in sorted(query.items()))
        canonical = '\n'.join([method, path, canonical_query, ''.join('%s:%s\n' % (k, lower[k]) for k in signed),
                               ';'.join(signed), payload_sha])
        scope = '%s/%s/s3/aws4_request' % (day, self.region)
        to_sign = '\n'.join(['AWS4-HMAC-SHA256', amz_date, scope, hashlib.sha256(canonical.encode()).hexdigest()])
        k = ('AWS4' + self.secret_key).encode()
        for part in (day, self.region, 's3', 'aws4_request'):
            k = hmac.new(k, part.encode(), hashlib.sha256).digest()
        sig = hmac.new(k, to_sign.encode(), hashlib.sha256).hexdigest()
        headers['Authorization'] = 'AWS4-HMAC-SHA256 Credential=%s/%s, SignedHeaders=%s, Signature=%s' % (
            self.access_key, scope, ';'.join(signed), sig)
        return headers

    def request(self, method, key='', query=None, headers=None, body=None, payload_sha=EMPTY_SHA):
        path = '/' + urllib.parse.quote(self.bucket, safe='')
        if key:
            path += '/' + urllib.parse.quote(key, safe='/-_.~')
        query = query or {}
        h = self._sign(method, path, query, headers or {}, payload_sha)
        url = self.endpoint + path + ('?' + urllib.parse.urlencode(sorted(query.items()), quote_via=urllib.parse.quote)
                                      if query else '')
        req = urllib.request.Request(url, data=body, method=method, headers=h)
        try:
            return urllib.request.urlopen(req, timeout=300)
        except urllib.error.HTTPError as e:
            raise S3Error(e.code, e.read() if method != 'HEAD' else b'') from None

    def head(self, key):
        """(size, metadata sha256 or None), or None when the object does not exist."""
        try:
            with self.request('HEAD', key) as r:
                return int(r.headers['Content-Length']), r.headers.get('x-amz-meta-sha256')
        except S3Error as e:
            if e.status == 404:
                return None
            raise

    def put_file(self, key, path, sha, size):
        with open(path, 'rb') as f:
            self.request('PUT', key, body=f, payload_sha=sha, headers={
                'Content-Length': str(size), 'Content-Type': 'application/octet-stream', 'x-amz-meta-sha256': sha}).close()

    def get_to(self, key, dest):
        """Stream the object into dest (atomic rename); return (sha256, size) of what arrived."""
        os.makedirs(os.path.dirname(os.path.abspath(dest)), exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(dest)), prefix='.rawstore-')
        h, n = hashlib.sha256(), 0
        try:
            with os.fdopen(fd, 'wb') as out, self.request('GET', key) as r:
                for b in iter(lambda: r.read(CHUNK), b''):
                    h.update(b)
                    n += len(b)
                    out.write(b)
            os.replace(tmp, dest)
        except BaseException:
            os.unlink(tmp)
            raise
        return h.hexdigest(), n

    def list_keys(self, prefix):
        keys, token = [], None
        while True:
            q = {'list-type': '2', 'prefix': prefix}
            if token:
                q['continuation-token'] = token
            with self.request('GET', query=q) as r:
                root = ET.fromstring(r.read())
            ns = root.tag[:root.tag.index('}') + 1] if root.tag.startswith('{') else ''
            keys += [c.findtext(ns + 'Key') for c in root.iter(ns + 'Contents')]
            token = root.findtext(ns + 'NextContinuationToken')
            if root.findtext(ns + 'IsTruncated') != 'true' or not token:
                return keys


# ---------------------------------------------------------------- manifest


def _manifest_revision(stream):
    """Identify the file actually opened, including atomic replacement or a changed in-place file."""
    try:
        stat = os.fstat(stream.fileno())
    except OSError:
        return None
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


def _parse_manifest(stream):
    """Rows by path. A row that is malformed, or that contradicts an earlier row for the same path, stops the run:
    skipping it, or letting the last one win, could change which object a path resolves to."""
    rows = {}
    for i, line in enumerate(stream):
        line = line.rstrip('\n')
        parts = line.split('\t')
        if not line or (i == 0 and tuple(parts) == COLUMNS):
            continue
        if not (len(parts) == 4 and re.fullmatch(r'[0-9a-f]{64}', parts[0]) and re.fullmatch(r'[0-9]+', parts[1])
                and parts[2] and parts[3]):
            raise SystemExit('gwt-rawstore: %s line %d is not a manifest row' % (stream.name, i + 1))
        try:
            size = int(parts[1])
        except ValueError:
            raise SystemExit('gwt-rawstore: %s line %d has an invalid size' % (stream.name, i + 1)) from None
        row = (parts[0], size, parts[2])
        if rows.setdefault(parts[3], row) != row:
            raise SystemExit('gwt-rawstore: %s line %d: %s is listed twice with different values'
                             % (stream.name, i + 1, parts[3]))
    return rows


def read_manifest(folder, *, memo=None):
    """{relative path: (sha256, size, key)} for the folder's rawstore.tsv, empty when there is none."""
    path = os.path.join(folder, MANIFEST)
    if not os.path.isfile(path):
        if os.path.lexists(path):
            raise SystemExit('gwt-rawstore: %s is not a regular manifest file' % path)
        if memo is not None:
            memo.pop(path, None)  # a missing file cannot have a live revision
        return {}
    with open(path, encoding='utf-8') as stream:
        revision = _manifest_revision(stream) if memo is not None else None
        previous = memo.get(path) if memo is not None else None
        if revision is not None and previous is not None and previous[0] == revision:
            return previous[1]
        try:
            rows = _parse_manifest(stream)
        except UnicodeDecodeError:
            raise SystemExit('gwt-rawstore: %s is not a UTF-8 manifest' % path) from None
        if revision is not None and revision == _manifest_revision(stream):
            if path not in memo and len(memo) >= 32:
                memo.pop(next(iter(memo)))
            memo[path] = (revision, rows)
        elif memo is not None:
            memo.pop(path, None)
        return rows


def _prevalidate_file_manifests(paths, *, memo=None):
    """Check every local manifest named by these paths before the first storage call."""
    for folder in dict.fromkeys(os.path.dirname(path) or '.' for path in paths):
        read_manifest(folder, memo=memo)


def _validate_upload_names(paths):
    for path in paths:
        if any(mark in os.path.basename(path) for mark in ('\t', '\r', '\n')):
            raise SystemExit('gwt-rawstore: filename %r contains a tab or line break and cannot be stored in rawstore.tsv' % path)


def write_manifest(folder, rows):
    path = os.path.join(folder, MANIFEST)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix='.rawstore-')
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        f.write('\t'.join(COLUMNS) + '\n')
        for rel in sorted(rows):
            sha, size, key = rows[rel]
            f.write('%s\t%d\t%s\t%s\n' % (sha, size, key, rel))
    os.chmod(tmp, 0o644)
    os.replace(tmp, path)


def manifests_under(roots):
    for root in roots:
        for d, dirs, files in os.walk(root):
            if MANIFEST in files or MANIFEST in dirs:
                yield d  # even a non-file entry must reach read_manifest()
            dirs[:] = [x for x in dirs if x not in ('.git', MANIFEST)]


def expand(paths, everything=False):
    """Files named directly, plus binary files (by extension) found under named directories."""
    out = []
    for p in paths:
        if os.path.isdir(p):
            for d, dirs, files in os.walk(p):
                dirs[:] = sorted(x for x in dirs if x != '.git')
                out += [os.path.join(d, f) for f in sorted(files) if everything or is_binary_name(f)]
        elif os.path.isfile(p):
            out.append(p)
        else:
            raise SystemExit('gwt-rawstore: no such file: ' + p)
    return out


# ---------------------------------------------------------------- operations


def transient(e):
    """An upload error worth another try: the network, a busy or failing store (5xx, 429), a body that no longer
    hashes to what was sent (the file changed while it was read), or a store that did not confirm the object."""
    if isinstance(e, S3Error):
        return e.status >= 500 or e.status == 429 or (e.status == 400 and e.code == 'XAmzContentSHA256Mismatch')
    if isinstance(e, (FileNotFoundError, PermissionError, IsADirectoryError)):
        return False
    return isinstance(e, (urllib.error.URLError, http.client.HTTPException, OSError, RuntimeError))


def describe(e):
    """An exception as one line that is never empty: a bare TimeoutError() prints as '', and a store's error body
    may hold line breaks."""
    msg = str(e).replace('\r', '\\r').replace('\n', '\\n')
    return f'{type(e).__name__}: {msg}' if msg else type(e).__name__


def put(store, files, prefix='', remove=False, jobs=4, log=print):
    """Upload files and record them in their folder's manifest. Returns the number of failures. A transient
    error is retried (TRIES attempts per file, the file hashed again each time); a file that still fails is named on
    a FAIL line, and a last line on stderr and stdout counts and names every one of them: a run that stored 3,681 of
    3,682 files exited 1 with no path, and a log of stdout alone showed nothing (30-10-2026)."""
    def attempt(path):
        sha, size = sha256_file(path)
        key = object_key(sha, os.path.basename(path), prefix)
        have = store.head(key)
        if have is None or have[0] != size:
            store.put_file(key, path, sha, size)
            have, uploaded = store.head(key), True
        else:
            uploaded = False
        if have is None or have[0] != size or (have[1] and have[1] != sha):
            raise RuntimeError('upload of %s not confirmed by the store (%r)' % (path, have))
        return path, sha, size, key, uploaded

    def one(path):
        for n in range(TRIES):
            try:
                return attempt(path)
            except Exception as e:
                if n + 1 == TRIES or not transient(e):
                    raise
                log('retry %s after %s' % (path, describe(e)), file=sys.stderr)
                time.sleep(WAIT * 2 ** n)

    _validate_upload_names(files)  # validate put names
    _prevalidate_file_manifests(files)  # validate put before contacting storage
    by_folder, failed = {}, []
    with concurrent.futures.ThreadPoolExecutor(max(1, jobs)) as ex:
        futs = {ex.submit(one, f): f for f in files}
        for fut in concurrent.futures.as_completed(futs):
            try:
                path, sha, size, key, uploaded = fut.result()
            except Exception as e:
                failed.append(futs[fut])
                log('FAIL %s: %s' % (futs[fut], describe(e)), file=sys.stderr)
                continue
            folder = os.path.dirname(path) or '.'
            by_folder.setdefault(folder, []).append((os.path.basename(path), sha, size, key, path))
            log('%s %s %s' % ('put ' if uploaded else 'have', sha[:12], path))
    for folder, items in by_folder.items():
        rows = read_manifest(folder)
        for rel, sha, size, key, _ in items:
            rows[rel] = (sha, size, key)
        write_manifest(folder, rows)
        if remove:
            for *_, path in items:
                os.unlink(path)
    if failed:
        line = 'put: %d of %d file(s) not stored: %s' % (len(failed), len(files), ' '.join(sorted(failed)))
        log(line, file=sys.stderr)
        log(line)
    return len(failed)


def resolve(store, ref, prefix='', *, manifests=None):
    """A path listed in a manifest, or a sha256 (full, or a prefix of 8+ hex) -> (sha, size or None, key, name)."""
    folder, name = os.path.split(ref)
    rows = read_manifest(folder or '.', memo=manifests)
    if name in rows:
        sha, size, key = rows[name]
        return sha, size, key, name
    if re.fullmatch(r'[0-9a-f]{8,64}', ref):
        keys = store.list_keys('%s%s/%s' % (prefix, ref[:2], ref))
        shas = {k[len(prefix):].split('/')[1] for k in keys}
        if len(shas) == 1:
            key = keys[0]
            return key[len(prefix):].split('/')[1], None, key, key.rsplit('/', 1)[1]
        if len(shas) > 1:
            raise SystemExit('gwt-rawstore: %s is ambiguous (%d objects)' % (ref, len(shas)))
    raise SystemExit('gwt-rawstore: %s is not in a manifest or the store' % ref)


def get(store, ref, cache, target=None, prefix='', *, manifests=None):
    sha, size, key, name = resolve(store, ref, prefix, manifests=manifests)
    cached = os.path.join(os.path.expanduser(cache), sha[:2], sha)
    if not (os.path.isfile(cached) and sha256_file(cached)[0] == sha):
        got_sha, got_size = store.get_to(key, cached)
        if got_sha != sha or (size is not None and got_size != size):
            os.unlink(cached)
            raise SystemExit('gwt-rawstore: %s arrived corrupt (sha256 %s, expected %s)' % (key, got_sha, sha))
    if target:
        if os.path.isdir(target):
            target = os.path.join(target, name)
        fd, tmp = tempfile.mkstemp(dir=os.path.dirname(os.path.abspath(target)), prefix='.rawstore-')
        os.close(fd)
        shutil.copyfile(cached, tmp)
        os.replace(tmp, target)
        return target
    return cached


def verify(store, roots, deep=False, log=print):
    bad = total = 0
    checked = [(folder, read_manifest(folder)) for folder in manifests_under(roots)]
    for folder, rows in checked:
        for rel, (sha, _, key) in sorted(rows.items()):
            if sha not in key.split('/'):
                bad += 1
                log('BAD  %s: key %s does not carry the sha256' % (os.path.join(folder, rel), key))
    if bad:
        log('%d invalid local rows; no objects checked' % bad)
        return bad
    for folder, rows in checked:
        for rel, (sha, size, key) in sorted(rows.items()):
            total += 1
            where = os.path.join(folder, rel)
            problem = None
            have = store.head(key)
            if have is None:
                problem = 'missing from the store'
            elif have[0] != size:
                problem = 'size %d in the store, %d in the manifest' % (have[0], size)
            elif have[1] and have[1] != sha:
                problem = 'store metadata says sha256 %s' % have[1]
            elif deep:
                with tempfile.TemporaryDirectory() as t:
                    got, _ = store.get_to(key, os.path.join(t, 'x'))
                if got != sha:
                    problem = 'content hashes to %s' % got
            if problem:
                bad += 1
                log('BAD  %s: %s' % (where, problem))
    log('%d rows checked, %d bad' % (total, bad))
    return bad


def git(*args, cwd=None):
    return subprocess.run(('git',) + args, cwd=cwd, check=True, capture_output=True, text=True).stdout


def ignore_binaries(folder, names):
    """One pattern per binary extension in the folder's .gitignore (`*.jpg` covers every subfolder), not one line
    per file: a folder of thousands of scans got thousands of lines."""
    ig = os.path.join(folder, '.gitignore')
    text = open(ig, encoding='utf-8').read() if os.path.isfile(ig) else ''
    new = sorted({'*' + os.path.splitext(n)[1] for n in names} - set(text.splitlines()))
    if new:
        with open(ig, 'a', encoding='utf-8') as f:
            f.write(('\n' if text and not text.endswith('\n') else '') + '\n'.join(new) + '\n')


def plan(store, files, prefix='', remove=False, evict=False, jobs=4, log=print):
    """migrate --dry-run: what the real run would upload, untrack and delete. It hashes each file and HEADs its key,
    nothing else: no PUT, no manifest or .gitignore written, no git rm or git add, no file deleted. Returns the
    number of files whose HEAD failed, which the real run could not store either."""
    _validate_upload_names(files)  # validate migration plan names
    _prevalidate_file_manifests(files)  # validate the migration plan before HEAD
    def look(path):
        try:
            sha, size = sha256_file(path)
            got = store.head(object_key(sha, os.path.basename(path), prefix))
            if got is not None and got[0] == size and got[1] and got[1] != sha:   # put() would not confirm it
                raise RuntimeError('the store holds %s with sha256 %s' % (path, got[1]))
            return path, sha, size, got, None
        except Exception as e:
            return path, None, None, None, e

    manifests, failed = {}, 0
    up, have, listed, ext = [0, 0], [0, 0], 0, {}
    with concurrent.futures.ThreadPoolExecutor(max(1, jobs)) as ex:
        for path, sha, size, got, err in ex.map(look, files):
            if err is not None:
                failed += 1
                log('FAIL %s: %s' % (path, describe(err)), file=sys.stderr)
                continue
            d, name = os.path.split(path)
            if d not in manifests:
                manifests[d] = read_manifest(d)
            row = manifests[d].get(name)
            in_manifest = row is not None and row[:2] == (sha, size)
            listed += in_manifest
            stored = got is not None and got[0] == size   # put() uploads exactly when this is false
            n = have if stored else up
            n[0] += 1
            n[1] += size
            e = os.path.splitext(name)[1].lower()
            c = ext.setdefault(e, [0, 0])
            c[0] += 1
            c[1] += size
            log('%s %s %s (%s)' % ('have     ' if stored else 'would put', sha[:12], path,
                                   'manifest row' if in_manifest else 'no manifest row'))
    log('dry run: %d files to upload (%d bytes), %d already in the store (%d bytes); %d of %d have a manifest row; '
        'rawstore.tsv would be written in %d folders' % (up[0], up[1], have[0], have[1], listed, len(files),
                                                        len(manifests)))
    if (remove or evict) and ext:
        log('dry run: %s would %s %d files (%d bytes): %s' % (
            '--evict' if evict else '--remove', 'untrack and delete' if evict else 'untrack, keeping on disk,',
            sum(c[0] for c in ext.values()), sum(c[1] for c in ext.values()),
            ', '.join('%s %d (%d bytes)' % (e or '(none)', c[0], c[1]) for e, c in sorted(ext.items()))))
    if failed:
        log('dry run: %d files could not be checked in the store' % failed, file=sys.stderr)
    log('dry run: nothing was uploaded, written, untracked or deleted')
    return failed


def migrate(store, folder, prefix='', remove=False, jobs=4, log=print, evict=False, dry_run=False):
    """Upload the binaries git tracks under folder. --remove untracks them and ignores them; --evict also deletes
    the local copies. put() HEADs every object after its upload, so a file is deleted only once the store holds it
    with its size and sha256; if any upload fails, nothing is untracked or deleted. History stays. dry_run reports
    what would happen (see plan) and writes nothing; it refuses a sparse checkout like the real run."""
    tracked = [p for p in git('ls-files', '-z', '--', '.', cwd=folder).split('\0') if p and is_binary_name(p)]
    files = [os.path.join(folder, p) for p in tracked if os.path.isfile(os.path.join(folder, p))]
    if len(files) != len(tracked):
        raise SystemExit('gwt-rawstore: %d tracked files are not in the working tree (sparse checkout?); '
                         'run migrate on a full clone' % (len(tracked) - len(files)))
    if dry_run:
        return plan(store, files, prefix=prefix, remove=remove, evict=evict, jobs=jobs, log=log)
    failures = put(store, files, prefix=prefix, jobs=jobs, log=log)
    if failures:
        log('%d uploads failed; nothing untracked' % failures, file=sys.stderr)
        return failures
    if not (remove or evict) or not files:
        return 0
    by_folder = {}
    for f in files:
        d, name = os.path.split(f)
        by_folder.setdefault(d, []).append(name)
    for d, names in by_folder.items():
        for i in range(0, len(names), GIT_BATCH):
            git('rm', '--cached', '--quiet', '--', *(':(literal)' + n for n in names[i:i + GIT_BATCH]), cwd=d)
        git('add', '--sparse', '--', MANIFEST, cwd=d)
        if evict:
            for n in names:
                os.unlink(os.path.join(d, n))
    ignore_binaries(folder, [os.path.basename(f) for f in files])
    git('add', '--sparse', '--', '.gitignore', cwd=folder)
    log('%s %d files in %d folders; review with git status, then commit'
        % ('evicted' if evict else 'untracked', len(files), len(by_folder)))
    log('git now ignores new %s files under %s; store them with gwt-fetch --rawstore or gwt-rawstore put --remove %s'
        % (', '.join(sorted({os.path.splitext(f)[1] for f in files})), folder, folder))
    return 0


def check_staged(max_kb, allow, log=print):
    """Pre-commit: refuse staged binaries over max_kb outside the allowed globs. Returns the number refused."""
    out = git('diff', '--cached', '--numstat', '--diff-filter=AM', '-z')
    refused = []
    for entry in out.split('\0'):
        parts = entry.split('\t')
        if len(parts) != 3 or not parts[2]:
            continue
        added, _, path = parts
        if added != '-' and not is_binary_name(path):
            continue
        if any(fnmatch.fnmatch(path, g) for g in allow):
            continue
        size = int(git('cat-file', '-s', ':' + path))
        if size > max_kb * 1024:
            refused.append((path, size))
    for path, size in refused:
        log('gwt-rawstore: %s is a %d KB binary; binaries over %d KB go to the raw store' % (path, size // 1024, max_kb),
            file=sys.stderr)
    if refused:
        log('Run: git restore --staged -- <file> && gwt-rawstore put <file>, then commit the rawstore.tsv beside it.',
            file=sys.stderr)
    return len(refused)


def allow_globs(cfg):
    globs = [g for g in cfg.get('GWT_RAWSTORE_ALLOW', '').split(':') if g]
    try:
        top = git('rev-parse', '--show-toplevel').strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return globs
    path = os.path.join(top, '.rawstore-allow')
    if os.path.isfile(path):
        globs += [l.strip() for l in open(path, encoding='utf-8') if l.strip() and not l.startswith('#')]
    return globs


def main(argv=None, store=None):
    p = argparse.ArgumentParser(prog='gwt-rawstore', description=__doc__.split('\n')[0])
    sub = p.add_subparsers(dest='cmd', required=True)
    g = sub.add_parser('put', help='upload files and record them in rawstore.tsv')
    g.add_argument('paths', nargs='+')
    g.add_argument('--remove', action='store_true', help='delete each local file once the store confirms it')
    g.add_argument('--all', action='store_true', help='in directories, take every file, not only binary extensions')
    g.add_argument('-j', '--jobs', type=int, default=4)
    g = sub.add_parser('get', help='fetch by manifest path or sha256 and verify')
    g.add_argument('refs', nargs='+')
    g.add_argument('-o', '--output', help='copy here (a directory when several refs are given)')
    g = sub.add_parser('verify', help='check every manifest row against the store')
    g.add_argument('roots', nargs='*', default=['.'])
    g.add_argument('--deep', action='store_true', help='download and hash every object too')
    g = sub.add_parser('migrate', help='move committed binaries under a folder to the store')
    g.add_argument('folder')
    m = g.add_mutually_exclusive_group()
    m.add_argument('--remove', action='store_true', help='git rm --cached them and ignore them; they stay on disk')
    m.add_argument('--evict', action='store_true', help='as --remove, then delete the local copies')
    g.add_argument('--dry-run', action='store_true',
                   help='report what would be uploaded, untracked and deleted; HEAD requests only, writes nothing')
    g.add_argument('-j', '--jobs', type=int, default=4)
    g = sub.add_parser('check-staged', help='pre-commit hook: refuse big staged binaries')
    g.add_argument('--max-kb', type=int, default=None)
    g = sub.add_parser('doctor', help='read-only check of a repo\'s disk health; never fetches')
    g.add_argument('--repo', default='.', help='a path inside the work tree (default: here)')
    g.add_argument('--json', action='store_true', help='print the report as JSON')
    g.add_argument('--max-packs', type=int, default=gwt_rawstore_doctor.PACKS)
    g.add_argument('--max-tmp-gb', type=float, default=gwt_rawstore_doctor.TMP_GB,
                   help='a scratch or cache folder, or .git for Time Machine, bigger than this is reported')
    g.add_argument('--max-binary-gb', type=float, default=gwt_rawstore_doctor.BINARY_GB)
    a = p.parse_args(argv)
    if a.cmd == 'doctor':
        return gwt_rawstore_doctor.main(a)

    return _dispatch(a, store)


def _dispatch(a, store):
    cfg = load_config()
    if a.cmd == 'check-staged':
        max_kb = a.max_kb if a.max_kb is not None else int(cfg.get('GWT_RAWSTORE_MAX_KB', '256'))
        return 1 if check_staged(max_kb, allow_globs(cfg)) else 0
    store = store or store_from_config(cfg)
    prefix, cache = cfg.get('GWT_RAWSTORE_PREFIX', ''), cfg.get('GWT_RAWSTORE_CACHE', '~/.cache/gwt-rawstore')
    if a.cmd == 'put':
        return 1 if put(store, expand(a.paths, a.all), prefix, a.remove, a.jobs) else 0
    if a.cmd == 'get':
        return _get_refs(a, store, cache, prefix)
    if a.cmd == 'verify':
        return 1 if verify(store, a.roots, a.deep) else 0
    if a.cmd == 'migrate':
        return 1 if migrate(store, a.folder, prefix, a.remove, a.jobs, evict=a.evict, dry_run=a.dry_run) else 0


def _get_refs(a, store, cache, prefix):
    if len(a.refs) > 1 and a.output and not os.path.isdir(a.output):
        raise SystemExit('gwt-rawstore: -o must be an existing directory when several refs are given')
    manifests = {} if len(a.refs) > 1 else None
    if manifests is not None:
        _prevalidate_file_manifests(a.refs, memo=manifests)
    for ref in a.refs:
        print(get(store, ref, cache, a.output, prefix, manifests=manifests))
    return 0


if __name__ == '__main__':
    sys.exit(main())
