"""gwt-fan --auto: read every known generation and draw one empty ring beyond the deepest one (invented tree)."""
import contextlib
import io
import json
import os
import re
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwt_fan as F


def chain(n):
    """A single line of fathers, n people deep: I1 is the child of I2, who is the child of I3, and so on."""
    people, fams = [], []
    for i in range(1, n + 1):
        people.append({'handle': f'I{i}', 'gramps_id': f'I{i}', 'primary_name': {'first_name': f'Pol{i}', 'surname_list': [{'surname': 'Quarvan'}]},
                       'parent_family_list': [f'f{i}'] if i < n else [], 'family_list': [], 'event_ref_list': []})
        if i < n:
            fams.append({'handle': f'f{i}', 'father_handle': f'I{i + 1}', 'mother_handle': None, 'child_ref_list': []})
    return {'dumped_at': '2026-03-05T08:00:00+0000', 'objects': {'people': people, 'events': [], 'families': fams, 'places': []}}


class Auto(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)

    def run_fan(self, people, *extra):
        dump = os.path.join(self.dir.name, 'd.json')
        with open(dump, 'w') as fh:
            json.dump(chain(people), fh)
        out = os.path.join(self.dir.name, 'fan.svg')
        buf, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(err):
            code = F.main(['--dump', dump, '--root', 'I1', '--out', out, *extra])
        self.err = err.getvalue()
        svg = ''
        if code == 0:
            with open(out, encoding='utf-8') as fh:
                svg = fh.read()
        return code, svg, buf.getvalue()

    def outer_ring(self, svg):
        return max(int(n).bit_length() - 1 for n in re.findall(r'<title>Sosa (\d+)', svg))

    def test_one_empty_ring_is_drawn_beyond_the_deepest_known_ancestor(self):
        code, svg, said = self.run_fan(6, '--auto')
        self.assertEqual(code, 0)
        self.assertEqual(self.outer_ring(svg), 6)
        self.assertIn('5 direct ancestors, 0 new, 6 rings', said)

    def test_without_the_option_the_deepest_ring_is_the_last(self):
        _, svg, said = self.run_fan(6)
        self.assertEqual(self.outer_ring(svg), 5)
        self.assertIn('5 rings', said)

    def test_it_reads_past_the_default_of_12_generations(self):
        _, svg, said = self.run_fan(16, '--auto')
        self.assertIn('15 direct ancestors', said)
        self.assertEqual(self.outer_ring(svg), 16)

    def test_it_never_draws_more_than_the_20_ring_limit(self):
        _, svg, said = self.run_fan(25, '--auto')
        self.assertEqual(self.outer_ring(svg), 20)
        self.assertIn('20 direct ancestors, 0 new, 20 rings', said)

    def test_a_person_with_no_known_parents_gets_just_the_first_empty_ring(self):
        _, svg, said = self.run_fan(1, '--auto')
        self.assertEqual(self.outer_ring(svg), 1)
        self.assertIn('1 rings', said)

    def test_the_option_is_off_by_default_and_generations_still_works(self):
        _, svg, said = self.run_fan(16, '--generations', '7')
        self.assertIn('7 direct ancestors, 0 new, 7 rings', said)
    def test_it_says_on_stderr_how_many_generations_it_read_and_how_many_cells_are_empty(self):
        self.run_fan(6, '--auto')
        self.assertIn('--auto read 5 generations; the extra ring has 2 empty cells', self.err)
        self.run_fan(1, '--auto')
        self.assertIn('--auto read 0 generations; the extra ring has 2 empty cells', self.err)
        self.run_fan(25, '--auto')
        self.assertIn('--auto read 20 generations; the extra ring has 0 empty cells', self.err)

    def test_the_empty_cells_are_two_for_every_person_of_the_deepest_ring(self):
        data = chain(4)
        people = data['objects']['people']
        people.append({'handle': 'I9', 'gramps_id': 'I9', 'primary_name': {'first_name': 'Pol9', 'surname_list': [{'surname': 'Quarvan'}]},
                       'parent_family_list': [], 'family_list': [], 'event_ref_list': []})
        data['objects']['families'][0]['mother_handle'] = 'I9'
        dump = os.path.join(self.dir.name, 'b.json')
        with open(dump, 'w') as fh:
            json.dump(data, fh)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as err:
            F.main(['--dump', dump, '--root', 'I1', '--out', os.path.join(self.dir.name, 'b.svg'), '--auto'])
        self.assertIn('--auto read 3 generations; the extra ring has 2 empty cells', err.getvalue())

    def test_nothing_is_said_on_stderr_without_the_option(self):
        self.run_fan(6)
        self.assertEqual(self.err, '')

    def test_an_explicit_generations_is_overridden_with_a_warning(self):
        _, svg, said = self.run_fan(16, '--auto', '--generations', '4')
        self.assertIn('warning: --auto replaces --generations', self.err)
        self.assertEqual(self.outer_ring(svg), 16)
        self.run_fan(6, '--auto')
        self.assertNotIn('warning', self.err)


if __name__ == '__main__':
    unittest.main()
