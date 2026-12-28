"""gwt-books: the ranges a collection does not have, written on the catalogue sheet. Invented data only."""
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
import io

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwt_books as B

LOG = ('book\timage\tdate\tnote\n'
       'Bautismos 1701-1712 (Villa Brumazul)\t37\t1703-04-11\t\n'
       'Bautismos 1701-1712 (Villa Brumazul)\t52\t1704-01-09\t\n')
SHEET = ('book\tplace\tgaps\n'
         'Bautismos 1701-1712 (Villa Brumazul)\tVilla Brumazul\tmatrimonios 1726-1735; indices 1709-1830\n')


class GapsTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.log = os.path.join(self.dir.name, 'libros.tsv')
        self.sheet = os.path.join(self.dir.name, 'catalogo.tsv')
        with open(self.log, 'w', encoding='utf-8') as fh:
            fh.write(LOG)
        with open(self.sheet, 'w', encoding='utf-8') as fh:
            fh.write(SHEET)

    def run_books(self, *extra):
        buf = io.StringIO()
        with redirect_stdout(buf):
            B.main(['--log', self.log, *extra])
        return buf.getvalue()

    def test_the_sheet_names_the_ranges_the_collection_does_not_have(self):
        gaps = B.book_gaps(self.sheet)
        self.assertEqual(gaps['Bautismos 1701-1712 (Villa Brumazul)'], 'matrimonios 1726-1735; indices 1709-1830')

    def test_a_sheet_without_the_column_changes_nothing(self):
        plain = os.path.join(self.dir.name, 'sin.tsv')
        with open(plain, 'w', encoding='utf-8') as fh:
            fh.write('book\tplace\nBautismos 1701-1712 (Villa Brumazul)\tVilla Brumazul\n')
        self.assertEqual(B.book_gaps(plain), {})

    def test_the_listing_carries_the_gaps_only_when_the_sheet_has_them(self):
        self.assertNotIn('gaps', self.run_books('books'))
        out = self.run_books('books', '--books', self.sheet)
        self.assertIn('\tgaps', out)
        self.assertIn('matrimonios 1726-1735', out)

    def test_the_handover_page_says_what_the_collection_lacks(self):
        out = self.run_books('relevo', '--book', 'Bautismos 1701-1712 (Villa Brumazul)',
                             '--total', '240', '--books', self.sheet)
        self.assertIn('## Ranges the collection does not have', out)
        self.assertIn('matrimonios 1726-1735', out)


if __name__ == '__main__':
    unittest.main()
