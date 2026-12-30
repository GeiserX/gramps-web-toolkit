"""gwt-books: direction, missing years, letter blocks, relevo page and index map. Everything here is invented."""
import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

import gwt_books as B


class Relevo(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.log = os.path.join(self.dir.name, 'libros.tsv')

    def run_books(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = B.main(['--log', self.log, *argv])
        return code, out.getvalue() + err.getvalue()

    def add(self, image, date):
        self.run_books('add', '--book', 'DEMO-209/3', '--image', str(image), '--date', date)

    def test_a_log_kept_with_the_names_a_lane_writes_is_read(self):
        """Un registro que un lector lleva a mano dice libro, vista, año y notas: es el mismo registro."""
        with open(self.log, 'w', encoding='utf-8') as fh:
            fh.write('libro\tvista\tanio\tnotas\nDEMO-209/3\t10\t1760-01\tprimer folio\n')
        code, out = self.run_books('read-so-far', '--book', 'DEMO-209/3')
        self.assertIn('last view read: image 10', out)

    def test_a_year_column_with_an_accent_is_the_date(self):
        """El registro dice año con tilde: el nombre se pliega antes de buscarlo, así que la tilde no lo esconde."""
        with open(self.log, 'w', encoding='utf-8') as fh:
            fh.write('libro\tvista\taño\tnotas\nDEMO-209/3\t10\t1760-01\tprimer folio\n')
        code, out = self.run_books('read-so-far', '--book', 'DEMO-209/3')
        self.assertIn('last view read: image 10 (1760-01', out)

    def test_a_table_of_acts_is_not_a_log_of_views(self):
        """Una tabla de actas dice lo que contiene un acta, no qué imagen se leyó: se dice, no se adivina."""
        with open(self.log, 'w', encoding='utf-8') as fh:
            fh.write('vista\tanio\ttipo\tesposo\tesposa\tveredicto\nv0001\t1709\tboda\tAna\tLuis\tSI\n')
        with self.assertRaises(SystemExit) as caught:
            self.run_books('read-so-far', '--book', 'DEMO-209/3')
        self.assertIn('this is a table of acts, not a log of views', str(caught.exception))

    def test_a_descending_book_is_navigated_backwards(self):
        self.add(10, '1760')
        self.add(50, '1720')
        self.assertIn('dates go backwards', self.run_books('next', '--book', 'DEMO-209/3', '--target', '1740')[1])
        self.run_books('direction', '--book', 'DEMO-209/3', 'descending')
        code, out = self.run_books('next', '--book', 'DEMO-209/3', '--target', '1740')
        self.assertEqual(code, 0)
        self.assertIn('open image 30', out)
        self.assertIn('open image 75', self.run_books('next', '--book', 'DEMO-209/3', '--target', '1700',
                                                      '--total', '100')[1])

    def test_a_declared_missing_year_is_never_suggested(self):
        self.add(10, '1750')
        self.add(50, '1770')
        self.run_books('missing', '--book', 'DEMO-209/3', '--years', '1759,1762-1763')
        for command in ('next', 'status'):
            code, out = self.run_books(command, '--book', 'DEMO-209/3', '--target', '1762')
            self.assertEqual(code, 1)
            self.assertIn('1762-1763 (declared missing)', out)
        self.assertIn('declared missing', self.run_books('read-so-far', '--book', 'DEMO-209/3')[1])
        self.assertEqual(self.run_books('next', '--book', 'DEMO-209/3', '--target', '1760')[0], 0)

    def test_a_second_different_date_for_the_same_image_is_named(self):
        """A landmark is what an image shows: two dates for one image mean one reading is wrong, and it is said."""
        self.add(10, '1750-01-01')
        code, out = self.run_books('add', '--book', 'DEMO-209/3', '--image', '10', '--date', '1750-01-01')
        self.assertNotIn('one of the two is wrong', out)
        code, out = self.run_books('add', '--book', 'DEMO-209/3', '--image', '10', '--date', '1750-02-02')
        self.assertIn('image 10 was recorded as 1750-01-01', out)
        self.assertIn('one of the two is wrong', out)
    def test_a_merge_carries_what_the_logs_keep_beside_them(self):
        """A book read downwards stays downwards after a merge, with its size and the years declared missing: the
        sidecars beside each log travel with the rows, which the merged file alone cannot hold."""
        with tempfile.TemporaryDirectory() as one, tempfile.TemporaryDirectory() as two, tempfile.TemporaryDirectory() as out:
            first, second = os.path.join(one, 'log.tsv'), os.path.join(two, 'log.tsv')
            merged = os.path.join(out, 'log.tsv')
            for path, image, date in ((first, '40', '1791-03-04'), (second, '39', '1793-07-19')):
                self.assertEqual(B.main(['--log', path, 'add', '--book', 'B1', '--image', image, '--date', date]), 0)
            self.assertEqual(B.main(['--log', first, 'direction', '--book', 'B1', 'descending']), 0)
            self.assertEqual(B.main(['--log', first, 'total', '--book', 'B1', '--total', '50']), 0)
            self.assertEqual(B.main(['--log', first, 'missing', '--book', 'B1', '--years', '1792']), 0)
            self.assertEqual(B.main(['--log', merged, 'merge', '--out', merged, first, second]), 0)
            out_text = io.StringIO()
            with redirect_stdout(out_text):
                B.main(['--log', merged, 'relevo', '--book', 'B1'])
            page = out_text.getvalue()
            self.assertIn('Direction: descending', page)
            self.assertIn('(1-50)', page)
            self.assertIn('1792', page)

    def test_a_second_merge_into_one_log_neither_repeats_nor_overwrites(self):
        """Merging twice into the same output keeps one note per criterion, and what the output already said wins."""
        with tempfile.TemporaryDirectory() as one, tempfile.TemporaryDirectory() as two, tempfile.TemporaryDirectory() as out:
            first, second = os.path.join(one, 'log.tsv'), os.path.join(two, 'log.tsv')
            merged = os.path.join(out, 'log.tsv')
            for path, image, date in ((first, '40', '1791-03-04'), (second, '39', '1793-07-19')):
                self.assertEqual(B.main(['--log', path, 'add', '--book', 'B1', '--image', image, '--date', date]), 0)
            self.assertEqual(B.main(['--log', merged, 'merge', '--out', merged, first, second]), 0)
            self.assertEqual(B.main(['--log', merged, 'direction', '--book', 'B1', 'ascending']), 0)
            self.assertEqual(B.main(['--log', first, 'direction', '--book', 'B1', 'descending']), 0)
            err = io.StringIO()
            with redirect_stderr(err):
                code = B.main(['--log', merged, 'merge', '--out', merged, first, second])
            self.assertEqual(code, 0)
            self.assertIn('disagree on direction', err.getvalue())
            with open(os.path.join(out, 'notas.tsv'), encoding='utf-8') as fh:
                rows = [line.split('\t') for line in fh.read().splitlines()]
            directions = [r[2] for r in rows if r[1] == 'direction']
            self.assertEqual(directions, ['ascending'], 'the output keeps what it already said, and says it once')
            # a book the merge does not touch keeps what the output already said about it
            self.assertEqual(B.main(['--log', merged, 'direction', '--book', 'B2', 'descending']), 0)
            # and a correction made in the output after a merge is the one that holds, not the first one ever written
            self.assertEqual(B.main(['--log', merged, 'direction', '--book', 'B1', 'descending']), 0)
            self.assertEqual(B.main(['--log', merged, 'merge', '--out', merged, first, second]), 0)
            with open(os.path.join(out, 'notas.tsv'), encoding='utf-8') as fh:
                kept = [line.split('\t') for line in fh.read().splitlines()]
            self.assertIn(['B2', 'direction', 'descending', kept[0][3]], kept)
            b1 = [r[2] for r in kept if r[0] == 'B1' and r[1] == 'direction']
            self.assertEqual(b1, ['descending'], 'the correction in the output survives a later merge')
    def test_a_letter_recorded_twice_at_two_images_is_named(self):
        """The start of a letter block is one fact: a second, different image means one of the readings is wrong."""
        self.run_books('letter', '--book', 'DEMO-IDX', '--letter', 'J', '--image', '30')
        code, out = self.run_books('letter', '--book', 'DEMO-IDX', '--letter', 'J', '--image', '30')
        self.assertNotIn('one of the two is wrong', out)
        code, out = self.run_books('letter', '--book', 'DEMO-IDX', '--letter', 'J', '--image', '42')
        self.assertIn('letter J was recorded at image 30', out)
    def test_a_book_size_recorded_twice_with_two_numbers_is_named(self):
        """The size of a book is one fact: recording a different one moves the end of the book, so it is said."""
        self.add(10, '1750-01-01')
        code, out = self.run_books('total', '--book', 'DEMO-209/3', '--total', '50')
        self.assertNotIn('one of the two is wrong', out)
        code, out = self.run_books('total', '--book', 'DEMO-209/3', '--total', '50')
        self.assertNotIn('one of the two is wrong', out)
        code, out = self.run_books('total', '--book', 'DEMO-209/3', '--total', '80')
        self.assertIn('was recorded as 50 images', out)
        self.assertIn('one of the two is wrong', out)

    def test_the_letter_block_is_located(self):
        self.run_books('letter', '--book', 'DEMO-IDX', '--letter', 'J', '--image', '30')
        self.run_books('letter', '--book', 'DEMO-IDX', '--letter', 'M', '--image', '42')
        self.assertIn('image 30 to image 42', self.run_books('letter', '--book', 'DEMO-IDX', '--letter', 'j')[1])
        code, out = self.run_books('letter', '--book', 'DEMO-IDX', '--letter', 'L')
        self.assertEqual(code, 1)
        self.assertIn('from image 30 (where J starts) to image 42', out)

    def test_the_letter_block_is_located_in_a_book_read_downwards(self):
        """In a downward index a later letter sits at a lower image: the block is looked for going down, not up."""
        self.run_books('direction', '--book', 'DEMO-IDX', 'descending')
        self.run_books('letter', '--book', 'DEMO-IDX', '--letter', 'J', '--image', '42')
        self.run_books('letter', '--book', 'DEMO-IDX', '--letter', 'M', '--image', '30')
        code, out = self.run_books('letter', '--book', 'DEMO-IDX', '--letter', 'L')
        self.assertEqual(code, 1)
        self.assertIn('look from image 42 (where J starts) down to image 30 (where M starts)', out)
        self.assertNotIn('to image 30 (where M starts)', out.split('look')[0])

    def test_the_ends_of_a_downward_index_are_the_books_own_ends(self):
        """With no earlier letter the search runs past the last image; with no later one, down to the first image."""
        self.run_books('direction', '--book', 'DEMO-IDX', 'descending')
        self.run_books('letter', '--book', 'DEMO-IDX', '--letter', 'J', '--image', '42')
        self.run_books('letter', '--book', 'DEMO-IDX', '--letter', 'M', '--image', '30')
        code, out = self.run_books('letter', '--book', 'DEMO-IDX', '--letter', 'C')
        self.assertEqual(code, 1)
        self.assertIn('look from image 42 (where J starts) to the end of the book', out)
        self.assertNotIn('from the first image', out)
        code, out = self.run_books('letter', '--book', 'DEMO-IDX', '--letter', 'P')
        self.assertEqual(code, 1)
        self.assertIn('look from image 30 (where M starts) down to the first image', out)

    def test_the_relevo_page(self):
        self.add(2, '1750')
        self.add(3, '1751')
        self.add(6, '1740')
        self.run_books('sought', '--book', 'DEMO-209/3', 'a baptism of 1745')
        code, out = self.run_books('relevo', '--book', 'DEMO-209/3', '--total', '8')
        self.assertEqual(code, 0)
        for text in ('Last view: image 6', '(1-8): 1, 4-5, 7-8', 'from image 3', '- a baptism of 1745'):
            self.assertIn(text, out)

    def test_the_index_map_says_unknown_rather_than_no_index(self):
        path = os.path.join(self.dir.name, 'indices.tsv')
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write('\t'.join(B.INDEX_COLUMNS) + '\n' +
                     'San Demo\tmatrimonios\t1700\t1750\tindex\tnombre\tDEMO-1\t2026-01-01\n')
        code, out = self.run_books('indices', '--parish', 'san demo', '--year', '1710', '--map', path)
        self.assertEqual(code, 0)
        self.assertIn('DEMO-1', out)
        code, out = self.run_books('indices', '--parish', 'San Demo', '--year', '1800', '--map', path)
        self.assertEqual(code, 1)
        self.assertIn('unknown', out)


if __name__ == '__main__':
    unittest.main()
