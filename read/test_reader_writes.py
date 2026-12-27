"""Two runs writing into one output folder: each writer its own temporary, and no row lost from the manifest.

Invented data: payloads of one letter repeated, and manifest rows named after invented parishes.
"""
import errno
import io
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import gwt_reader as R  # noqa: E402

WRITER = r"""
import sys
sys.path.insert(0, sys.argv[1])
import gwt_reader as R
path, letter, n = sys.argv[2], sys.argv[3], int(sys.argv[4])
for _ in range(n):
    R.write_atomic(path, letter * 200000)
"""

MANIFEST_WRITER = r"""
import sys
sys.path.insert(0, sys.argv[1])
import gwt_reader as R
path, tag, n = sys.argv[2], sys.argv[3], int(sys.argv[4])
for i in range(n):
    R.write_manifest(path, [{'file': 'zorvalo-%s-%02d.txt' % (tag, i), 'label': 'Zorvalo ' + tag}])
"""


class Writes(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='gwt-reader-writes-'))
        self.addCleanup(lambda: __import__('shutil').rmtree(self.tmp, ignore_errors=True))

    def test_two_writers_of_one_path_never_leave_a_reader_a_mixed_file(self):
        path = self.tmp / 'quirell.txt'
        procs = [subprocess.Popen([sys.executable, '-c', WRITER, HERE, str(path), letter, '40'])
                 for letter in ('a', 'b')]
        seen = set()
        while any(p.poll() is None for p in procs):
            try:
                seen.add(path.read_text(encoding='utf-8'))
            except FileNotFoundError:
                pass
        for p in procs:
            p.wait()
        self.assertEqual([p.returncode for p in procs], [0, 0])
        seen.add(path.read_text(encoding='utf-8'))
        whole = {'a' * 200000, 'b' * 200000}
        self.assertTrue(seen <= whole, 'a reader saw a file that is neither writer\'s whole payload')
        self.assertIn(path.read_text(encoding='utf-8'), whole)
        self.assertEqual([p.name for p in self.tmp.iterdir() if p.name.endswith('.part')], [])

    def test_a_row_added_by_another_run_is_not_lost(self):
        path = self.tmp / 'manifest.tsv'
        procs = [subprocess.Popen([sys.executable, '-c', MANIFEST_WRITER, HERE, str(path), tag, '25'])
                 for tag in ('a', 'b')]
        for p in procs:
            p.wait()
        self.assertEqual([p.returncode for p in procs], [0, 0])
        rows = R.read_manifest(str(path))
        names = [r['file'] for r in rows]
        self.assertEqual(len(names), 50, 'a row of one run was lost')
        self.assertEqual(len(set(names)), 50)

    def test_the_temporary_is_this_writers_own(self):
        path = self.tmp / 'brineda.txt'
        seen = []
        real_replace = os.replace

        def replace(src, dst):
            seen.append(os.path.basename(src))
            return real_replace(src, dst)

        R.os.replace = replace
        try:
            R.write_atomic(str(path), 'x')
            R.write_atomic(str(path), 'y')
        finally:
            R.os.replace = real_replace
        self.assertEqual(len(seen), 2)
        self.assertNotEqual(seen[0], seen[1], 'two writes shared one temporary file')
        self.assertEqual(path.read_text(encoding='utf-8'), 'y')

    def test_the_file_keeps_the_mode_a_plain_write_would_give_it(self):
        path = self.tmp / 'almarzo.txt'
        R.write_atomic(str(path), 'x')
        plain = self.tmp / 'plain.txt'
        with open(plain, 'w', encoding='utf-8') as f:
            f.write('x')
        self.assertEqual(path.stat().st_mode & 0o777, plain.stat().st_mode & 0o777)

    def test_a_failed_write_leaves_no_temporary_behind(self):
        path = self.tmp / 'ficticia.txt'

        class Boom:  # a payload that fails while it is encoded
            def encode(self, encoding='utf-8'):
                raise ValueError('boom')

        with self.assertRaises(ValueError):
            R.write_atomic(str(path), Boom())
        self.assertEqual(list(self.tmp.glob('*.part')), [])
        self.assertFalse(path.exists())

    def test_a_platform_without_fcntl_still_merges_the_manifest_and_says_so(self):
        path = str(self.tmp / 'manifest.tsv')
        R.write_manifest(path, [{'file': 'zorvalo-a.txt', 'label': 'Zorvalo'}])
        err = io.StringIO()
        # a platform without fcntl: the import itself fails, and the merge goes on unlocked
        with mock.patch.dict(sys.modules, {'fcntl': None}), mock.patch('sys.stderr', err):
            R.write_manifest(path, [{'file': 'quirell-b.txt', 'label': 'Quirell'}])
        self.assertEqual([r['file'] for r in R.read_manifest(path)], ['quirell-b.txt', 'zorvalo-a.txt'])
        said = err.getvalue()
        self.assertIn('no flock here', said)
        self.assertIn('can lose a row', said)

    def test_a_folder_that_refuses_a_lock_still_merges_the_manifest_and_says_so(self):
        path = str(self.tmp / 'manifest.tsv')
        R.write_manifest(path, [{'file': 'zorvalo-a.txt', 'label': 'Zorvalo'}])
        err = io.StringIO()
        with mock.patch('sys.stderr', err), mock.patch('fcntl.flock', side_effect=OSError(errno.ENOTSUP, 'x')):
            R.write_manifest(path, [{'file': 'quirell-b.txt', 'label': 'Quirell'}])
        self.assertEqual([r['file'] for r in R.read_manifest(path)], ['quirell-b.txt', 'zorvalo-a.txt'])
        said = err.getvalue()  # it says the merge went unlocked instead of passing silently
        self.assertIn('cannot lock', said)
        self.assertIn('can lose a row', said)


if __name__ == '__main__':
    unittest.main()
