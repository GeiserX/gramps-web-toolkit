import tempfile
import unittest
from pathlib import Path

import gwt_coverage as C


class UnreadableInk(unittest.TestCase):
    def test_it_is_its_own_result(self):
        with tempfile.TemporaryDirectory() as d:
            path = str(Path(d, 'c.tsv'))
            C.main(['add', '--file', path, '--branch', 'DEMO', '--book', 'DEMO book', '--ark', 'a', '--images', '3',
                    '--years', '1800', '--place', 'Villa Demo', '--result', 'unreadable-ink', '--agent', 'x', '--served-px', '3000'])
            self.assertIn('\tilegible-tinta\t', Path(path).read_text())


if __name__ == '__main__':
    unittest.main()
