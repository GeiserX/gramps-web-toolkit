"""gwt-geocode puts the change list in place only when the run ends well, and two runs never share a temp file in
the cache. Invented places from the fixtures."""
import contextlib, io, json, os, stat, sys, tempfile, unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwt_geocode as G
from test_gwt_geocode import DUMP, FakeHttp, TREE, quiet_http, scripted

OLD = '{"op": "update_place", "place": "P9999"}\n'


class StagedOut(unittest.TestCase):
    def setUp(self):
        self.dir = self.enterContext(tempfile.TemporaryDirectory())
        self.out = os.path.join(self.dir, 'changes.jsonl')

    def run_(self, *extra, snapshot=TREE, http=None):
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = G.main(['--snapshot', snapshot, '--out', self.out, '--no-cache', *extra], http=http or FakeHttp())
        return code, err.getvalue()

    def old_list(self, mode=0o644):
        with open(self.out, 'w', encoding='utf-8') as f:
            f.write(OLD)
        os.chmod(self.out, mode)

    def files(self):
        return sorted(os.listdir(self.dir))

    def test_a_bad_geonames_file_leaves_the_earlier_change_list_as_it_was(self):
        self.old_list()
        http = FakeHttp()
        code, err = self.run_('--geonames', os.path.join(self.dir, 'no-such-dump.txt'), http=http)
        self.assertEqual(code, 2, err)
        self.assertEqual(http.calls, [])
        with open(self.out, encoding='utf-8') as f:
            self.assertEqual(f.read(), OLD)
        self.assertEqual(self.files(), ['changes.jsonl'])

    def test_a_run_that_crashes_leaves_the_earlier_change_list_and_no_temp_file(self):
        self.old_list()
        with mock.patch.object(G.Geocoder, 'run', side_effect=RuntimeError('boom')):
            with self.assertRaises(RuntimeError):
                self.run_('--geonames', DUMP)
        with open(self.out, encoding='utf-8') as f:
            self.assertEqual(f.read(), OLD)
        self.assertEqual(self.files(), ['changes.jsonl'])

    def test_a_good_run_replaces_the_change_list_and_keeps_its_mode(self):
        for mode in (0o664, 0o600):
            with self.subTest(mode=oct(mode)):
                self.old_list(mode)
                code, err = self.run_('--geonames', DUMP, '--ruling', 'R-7')
                self.assertEqual(code, 0, err)
                with open(self.out, encoding='utf-8') as f:
                    ops = [json.loads(line) for line in f]
                self.assertTrue(ops)
                self.assertEqual({op['ruling'] for op in ops}, {'R-7'})
                self.assertEqual(stat.S_IMODE(os.stat(self.out).st_mode), mode)
                self.assertEqual(self.files(), ['changes.jsonl'])

    def test_a_good_run_with_nothing_to_change_writes_an_empty_change_list(self):
        self.old_list()
        snapshot = os.path.join(self.dir, 'empty.json')
        with open(snapshot, 'w', encoding='utf-8') as f:
            json.dump({'objects': {'places': [], 'events': []}}, f)
        code, err = self.run_('--geonames', DUMP, snapshot=snapshot)
        self.assertEqual(code, 0, err)
        self.assertEqual(os.path.getsize(self.out), 0)
        self.assertEqual(self.files(), ['changes.jsonl', 'empty.json'])

    def test_a_new_change_list_is_written_with_no_file_left_beside_it(self):
        code, err = self.run_('--geonames', DUMP)
        self.assertEqual(code, 0, err)
        self.assertTrue(os.path.getsize(self.out))
        self.assertEqual(self.files(), ['changes.jsonl'])

    @unittest.skipIf(os.geteuid() == 0, 'root writes a read-only file')
    def test_a_read_only_change_list_is_refused_before_any_request_and_not_replaced(self):
        self.old_list(0o444)
        http = FakeHttp()
        code, err = self.run_('--geonames', DUMP, http=http)
        self.assertEqual((code, http.calls), (2, []))
        self.assertIn('--out', err)
        with open(self.out, encoding='utf-8') as f:
            self.assertEqual(f.read(), OLD)
        self.assertEqual(self.files(), ['changes.jsonl'])

    def test_a_folder_as_the_change_list_is_refused_before_any_request(self):
        os.mkdir(self.out)
        http = FakeHttp()
        code, err = self.run_('--geonames', DUMP, http=http)
        self.assertEqual((code, http.calls), (2, []))
        self.assertEqual(self.files(), ['changes.jsonl'])


class CacheTempFile(unittest.TestCase):
    def setUp(self):
        self.cache = self.enterContext(tempfile.TemporaryDirectory())

    def ask(self):
        opener, _ = scripted(b'[{"x": 1}]')
        http = quiet_http(opener, cache=self.cache)
        return http, http.get_json(G.Nominatim.URL, {'q': 'a'})

    def test_the_answer_is_cached_and_nothing_else_is_left(self):
        http, data = self.ask()
        self.assertEqual(data, [{'x': 1}])
        self.assertEqual(len(os.listdir(self.cache)), 1)
        self.assertTrue(os.listdir(self.cache)[0].endswith('.json'))

    def test_the_temp_file_of_another_run_is_neither_used_nor_removed(self):
        http, _ = self.ask()
        cached = os.path.join(self.cache, os.listdir(self.cache)[0])
        os.remove(cached)
        with open(cached + '.tmp', 'w', encoding='utf-8') as f:
            f.write('half an answ')
        self.assertEqual(self.ask()[1], [{'x': 1}])
        with open(cached + '.tmp', encoding='utf-8') as f:
            self.assertEqual(f.read(), 'half an answ')
        with open(cached, encoding='utf-8') as f:
            self.assertEqual(json.load(f), [{'x': 1}])

    def test_a_failed_cache_write_leaves_no_temp_file(self):
        with mock.patch.object(G.os, 'replace', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                self.ask()
        self.assertEqual(os.listdir(self.cache), [])


if __name__ == '__main__':
    unittest.main()
