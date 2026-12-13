"""Offline tests of what a ledger write keeps and refuses. Every person, source and reader below is invented."""
import collections
import io
import os
from pathlib import Path
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

import gwt_ledger as L


class WriteRulesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name).resolve() / 'buscado.tsv'

    def cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = L.main(['--ledger', str(self.path), '--ledger-dir', '', *args])
        return code, out.getvalue(), err.getvalue()

    def add(self, query='Quarvan Delmor bautismo 1850', result='hit', person='xp-201'):
        return self.cli('add', '--person', person, '--source', 'archivo-quarvan', '--query', query,
                        '--result', result, '--date', '2026-12-01', '--agent', 'lane-a', '--new-source')

    @unittest.skipIf(os.geteuid() == 0, 'root writes a read-only file')
    def test_a_read_only_ledger_is_not_replaced(self):
        self.assertEqual(self.add()[0], 0)
        self.path.chmod(0o400)
        self.addCleanup(self.path.chmod, 0o600)
        before = self.path.read_bytes()
        code, _, err = self.add(query='Quarvan Delmor boda 1875')
        self.assertEqual(code, 2, err)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(list(self.path.parent.glob('.gwt-ledger-*.tmp')), [])

    def test_ten_cell_rows_under_a_legacy_header_are_kept_and_the_header_upgraded(self):
        for header in (L.LEGACY_COLUMNS[:-1], L.LEGACY_COLUMNS):
            with self.subTest(width=len(header)):
                self.path.write_text('\t'.join(header) + '\n' +
                                     'xp-210\tXP\tarchivo-quarvan\told\t2026-01-01\tnone\t\tlane\n' +
                                     'xp-211\tXP\tarchivo-quarvan\tnewer\t2026-01-02\tnone\t\tlane\t\tcontrol-run-7\n')
                self.assertEqual(self.add()[0], 0)
                rows = self.path.read_text().splitlines()
                self.assertEqual(rows[0].split('\t'), list(L.COLUMNS))
                self.assertEqual(rows[2].split('\t')[-1], 'control-run-7')
                self.assertEqual(len(rows), 4)

    def test_stored_cells_are_written_back_as_read_so_a_void_still_names_its_row(self):
        hand = 'xp-220\tXP\tarchivo-quarvan\tquarvan bautismo\t2026-01-01\thit\tnota.txt \tlane\t\tcontrol-1'
        self.path.write_text('\t'.join(L.COLUMNS) + '\n' + hand + '\n')
        code, _, err = self.cli('void', '--person', 'xp-220', '--source', 'archivo-quarvan',
                                '--query', 'quarvan bautismo', '--reason', 'another person', '--new-source')
        self.assertEqual(code, 0, err)
        self.assertEqual(self.path.read_text().splitlines()[1], hand)  # the trailing space stays
        code, out, _ = self.cli('check', '--person', 'xp-220', '--source', 'archivo-quarvan',
                                '--query', 'quarvan bautismo', '--new-source')
        self.assertEqual((code, out), (1, ''))  # the voided hit no longer counts

    def test_a_void_that_cannot_be_saved_prints_no_target(self):
        self.assertEqual(self.add()[0], 0)
        with patch.object(L, 'add_row', side_effect=OSError('invented: ledger is a symlink')):
            code, out, err = self.cli('void', '--person', 'xp-201', '--source', 'archivo-quarvan',
                                      '--query', 'Quarvan Delmor bautismo 1850', '--reason', 'wrong', '--new-source')
        self.assertEqual((code, out), (2, ''))
        self.assertIn('cannot write the void row', err)

    def test_variantes_counts_only_searches_that_ran(self):
        self.add(query='Quarvan bautismo', result='blocked', person='Quarvan Delmor')
        self.add(query='Quarvan boda', result='partial', person='Quarvan Delmor')
        code, out, _ = self.cli('variantes', '--name', 'Quarvan Delmor')
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines(), ['variant\thits\tsearches', 'quarvan boda\t0\t1'])

    def test_the_folder_is_synced_after_the_rename_and_a_failed_sync_says_the_rows_may_show(self):
        synced, real = [], L.os.fsync

        def fsync(fd):
            synced.append(L.stat.S_ISDIR(os.fstat(fd).st_mode))
            return real(fd)

        with patch.object(L.os, 'fsync', side_effect=fsync):
            self.assertEqual(self.add()[0], 0)
        self.assertEqual(synced, [False, True])  # the new file, then its folder after the rename

        def no_dir_sync(fd):
            if L.stat.S_ISDIR(os.fstat(fd).st_mode):
                raise OSError('invented: folder sync failed')
            return real(fd)

        with patch.object(L.os, 'fsync', side_effect=no_dir_sync):
            code, _, err = self.add(query='Quarvan Delmor boda 1875')
        self.assertEqual(code, 2)
        self.assertIn('may already show the new rows', err)
        self.assertIn('quarvan delmor boda 1875', self.path.read_text())

    def test_import_into_a_ledger_that_refuses_the_write_exits_2_and_prints_no_counts(self):
        self.path.write_text('\t'.join(L.COLUMNS + ('extra',)) + '\n')  # a header the writer will not discard
        before = self.path.read_bytes()
        src = Path(self.tmp.name) / 'old-log.tsv'
        src.write_text('who\twhere\twhat\toutcome\nxp-230\tarchivo-quarvan\tQuarvan bautismo\thit\n')
        code, out, err = self.cli('import-tsv', str(src), '--new-source',
                                  '--map', 'person_key=who,source=where,query=what,result=outcome')
        self.assertEqual((code, out), (2, ''))
        self.assertIn('cannot write', err)
        self.assertIn('unsupported ledger header', err)
        self.assertEqual(self.path.read_bytes(), before)

    def test_a_reader_with_no_key_is_refused_in_the_shared_ledger_too(self):
        for reader in ('---', '...'):
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as caught:
                self.cli('mark', '--ark', 'ark:/fake/register-A', '--image-from', '1', '--image-to', '2',
                         '--reader=' + reader, '--date', '2026-11-01', '--result', 'negative', '--ref', 'nota.txt')
            self.assertEqual(caught.exception.code, 2, reader)
        self.assertFalse(self.path.exists())


