"""gwt-warn: incoherences on invented trees. Every name and year here is invented."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwt_warn as W
from test_gwt_collapse import dump, man, woman


def write(data):
    handle, path = tempfile.mkstemp(suffix='.json')
    with os.fdopen(handle, 'w') as out:
        json.dump(data, out)
    return path


def run(data, *extra):
    path = write(data)
    out, err = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = W.main(['check', path, '--csv', *extra])
    finally:
        os.remove(path)
    return code, [line.split(',', 4) for line in out.getvalue().splitlines()[1:]], err.getvalue()


def codes(rows):
    return [(r[1], r[2]) for r in rows]


# Father F born 1800, mother M born 1805, child K born 1830.
CLEAN = dump([man('F', 1800), woman('M', 1805), man('K', 1830)], [('F', 'M', ['K'])])


class AgeTest(unittest.TestCase):
    def test_a_coherent_family_has_no_findings(self):
        self.assertEqual(run(CLEAN), (0, [], 'findings: 0, errors: 0\n'))

    def test_a_child_born_before_a_parent_is_an_error(self):
        code, rows, _ = run(dump([man('F', 1850), woman('M', 1805), man('K', 1830)], [('F', 'M', ['K'])]))
        self.assertEqual((code, codes(rows)), (1, [('born-before-parent', 'K')]))
        self.assertIn('father F born 1850', rows[0][4])

    def test_the_age_limits_are_inclusive_and_set_by_options(self):
        young = dump([man('F', 1800), woman('M', 1820), man('K', 1834)], [('F', 'M', ['K'])])
        self.assertEqual(codes(run(young)[1]), [])
        self.assertEqual(codes(run(young, '--min-mother', '15')[1]), [('parent-too-young', 'K')])
        old = dump([man('F', 1750), woman('M', 1780), man('K', 1830)], [('F', 'M', ['K'])])
        self.assertEqual(codes(run(old)[1]), [])
        self.assertEqual([r[4] for r in run(old, '--max-father', '79')[1]], ['father F was 80 at the birth'])
        self.assertEqual([r[4] for r in run(old, '--max-mother', '49')[1]], ['mother M was 50 at the birth'])

    def test_a_birth_in_the_year_of_a_parent_is_too_young_not_before(self):
        data = dump([man('F', 1805), woman('M', 1805), man('K', 1805)], [('F', 'M', ['K'])])
        self.assertEqual(codes(run(data)[1]), [('parent-too-young', 'K')] * 2)

    def test_the_mother_and_father_limits_are_separate(self):
        data = dump([man('F', 1790), woman('M', 1770), man('K', 1830)], [('F', 'M', ['K'])])
        rows = run(data)[1]
        self.assertEqual([r[4] for r in rows], ['mother M was 60 at the birth'])

    def test_an_unknown_birth_year_is_never_judged(self):
        data = dump([man('F'), woman('M', 1805), man('K', 1830)], [('F', 'M', ['K'])])
        self.assertEqual(run(data)[1], [])


def twins(first_a, born_a, first_b, born_b):
    """Two unrelated people with the given first names and birth years, the same surname."""
    data = dump([man('A', born_a), man('B', born_b)], [])
    data['objects']['people'][0]['primary_name']['first_name'] = first_a
    data['objects']['people'][1]['primary_name']['first_name'] = first_b
    return data


class CycleAndDuplicateTest(unittest.TestCase):
    def test_a_person_who_is_their_own_ancestor_is_an_error(self):
        data = dump([man('A', 1800), woman('B', 1805)], [('A', 'B', ['A'])])
        code, rows, _ = run(data)
        self.assertEqual((code, sorted(r[1] for r in rows if r[1] == 'cycle')), (1, ['cycle']))

    def test_every_member_of_a_cycle_is_reported(self):
        data = dump([man('A', 1800), man('B', 1800), man('C', 1800), man('X', 1830)],
                    [('B', None, ['A']), ('C', None, ['B']), ('A', None, ['C']), ('A', None, ['X'])])
        code, rows, _ = run(data)
        cycle_ids = sorted(r[2] for r in rows if r[1] == 'cycle')
        self.assertEqual((code, cycle_ids), (1, ['A', 'B', 'C']))

    def test_diamond_inside_cycle_reports_every_member(self):
        parents = {'A': ('B', 'C'), 'B': ('D', None), 'C': ('D', None), 'D': ('A', None)}
        self.assertEqual(W.cycles(parents), ['A', 'B', 'C', 'D'])

    def test_deep_ancestry_chain_does_not_hit_recursion_limit(self):
        n = 1500
        parents = {f'P{i}': (f'P{i + 1}' if i + 1 < n else None, None) for i in range(n)}
        self.assertEqual(W.cycles(parents), [])

    def test_the_same_name_and_close_birth_years_are_a_probable_duplicate(self):
        code, rows, _ = run(twins('Luis A', 1800, 'LUÍS  a', 1802))
        self.assertEqual((code, codes(rows)), (0, [('probable-duplicate', 'A')]))
        self.assertIn('same name as B (1800 and 1802)', rows[0][4])

    def test_far_birth_years_a_different_name_or_a_missing_year_are_not_duplicates(self):
        self.assertEqual(run(twins('Luis A', 1800, 'Luis A', 1803))[1], [])
        self.assertEqual(codes(run(twins('Luis A', 1800, 'Luis A', 1803), '--years', '3')[1]),
                         [('probable-duplicate', 'A')])
        self.assertEqual(run(twins('Luis A', 1800, 'Luis B', 1800))[1], [])
        self.assertEqual(run(twins('Luis A', 1800, 'Luis A', None))[1], [])

    def test_a_single_word_name_is_never_compared(self):
        data = twins('', 1800, '', 1800)
        for person in data['objects']['people']:
            person['primary_name']['surname_list'] = [{'surname': ''}]
        self.assertEqual(run(data)[1], [])

    def test_a_parent_and_child_with_one_name_are_not_duplicates(self):
        for parent, child in (('B', 'A'), ('A', 'B')):
            data = dump([man(parent, 1800), woman('M', 1805), man(child, 1820)], [(parent, 'M', [child])])
            data['objects']['people'][2]['primary_name']['first_name'] = data['objects']['people'][0]['primary_name']['first_name']
            self.assertEqual(codes(run(data, '--years', '40')[1]), [])

    def test_normal_strips_accents_case_and_punctuation(self):
        self.assertEqual(W.normal("  María-José  O'NEIL "), 'maria jose o neil')

    def test_a_non_dump_exits_2(self):
        out = io.StringIO()
        path = write({'objects': {}})
        self.addCleanup(os.remove, path)
        with contextlib.redirect_stderr(out):
            self.assertEqual(W.main(['check', path]), 2)


if __name__ == '__main__':
    unittest.main()
