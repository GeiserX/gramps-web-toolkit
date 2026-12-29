import os, sys, tempfile, unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwt_coverage as c


class ServedPx(unittest.TestCase):
    def test_unreadable_ink_needs_the_width_read(self):
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, 'c.tsv')
            row = {'book': 'DEMO-1', 'result': 'ilegible-tinta'}
            with self.assertRaises(ValueError):
                c.add(path, row)
            self.assertFalse(os.path.exists(path))
            c.add(path, dict(row, served_px='3000'))
            self.assertEqual(c.read(path)[0]['served_px'], '3000')
