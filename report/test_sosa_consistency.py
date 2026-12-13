"""The Sosa numbers of gwt-collapse and of the pedigree reports are the same numbers. Invented trees only."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'kinship'))
import gwt_collapse as C
import gwt_pedigree_reports as P
import gwt_report as R
from test_gwt_collapse import COUSINS, FAR, dump, man, woman


def both(data, root='I1', max_gen=6):
    """({sosa: id} from gwt-collapse, {sosa: id} from the pedigree reports) for the same dump file."""
    handle, path = tempfile.mkstemp(suffix='.json')
    with os.fdopen(handle, 'w') as out:
        json.dump(data, out)
    try:
        _, parents = C.tree(C.load(path))
        found, _ = C.positions(parents, root, max_gen)
        T = R.load(path)
        slots, _ = P.ancestry(T, R.person_handle(T, root), max_gen)
    finally:
        os.remove(path)
    reports = {n: T['people'][h]['gramps_id'] for n, h in slots.items()}
    return dict(found), reports


class SameNumbersTest(unittest.TestCase):
    def test_a_tree_with_a_collapse_gets_the_same_numbers(self):
        mine, theirs = both(COUSINS)
        self.assertEqual(mine, theirs)
        self.assertEqual((mine[8], mine[12]), ('I8', 'I8'))

    def test_a_collapse_across_far_generations_gets_the_same_numbers(self):
        mine, theirs = both(FAR)
        self.assertEqual(mine, theirs)
        self.assertEqual(sorted(n for n, gid in mine.items() if gid == 'I20'), [8, 120])

    def test_the_generation_is_the_same_logic(self):
        mine, _ = both(COUSINS)
        self.assertEqual({n: C.generation(n) for n in mine}, {n: n.bit_length() - 1 for n in mine})

    def test_an_adopted_link_is_left_out_by_both(self):
        data = dump([man('I1'), man('I2'), woman('I3')], [('I2', 'I3', ['I1'])])
        data['objects']['families'][0]['child_ref_list'][0]['frel'] = 'Adopted'
        mine, theirs = both(data)
        self.assertEqual((mine, theirs), ({1: 'I1', 3: 'I3'}, {1: 'I1', 3: 'I3'}))


if __name__ == '__main__':
    unittest.main()
