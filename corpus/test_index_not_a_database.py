"""An index file that is not a SQLite database is bad input for every command that opens it: one line on stderr
and exit code 2, and the file is left as it was."""
import os, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwt_corpus as C
from test_gwt_corpus import Base, run

NOTES = b'these are my notes, not an index\n' * 40


class NotADatabase(unittest.TestCase):
    def setUp(self):
        self.dir = self.enterContext(tempfile.TemporaryDirectory())
        self.db = os.path.join(self.dir, 'notes.db')
        with open(self.db, 'wb') as f:
            f.write(NOTES)
        self.root = os.path.join(self.dir, 'root')
        os.mkdir(self.root)

    def refused(self, *argv):
        code, out, err = run(*argv)
        self.assertEqual((code, out), (C.EXIT_BAD, ''), err)
        self.assertEqual(len(err.splitlines()), 1, err)
        self.assertTrue(err.startswith('gwt-corpus: ' + self.db + ': the index cannot be read'), err)
        with open(self.db, 'rb') as f:
            self.assertEqual(f.read(), NOTES)

    def test_search(self):
        self.refused('search', '--db', self.db, 'olmedo')

    def test_update(self):
        self.refused('update', '--db', self.db, self.root)

    def test_sweep(self):
        names = os.path.join(self.dir, 'names.tsv')
        with open(names, 'w', encoding='utf-8') as f:
            f.write('key\tgiven\tsurname\nk1\tAna\tOlmedo\n')
        self.refused('sweep', '--db', self.db, '--names', names, '--control', 'Ana Olmedo')

    def test_exit_2_is_the_documented_code_for_bad_input(self):
        self.assertEqual(C.EXIT_BAD, 2)


class RealIndexStillWorks(Base):
    def test_a_real_index_is_still_searched(self):
        code, out, err = self.search('olmedo')
        self.assertIn(code, (0, 1), err)
        self.assertNotIn('cannot be read', err)


if __name__ == '__main__':
    unittest.main()
