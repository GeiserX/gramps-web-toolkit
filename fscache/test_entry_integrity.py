"""Damaged, old and future-dated cache entries, and answers http.client cannot finish. All data invented."""
import http.client, io, json, os, sys, tempfile, unittest, urllib.error
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwt_fscache as C

RECORD = 'https://api.example.org/ark:/61903/1:1:ABCD-123'   # never expires
SEARCH = 'https://api.example.org/service/search/hr/v2/personas?q.surname=Zorvalo'
BODY = b'{"ok":1}'


class Entries(unittest.TestCase):
    def setUp(self):
        self.dir = self.enterContext(tempfile.TemporaryDirectory())
        self.now = 1_000_000.0
        self.cache = C.FSCache(self.dir, clock=lambda: self.now)

    def entry(self, url=RECORD, body=BODY, sent=None, legacy=False, verb='GET', **changes):
        """Store an answer, then edit what is on disk. legacy: an entry from before the size and digest were kept."""
        self.cache.store(verb, url, {}, None, 200, sent or {}, body)
        _, meta_path, body_path = self.cache._paths(self.cache.key(verb, url, {}, None))
        with open(meta_path, encoding='utf-8') as f:
            meta = json.load(f)
        if legacy:
            del meta['size'], meta['sha256']
        meta.update(changes)
        with open(meta_path, 'w', encoding='utf-8') as f:
            json.dump(meta, f)
        return body_path

    def hit(self, url=RECORD):
        return self.cache.lookup('GET', url, {}) is not None

    def cut(self, path, body=BODY[:3]):
        with open(path, 'wb') as f:
            f.write(body)

    def test_a_cut_emptied_or_changed_body_is_a_miss(self):
        self.entry()
        self.assertTrue(self.hit())
        for body in (BODY[:3], b'', b'{"ok":2}'):
            self.cut(self.entry(), body)
            self.assertFalse(self.hit(), body)

    def test_metadata_store_never_writes_is_a_miss(self):
        for changes in ({'status': 403}, {'status': '200'}, {'status': True}, {'headers': None}, {'fetched': 'today'},
                        {'fetched': True}, {'fetched': float('nan')}, {'size': 3}, {'sha256': None}):
            self.entry(**changes)
            self.assertFalse(self.hit(), changes)

    def test_an_empty_answer_stored_now_is_an_answer(self):
        self.entry(body=b'')
        self.assertTrue(self.hit())

    def test_an_entry_from_before_the_digest_stays_good(self):
        for headers in ({}, {'Content-Length': str(len(BODY))}, {'Content-Length': '3', 'Content-Encoding': 'gzip'},
                        {'Content-Length': '900', 'Content-Encoding': 'gzip'}, {'Content-Length': 'x'}):
            self.entry(sent=headers, legacy=True)
            self.assertTrue(self.hit(), headers)
        self.entry(body=b'', sent={'content-length': '0'}, legacy=True)
        self.assertTrue(self.hit())
        self.entry(body=b'', legacy=True, status=204)
        self.assertTrue(self.hit())

    def test_an_old_entry_shorter_than_declared_or_empty_is_a_miss(self):
        self.cut(self.entry(sent={'Content-Length': str(len(BODY))}, legacy=True))
        self.assertFalse(self.hit())
        self.entry(body=b'', legacy=True)
        self.assertFalse(self.hit())

    def test_an_old_head_answer_has_no_body_to_check(self):
        self.cache = C.FSCache(self.dir, methods=('GET', 'HEAD'), clock=lambda: self.now)
        for headers in ({'Content-Length': '123'}, {}):
            for method in ('HEAD', 'head'):
                self.entry(body=b'', sent=headers, legacy=True, method='HEAD', verb=method)
                self.assertIsNotNone(self.cache.lookup(method, RECORD, {}), headers)
        self.entry(body=b'', sent={'Content-Length': '123'}, legacy=True)
        self.assertFalse(self.hit())

    def test_a_number_too_long_to_convert_is_a_miss(self):
        self.entry(fetched=10 ** 400)
        self.assertFalse(self.hit())
        self.entry(sent={'Content-Length': '9' * 4500}, legacy=True)
        self.assertFalse(self.hit())

    def test_a_date_in_the_future_is_a_miss_only_where_the_date_matters(self):
        for ahead, want in ((60, True), (C.CLOCK_SLACK, True), (C.CLOCK_SLACK + 1, False), (10 * C.DAY, False)):
            self.entry(SEARCH, fetched=self.now + ahead)
            self.assertEqual(self.hit(SEARCH), want, ahead)
        self.entry(RECORD, fetched=self.now + 10 * C.DAY)
        self.assertTrue(self.hit(RECORD))


class CutAnswers(unittest.TestCase):
    def fetch(self, **opener):
        with mock.patch.object(C.urllib.request, 'build_opener') as build:
            build.return_value.open = mock.Mock(**opener)
            return C.urllib_fetch('GET', RECORD, {}, None)

    def test_an_answer_cut_on_the_way_is_status_0(self):
        for exc in (http.client.IncompleteRead(b'{"o', 5), http.client.BadStatusLine(''), http.client.RemoteDisconnected()):
            status, headers, body = self.fetch(side_effect=exc)
            self.assertEqual((status, headers), (0, {}))
            self.assertTrue(body, exc)

    def test_an_error_page_cut_on_the_way_keeps_its_status(self):
        page = mock.Mock(wraps=io.BytesIO(b''))
        page.read.side_effect = http.client.IncompleteRead(b'x', 5)
        error = urllib.error.HTTPError(RECORD, 429, 'Too Many Requests', {'Retry-After': '9'}, page)
        with mock.patch.object(error, 'read', page.read):
            status, headers, body = self.fetch(side_effect=error)
        self.assertEqual((status, headers), (429, {'Retry-After': '9'}))
        self.assertIn(b'IncompleteRead', body)


if __name__ == '__main__':
    unittest.main()
