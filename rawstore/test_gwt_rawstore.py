import datetime, hashlib, io, os, subprocess, sys, tempfile, threading, unittest, urllib.parse
from contextlib import redirect_stderr, redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock
from xml.sax.saxutils import escape

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwt_rawstore as R

BUCKET = 'raw-test'


class FakeS3(BaseHTTPRequestHandler):
    """Path-style S3 stub: PUT/GET/HEAD/ListObjectsV2. Like Garage, it rejects a PUT whose body does not
    hash to x-amz-content-sha256, and it records every request."""
    objects, calls, fail = {}, [], {}   # fail: key -> how many PUTs of it answer 503 first

    def log_message(self, *a):
        pass

    def _split(self):
        u = urllib.parse.urlsplit(self.path)
        parts = u.path.split('/', 2)
        return parts[1], urllib.parse.unquote(parts[2]) if len(parts) > 2 else '', urllib.parse.parse_qs(u.query)

    def _reply(self, status, body=b'', headers=None):
        self.send_response(status)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header('Content-Length', str(len(body)) if self.command != 'HEAD' else headers.get('X-Len', '0'))
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def _auth_ok(self, bucket):
        self.calls.append((self.command, self.path))
        if bucket != BUCKET or not self.headers.get('Authorization', '').startswith('AWS4-HMAC-SHA256 Credential=AK/'):
            self._reply(403, b'<Error>AccessDenied</Error>', {})
            return False
        return True

    def do_PUT(self):
        bucket, key, _ = self._split()
        if not self._auth_ok(bucket):
            return
        body = self.rfile.read(int(self.headers['Content-Length']))
        if self.fail.get(key):
            self.fail[key] -= 1
            return self._reply(503, b'<Error>SlowDown</Error>', {})
        if hashlib.sha256(body).hexdigest() != self.headers['x-amz-content-sha256']:
            return self._reply(400, b'<Error><Code>XAmzContentSHA256Mismatch</Code></Error>', {})
        self.objects[key] = (body, self.headers.get('x-amz-meta-sha256'))
        self._reply(200, b'', {})

    def do_HEAD(self):
        bucket, key, _ = self._split()
        if not self._auth_ok(bucket):
            return
        if key not in self.objects:
            return self._reply(404, b'', {})
        body, meta = self.objects[key]
        self._reply(200, b'', {'X-Len': str(len(body)), **({'x-amz-meta-sha256': meta} if meta else {})})

    def do_GET(self):
        bucket, key, q = self._split()
        if not self._auth_ok(bucket):
            return
        if not key:
            prefix = q.get('prefix', [''])[0]
            keys = sorted(k for k in self.objects if k.startswith(prefix))
            xml = ('<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/"><IsTruncated>false</IsTruncated>'
                   + ''.join('<Contents><Key>%s</Key></Contents>' % escape(k) for k in keys) + '</ListBucketResult>')
            return self._reply(200, xml.encode(), {})
        if key not in self.objects:
            return self._reply(404, b'<Error>NoSuchKey</Error>', {})
        self._reply(200, self.objects[key][0], {})


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), FakeS3)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.endpoint = 'http://127.0.0.1:%d' % cls.server.server_port

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def setUp(self):
        FakeS3.objects.clear()
        FakeS3.calls.clear()
        FakeS3.fail.clear()
        self.wait, R.WAIT = getattr(R, 'WAIT', None), 0
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name
        self.store = R.S3(self.endpoint, BUCKET, 'AK', 'SK')
        self.out, self.stdout, self.stderr = [], [], []

    def tearDown(self):
        R.WAIT = self.wait
        self.tmp.cleanup()

    def log(self, *a, **k):
        line = ' '.join(map(str, a))
        self.out.append(line)
        (self.stderr if k.get('file') is sys.stderr else self.stdout).append(line)

    def write(self, rel, data):
        p = os.path.join(self.dir, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, 'wb') as f:
            f.write(data)
        return p


class SigV4Test(unittest.TestCase):
    def test_matches_the_aws_documented_example(self):
        # "GET Object" example from the AWS SigV4 for S3 documentation.
        s = R.S3('https://examplebucket.s3.amazonaws.com', 'x', 'AKIAIOSFODNN7EXAMPLE',
                 'wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY',
                 clock=lambda: datetime.datetime(2013, 5, 24, tzinfo=datetime.timezone.utc))
        h = s._sign('GET', '/test.txt', {}, {'Range': 'bytes=0-9'}, R.EMPTY_SHA)
        self.assertTrue(h['Authorization'].endswith(
            'Signature=f0e8bdb87c964420e857bd35b5d6ed310bd44f0170aba48dd91039c6036bdb41'), h['Authorization'])


