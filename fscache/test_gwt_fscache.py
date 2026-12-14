import io, json, os, sys, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwt_fscache as C

RECORD = 'https://api.example.org/ark:/61903/1:1:ABCD-123'
IMAGE = 'https://api.example.org/ark:/61903/3:1:XYZ9-77'
SEARCH = 'https://api.example.org/service/search/hr/v2/personas?q.surname=Peiro'


class Fake:
    """Counting fetcher: answers from a script of (status, body) per URL and records every call."""
    def __init__(self, answers=None, default=(200, b'{"ok":1}')):
        self.answers, self.default, self.calls = dict(answers or {}), default, []

    def __call__(self, method, url, headers, data):
        self.calls.append((method, url, dict(headers or {}), data))
        status, body = self.answers.get(url, self.default)
        return status, {'Content-Type': 'application/json', 'Set-Cookie': 'session=secret'}, body


class Clock:
    def __init__(self, t=1_000_000.0):
        self.t = t

    def __call__(self):
        return self.t


class FSCacheTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.clock = Clock()
        self.cache = C.FSCache(self.dir.name, clock=self.clock)

    def tearDown(self):
        self.dir.cleanup()

    def test_hit_costs_zero_network_requests(self):
        fake = Fake()
        get = self.cache.wrap(fake)
        first = get('GET', RECORD, {'accept': 'application/json'})
        for _ in range(50):
            again = get('GET', RECORD, {'accept': 'application/json'})
        self.assertEqual(len(fake.calls), 1)
        self.assertEqual(again[0], 200)
        self.assertEqual(again[2], first[2])

    def test_hit_does_not_even_construct_a_request(self):
        get = self.cache.wrap(Fake())
        get('GET', RECORD)
        boom = mock.Mock(side_effect=AssertionError('network touched'))
        with mock.patch.object(C.urllib.request, 'build_opener', boom):
            self.assertEqual(self.cache.fetch('GET', RECORD, None, None, boom)[0], 200)
        boom.assert_not_called()

    def test_errors_are_never_cached(self):
        for status in (403, 429, 500, 502, 503, 0):
            fake = Fake(default=(status, b'blocked'))
            get = self.cache.wrap(fake)
            get('GET', RECORD + str(status))
            get('GET', RECORD + str(status))
            self.assertEqual(len(fake.calls), 2, status)
        self.assertEqual(self.cache.stats()['entries'], 0)

    def test_a_block_does_not_poison_a_later_success(self):
        fake = Fake(default=(429, b'slow down'))
        get = self.cache.wrap(fake)
        self.assertEqual(get('GET', RECORD)[0], 429)
        fake.default = (200, b'record')
        self.assertEqual(get('GET', RECORD)[2], b'record')
        self.assertEqual(get('GET', RECORD)[2], b'record')
        self.assertEqual(len(fake.calls), 2)

    def test_records_and_images_never_expire_searches_do(self):
        fake = Fake()
        get = self.cache.wrap(fake)
        for url in (RECORD, IMAGE, SEARCH):
            get('GET', url)
        self.clock.t += 8 * C.DAY  # past the 7-day search TTL
        for url in (RECORD, IMAGE, SEARCH):
            get('GET', url)
        self.assertEqual([u for _, u, _, _ in fake.calls], [RECORD, IMAGE, SEARCH, SEARCH])
        self.clock.t += 3650 * C.DAY
        get('GET', RECORD); get('GET', IMAGE)
        self.assertEqual(len(fake.calls), 4)

    def test_custom_ttl_rules(self):
        cache = C.FSCache(self.dir.name, rules=[(r'/fast/', 10)], default_ttl=None, clock=self.clock)
        fake = Fake()
        get = cache.wrap(fake)
        get('GET', 'https://x.test/fast/1'); get('GET', 'https://x.test/slow/1')
        self.clock.t += 11
        get('GET', 'https://x.test/fast/1'); get('GET', 'https://x.test/slow/1')
        self.assertEqual(len(fake.calls), 3)

    def test_zero_ttl_does_not_write_even_when_fetch_succeeds(self):
        url = 'https://archive.invalid/catalogo/search'
        cache = C.FSCache(self.dir.name, rules=C.PARES_RULES, clock=self.clock)
        fake = Fake(default=(200, b'first'))
        get = cache.wrap(fake)
        self.assertEqual(get('GET', url)[2], b'first')
        self.assertEqual(os.listdir(self.dir.name), [])
        fake.default = (200, b'second')
        self.assertEqual(get('GET', url)[2], b'second')
        self.assertEqual(len(fake.calls), 2)
        self.assertEqual(os.listdir(self.dir.name), [])

    def test_zero_ttl_skips_legacy_entry_before_reading_disk(self):
        url = 'https://archive.invalid/catalogo/search'
        self.assertTrue(self.cache.store('GET', url, None, None, 200, {}, b'previous'))
        self.assertEqual(self.cache.lookup('GET', url)[2], b'previous')
        for policy in (dict(rules=C.PARES_RULES), dict(rules=[], default_ttl=0)):
            with self.subTest(policy=policy):
                cache = C.FSCache(self.dir.name, clock=self.clock, **policy)
                with mock.patch.object(C, 'open', wraps=open, create=True) as opened:
                    self.assertIsNone(cache.lookup('GET', url))
                opened.assert_not_called()
                self.assertFalse(cache.store('GET', url, None, None, 200, {}, b'new'))
        self.assertEqual(self.cache.lookup('GET', url)[2], b'previous')

    def test_key_uses_method_url_vary_headers_and_body_but_not_auth(self):
        fake = Fake()
        cache = C.FSCache(self.dir.name, methods=('GET', 'POST'), clock=self.clock)
        get = cache.wrap(fake)
        get('GET', RECORD, {'accept': 'application/json', 'authorization': 'Bearer one'})
        get('GET', RECORD, {'accept': 'application/json', 'authorization': 'Bearer two'})  # token rotated: hit
        get('GET', RECORD, {'accept': 'application/x-gedcomx-v1+json'})                    # other accept: miss
        get('POST', RECORD, {}, b'{"a":1}')
        get('POST', RECORD, {}, b'{"a":1}')                                                 # same body: hit
        get('POST', RECORD, {}, b'{"a":2}')                                                 # other body: miss
        self.assertEqual(len(fake.calls), 4)

    def test_post_is_not_cached_unless_asked(self):
        fake = Fake()
        get = self.cache.wrap(fake)
        get('POST', SEARCH, {}, b'q'); get('POST', SEARCH, {}, b'q')
        self.assertEqual(len(fake.calls), 2)

    def test_secrets_never_reach_disk(self):
        self.cache.wrap(Fake())('GET', RECORD, {'authorization': 'Bearer TOPSECRET', 'accept': 'a'})
        blob = b''
        for d, _, files in os.walk(self.dir.name):
            for name in files:
                with open(os.path.join(d, name), 'rb') as f:
                    blob += f.read()
        self.assertNotIn(b'TOPSECRET', blob)
        self.assertNotIn(b'session=secret', blob)
        meta = [f for d, _, fs in os.walk(self.dir.name) for f in fs if f.endswith('.json')]
        self.assertEqual(len(meta), 1)

    def test_refresh_bypasses_and_rewrites(self):
        fake = Fake()
        self.cache.fetch('GET', RECORD, None, None, fake)
        fake.default = (200, b'new')
        self.assertEqual(self.cache.fetch('GET', RECORD, None, None, fake, refresh=True)[2], b'new')
        self.assertEqual(self.cache.fetch('GET', RECORD, None, None, fake)[2], b'new')
        self.assertEqual(len(fake.calls), 2)

    def test_forget_drops_one_answer(self):
        fake = Fake()
        self.cache.fetch('GET', RECORD, None, None, fake)
        self.cache.fetch('GET', IMAGE, None, None, fake)
        self.assertTrue(self.cache.forget('GET', RECORD))
        self.assertFalse(self.cache.forget('GET', RECORD))
        self.assertIsNone(self.cache.lookup('GET', RECORD))
        _, meta, body = self.cache._paths(self.cache.key('GET', RECORD, None, None))
        self.assertFalse(os.path.exists(meta) or os.path.exists(body), 'forget left part of the answer on disk')
        self.assertIsNotNone(self.cache.lookup('GET', IMAGE), 'forget dropped another answer')

    def test_binary_bodies_round_trip(self):
        png = bytes(range(256)) * 40
        fake = Fake({IMAGE: (200, png)})
        get = self.cache.wrap(fake)
        get('GET', IMAGE)
        self.assertEqual(get('GET', IMAGE)[2], png)
        self.assertEqual(len(fake.calls), 1)

    def test_cli_get_hit_offline_and_sends_no_credential(self):
        fake = Fake({RECORD: (200, b'body-1')})
        env = {'GWT_FSCACHE_TOKEN': 'tok-123', 'GWT_FSCACHE_TOKEN_FILE': '/nonexistent/tok'}

        def cli(*argv):
            out, err = io.BytesIO(), io.StringIO()
            stdout = io.TextIOWrapper(out)
            with mock.patch.dict(os.environ, env), redirect_stdout(stdout), redirect_stderr(err):
                code = C.main(['--dir', self.dir.name] + list(argv), fetcher=fake)
                stdout.flush()
            return code, out.getvalue(), err.getvalue()

        self.assertEqual(cli('get', '--offline', RECORD)[0], 4)
        self.assertEqual(len(fake.calls), 0)
        self.assertEqual(cli('get', RECORD), (0, b'body-1', 'HTTP 200 MISS\n'))
        self.assertNotIn('authorization', fake.calls[0][2])
        self.assertEqual(cli('get', RECORD), (0, b'body-1', 'HTTP 200 HIT\n'))
        self.assertEqual(cli('get', '--offline', RECORD)[0], 0)
        self.assertEqual(len(fake.calls), 1)
        _code, out, _ = cli('stats')
        self.assertEqual(json.loads(out)['entries'], 1)

    def test_cli_get_of_something_that_is_not_an_http_url_is_exit_2_and_never_fetches(self):
        fake = Fake({})
        root = os.path.join(self.dir.name, 'absent')
        for bad in ('notaurl', 'file:///example', 'ftp://invented.example/x', '', 'https://',
                    'http:missing', 'http://[', 'https://example.org:bad', 'https://example.org/\n',
                    'https://user@example.org/'):
            err = io.StringIO()
            with redirect_stderr(err):
                code = C.main(['--dir', root, 'get', bad], fetcher=fake)
            self.assertFalse(os.path.exists(root))
            self.assertEqual(code, 2, bad)
            self.assertIn('not an http(s) URL', err.getvalue())
        self.assertEqual(fake.calls, [])

    def test_public_cli_refuses_private_or_malformed_headers_before_lookup(self):
        root = os.path.join(self.dir.name, 'missing')
        fake = Fake()
        for h in ('Cookie: sample', 'AUTHORIZATION: sample', 'proxy-authorization: sample',
                  'no-colon', 'Accept: x\nCookie: sample'):
            with redirect_stderr(io.StringIO()):
                self.assertEqual(C.main(['--dir', root, 'get', '-H', h, RECORD], fake), 2)
            self.assertFalse(os.path.exists(root))
        self.assertEqual(fake.calls, [])

    def test_public_cli_refuses_unsendable_headers_and_keeps_valid_ones(self):
        root = os.path.join(self.dir.name, 'missing')
        fake = Fake()
        for h in ('Accept: snowman-\u2603', 'Bad Name: x', 'Accept: a\x01b', 'Acc\u00e9pt: x'):
            with redirect_stderr(io.StringIO()):
                self.assertEqual(C.main(['--dir', root, 'get', '-H', h, RECORD], fake), 2, h)
            self.assertFalse(os.path.exists(root))
        self.assertEqual(fake.calls, [])
        out = os.path.join(self.dir.name, 'body')
        with redirect_stderr(io.StringIO()):
            self.assertEqual(C.main(['--dir', root, 'get', '-o', out, '-H', 'Accept: application/json',
                                     '-H', 'X-Note: caf\u00e9\tok', RECORD], fake), 0)
        self.assertEqual(len(fake.calls), 1)


    def test_private_vary_values_are_omitted_from_metadata(self):
        cache = C.FSCache(self.dir.name, vary=('accept', 'cookie', 'authorization'))
        headers = {'accept': 'text/plain', 'Cookie': 'sample', 'Authorization': 'sample'}
        cache.store('GET', RECORD, headers, None, 200, headers, b'body')
        _, meta_path, _ = cache._paths(cache.key('GET', RECORD, headers))
        with open(meta_path) as f:
            meta = json.load(f)
        self.assertEqual(meta['vary'], {'accept': 'text/plain'})
        self.assertEqual(meta['headers'], {'accept': 'text/plain'})

    def test_zero_ttl_never_stores_or_serves_even_in_one_clock_tick(self):
        cache = C.FSCache(self.dir.name, rules=C.PARES_RULES, clock=self.clock)
        url = 'https://example.org/catalogo/search'
        fake = Fake()
        cache.fetch('GET', url, {}, None, fake)
        self.assertEqual(cache.stats()['entries'], 0)
        self.cache.store('GET', url, {}, None, 200, {}, b'old')
        self.assertIsNone(cache.lookup('GET', url))

    def test_redirect_is_http_only(self):
        req = C.urllib.request.Request('https://example.org/a')
        redirect = C._HTTPRedirect().redirect_request
        self.assertIsNone(redirect(req, None, 302, '', {}, 'ftp://example.org/b'))
        self.assertEqual(redirect(req, None, 302, '', {}, 'https://example.org/b').full_url,
                         'https://example.org/b')

    @mock.patch('urllib.request.build_opener', side_effect=AssertionError('unexpected network'))
    def test_the_stdlib_fetcher_refuses_a_non_http_scheme_without_raising(self, opener):
        self.assertEqual(C.urllib_fetch('GET', 'file:///example', {}, None)[0], 0)
        self.assertEqual(C.urllib_fetch('GET', 'notaurl', {}, None)[0], 0)


if __name__ == '__main__':
    unittest.main()
