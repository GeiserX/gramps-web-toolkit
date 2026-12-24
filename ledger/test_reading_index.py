"""Offline contract tests: every identifier and reader below is invented."""
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

import gwt_ledger as L


class ReadingScopeTest(unittest.TestCase):
    """A reading made to find one name closes no page for other names."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'shared.tsv'

    def mark(self, start, end, *scope, reader='ReaderA'):
        out = io.StringIO()
        with redirect_stdout(out):
            code = L.main(['--ledger', str(self.path), 'mark', '--ark', 'ark:/fake/register-A',
                           '--image-from', str(start), '--image-to', str(end), '--reader', reader,
                           '--date', '2026-11-01', '--result', 'negative', '--ref', 'invented-note.txt', *scope])
        self.assertEqual(code, 0)

    def query(self):
        out = io.StringIO()
        with redirect_stdout(out):
            L.main(['--ledger', str(self.path), 'query', '--ark', 'ark:/fake/register-A', '--total', '30'])
        return json.loads(out.getvalue())

    def test_a_targeted_reading_is_listed_apart_and_covers_nothing(self):
        self.mark(1, 10)
        self.mark(11, 20, '--scope', 'targeted:Quarvan Delmor')
        q = self.query()
        self.assertEqual(q['covered'], [[1, 10]])
        self.assertEqual(q['unread'], [[11, 30]])
        self.assertEqual([(m['image_from'], m['scope']) for m in q['targeted']], [(11, 'targeted:quarvan-delmor')])

    def test_crops_remain_unread_and_do_not_count_as_independent_reads(self):
        self.mark(3, 3, '--scope', 'crop')
        self.mark(3, 4, '--scope', 'crop', reader='ReaderB')
        self.mark(5, 5, '--scope', 'targeted:Quarvan Delmor')
        before = self.path.read_bytes()
        q = self.query()
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(q['covered'], [])
        self.assertEqual(q['unread'], [[1, 30]])
        self.assertEqual(q['double_read'], [])
        self.assertEqual([(m['image_from'], m['reader']) for m in q['crops']], [(3, 'ReaderA'), (3, 'ReaderB')])
        self.assertEqual([r['scope'] for r in q['targeted']], ['targeted:quarvan-delmor'])
        self.assertEqual(self.query_name('Harlo')['crops'], q['crops'])
        self.mark(3, 3, reader='ReaderC')
        q = self.query()
        self.assertEqual(q['covered'], [[3, 3]])
        self.assertEqual(q['unread'], [[1, 2], [4, 30]])
        self.assertEqual(q['double_read'], [])
        self.assertEqual(len(q['crops']), 2)
        self.mark(3, 3, reader='ReaderD')
        self.assertEqual(self.query()['double_read'], [[3, 3]])

    def test_transcription_is_visible_without_closing_images(self):
        self.mark(1, 2)
        self.mark(3, 8, '--scope', 'transcription')
        self.mark(6, 9, '--scope', 'transcription', reader='ReaderB')
        q = self.query_name('Villazul')
        self.assertEqual([(r['image_from'], r['image_to'], r['scope']) for r in q['transcriptions']],
                         [(3, 8, 'transcription'), (6, 9, 'transcription')])
        self.assertEqual(q['covered'], [[1, 2]])
        self.assertEqual(q['unread'], [[3, 30]])
        self.assertEqual(q['double_read'], [])
        self.assertEqual(q['crops'], [])
        self.assertEqual(q['targeted'], [])
        self.mark(3, 6, reader='ReaderC')
        q = self.query()
        self.assertEqual(q['covered'], [[1, 6]])
        self.assertEqual(q['unread'], [[7, 30]])
        self.assertEqual(q['double_read'], [])
        self.assertEqual(len(q['transcriptions']), 2)
        self.mark(5, 6, reader='ReaderD')
        self.assertEqual(self.query()['double_read'], [[5, 6]])

    def test_transcriptions_bound_known_unread_range_but_not_unknown_tail(self):
        self.mark(10, 19, '--scope', 'transcription')
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(L.main(['--ledger', str(self.path), 'query', '--ark', 'ark:/fake/register-A']), 0)
        q = json.loads(out.getvalue())
        self.assertEqual(q['covered'], [])
        self.assertEqual(q['unread'], [[1, 19]])
        self.assertTrue(q['unknown_tail'])

    def resume(self, total=None, *flags):
        options = ['--total', str(total)] if total is not None else []
        with redirect_stdout(io.StringIO()) as out:
            code = L.main(['--ledger', str(self.path), 'query', '--ark', 'ark:/fake/register-A',
                           '--resume', *options, *flags])
        self.assertEqual(code, 0)
        return json.loads(out.getvalue())

    def test_resume_splits_unread_by_transcription_not_crops_or_targeted(self):
        self.mark(3, 8, '--scope', 'transcription')
        self.mark(6, 10, '--scope', 'transcription', reader='ReaderB')
        self.mark(3, 6)
        self.mark(9, 9, reader='ReaderB')
        self.mark(11, 11, '--scope', 'crop')
        self.mark(12, 12, '--scope', 'targeted:Villazul')
        before = self.path.read_bytes()
        q = self.resume(15, '--name', 'Quirell')
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(q['covered'], [[3, 6], [9, 9]])
        self.assertEqual(q['double_read'], [])
        self.assertEqual(q['resume'], {
            'pending_visual_after_transcription': [[7, 8], [10, 10]],
            'no_full_read_or_transcription': [[1, 2], [11, 15]],
        })
        q.pop('resume')
        with redirect_stdout(io.StringIO()) as out:
            L.main(['--ledger', str(self.path), 'query', '--ark', 'ark:/fake/register-A',
                    '--total', '15', '--name', 'Quirell'])
        self.assertEqual(q, json.loads(out.getvalue()))
        self.assertNotIn('resume', self.query())

    def test_resume_keeps_unknown_tail_and_does_not_expand_large_ranges(self):
        n = 10**12
        self.assertEqual(self.resume()['resume'], {
            'pending_visual_after_transcription': [], 'no_full_read_or_transcription': [],
        })
        self.mark(n - 3, n, '--scope', 'transcription')
        self.mark(n - 2, n - 2)
        q = self.resume()
        self.assertTrue(q['unknown_tail'])
        self.assertIsNone(q['total'])
        self.assertEqual(q['resume'], {
            'pending_visual_after_transcription': [[n - 3, n - 3], [n - 1, n]],
            'no_full_read_or_transcription': [[1, n - 4]],
        })
        q = self.resume(n + 5)
        self.assertFalse(q['unknown_tail'])
        self.assertEqual(q['resume']['no_full_read_or_transcription'], [[1, n - 4], [n + 1, n + 5]])

    def handoff(self, first, last, *flags, ark='ark:/fake/register-A'):
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(L.main(['--ledger', str(self.path), 'query', '--ark', ark,
                                     '--resume-range', str(first), str(last), *flags]), 0)
        return json.loads(out.getvalue())

    def test_bounded_handoff_clips_every_group_and_uses_first_unread(self):
        self.mark(1, 6)
        self.mark(9, 10)
        self.mark(8, 13, '--scope', 'transcription')
        self.mark(7, 7, '--scope', 'crop')
        before = self.path.read_bytes()
        self.assertEqual(self.handoff(5, 12), {
            'range': [5, 12], 'covered': [[5, 6], [9, 10]],
            'pending_visual_after_transcription': [[8, 8], [11, 12]],
            'no_full_read_or_transcription': [[7, 7]], 'next_visual_image': 7,
        })
        self.assertEqual(self.handoff(9, 10)['next_visual_image'], None)
        self.assertEqual(self.handoff(8, 8)['next_visual_image'], 8)
        self.assertEqual(self.path.read_bytes(), before)

    def test_bounded_handoff_never_guesses_tail_or_uses_other_ark(self):
        self.mark(1, 4)
        for args in (['--ark', 'ark:/fake/register-A', '--resume-range', '3', '5'],
                     ['--ark', 'ark:/fake/register-A', '--resume-range', '4', '3'],
                     ['--ark', 'ark:/fake/register-A', '--resume-range', '0', '4'],
                     ['--ark', 'ark:/fake/register-A', '--resume-range', '3', '5', '--total', '4'],
                     ['--ark', 'ark:/fake/register-A', '--resume', '--resume-range', '3', '4'],
                     ['--ark', 'ark:/fake/register-A', '--name', 'Inventado', '--resume-range', '3', '4'],
                     ['--ark', 'ark:/fake/register-B', '--resume-range', '3', '4']):
            with self.subTest(args=args), redirect_stdout(io.StringIO()) as out, \
                 redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit) as exc:
                L.main(['--ledger', str(self.path), 'query', *args])
            self.assertEqual(exc.exception.code, 2)
            self.assertEqual(out.getvalue(), '')
            self.assertNotIn('ark:/fake', err.getvalue())
        other = self.handoff(3, 4, '--total', '6', ark='ark:/fake/register-B')
        self.assertEqual(other['covered'], [])
        self.assertEqual(other['no_full_read_or_transcription'], [[3, 4]])
        self.assertEqual(other['next_visual_image'], 3)
        self.assertEqual(self.handoff(3, 5, '--total', '5')['no_full_read_or_transcription'], [[5, 5]])

    def test_a_reading_with_no_scope_is_full(self):
        self.mark(1, 10)
        self.mark(11, 20, '--scope', 'full')
        q = self.query()
        self.assertEqual(q['covered'], [[1, 20]])
        self.assertEqual(q['targeted'], [])
        self.assertNotIn('transcriptions', q)
        self.assertEqual({m['scope'] for m in q['rows']}, {'full'})

    def test_an_old_file_without_the_scope_column_keeps_its_rows_when_a_scope_is_added(self):
        self.mark(1, 10)
        header = self.path.read_text(encoding='utf-8').splitlines()[0]
        self.assertNotIn('scope', header.split('\t'))
        self.mark(11, 20, '--scope', 'targeted:Harlo')
        lines = self.path.read_text(encoding='utf-8').splitlines()
        self.assertEqual(lines[0].split('\t')[-1], 'scope')
        self.assertEqual(len(lines), 3)
        self.mark(21, 25)  # a later full mark keeps the column and the targeted row
        self.assertEqual(self.query()['covered'], [[1, 10], [21, 25]])
        self.assertEqual(len(self.query()['targeted']), 1)

    def test_a_scope_that_is_neither_full_nor_a_named_target_is_refused(self):
        for bad in ('targeted:', 'targeted:   ', 'partial', ''):
            with self.subTest(bad=bad), redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as cm:
                    self.mark(1, 2, '--scope', bad)
                self.assertEqual(cm.exception.code, 2)
        self.assertFalse(self.path.exists())

    def test_a_targeted_reading_still_bounds_the_total(self):
        self.mark(1, 40, '--scope', 'targeted:Harlo')
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            self.query()

    def query_name(self, name):
        out = io.StringIO()
        with redirect_stdout(out):
            L.main(['--ledger', str(self.path), 'query', '--ark', 'ark:/fake/register-A', '--total', '30',
                    '--name', name])
        return json.loads(out.getvalue())

    def test_query_name_lists_only_the_targeted_of_that_name(self):
        self.mark(1, 10)
        self.mark(11, 20, '--scope', 'targeted:Quarvan Delmor')
        self.mark(21, 25, '--scope', 'targeted:Harlo')
        q = self.query_name('quarvan-delmor')
        self.assertEqual([(m['image_from'], m['scope']) for m in q['targeted']], [(11, 'targeted:quarvan-delmor')])
        self.assertEqual(len(q['rows']), 3)  # the rows and the coverage are not touched
        self.assertEqual(q['covered'], [[1, 10]])
        self.assertEqual(self.query_name('zorvel')['targeted'], [])  # a name nobody read is an empty answer

    def test_query_name_folds_like_a_scope(self):
        self.mark(11, 20, '--scope', 'targeted:Quarvan Delmor')
        self.assertEqual([m['scope'] for m in self.query_name('Quarvan Delmor')['targeted']],
                         ['targeted:quarvan-delmor'])

    def test_query_name_without_a_slug_is_refused(self):
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as cm:
            self.query_name('...')
        self.assertEqual(cm.exception.code, 2)


class ReadingIndexTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'shared.tsv'

    def cli(self, *args, lanes=''):
        out = io.StringIO()
        with redirect_stdout(out):
            code = L.main(['--ledger', str(self.path), '--ledger-dir', lanes, *args])
        self.assertEqual(code, 0)
        return out.getvalue()

    def mark(self, start=1, end=15, reader='ReaderA', ark='ark:/fake/register-A', result='negative', lanes=''):
        self.cli('mark', '--ark', ark, '--image-from', str(start), '--image-to', str(end),
                 '--reader', reader, '--date', '2026-11-01', '--result', result,
                 '--ref', 'invented-note.txt', lanes=lanes)

    def query(self, *args, ark='ark:/fake/register-A', lanes=''):
        return json.loads(self.cli('query', '--ark', ark, *args, lanes=lanes))

    def test_holes_and_exact_source(self):
        self.mark()
        self.mark(17, 19, result='found')
        self.mark(16, 30, ark='ark:/fake/register-B')
        q = self.query('--total', '30')
        self.assertEqual(q['covered'], [[1, 15], [17, 19]])
        self.assertEqual(q['unread'], [[16, 16], [20, 30]])
        self.assertEqual(q['total'], 30)
        self.assertFalse(q['unknown_tail'])
        self.assertEqual(len(q['rows']), 2)

    def test_independent_readings_preserved_with_overlap(self):
        self.mark(5, 10)
        self.mark(8, 12, reader='ReaderB', result='partial')
        q = self.query()
        self.assertEqual(q['double_read'], [[8, 10]])
        self.assertEqual(q['covered'], [[5, 12]])
        self.assertEqual(q['unread'], [[1, 4]])
        self.assertIsNone(q['total'])
        self.assertTrue(q['unknown_tail'])
        self.assertEqual([(r['reader'], r['image_from'], r['image_to'], r['result']) for r in q['rows']],
                         [('ReaderA', 5, 10, 'negative'), ('ReaderB', 8, 12, 'partial')])
        self.assertEqual(q['rows'][0]['ref'], 'invented-note.txt')
        self.assertEqual(q['rows'][0]['date'], '2026-11-01')
        self.mark(6, 9)  # the same reader twice is not a second independent reader
        self.assertEqual(self.query()['double_read'], [[8, 10]])

    def test_empty_unknown_tail_and_large_ranges(self):
        self.assertEqual(self.query()['unread'], [])
        self.assertTrue(self.query()['unknown_tail'])
        self.assertEqual(self.query('--total', '30')['unread'], [[1, 30]])
        self.mark(1, 10**12)
        self.assertEqual(self.query()['covered'], [[1, 10**12]])

    def test_invalid_marks_exit_2_without_changing_file(self):
        self.mark()
        before = self.path.read_bytes()
        for flag, value in [('--image-from', '0'), ('--image-to', '0'), ('--image-from', '16'),
                            ('--result', 'maybe'), ('--date', '2026-02-30'), ('--reader', '  '),
                            ('--ark', ''), ('--image-to', '-1')]:
            args = ['mark', '--ark', 'ark:/fake/register-A', '--image-from', '1', '--image-to', '15',
                    '--reader', 'ReaderA', '--date', '2026-11-01', '--result', 'negative', '--ref', 'fake']
            args[args.index(flag) + 1] = value
            with self.subTest(flag=flag, value=value), redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as exc:
                    self.cli(*args)
                self.assertEqual(exc.exception.code, 2)
                self.assertEqual(self.path.read_bytes(), before)

    def test_total_cannot_hide_logged_images(self):
        self.mark()
        for total in ('0', '-1', '14'):
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as exc:
                self.query('--total', total)
            self.assertEqual(exc.exception.code, 2)

    def test_legacy_rows_and_lane_files_share_one_index(self):
        self.path.write_text('\t'.join(L.COLUMNS[:-1]) + '\n' +
                             'fake\tFake\tfake\tfake query\t2026-01-01\tnone\t\tlane-old\n')
        self.mark()
        lanes = str(Path(self.tmp.name) / 'lanes')
        self.mark(17, 19, reader='ReaderB', lanes=lanes)
        self.cli('add', '--person', 'fake2', '--source', 'fake', '--query', 'new query', '--result', 'hit')
        self.assertEqual(self.query('--total', '30', lanes=lanes)['unread'], [[16, 16], [20, 30]])
        self.assertIn('rows\t2', self.cli('stats', lanes=lanes))
        self.assertIn('new query', self.cli('check', '--query', 'new query'))
        self.assertEqual(len(L.read_rows(str(self.path))), 3)
        self.assertEqual(len(L.find(L.read_rows(str(self.path)))), 2)
        self.assertTrue((Path(lanes) / 'readerb.tsv').exists())

    def test_invalid_mark_creates_no_ledger_or_lock(self):
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as exc:
            self.mark(0, 15)
        self.assertEqual(exc.exception.code, 2)
        self.assertEqual(list(self.path.parent.iterdir()), [])

    def test_shared_ledger_inside_lane_directory_is_read_once(self):
        self.mark(1, 5)
        self.cli('add', '--person', 'fake', '--source', 'fake', '--query', 'fake', '--result', 'none')
        self.mark(3, 7, reader='ReaderB', lanes=str(self.path.parent))
        alias = self.path.parent / 'lane-alias'
        alias.symlink_to(self.path.parent, target_is_directory=True)
        for lanes in (self.path.parent, alias):
            with self.subTest(lanes=lanes):
                q = self.query(lanes=str(lanes))
                self.assertEqual([r['reader'] for r in q['rows']], ['ReaderA', 'ReaderB'])
                self.assertEqual(q['covered'], [[1, 7]])
                self.assertEqual(q['double_read'], [[3, 5]])
                self.assertIn('rows\t1\n', self.cli('stats', lanes=str(lanes)))

    def test_identical_rows_in_separate_lane_files_are_preserved(self):
        self.mark(1, 5)
        lanes = self.path.parent / 'lanes'
        lanes.mkdir()
        (lanes / 'copy.tsv').write_bytes(self.path.read_bytes())
        q = self.query(lanes=str(lanes))
        self.assertEqual(len(q['rows']), 2)
        self.assertEqual(q['rows'][0], q['rows'][1])
        self.assertEqual(q['double_read'], [])

    def test_launcher_help_and_query(self):
        launcher = str(Path(L.__file__).with_name('gwt-ledger'))
        help_run = subprocess.run([sys.executable, launcher, 'query', '--help'],
                                  capture_output=True, text=True, check=False)
        self.assertEqual(help_run.returncode, 0)
        self.assertIn('--total', help_run.stdout)
        self.assertIn('unknown', help_run.stdout)
        self.mark()
        result = subprocess.run([sys.executable, launcher, '--ledger', str(self.path), '--ledger-dir', '',
                                 'query', '--ark', 'ark:/fake/register-A'],
                                capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(json.loads(result.stdout)['unknown_tail'])

    def test_failed_replace_leaves_old_file_and_no_temp(self):
        self.mark()
        before = self.path.read_bytes()
        with patch.object(L.os, 'replace', side_effect=OSError('invented write failure')), \
                redirect_stderr(io.StringIO()):
            code = L.main(['--ledger', str(self.path), 'mark', '--ark', 'ark:/fake/register-A',
                           '--image-from', '16', '--image-to', '19', '--reader', 'ReaderB',
                           '--result', 'negative', '--ref', 'fake'])
        self.assertEqual(code, 2)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(sorted(p.name for p in self.path.parent.iterdir()), ['shared.tsv', 'shared.tsv.lock'])

    def test_both_writers_hold_sidecar_lock_through_read_and_replace(self):
        real_flock, real_read, real_replace = L.fcntl.flock, L.read_rows, L.os.replace
        held = []

        lock_path = Path(str(self.path) + '.lock')

        def flock(file, operation):
            # The sidecar is opened with os.fdopen, so file.name is an int; compare the inode.
            self.assertIsInstance(file.name, int)
            self.assertEqual((os.fstat(file.fileno()).st_dev, os.fstat(file.fileno()).st_ino),
                             (lock_path.stat().st_dev, lock_path.stat().st_ino))
            if operation == L.fcntl.LOCK_EX:
                held.append(True)
            elif operation == L.fcntl.LOCK_UN:
                held.pop()
            real_flock(file, operation)

        def read(path):
            self.assertEqual(held, [True], 'read-modify-write must start under the lock')
            return real_read(path)

        def replace(src, dst):
            self.assertEqual(held, [True], 'lock must survive the rename')
            self.assertEqual(Path(src).parent, self.path.parent)
            real_replace(src, dst)

        with patch.object(L.fcntl, 'flock', side_effect=flock), patch.object(L, 'read_rows', side_effect=read), \
                patch.object(L.os, 'replace', side_effect=replace):
            self.mark()
            self.cli('add', '--person', 'fake', '--source', 'fake', '--query', 'fake', '--result', 'none')
        self.assertEqual(held, [])

    def test_concurrent_search_and_reading_writers_preserve_all_rows(self):
        script = '''import sys
import gwt_ledger as L
for i in range(12):
    if int(sys.argv[2]) % 2:
        L.main(['--ledger', sys.argv[1], 'add', '--person', 'fake', '--source', 'fake', '--query', sys.argv[2]+' '+str(i), '--result', 'none', '--agent', 'writer'+sys.argv[2]])
    else:
        L.main(['--ledger', sys.argv[1], 'mark', '--ark', 'ark:/fake/register-A', '--image-from', str(i+1), '--image-to', str(i+1), '--reader', 'Reader'+sys.argv[2], '--result', 'negative', '--ref', 'fake'])
'''
        procs = [subprocess.Popen([sys.executable, '-c', script, str(self.path), str(i)],
                                  env={**os.environ, 'PYTHONPATH': str(Path(L.__file__).parent)}) for i in range(8)]
        self.assertEqual([p.wait(timeout=30) for p in procs], [0]*8)
        self.assertEqual(len(L.read_rows(str(self.path))), 96)
        q = self.query()
        self.assertEqual(len(q['rows']), 48)
        self.assertEqual(q['double_read'], [[1, 12]])
        self.assertIn('rows\t48', self.cli('stats'))


if __name__ == '__main__':
    unittest.main()
