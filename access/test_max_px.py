import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import gwt_access as A


class MaxPx(unittest.TestCase):
    def test_it_is_kept_and_an_older_map_still_loads(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d, 'access.tsv')
            path.write_text('archive\tkind\tnote\nDemo\tmunicipal\told\n')
            out = io.StringIO()
            with redirect_stdout(out):
                A.main(['--map', str(path), 'set', 'Demo', '--max-px', '600'])
                A.main(['--map', str(path), 'show', 'Demo'])
            self.assertIn('600', out.getvalue())
            self.assertIn('max_px', path.read_text().splitlines()[0])


if __name__ == '__main__':
    unittest.main()
