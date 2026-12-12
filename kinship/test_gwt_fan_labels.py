"""gwt-fan: small labels on the outer rings and the outer margin (invented full binary tree)."""
import contextlib
import io
import json
import math
import os
import re
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwt_fan as F

SURNAMES = ['Quarvan', 'Delmor', 'Ostrel', 'Brenta', 'Fiveo', 'Lumara', 'Tenvik', 'Harlo']


def full(depth):
    people, events, fams = [], [], []
    top = 2 ** (depth + 1)
    for n in range(1, top):
        year = 1950 - 29 * (n.bit_length() - 1)
        events += [{'handle': f'b{n}', 'type': 'Birth', 'date': {'dateval': [0, 0, year, False]}},
                   {'handle': f'd{n}', 'type': 'Death', 'date': {'dateval': [0, 0, year + 60, False]}}]
        people.append({'handle': f'p{n}', 'gramps_id': f'I{n}', 'primary_name': {'first_name': 'Pol', 'surname_list': [{'surname': SURNAMES[n % 8]}]},
                       'parent_family_list': [f'f{n}'] if 2 * n < top else [], 'family_list': [], 'event_ref_list': [{'ref': f'b{n}'}, {'ref': f'd{n}'}]})
        if 2 * n < top:
            fams.append({'handle': f'f{n}', 'father_handle': f'p{2 * n}', 'mother_handle': f'p{2 * n + 1}', 'child_ref_list': []})
    return {'dumped_at': '2026-03-05T08:00:00+0000', 'objects': {'people': people, 'events': events, 'families': fams, 'places': []}}


class Labels(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        dump = os.path.join(cls.dir.name, 'd.json')
        with open(dump, 'w') as fh:
            json.dump(full(11), fh)
        cls.out = os.path.join(cls.dir.name, 'fan.svg')
        with contextlib.redirect_stdout(io.StringIO()):
            assert F.main(['--dump', dump, '--root', 'I1', '--out', cls.out, '--generations', '11']) == 0
        with open(cls.out, encoding='utf-8') as fh:
            cls.svg = fh.read()
        cls.sizes = [float(x) for x in re.findall(r'<text transform[^>]*font-size="([\d.]+)"', cls.svg)]

    @classmethod
    def tearDownClass(cls):
        cls.dir.cleanup()

    def test_outer_rings_carry_labels_smaller_than_the_inner_minimum(self):
        small = [x for x in self.sizes if x < 9]
        self.assertGreater(len(small), 100)
        self.assertGreaterEqual(min(self.sizes), 5)

    def test_the_inner_rings_never_go_below_9_px(self):
        inner = [float(m) for t, m in re.findall(r'<text transform="translate\(([^)]*)\)[^>]*font-size="([\d.]+)"', self.svg)
                 if self.ring(t) <= 9]
        self.assertTrue(inner)
        self.assertGreaterEqual(min(inner), 9)

    def ring(self, translate):
        x, y = (float(v) for v in translate.split(','))
        box = re.search(r'viewBox="0 0 (\d+) (\d+)"', self.svg)
        c = float(box.group(1)) / 2
        return int((math.hypot(x - c, y - c) - 0.9 * 118) // 118) + 1

    def test_the_outer_margin_is_two_percent_of_the_radius(self):
        box = re.search(r'viewBox="0 0 (\d+) (\d+)"', self.svg)
        outer = 0.9 * 118 + 118 * 11
        self.assertAlmostEqual(int(box.group(1)), 2 * (outer + outer * 0.02), delta=1)

    def test_a_small_chart_keeps_the_20_px_margin(self):
        tree_dump = os.path.join(self.dir.name, 's.json')
        with open(tree_dump, 'w') as fh:
            json.dump(full(2), fh)
        out = os.path.join(self.dir.name, 's.svg')
        with contextlib.redirect_stdout(io.StringIO()):
            F.main(['--dump', tree_dump, '--root', 'I1', '--out', out])
        with open(out, encoding='utf-8') as fh:
            box = re.search(r'viewBox="0 0 (\d+) (\d+)"', fh.read())
        self.assertEqual(int(box.group(1)), round(2 * (0.9 * 118 + 118 * 2 + 20)))


if __name__ == '__main__':
    unittest.main()
