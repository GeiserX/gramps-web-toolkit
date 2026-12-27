"""gwt-fan --generations: the number asked for is the number drawn, and the empty rings are said out loud."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_gwt_fan as base

REPO = Path(__file__).resolve().parents[1]


class GenerationsTest(unittest.TestCase):
    def draw(self, *argv):
        """Run the tool on an invented tree of four generations and return (exit code, svg text, stderr)."""
        root = Path(tempfile.mkdtemp())
        dump = root / 'tree.json'
        dump.write_text(json.dumps(base.chain(4)), encoding='utf-8')
        out = root / 'fan.svg'
        done = subprocess.run([sys.executable, str(REPO / 'kinship' / 'gwt_fan.py'), '--dump', str(dump),
                               '--root', 'I1', '--out', str(out), *argv],
                              capture_output=True, text=True)
        return done.returncode, out.read_text(encoding='utf-8') if out.is_file() else '', done.stderr

    def test_the_generations_asked_for_are_the_generations_drawn(self):
        code, svg, err = self.draw('--generations', '6')
        self.assertEqual(code, 0, err)
        self.assertIn('Anillos: 6.', svg)
        self.assertIn('the tree has 3 generations; rings 4 to 6 are drawn empty', err)

    def test_without_the_option_the_tree_s_own_depth_is_drawn(self):
        code, svg, err = self.draw()
        self.assertEqual(code, 0, err)
        self.assertIn('Anillos: 3.', svg)
        self.assertNotIn('drawn empty', err)

    def test_fewer_rings_than_the_tree_has_still_draws_that_many(self):
        code, svg, err = self.draw('--generations', '2')
        self.assertEqual(code, 0, err)
        self.assertIn('Anillos: 2.', svg)
        self.assertNotIn('drawn empty', err)

    def test_compact_without_the_option_still_draws_the_wide_default(self):
        code, svg, err = self.draw('--compact')
        self.assertEqual(code, 0, err)
        self.assertIn('12 anillos', svg)

    def test_compact_honours_the_generations_asked_for(self):
        code, svg, err = self.draw('--compact', '--generations', '6')
        self.assertEqual(code, 0, err)
        self.assertIn('6 anillos', svg)
        self.assertIn('rings 4 to 6 are drawn empty', err)

    def test_auto_still_reads_every_generation_and_adds_one_empty_ring(self):
        code, svg, err = self.draw('--auto')
        self.assertEqual(code, 0, err)
        self.assertIn('Anillos: 4.', svg)
        self.assertIn('--auto read 3 generations', err)


if __name__ == '__main__':
    unittest.main()