class PutGetTest(Base):
    def test_put_writes_manifest_and_content_addressed_key(self):
        img = self.write('r1/scan one.jpg', b'JPEGDATA')
        self.write('r1/notes.txt', b'text stays in git')
        self.assertEqual(R.put(self.store, R.expand([os.path.join(self.dir, 'r1')]), log=self.log), 0)
        sha = hashlib.sha256(b'JPEGDATA').hexdigest()
        key = '%s/%s/scan one.jpg' % (sha[:2], sha)
        self.assertEqual(FakeS3.objects[key], (b'JPEGDATA', sha))
        self.assertEqual(R.read_manifest(os.path.join(self.dir, 'r1')), {'scan one.jpg': (sha, 8, key)})
        self.assertTrue(os.path.exists(img))
        self.assertEqual(len(FakeS3.objects), 1)  # the .txt was not picked up from the directory

    def test_second_put_skips_upload_and_remove_deletes_local(self):
        img = self.write('r1/a.png', b'PNG')
        R.put(self.store, [img], log=self.log)
        puts = [c for c in FakeS3.calls if c[0] == 'PUT']
        R.put(self.store, [img], remove=True, log=self.log)
        self.assertEqual(puts, [c for c in FakeS3.calls if c[0] == 'PUT'])
        self.assertFalse(os.path.exists(img))
        self.assertIn('a.png', R.read_manifest(os.path.join(self.dir, 'r1')))

    def test_put_extends_existing_manifest(self):
        a, b = self.write('r1/a.png', b'A'), self.write('r1/b.png', b'B')
        R.put(self.store, [a], log=self.log)
        R.put(self.store, [b], log=self.log)
        self.assertEqual(set(R.read_manifest(os.path.join(self.dir, 'r1'))), {'a.png', 'b.png'})

    def test_failed_upload_is_not_recorded_or_removed(self):
        img = self.write('r1/a.png', b'A')
        bad = R.S3(self.endpoint, 'other-bucket', 'AK', 'SK')
        with redirect_stderr(io.StringIO()):
            self.assertEqual(R.put(bad, [img], remove=True, log=self.log), 1)
        self.assertTrue(os.path.exists(img))
        self.assertFalse(os.path.exists(os.path.join(self.dir, 'r1', R.MANIFEST)))

    def test_transient_failure_is_retried(self):
        img = self.write('r1/a.png', b'A')
        sha = hashlib.sha256(b'A').hexdigest()
        FakeS3.fail['%s/%s/a.png' % (sha[:2], sha)] = 2
        err = io.StringIO()
        with redirect_stderr(err):
            self.assertEqual(R.put(self.store, [img], log=self.log), 0)
        self.assertEqual(len([c for c in FakeS3.calls if c[0] == 'PUT']), 3)
        self.assertIn('a.png', R.read_manifest(os.path.join(self.dir, 'r1')))
        # a store that keeps failing: the file is named, and so is every failed file on the last line
        FakeS3.fail['%s/%s/a.png' % (sha[:2], sha)] = 9
        FakeS3.objects.clear()
        with redirect_stderr(io.StringIO()):
            self.assertEqual(R.put(self.store, [img], log=self.log), 1)
        self.assertTrue(any(l.startswith('FAIL ' + img + ': S3Error') for l in self.stderr), self.stderr)
        # the summary goes to both streams: a log kept from stdout alone still names the file
        self.assertEqual(self.stderr[-1], 'put: 1 of 1 file(s) not stored: ' + img)
        self.assertEqual(self.stdout[-1], 'put: 1 of 1 file(s) not stored: ' + img)

    def test_checksum_mismatch_is_transient_past_the_message_cut(self):
        # the code sits after the 300 bytes the message keeps
        body = b'<?xml version="1.0"?><Error>' + b' ' * 400 + b'<Code>XAmzContentSHA256Mismatch</Code></Error>'
        self.assertTrue(R.transient(R.S3Error(400, body)))
        self.assertFalse(R.transient(R.S3Error(400, b'<Error><Code>InvalidArgument</Code></Error>')))

    def test_description_stays_on_one_line(self):
        self.assertEqual(R.describe(R.S3Error(500, b'<Error>\r\n<Code>X</Code>\n</Error>')),
                         'S3Error: S3 answered 500: <Error>\\r\\n<Code>X</Code>\\n</Error>')
        self.assertEqual(R.describe(TimeoutError()), 'TimeoutError')

    def test_failure_names_the_file_even_with_an_empty_error(self):
        a, b = self.write('r1/a.png', b'A'), self.write('r1/b.png', b'B')

        class Mute(R.S3):
            def head(self, key):
                raise TimeoutError()   # str() is '': the old FAIL line said nothing
        with redirect_stderr(io.StringIO()):
            self.assertEqual(R.put(Mute(self.endpoint, BUCKET, 'AK', 'SK'), [a, b], log=self.log), 2)
        self.assertIn('FAIL %s: TimeoutError' % a, self.out)
        self.assertEqual(self.out[-1], 'put: 2 of 2 file(s) not stored: %s %s' % (a, b))
        # a permanent error (403) is not retried
        FakeS3.calls.clear()
        with redirect_stderr(io.StringIO()):
            self.assertEqual(R.put(R.S3(self.endpoint, 'other-bucket', 'AK', 'SK'), [a], log=self.log), 1)
        self.assertEqual(len(FakeS3.calls), 1)

    def test_get_by_path_and_by_sha_verifies(self):
        img = self.write('r1/a.tif', b'TIFF' * 1000)
        R.put(self.store, [img], remove=True, log=self.log)
        cache = os.path.join(self.dir, 'cache')
        got = R.get(self.store, img, cache)
        self.assertEqual(open(got, 'rb').read(), b'TIFF' * 1000)
        sha = hashlib.sha256(b'TIFF' * 1000).hexdigest()
        target = os.path.join(self.dir, 'back.tif')
        self.assertEqual(R.get(self.store, sha[:10], cache, target), target)
        self.assertEqual(open(target, 'rb').read(), b'TIFF' * 1000)

    def test_get_refuses_corrupt_object(self):
        img = self.write('r1/a.jpg', b'GOOD')
        R.put(self.store, [img], log=self.log)
        key = next(iter(FakeS3.objects))
        FakeS3.objects[key] = (b'EVIL', None)
        with self.assertRaises(SystemExit) as e:
            R.get(self.store, img, os.path.join(self.dir, 'cache'))
        self.assertIn('corrupt', str(e.exception))


