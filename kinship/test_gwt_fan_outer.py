"""gwt-fan --outer-from: colour only from a ring on (invented tree)."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwt_fan as F
from test_gwt_fan import build


class OuterFrom(unittest.TestCase):
    def run_fan(self, *extra):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'd.json')
            json.dump(build(), open(path, 'w'))
            out, table = os.path.join(d, 'o.svg'), os.path.join(d, 't.tsv')
            err = io.StringIO()
            with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                code = F.main(['--dump', path, '--root', 'I1', '--out', out, '--table', table, '--generations', '4', *extra])
            svg = open(out).read() if os.path.exists(out) else ''
            return code, svg, open(table).read() if os.path.exists(table) else '', err.getvalue()

    def test_default_keeps_every_label(self):
        code, svg, _, _ = self.run_fan()
        self.assertEqual(code, 0)
        self.assertIn('Tolle', svg)

    def test_ring_3_is_colour_only_from_3(self):
        code, svg, table, _ = self.run_fan('--outer-from', '3')
        self.assertEqual(code, 0)
        self.assertNotIn('Tolle', svg)
        self.assertIn('Tolle', table)

    def test_the_ring_before_keeps_its_text(self):
        _, svg, _, _ = self.run_fan('--outer-from', '3')
        self.assertIn('Nieto', svg)

    def test_ring_3_keeps_text_when_outer_from_is_4(self):
        _, svg, _, _ = self.run_fan('--outer-from', '4')
        self.assertIn('Tolle', svg)

    def test_the_cells_are_still_drawn(self):
        _, plain, _, _ = self.run_fan()
        _, quiet, _, _ = self.run_fan('--outer-from', '1')
        self.assertEqual(plain.count('<path'), quiet.count('<path'))
        self.assertNotIn('<text transform', quiet)

    def test_zero_is_refused(self):
        code, svg, _, err = self.run_fan('--outer-from', '0')
        self.assertEqual(code, 2)
        self.assertIn('--outer-from must be 1 or more', err)

    def test_the_setting_does_not_leak_into_the_next_run(self):
        self.run_fan('--outer-from', '1')
        _, svg, _, _ = self.run_fan()
        self.assertIn('Tolle', svg)


if __name__ == '__main__':
    unittest.main()
