import tempfile
import unittest
from pathlib import Path

import gwt_clues as C


class AnnualList(unittest.TestCase):
    def add(self, path, **over):
        return C.add(path, dict(person='Zed Demo x Ana Demo', kind='Status-Animarum', book='DEMO list', image='3',
                                state='clue', **over))

    def test_it_is_kept_under_one_kind(self):
        with tempfile.TemporaryDirectory() as d:
            path = str(Path(d, 'c.tsv'))
            self.assertTrue(self.add(path))
            self.assertEqual(C.read(path)[0]['kind'], 'annual-list')

    def test_it_is_never_a_fact(self):
        with tempfile.TemporaryDirectory() as d:
            path = str(Path(d, 'c.tsv'))
            with self.assertRaises(ValueError):
                C.add(path, dict(person='Zed Demo', kind='lista-anual', book='DEMO list', image='3', state='fact'))
            self.assertEqual(C.read(path), [])


if __name__ == '__main__':
    unittest.main()