class VerifyTest(Base):
    def test_verify_reports_missing_and_wrong_size(self):
        a, b, c = (self.write('r1/%s.jpg' % n, n.encode() * 3) for n in 'abc')
        R.put(self.store, [a, b, c], log=self.log)
        self.assertEqual(R.verify(self.store, [self.dir], deep=True, log=self.log), 0)
        keys = sorted(FakeS3.objects)
        del FakeS3.objects[keys[0]]
        FakeS3.objects[keys[1]] = (b'x', None)
        self.assertEqual(R.verify(self.store, [self.dir], log=self.log), 2)
        self.assertIn('missing from the store', '\n'.join(self.out))

    def test_deep_verify_catches_same_size_corruption(self):
        a = self.write('r1/a.jpg', b'AAAA')
        R.put(self.store, [a], log=self.log)
        key = next(iter(FakeS3.objects))
        FakeS3.objects[key] = (b'BBBB', None)
        self.assertEqual(R.verify(self.store, [self.dir], log=self.log), 0)
        self.assertEqual(R.verify(self.store, [self.dir], deep=True, log=self.log), 1)


class GitTest(Base):
    def setUp(self):
        super().setUp()
        self.git('init', '-q')
        self.git('config', 'user.email', 't@example.org')
        self.git('config', 'user.name', 't')
        self.git('config', 'commit.gpgsign', 'false')
        self.git('config', 'core.hooksPath', '/dev/null')

    def git(self, *a):
        return subprocess.run(('git',) + a, cwd=self.dir, check=True, capture_output=True, text=True).stdout

    def test_migrate_remove_untracks_ignores_and_keeps_history(self):
        self.write('raw/r1/a.jpg', b'A' * 10)
        self.write('raw/r1/sub/b.pdf', b'B' * 10)
        self.write('raw/r1/notes.md', b'# notes')
        self.git('add', '.')
        self.git('commit', '-qm', 'raw')
        self.assertEqual(R.migrate(self.store, os.path.join(self.dir, 'raw/r1'), remove=True, log=self.log), 0)
        self.assertEqual(len(FakeS3.objects), 2)
        status = self.git('status', '--porcelain')
        self.assertIn('D  raw/r1/a.jpg', status)
        self.assertIn('A  raw/r1/rawstore.tsv', status)
        self.assertIn('A  raw/r1/.gitignore', status)
        self.assertNotIn('??', status)  # the files stay on disk, ignored
        # one pattern per extension in the migrated folder, not one line per file in every subfolder
        self.assertEqual(open(os.path.join(self.dir, 'raw/r1/.gitignore')).read(), '*.jpg\n*.pdf\n')
        self.assertFalse(os.path.exists(os.path.join(self.dir, 'raw/r1/sub/.gitignore')))
        self.assertTrue(os.path.exists(os.path.join(self.dir, 'raw/r1/a.jpg')))
        self.git('commit', '-qm', 'migrate')
        self.assertEqual(self.git('show', 'HEAD~1:raw/r1/a.jpg'), 'A' * 10)
        self.assertEqual(R.verify(self.store, [os.path.join(self.dir, 'raw')], log=self.log), 0)

    def commit_scans(self, n=3):
        for i in range(n):
            self.write('raw/r1/%04d.jpg' % i, b'scan %d' % i)
        self.write('raw/r1/notes.md', b'# notes')
        self.git('add', '.')
        self.git('commit', '-qm', 'raw')
        return os.path.join(self.dir, 'raw/r1')

    def test_migrate_evict_deletes_confirmed_copies_and_keeps_history(self):
        folder = self.commit_scans()
        self.assertEqual(R.migrate(self.store, folder, evict=True, log=self.log), 0)
        self.assertEqual(sorted(os.listdir(folder)), ['.gitignore', 'notes.md', 'rawstore.tsv'])
        status = self.git('status', '--porcelain')
        self.assertIn('D  raw/r1/0000.jpg', status)
        self.assertNotIn('??', status)
        self.assertEqual(open(os.path.join(folder, '.gitignore')).read(), '*.jpg\n')  # one line for 3 files
        # git no longer shows a new scan saved there, so the run says how to store one
        self.assertTrue(any('gwt-rawstore put --remove' in l for l in self.stdout), self.stdout)
        self.git('commit', '-qm', 'evict')
        self.assertEqual(self.git('show', 'HEAD~1:raw/r1/0001.jpg'), 'scan 1')
        self.assertEqual(R.verify(self.store, [folder], deep=True, log=self.log), 0)
        self.assertTrue(R.get(self.store, os.path.join(folder, '0002.jpg'), os.path.join(self.dir, 'cache')))

    def test_migrate_untracks_names_git_would_read_as_patterns(self):
        # ':' starts a pathspec magic and '[1]' is a glob; each name must reach git rm as itself
        for n in (':0001.jpg', 'p [1].jpg', 'p 1.jpg'):
            self.write('raw/r1/' + n, n.encode())
        self.git('add', '.')
        self.git('commit', '-qm', 'raw')
        self.assertEqual(R.migrate(self.store, os.path.join(self.dir, 'raw/r1'), evict=True, log=self.log), 0)
        self.assertEqual(self.git('ls-files', 'raw/r1'), 'raw/r1/.gitignore\nraw/r1/rawstore.tsv\n')

    def test_migrate_untracks_in_batches(self):
        folder = self.commit_scans(5)
        calls = []
        real = R.git

        def spy(*a, **kw):
            calls.append(a)
            return real(*a, **kw)
        with mock.patch.object(R, 'GIT_BATCH', 2), mock.patch.object(R, 'git', spy):
            self.assertEqual(R.migrate(self.store, folder, evict=True, log=self.log), 0)
        self.assertEqual([len(a) - 4 for a in calls if a[:2] == ('rm', '--cached')], [2, 2, 1])
        self.assertEqual(self.git('ls-files', 'raw/r1'), 'raw/r1/.gitignore\nraw/r1/notes.md\nraw/r1/rawstore.tsv\n')

    def test_migrate_evict_heads_each_file_only_inside_put(self):
        folder = self.commit_scans()
        self.assertEqual(R.migrate(self.store, folder, evict=True, log=self.log), 0)
        # put already HEADs each object before and after the upload; a second check would cost a request per file
        self.assertEqual(sum(1 for c in FakeS3.calls if c[0] == 'HEAD'), 2 * 3)

    def test_migrate_evict_deletes_and_untracks_nothing_when_an_upload_fails(self):
        folder = self.commit_scans()
        FakeS3.fail[R.object_key(R.sha256_file(os.path.join(folder, '0001.jpg'))[0], '0001.jpg')] = 99
        with redirect_stderr(io.StringIO()):
            self.assertEqual(R.migrate(self.store, folder, evict=True, log=self.log), 1)
        self.assertTrue(all(os.path.exists(os.path.join(folder, '%04d.jpg' % i)) for i in range(3)))
        self.assertNotIn('D  ', self.git('status', '--porcelain'))
        self.assertFalse(os.path.exists(os.path.join(folder, '.gitignore')))

    def test_ignore_patterns_start_on_their_own_line(self):
        self.write('raw/.gitignore', b'.DS_Store')   # no newline at the end
        R.ignore_binaries(os.path.join(self.dir, 'raw'), ['a.jpg', 'b.pdf'])
        self.assertEqual(open(os.path.join(self.dir, 'raw/.gitignore')).read(), '.DS_Store\n*.jpg\n*.pdf\n')
        R.ignore_binaries(os.path.join(self.dir, 'raw'), ['c.jpg'])   # a second migrate adds no duplicate
        self.assertEqual(open(os.path.join(self.dir, 'raw/.gitignore')).read(), '.DS_Store\n*.jpg\n*.pdf\n')

    def cli(self, *argv):
        env = {k: v for k, v in os.environ.items() if not k.startswith('GWT_RAWSTORE_')}
        env['GWT_RAWSTORE_CONFIG'] = os.path.join(self.dir, 'no-config')
        with mock.patch.dict(os.environ, env, clear=True), redirect_stdout(io.StringIO()):
            return R.main(list(argv), store=self.store)

    def test_migrate_cli_takes_evict_and_remove(self):
        folder = self.commit_scans()
        self.assertEqual(self.cli('migrate', folder, '--evict'), 0)
        self.assertEqual(sorted(os.listdir(folder)), ['.gitignore', 'notes.md', 'rawstore.tsv'])
        self.assertIn('D  raw/r1/0000.jpg', self.git('status', '--porcelain'))
        self.write('raw/r2/a.jpg', b'A')
        self.git('add', '.')
        self.git('commit', '-qm', 'r2')
        self.assertEqual(self.cli('migrate', os.path.join(self.dir, 'raw/r2'), '--remove'), 0)
        self.assertTrue(os.path.exists(os.path.join(self.dir, 'raw/r2/a.jpg')))
        self.assertIn('D  raw/r2/a.jpg', self.git('status', '--porcelain'))
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            self.cli('migrate', folder, '--remove', '--evict')

    def test_migrate_without_remove_touches_no_index(self):
        self.write('r1/a.jpg', b'A')
        self.git('add', '.')
        self.git('commit', '-qm', 'raw')
        R.migrate(self.store, os.path.join(self.dir, 'r1'), log=self.log)
        self.assertEqual(self.git('status', '--porcelain'), '?? r1/rawstore.tsv\n')

    def dry_run_repo(self):
        """Three committed binaries; only the first has a manifest row, and only its object is in the store."""
        first = self.write('raw/a/scan-0001.jpg', b'first scan')
        self.write('raw/a/scan-0002.jpg', b'second scan')
        self.write('raw/b/index.json.gz', b'\x1f\x8b compressed index')
        self.write('raw/a/notes.md', b'# notes')
        self.assertEqual(R.put(self.store, [first], log=self.log), 0)   # writes raw/a/rawstore.tsv
        self.git('add', '.')
        self.git('commit', '-qm', 'raw')
        FakeS3.calls.clear()
        self.stdout.clear()
        return os.path.join(self.dir, 'raw')

    def tree_state(self):
        files = {}
        for d, dirs, names in os.walk(self.dir):
            dirs[:] = [x for x in dirs if x != '.git']
            for n in names:
                with open(os.path.join(d, n), 'rb') as f:
                    files[os.path.relpath(os.path.join(d, n), self.dir)] = f.read()
        return files, self.git('ls-files', '-s'), self.git('status', '--porcelain'), dict(FakeS3.objects)

    def test_migrate_dry_run_writes_nothing(self):
        for flags in ({}, {'remove': True}, {'evict': True}):
            with self.subTest(**flags):
                self.tearDown()
                self.setUp()
                folder = self.dry_run_repo()
                before = self.tree_state()
                real_git, git_calls, writes = R.git, [], []

                def spy_git(*a, **kw):
                    git_calls.append(a)
                    return real_git(*a, **kw)
                with mock.patch.object(R, 'git', spy_git), \
                        mock.patch.object(R.S3, 'put_file', lambda *a, **k: writes.append(('put_file', a))), \
                        mock.patch.object(R, 'write_manifest', lambda *a, **k: writes.append(('manifest', a))), \
                        mock.patch.object(R, 'ignore_binaries', lambda *a, **k: writes.append(('ignore', a))):
                    self.assertEqual(R.migrate(self.store, folder, log=self.log, dry_run=True, **flags), 0)
                self.assertEqual(writes, [])
                self.assertEqual([a[0] for a in git_calls], ['ls-files'])
                self.assertEqual({c[0] for c in FakeS3.calls}, {'HEAD'})   # HEAD only, never a PUT
                self.assertEqual(len(FakeS3.calls), 3)
                self.assertEqual(self.tree_state(), before)   # no file written, deleted or staged
                out = '\n'.join(self.stdout)
                self.assertRegex(out, r'have +\w{12} .*scan-0001\.jpg \(manifest row\)')
                self.assertRegex(out, r'would put \w{12} .*scan-0002\.jpg \(no manifest row\)')
                self.assertRegex(out, r'would put \w{12} .*index\.json\.gz \(no manifest row\)')
                self.assertIn('dry run: 2 files to upload (%d bytes), 1 already in the store (10 bytes); '
                              '1 of 3 have a manifest row; rawstore.tsv would be written in 2 folders'
                              % (len(b'second scan') + len(b'\x1f\x8b compressed index')), out)
                if flags:
                    self.assertIn('%s would %s 3 files (40 bytes): .gz 1 (19 bytes), .jpg 2 (21 bytes)'
                                  % (('--evict', 'untrack and delete') if 'evict' in flags
                                     else ('--remove', 'untrack, keeping on disk,')), out)
                else:
                    self.assertNotIn('would untrack', out)
                self.assertIn('dry run: nothing was uploaded, written, untracked or deleted', out)

    def test_migrate_dry_run_reports_what_the_real_run_then_does(self):
        folder = self.dry_run_repo()
        self.assertEqual(R.migrate(self.store, folder, log=self.log, dry_run=True), 0)
        planned = sorted(l.split()[3] for l in self.stdout if l.startswith('would put'))
        self.stdout.clear()
        self.assertEqual(R.migrate(self.store, folder, log=self.log), 0)
        self.assertEqual(sorted(l.split()[-1] for l in self.stdout if l.startswith('put ')), planned)

    def test_migrate_dry_run_counts_a_stale_manifest_row_as_missing(self):
        folder = self.dry_run_repo()
        self.write('raw/a/scan-0001.jpg', b'first scan, rescanned')   # same name, new bytes: the row is stale
        self.assertEqual(R.migrate(self.store, folder, log=self.log, dry_run=True), 0)
        self.assertRegex('\n'.join(self.stdout), r'would put \w{12} .*scan-0001\.jpg \(no manifest row\)')

    def test_migrate_dry_run_counts_an_object_of_the_wrong_size_as_missing(self):
        folder = self.dry_run_repo()
        path = os.path.join(folder, 'a', 'scan-0001.jpg')
        FakeS3.objects[R.object_key(R.sha256_file(path)[0], 'scan-0001.jpg')] = (b'cut', None)   # put() uploads again
        self.assertEqual(R.migrate(self.store, folder, log=self.log, dry_run=True), 0)
        self.assertRegex('\n'.join(self.stdout), r'would put \w{12} .*scan-0001\.jpg \(manifest row\)')

    def test_migrate_dry_run_heads_the_keys_under_the_prefix(self):
        folder = self.dry_run_repo()
        self.assertEqual(R.put(self.store, [os.path.join(folder, 'b', 'index.json.gz')], prefix='p/', log=self.log), 0)
        self.stdout.clear()
        self.assertEqual(R.migrate(self.store, folder, prefix='p/', log=self.log, dry_run=True), 0)
        self.assertRegex('\n'.join(self.stdout), r'have +\w{12} .*index\.json\.gz')

    def test_migrate_dry_run_fails_on_a_store_it_cannot_read(self):
        folder = self.dry_run_repo()
        store = R.S3(self.endpoint, BUCKET, 'WRONG', 'SK')   # the stub answers 403
        with redirect_stderr(io.StringIO()):
            self.assertEqual(R.migrate(store, folder, log=self.log, dry_run=True), 3)
        self.assertEqual(sum(1 for l in self.stderr if l.startswith('FAIL ')), 3)

    def test_migrate_dry_run_fails_where_the_real_run_cannot_confirm_the_object(self):
        folder = self.dry_run_repo()
        path = os.path.join(folder, 'a', 'scan-0001.jpg')
        key = R.object_key(R.sha256_file(path)[0], 'scan-0001.jpg')
        FakeS3.objects[key] = (FakeS3.objects[key][0], '0' * 64)   # right size, another sha256: put() refuses it
        self.assertEqual(R.migrate(self.store, folder, log=self.log, dry_run=True), 1)
        self.assertTrue(any(l.startswith('FAIL ' + path + ': ') for l in self.stderr), self.stderr)
        with mock.patch.object(R, 'WAIT', 0):
            self.assertEqual(R.migrate(self.store, folder, log=self.log), 1)   # the real run fails on it too

    def test_migrate_dry_run_names_a_file_it_cannot_read(self):
        folder = self.dry_run_repo()
        path = os.path.join(folder, 'a', 'scan-0002.jpg')
        real = R.sha256_file

        def unreadable(p):
            if p == path:
                raise PermissionError(13, 'Permission denied', p)
            return real(p)
        with mock.patch.object(R, 'sha256_file', unreadable):
            self.assertEqual(R.migrate(self.store, folder, log=self.log, dry_run=True), 1)
        self.assertTrue(any(l.startswith('FAIL ' + path + ': PermissionError') for l in self.stderr), self.stderr)

    def test_migrate_dry_run_refuses_a_sparse_checkout_like_the_real_run(self):
        folder = self.dry_run_repo()
        os.unlink(os.path.join(folder, 'b', 'index.json.gz'))
        for dry in (True, False):
            with self.assertRaisesRegex(SystemExit, '1 tracked files are not in the working tree'):
                R.migrate(self.store, folder, log=self.log, dry_run=dry)
        self.assertEqual(FakeS3.calls, [])

    def test_migrate_cli_takes_dry_run_with_remove_and_evict(self):
        folder = self.dry_run_repo()
        for flags in ((), ('--remove',), ('--evict',)):
            self.assertEqual(self.cli('migrate', folder, '--dry-run', *flags), 0)
        self.assertEqual({c[0] for c in FakeS3.calls}, {'HEAD'})
        self.assertEqual(self.git('status', '--porcelain'), '')
        self.assertTrue(os.path.exists(os.path.join(folder, 'b', 'index.json.gz')))

    def test_check_staged_refuses_big_binary_outside_allowed(self):
        self.write('raw/big.jpg', b'\xff\xd8' + os.urandom(300 * 1024))
        self.write('assets/logo.png', b'\x89PNG' + os.urandom(300 * 1024))
        self.write('raw/small.jpg', b'\xff\xd8' + os.urandom(10))
        self.write('raw/long.md', b'text\n' * 100000)
        self.git('add', '.')
        cwd = os.getcwd()
        os.chdir(self.dir)
        try:
            with redirect_stderr(io.StringIO()):
                refused = R.check_staged(256, ['assets/*'], log=self.log)
        finally:
            os.chdir(cwd)
        self.assertEqual(refused, 1)
        self.assertIn('raw/big.jpg', self.out[0])
        self.assertIn('gwt-rawstore put', self.out[-1])

    def test_check_staged_passes_clean_index(self):
        self.write('a.md', b'hi')
        self.git('add', '.')
        cwd = os.getcwd()
        os.chdir(self.dir)
        try:
            self.assertEqual(R.check_staged(256, [], log=self.log), 0)
        finally:
            os.chdir(cwd)


