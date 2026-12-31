"""Damaged rawstore.tsv lines and repeated paths, with a store that never leaves this process. All data invented."""
import contextlib, hashlib, io, os, sys, tempfile, unittest
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwt_rawstore as R

DATA = b'JPEGDATA'
SHA = hashlib.sha256(DATA).hexdigest()
KEY = '%s/%s/a.jpg' % (SHA[:2], SHA)
GOOD = '%s\t%d\t%s\ta.jpg\n' % (SHA, len(DATA), KEY)
HEADER = '\t'.join(R.COLUMNS) + '\n'
BAD = {
    'traversal': '../../../../etc/x\t8\tk\tb.jpg\n', 'short hash': SHA[:63] + '\t8\tk\tb.jpg\n', 'long hash': SHA + 'a\t8\tk\tb.jpg\n',
    'upper-case hash': SHA.upper() + '\t8\tk\tb.jpg\n', 'three cells': SHA + '\t8\tb.jpg\n', 'size': SHA + '\t-8\tk\tb.jpg\n', 'long size': SHA + '\t' + '9' * 4500 + '\tk\tb.jpg\n',
    'conflict marker': '<<<<<<< HEAD\n', 'no path': SHA + '\t8\tk\t\n'}


class Store:
    """The three calls gwt-rawstore makes, over a dict."""
    def __init__(self):
        self.objects, self.calls = {}, []

    def head(self, key):
        self.calls.append(('HEAD', key))
        return (len(self.objects[key]), hashlib.sha256(self.objects[key]).hexdigest()) if key in self.objects else None

    def put_file(self, key, path, sha, size):
        self.calls.append(('PUT', key))
        with open(path, 'rb') as f:
            self.objects[key] = f.read()

    def list_keys(self, prefix):
        return [k for k in self.objects if k.startswith(prefix)]


class Manifest(unittest.TestCase):
    def setUp(self):
        self.dir = os.path.realpath(self.enterContext(tempfile.TemporaryDirectory()))
        self.store, self.out = Store(), []

    def log(self, *a, **k):
        self.out.append(' '.join(map(str, a)))

    def write(self, name, data):
        with open(os.path.join(self.dir, name), 'wb') as f:
            f.write(data)
        return os.path.join(self.dir, name)

    def manifest(self, text):
        return self.write(R.MANIFEST, text.encode())

    def test_get_reuses_manifest_but_verifies_every_object(self):
        self.manifest(HEADER + GOOD + GOOD.replace('a.jpg', 'b.jpg'))
        cache = os.path.join(self.dir, 'cache')
        os.makedirs(os.path.join(cache, SHA[:2]))
        self.write(os.path.join(cache, SHA[:2], SHA), DATA)
        refs = [os.path.join(self.dir, name) for name in ('a.jpg', 'b.jpg', 'a.jpg')]
        args = SimpleNamespace(refs=refs, output=None)
        with patch.object(R, '_row_problem', wraps=R._row_problem) as check, \
                patch.object(R, 'sha256_file', wraps=R.sha256_file) as verify, \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(R._get_refs(args, self.store, cache, ''), 0)
            self.assertEqual(check.call_count, 2)
            self.assertEqual(verify.call_count, 3)
            self.assertEqual(R._get_refs(args, self.store, cache, ''), 0)
            self.assertEqual(check.call_count, 4)

    def test_get_refreshes_changed_and_replaced_manifests(self):
        path = self.manifest(GOOD)
        memo = {}

        def read():
            return R.parse_manifest(self.dir, memo=memo)

        original = read()
        before = os.stat(path)
        self.manifest(GOOD.replace('a.jpg', 'b.jpg'))
        stamp = before.st_mtime_ns + 2_000_000_000
        os.utime(path, ns=(stamp, stamp))
        self.assertIn('b.jpg', read()[0])
        replacement = self.write('other.tsv', GOOD.encode())
        os.utime(replacement, ns=(stamp, stamp))
        os.replace(replacement, path)
        self.assertEqual(read(), original)
        self.manifest(GOOD + BAD['three cells'])
        os.utime(path, ns=(stamp, stamp))
        self.assertIn('line 2', read()[1][0])
        os.unlink(path)
        self.assertEqual(read(), ({}, []))

    def test_a_damaged_line_stops_put_before_the_first_request_and_stays_in_the_file(self):
        img = self.write('c.jpg', DATA)
        for name, line in BAD.items():
            path = self.manifest(HEADER + GOOD + line)
            for run in (R.put, R.plan):
                with self.assertRaises(SystemExit, msg=name) as e:
                    run(self.store, [img], log=self.log)
                self.assertIn('line 3: ', str(e.exception), name)
            with open(path, encoding='utf-8') as f:
                self.assertEqual(f.read(), HEADER + GOOD + line, name)
        self.assertEqual(self.store.calls, [])

    def test_two_different_rows_for_one_path_are_damage_and_a_repeated_row_is_not(self):
        other = '%s\t9\tk\ta.jpg\n' % ('0' * 64)
        self.manifest(HEADER + GOOD + GOOD + '\n')
        self.assertEqual(R.read_manifest(self.dir), {'a.jpg': (SHA, 8, KEY)})
        self.manifest(GOOD + other)   # and a manifest with no header line still reads
        rows, problems = R.parse_manifest(self.dir)
        self.assertEqual(rows, {})
        self.assertIn('a.jpg already has a different row', problems[0])

    def test_verify_counts_each_damaged_line(self):
        self.store.objects[KEY] = DATA
        self.manifest(HEADER + GOOD)
        self.assertEqual(R.verify(self.store, [self.dir], log=self.log), 0)
        self.manifest(HEADER + GOOD + BAD['traversal'] + BAD['three cells'])
        self.out.clear()
        self.assertEqual(R.verify(self.store, [self.dir], log=self.log), 2)
        self.assertEqual(sum(line.startswith('BAD ') for line in self.out), 2)
        self.assertEqual(self.out[-1], '3 rows checked, 2 bad')

    def test_a_hash_or_a_sound_row_still_resolves_beside_a_damaged_line(self):
        self.store.objects[KEY] = DATA
        self.manifest(HEADER + GOOD + BAD['traversal'])
        with contextlib.chdir(self.dir):
            self.assertEqual(R.resolve(self.store, SHA)[0], SHA)
            self.assertEqual(R.resolve(self.store, SHA[:12])[0], SHA)
        self.assertEqual(R.resolve(self.store, os.path.join(self.dir, 'a.jpg'))[:2], (SHA, 8))
        with self.assertRaises(SystemExit) as e:
            R.resolve(self.store, os.path.join(self.dir, 'b.jpg'))
        self.assertIn('damaged manifest', str(e.exception))

    def test_a_file_reached_by_two_paths_is_put_and_removed_once(self):
        img = self.write('a.jpg', DATA)
        os.symlink(img, os.path.join(self.dir, 'link.jpg'))
        twice = [img, os.path.join(self.dir, '.', 'a.jpg'), self.dir]
        self.assertEqual([os.path.basename(p) for p in R.expand(twice)], ['a.jpg', 'link.jpg'])   # a link is its own entry
        os.unlink(os.path.join(self.dir, 'link.jpg'))
        self.assertEqual(R.put(self.store, R.expand(twice), remove=True, log=self.log), 0)
        self.assertFalse(os.path.exists(img))
        self.assertEqual([c for c in self.store.calls if c[0] == 'PUT'], [('PUT', KEY)])


if __name__ == '__main__':
    unittest.main()