class ReaderCountTest(unittest.TestCase):
    def row(self, start, end, reader):
        return {'ark': 'ark:/fake/register-A', 'image_from': str(start), 'image_to': str(end), 'reader': reader,
                'date': '2026-11-01', 'result': 'negative', 'ref': 'nota.txt', 'scope': ''}

    def test_two_spellings_of_one_reader_are_one_reader(self):
        rows = [self.row(1, 5, 'Reader A'), self.row(1, 5, 'reader-a')]
        self.assertEqual(L.reading_coverage(rows, 'ark:/fake/register-A')['double_read'], [])
        rows.append(self.row(3, 4, 'Reader B'))
        self.assertEqual(L.reading_coverage(rows, 'ark:/fake/register-A')['double_read'], [[3, 4]])

    def test_the_sweep_counts_only_the_readers_an_endpoint_changes(self):
        rows = [self.row(i, i, 'reader-%d' % i) for i in range(1, 401)]
        seen = []

        class Counting(collections.Counter):
            def values(self):
                seen.append(len(self))
                return super().values()

        with patch.object(L.collections, 'Counter', Counting):
            result = L.reading_coverage(rows, 'ark:/fake/register-A')
        self.assertEqual((result['covered'], result['double_read']), ([[1, 400]], []))
        self.assertEqual(seen, [])  # no pass over every reader ever seen at each endpoint

    def test_a_stored_mark_whose_reader_has_no_key_is_refused_not_counted(self):
        rows = [self.row(1, 5, '---'), self.row(1, 5, '...')]
        with self.assertRaisesRegex(ValueError, 'invalid stored reading row'):
            L.reading_coverage(rows, 'ark:/fake/register-A')


if __name__ == '__main__':
    unittest.main()