class ManifestCheckTest(unittest.TestCase):
    """A bad local manifest stops get() before the store, the cache, the target or the memo are touched."""

    A = ('a' * 64, '4', 'zorvalo/key-a', 'leaf.jpg')
    B = ('b' * 64, '4', 'quirell/key-b', 'leaf.jpg')

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = self.tmp.name
        self.store = mock.Mock(spec=['head', 'put_file', 'get_to', 'list_keys'])

    def manifest(self, *rows):
        with open(os.path.join(self.dir, R.MANIFEST), 'w') as f:
            f.write(''.join('\t'.join(r) + '\n' for r in (R.COLUMNS,) + rows))

    def assert_blocked(self, ref, *rows):
        self.manifest(*rows)
        target, cache, memo = os.path.join(self.dir, 'out.jpg'), os.path.join(self.dir, 'cache'), {}
        with self.assertRaisesRegex(SystemExit, 'rawstore.tsv line'):
            R.get(self.store, ref, cache, target, manifests=memo)
        self.assertEqual(self.store.mock_calls, [])
        self.assertEqual((os.path.exists(target), os.path.exists(cache), memo), (False, False, {}))

    def test_conflicting_duplicate_path_is_refused_in_either_order(self):
        for rows in ((self.A, self.B), (self.B, self.A)):
            self.assert_blocked(os.path.join(self.dir, 'leaf.jpg'), *rows)

    def test_duplicate_path_differing_only_in_size_or_key_is_refused(self):
        sha, size, key, path = self.A
        for other in ((sha, '5', key, path), (sha, size, 'brineda/key', path)):
            self.assert_blocked(os.path.join(self.dir, path), self.A, other)

    def test_malformed_row_is_refused(self):
        sha, size, key, path = self.A
        for bad in ((sha, size, key), self.A + ('x',), ('a' * 63, size, key, path), (sha, '-4', key, path),
                    (sha, 'four', key, path), (sha, size, '', path), (sha, size, key, '')):
            with self.subTest(bad=bad):
                self.assert_blocked(os.path.join(self.dir, path), bad)

    def test_bad_manifest_blocks_a_sha_prefix_lookup(self):
        with mock.patch('os.path.split', return_value=(self.dir, 'c' * 8)):
            self.assert_blocked('c' * 8, self.A, self.B)

    def test_unique_paths_exact_duplicates_and_sha_prefix_still_resolve(self):
        other = ('b' * 64, '7', 'quirell/key-b', 'other.jpg')
        self.manifest(self.A, other, self.A, ('',))
        for memo in (None, {}):
            for sha, size, key, path in (self.A, other):
                self.assertEqual(R.resolve(self.store, os.path.join(self.dir, path), manifests=memo),
                                 (sha, int(size), key, path))
        self.assertEqual(self.store.mock_calls, [])
        sha = 'c' * 64
        self.store.list_keys.return_value = ['%s/%s/brineda.jpg' % (sha[:2], sha)]
        self.assertEqual(R.resolve(self.store, sha[:8])[0], sha)


    def test_writer_and_dry_run_stop_before_any_storage_call_for_a_bad_second_folder(self):
        good = os.path.join(self.dir, 'good')
        bad = os.path.join(self.dir, 'bad')
        os.mkdir(good)
        os.mkdir(bad)
        paths = [os.path.join(dirname, 'scan.jpg') for dirname in (good, bad)]
        for path in paths:
            with open(path, 'wb') as f:
                f.write(b'fictional')
        with open(os.path.join(bad, R.MANIFEST), 'w') as f:
            f.write('malformed local manifest\n')
        for action in (R.put, R.plan):
            with self.subTest(action=action):
                with self.assertRaisesRegex(SystemExit, 'rawstore.tsv line'):
                    action(self.store, paths, remove=True)
                self.assertEqual(self.store.mock_calls, [])
                self.assertTrue(all(os.path.isfile(path) for path in paths))
                self.assertFalse(os.path.exists(os.path.join(good, R.MANIFEST)))

    def test_verify_preflights_all_manifests_even_when_the_first_rows_are_valid(self):
        good = os.path.join(self.dir, 'good')
        bad = os.path.join(self.dir, 'bad')
        os.mkdir(good)
        os.mkdir(bad)
        sha = 'a' * 64
        for folder, text in [(good, f'{sha}\t4\taa/{sha}/leaf.jpg\tleaf.jpg\n'),
                             (bad, 'invalid local manifest\n')]:
            with open(os.path.join(folder, R.MANIFEST), 'w') as f:
                f.write(text)
        with self.assertRaisesRegex(SystemExit, 'rawstore.tsv line'):
            R.verify(self.store, [good, bad])
        self.assertEqual(self.store.mock_calls, [])

    def test_verify_checks_each_local_key_before_any_remote_lookup(self):
        sha = 'a' * 64
        good, bad = (os.path.join(self.dir, part) for part in ('valid', 'invalid'))
        for folder, key in [(good, f'aa/{sha}/leaf.jpg'), (bad, 'quirell/leaf.jpg')]:
            os.mkdir(folder)
            R.write_manifest(folder, {'leaf.jpg': (sha, 4, key)})
        self.store.head.return_value = (4, sha)
        for deep in (False, True):
            with self.subTest(deep=deep):
                messages = []
                self.assertEqual(R.verify(self.store, [good, bad], deep=deep, log=messages.append), 1)
                self.assertIn('does not carry the sha256', '\n'.join(messages))
                self.assertEqual(self.store.mock_calls, [])

    def test_put_and_migrate_reject_unrepresentable_filenames_before_storage(self):
        good = os.path.join(self.dir, 'normal.jpg')
        with open(good, 'wb') as f:
            f.write(b'invented')
        for char in ('\t', '\n', '\r'):
            leaf = f'other{char}scan.jpg'
            bad = os.path.join(self.dir, leaf)
            with open(bad, 'wb') as f:
                f.write(b'invented')
            for action in ('put', 'migrate', 'migrate-dry-run'):
                with self.subTest(char=char, action=action):
                    self.store.reset_mock()
                    self.store.head.return_value = (8, None)
                    with self.assertRaisesRegex(SystemExit, 'cannot be stored in rawstore.tsv'):
                        if action == 'put':
                            R.put(self.store, [good, bad], log=lambda *a, **kw: None)
                        else:
                            with mock.patch.object(R, 'git', return_value=f'normal.jpg\0{leaf}\0'):
                                R.migrate(self.store, self.dir, dry_run=action.endswith('dry-run'),
                                          log=lambda *a, **kw: None)
                    self.assertEqual(self.store.mock_calls, [])
                    self.assertTrue(os.path.isfile(bad))
                    self.assertTrue(os.path.isfile(good))
                    self.assertFalse(os.path.exists(os.path.join(self.dir, R.MANIFEST)))

    def test_verify_discovers_manifest_directories_before_any_storage_lookup(self):
        valid = os.path.join(self.dir, 'valid')
        invalid = os.path.join(self.dir, 'invalid')
        os.mkdir(valid)
        os.mkdir(invalid)
        sha = 'a' * 64
        with open(os.path.join(valid, R.MANIFEST), 'w') as f:
            f.write(f'{sha}\t4\taa/{sha}/leaf.jpg\tleaf.jpg\n')
        os.mkdir(os.path.join(invalid, R.MANIFEST))
        for roots in ([invalid], [valid, invalid], [self.dir]):
            with self.subTest(roots=roots):
                with self.assertRaisesRegex(SystemExit, 'rawstore.tsv is not a regular manifest file'):
                    R.verify(self.store, roots)
                self.assertEqual(self.store.mock_calls, [])

    def test_multi_get_checks_second_folder_before_resolving_a_prior_hash(self):
        self.manifest(self.A, self.B)
        target = os.path.join(self.dir, 'out')
        os.mkdir(target)
        with mock.patch.object(R, 'load_config', return_value={}):
            with self.assertRaisesRegex(SystemExit, 'rawstore.tsv line'):
                R.main(['get', 'f' * 8, os.path.join(self.dir, 'leaf.jpg'), '-o', target], store=self.store)
        self.assertEqual(self.store.mock_calls, [])
        self.assertEqual(os.listdir(target), [])

    def test_existing_non_file_manifest_is_not_silently_treated_as_missing(self):
        os.mkdir(os.path.join(self.dir, R.MANIFEST))
        with self.assertRaisesRegex(SystemExit, 'not a regular manifest file'):
            R.resolve(self.store, os.path.join(self.dir, 'leaf.jpg'))
        self.assertEqual(self.store.mock_calls, [])

    def test_bad_integer_or_utf8_stops_with_a_manifest_error(self):
        path = os.path.join(self.dir, R.MANIFEST)
        for payload, message in [(('a' * 64 + '\t' + '9' * 5000 + '\tk\tp\n').encode(), 'invalid size'),
                                 (b'\xff\n', 'not a UTF-8 manifest')]:
            with open(path, 'wb') as f:
                f.write(payload)
            with self.assertRaisesRegex(SystemExit, message):
                R.resolve(self.store, os.path.join(self.dir, 'p'))
        self.assertEqual(self.store.mock_calls, [])


