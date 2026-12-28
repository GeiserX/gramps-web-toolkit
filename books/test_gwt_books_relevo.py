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

    def test_the_letter_block_is_located(self):
        self.run_books('letter', '--book', 'DEMO-IDX', '--letter', 'J', '--image', '30')
        self.run_books('letter', '--book', 'DEMO-IDX', '--letter', 'M', '--image', '42')
        self.assertIn('image 30 to image 42', self.run_books('letter', '--book', 'DEMO-IDX', '--letter', 'j')[1])
        code, out = self.run_books('letter', '--book', 'DEMO-IDX', '--letter', 'L')
        self.assertEqual(code, 1)
        self.assertIn('from image 30 (where J starts) to image 42', out)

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
