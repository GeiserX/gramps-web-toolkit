"""Tests for the handover page of a reader taking over a lane: `gwt-books relevo --all` and `--reader`.

Invented books, invented views, no network. Run: cd books && python3 -m unittest -v test_relevo_reader"""
import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout, redirect_stderr

import gwt_books as gb


class RelevoReader(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.log = os.path.join(self.dir.name, 'libros.tsv')

    def tearDown(self):
        self.dir.cleanup()

    def add(self, book, image, date, acts='', reader='', note=''):
        argv = ['--log', self.log, 'add', '--book', book, '--image', str(image), '--date', date,
                '--acts', acts, '--note', note]
        if reader:
            argv += ['--reader', reader]
        with redirect_stdout(io.StringIO()):
            self.assertEqual(gb.main(argv), 0)

    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = gb.main(['--log', self.log] + list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_a_reader_is_recorded_with_the_view(self):
        self.add('B1', 10, '1750-01-01', 'bautismos', reader='lane-a')
        with open(self.log, encoding='utf-8') as fh:
            rows = fh.read().splitlines()
        self.assertEqual(rows[0].split('\t')[-1], 'reader')
        self.assertEqual(rows[1].split('\t')[-1], 'lane-a')

    def test_the_handover_of_every_book_says_where_each_one_stopped(self):
        self.add('B1', 10, '1750-01-01', 'bautismos', reader='lane-a')
        self.add('B1', 11, '1750-02-01', 'bautismos', reader='lane-b')
        self.add('B2', 40, '1800-01-01', 'entierros', reader='lane-b')
        code, out, _err = self.run_cli('relevo', '--all')
        self.assertEqual(code, 0)
        lines = out.splitlines()
        self.assertEqual(lines[0], '# Relevo: 2 book(s)')
        self.assertEqual(lines[1], 'libro\tvistas\tultima_vista\tultima_fecha\tsiguiente\tbuscado')
        self.assertEqual(lines[2].split('\t')[:5], ['B1', '2', '11', '1750-02-01', '12'])
        self.assertEqual(lines[3].split('\t')[:5], ['B2', '1', '40', '1800-01-01', '41'])
        self.assertIn('# Relevo: B1', out)
        self.assertIn('# Relevo: B2', out)
        self.assertIn('Next view to open: image 12', out)
        self.assertIn('Last view: image 11 (1750-02-01, recorded', out)

    def test_the_page_of_one_reader_leaves_out_the_other_reader(self):
        self.add('B1', 10, '1750-01-01', reader='lane-a')
        self.add('B2', 40, '1800-01-01', reader='lane-b')
        code, out, _err = self.run_cli('relevo', '--all', '--reader', 'LANE-A')
        self.assertEqual(code, 0)
        self.assertIn('# Relevo: 1 book(s) read by LANE-A', out)
        self.assertIn('# Relevo: B1', out)
        self.assertNotIn('# Relevo: B2', out)
        self.assertIn(', by lane-a)', out)

    def test_an_unknown_reader_says_the_log_holds_no_views_of_theirs(self):
        self.add('B1', 10, '1750-01-01', reader='lane-a')
        code, out, err = self.run_cli('relevo', '--all', '--reader', 'lane-z')
        self.assertEqual(code, 1)
        self.assertIn('no views by lane-z', err)
        self.assertEqual(out, '')

    def test_a_book_with_no_views_says_there_is_nothing_to_hand_over(self):
        self.add('B1', 10, '1750-01-01')
        code, out, err = self.run_cli('relevo', '--book', 'B9')
        self.assertEqual(code, 1)
        self.assertIn('nothing to hand over', err)
        self.assertEqual(out, '')

    def cli(self, *argv):
        with redirect_stdout(io.StringIO()):
            self.assertEqual(gb.main(['--log', self.log] + list(argv)), 0)

    def test_a_book_read_downwards_opens_the_image_below_the_lowest_one_read(self):
        self.cli('direction', '--book', 'B1', 'descending')
        self.add('B1', 40, '1750-01-01', reader='lane-a')
        self.add('B1', 39, '1749-12-01', reader='lane-a')
        code, out, _err = self.run_cli('relevo', '--all')
        self.assertEqual(code, 0)
        self.assertIn('Last view: image 39', out)
        self.assertIn('Next view to open: image 38', out)
        self.assertNotIn('image 41', out)
        summary = out.splitlines()[2].split('\t')
        self.assertEqual(summary[:5], ['B1', '2', '39', '1749-12-01', '38'])

    def test_a_book_read_downwards_to_its_first_image_has_nowhere_to_go(self):
        self.cli('direction', '--book', 'B1', 'descending')
        self.add('B1', 1, '1700-01-01')
        code, out, _err = self.run_cli('relevo', '--all')
        self.assertEqual(code, 0)
        self.assertIn('reached the end of the book in this direction', out)
        self.assertNotIn('image 0', out)
        self.assertEqual(out.splitlines()[2].split('\t')[4], '-')

    def test_a_book_read_to_its_last_image_has_nowhere_to_go_either(self):
        self.cli('total', '--book', 'B1', '--total', '50')
        self.add('B1', 50, '1800-01-01')
        code, out, _err = self.run_cli('relevo', '--all')
        self.assertEqual(code, 0)
        self.assertIn('reached the end of the book in this direction', out)
        self.assertEqual(out.splitlines()[2].split('\t')[4], '-')

    def test_read_so_far_follows_the_direction_of_a_book_read_downwards(self):
        """The second reader of a descending book resumes below the lowest image read, never above it."""
        self.cli('direction', '--book', 'B1', 'descending')
        self.add('B1', 40, '1750-01-01', reader='lane-a')
        self.add('B1', 39, '1749-12-01', reader='lane-a')
        code, out, _err = self.run_cli('read-so-far', '--book', 'B1')
        self.assertEqual(code, 0)
        self.assertIn('last view read: image 39', out)
        self.assertIn('next view to open: image 38', out)
        self.assertNotIn('image 41', out)

    def test_read_so_far_says_the_reading_reached_the_end_of_a_downward_book(self):
        self.cli('direction', '--book', 'B1', 'descending')
        self.cli('total', '--book', 'B1', '--total', '3')
        self.add('B1', 3, '1750-01-01', reader='lane-a')
        self.add('B1', 1, '1749-12-01', reader='lane-a')
        code, out, _err = self.run_cli('read-so-far', '--book', 'B1')
        self.assertEqual(code, 0)
        self.assertIn('last view read: image 1', out)
        self.assertIn('next view to open: none, the reading reached the end of the book in this direction', out)
        self.assertNotIn('image 0', out)

    def test_relevo_needs_a_book_or_all(self):
        self.add('B1', 10, '1750-01-01')
        with self.assertRaises(SystemExit) as caught:
            self.run_cli('relevo')
        self.assertIn('--all', str(caught.exception))

    def test_an_old_log_without_the_reader_column_still_reads(self):
        with open(self.log, 'w', encoding='utf-8') as fh:
            fh.write('book\timage\tdate\tnote\tseen\nB1\t10\t1750-01-01\t\t2026-12-20\n')
        code, out, _err = self.run_cli('relevo', '--all')
        self.assertEqual(code, 0)
        self.assertIn('# Relevo: B1', out)
        self.assertNotIn(', by ', out)


if __name__ == '__main__':
    unittest.main()