class ConfigTest(unittest.TestCase):
    def test_env_beats_file_and_missing_keys_are_named(self):
        with tempfile.NamedTemporaryFile('w', delete=False) as f:
            f.write('# comment\nGWT_RAWSTORE_BUCKET=from-file\nexport GWT_RAWSTORE_ENDPOINT="http://x:9000"\n')
        try:
            cfg = R.load_config({'GWT_RAWSTORE_CONFIG': f.name, 'GWT_RAWSTORE_BUCKET': 'from-env'})
        finally:
            os.unlink(f.name)
        self.assertEqual((cfg['GWT_RAWSTORE_BUCKET'], cfg['GWT_RAWSTORE_ENDPOINT']), ('from-env', 'http://x:9000'))
        with self.assertRaises(SystemExit) as e:
            R.store_from_config(cfg)
        self.assertIn('GWT_RAWSTORE_ACCESS_KEY', str(e.exception))


if __name__ == '__main__':
    unittest.main()


def test_get_batch_reuses_only_the_manifest_revision_actually_opened(tmp_path, monkeypatch, capsys):
    from pathlib import Path
    from types import SimpleNamespace

    def sha(data):
        return hashlib.sha256(data).hexdigest()

    a, b, c = b'file A', b'file B', b'file C'
    dest = tmp_path / 'out'
    dest.mkdir()

    class Store:
        calls = []

        def get_to(self, key, cached):
            self.calls.append(key)
            target = Path(cached)
            target.parent.mkdir(parents=True, exist_ok=True)
            payload = {'demo-A': a, 'demo-B': b, 'demo-C': c}[key]
            target.write_bytes(payload)
            if key == 'demo-B':
                R.write_manifest(str(tmp_path), {'a.jpg': (sha(c), len(c), 'demo-C'),
                                                 'b.jpg': (sha(b), len(b), 'demo-B')})
            return sha(payload), len(payload)

    store = Store()
    parse = R._parse_manifest
    parsed = []

    def counted(stream):
        parsed.append(stream.name)
        return parse(stream)

    monkeypatch.setattr(R, '_parse_manifest', counted)
    R.write_manifest(str(tmp_path), {'a.jpg': (sha(a), len(a), 'demo-A'), 'b.jpg': (sha(b), len(b), 'demo-B')})
    refs = [str(tmp_path / 'a.jpg'), str(tmp_path / 'b.jpg'), str(tmp_path / 'a.jpg')]
    output = SimpleNamespace(refs=refs, output=str(dest))
    cache = str(tmp_path / 'cache')
    assert R._get_refs(output, store, cache, '') == 0
    assert len(parsed) == 2 and store.calls == ['demo-A', 'demo-B', 'demo-C']
    assert (dest / 'a.jpg').read_bytes() == c and (dest / 'b.jpg').read_bytes() == b
    assert capsys.readouterr().out.splitlines() == [str(dest / name) for name in ('a.jpg', 'b.jpg', 'a.jpg')]
    # A bad file in the object cache is still detected by the normal sha256 check.
    (Path(cache) / sha(c)[:2] / sha(c)).write_bytes(b'bad')
    assert R._get_refs(SimpleNamespace(refs=[refs[0], refs[0]], output=None), store, cache, '') == 0
    assert store.calls == ['demo-A', 'demo-B', 'demo-C', 'demo-C']


def test_manifest_cache_observes_removal_and_replacement(tmp_path):
    folder = str(tmp_path)
    R.write_manifest(folder, {'gone': ('1' * 64, 1, 'demo')})
    memo = {}
    assert 'gone' in R.read_manifest(folder, memo=memo)
    path = tmp_path / R.MANIFEST
    path.unlink()
    assert R.read_manifest(folder, memo=memo) == {} and not memo
    R.write_manifest(folder, {'other': ('2' * 64, 1, 'demo2')})
    assert set(R.read_manifest(folder, memo=memo)) == {'other'}
