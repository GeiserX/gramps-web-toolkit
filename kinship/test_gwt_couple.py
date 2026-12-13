"""gwt-couple: kinship between spouses on invented trees. Every name and number here is invented."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from fractions import Fraction

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwt_couple as K
from test_gwt_collapse import dump, man, woman


def write(data):
    handle, path = tempfile.mkstemp(suffix='.json')
    with os.fdopen(handle, 'w') as out:
        json.dump(data, out)
    return path


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = K.main(list(argv))
    return code, out.getvalue(), err.getvalue()


def with_family_ids(data):
    for number, fam in enumerate(data['objects']['families']):
        fam['gramps_id'] = f'F{number}'
    return data


def tree(people, families):
    return with_family_ids(dump(people, families))


# Siblings S1 (man) and S2 (woman) are children of P1 and P2; W is S1's unrelated wife.
SIB = tree([man('P1'), woman('P2'), man('S1'), woman('S2'), woman('W'), man('H'), man('K1'), woman('K2')],
           [('P1', 'P2', ['S1', 'S2']), ('S1', 'S2', ['K1']), ('S1', 'W', []), ('H', 'S2', [])])
# First cousins C1 and C2: grandparents G1 and G2, their children A1 and A2, grandchildren C1 and C2.
COUSINS = tree([man('G1'), woman('G2'), man('A1'), woman('A2'), man('X1'), woman('X2'), man('C1'), woman('C2'),
                man('Z')],
               [('G1', 'G2', ['A1', 'A2']), ('A1', 'X2', ['C1']), ('X1', 'A2', ['C2']), ('C1', 'C2', ['Z'])])

# X is the grandfather of Z0 (through A) and of Z1 (through Zm), who are the parents of D; GG is above X.
DEEP = tree([man('X'), woman('XW'), man('A'), woman('AW'), man('Y'), woman('Zm'), man('Z0'), woman('Z1'),
             man('GG'), woman('GW'), man('D')],
            [('X', 'XW', ['A', 'Zm']), ('A', 'AW', ['Z0']), ('Y', 'Zm', ['Z1']), ('Z0', 'Z1', ['D']),
             ('GG', 'GW', ['X'])])
# D's father A is a son of X, and D's mother Zm is a granddaughter of X through Q: X is 2 and 3 generations above D.
TWICE = tree([man('X'), woman('XW'), man('A'), man('Q'), woman('QW'), woman('Zm'), man('D')],
             [('X', 'XW', ['A', 'Q']), ('Q', 'QW', ['Zm']), ('A', 'Zm', ['D'])])
# Two related couples, the cousins (1/16) listed before the siblings (1/4).
SORT = tree([man('G1'), woman('G2'), man('A1'), woman('A2'), man('X1'), woman('X2'), man('C1'), woman('C2'),
             man('Z'), man('B1'), woman('B2')],
            [('G1', 'G2', ['A1', 'A2', 'B1', 'B2']), ('A1', 'X2', ['C1']), ('X1', 'A2', ['C2']),
             ('C1', 'C2', ['Z']), ('B1', 'B2', [])])


def facts(data, a, b):
    path = write(data)
    try:
        objects = K.C.load(path)
    finally:
        os.remove(path)
    return K.couple_rows(objects, [('', a, b)])[0]


class RelationTest(unittest.TestCase):
    def test_labels_by_generations_from_the_closest_ancestor(self):
        cases = {(1, 1): 'siblings', (0, 3): 'direct line, 3 generations', (1, 2): 'uncle/niece line, 1 generation',
                 (1, 3): 'uncle/niece line, 2 generations', (2, 2): 'cousins of degree 1, 0 generations removed',
                 (2, 3): 'cousins of degree 1, 1 generation removed', (3, 3): 'cousins of degree 2, 0 generations removed',
                 (3, 5): 'cousins of degree 2, 2 generations removed', (0, 0): 'same person'}
        self.assertEqual({k: K.relation(*k)[3] for k in cases}, cases)
        self.assertEqual(K.relation(2, 2)[:3], (1, 0, 'primos de grado 1, 0 generaciones de diferencia'))
        self.assertEqual(K.relation(0, 1)[2], 'línea directa, 1 generación')
        self.assertEqual(K.relation(1, 3)[2], 'tío/sobrino, 2 generaciones')
        self.assertEqual(K.relation(2, 2, half=True)[2:],
                         ('primos medios de grado 1, 0 generaciones de diferencia (un solo ancestro común)',
                          'half cousins of degree 1, 0 generations removed (one common ancestor)'))


class CoupleTest(unittest.TestCase):
    def test_siblings_have_coefficient_one_quarter(self):
        row = facts(SIB, 'S1', 'S2')
        self.assertEqual((row['phi'], row['kind'][3], [c[0] for c in row['common']]),
                         (Fraction(1, 4), 'siblings', ['P1', 'P2']))

    def test_first_cousins_have_coefficient_one_sixteenth(self):
        row = facts(COUSINS, 'C1', 'C2')
        self.assertEqual((row['phi'], row['kind'][0], row['kind'][1]), (Fraction(1, 16), 1, 0))
        self.assertEqual(sorted(row['common']), [('G1', 2, 2), ('G2', 2, 2)])

    def test_cousins_sharing_one_grandparent_are_half_cousins(self):
        data = tree([man('G1'), woman('G2'), woman('G3'), man('A1'), woman('A2'), man('X1'), woman('X2'),
                     man('C1'), woman('C2')],
                    [('G1', 'G2', ['A1']), ('G1', 'G3', ['A2']), ('A1', 'X2', ['C1']), ('X1', 'A2', ['C2'])])
        row = facts(data, 'C1', 'C2')
        self.assertEqual((row['kind'][0], 'half cousins' in row['kind'][3], row['phi']), (1, True, Fraction(1, 32)))
        self.assertNotIn('half', facts(COUSINS, 'C1', 'C2')['kind'][3])

    def test_half_is_judged_at_the_closest_level_only(self):
        data = tree([man('G1'), woman('G2'), woman('G3'), man('A1'), woman('A2'), man('Y'), woman('YW'),
                     man('N1'), man('N2'), woman('M1'), woman('M2'), woman('NW1'), woman('NW2'),
                     man('C1'), woman('C2')],
                    [('G1', 'G2', ['A1']), ('G1', 'G3', ['A2']), ('Y', 'YW', ['N1', 'N2']),
                     ('N1', 'NW1', ['M1']), ('N2', 'NW2', ['M2']), ('A1', 'M1', ['C1']), ('A2', 'M2', ['C2'])])
        row = facts(data, 'C1', 'C2')
        self.assertEqual(sorted(g for g, _, _ in row['common']), ['G1', 'Y', 'YW'])
        self.assertIn('half cousins', row['kind'][3])

    def test_unrelated_people_have_no_ancestor_and_zero(self):
        row = facts(SIB, 'S1', 'W')
        self.assertEqual((row['phi'], row['kind'], row['common']), (0, None, []))

    def test_a_parent_and_child_are_a_direct_line_with_one_quarter(self):
        row = facts(SIB, 'P1', 'S1')
        self.assertEqual((row['kind'][3], row['phi']), ('direct line, 1 generation', Fraction(1, 4)))

    def test_half_siblings_share_one_parent(self):
        data = tree([man('P1'), woman('P2'), woman('P3'), man('S1'), woman('S2')],
                    [('P1', 'P2', ['S1']), ('P1', 'P3', ['S2'])])
        row = facts(data, 'S1', 'S2')
        self.assertEqual((row['kind'][3], row['phi']), ('half siblings', Fraction(1, 8)))

    def test_an_inbred_ancestor_raises_the_coefficient(self):
        # S1 and S2 are siblings and parents of K1; K1 and a cousin of K1 share them: phi(K1,K1) = (1+1/4)/2.
        path = write(SIB)
        self.addCleanup(os.remove, path)
        objects = K.C.load(path)
        _, parents = K.C.tree(objects)
        phi = K.kinship(parents, K.ranks(parents))
        self.assertEqual(phi('K1', 'K1'), Fraction(5, 8))

    def test_children_of_a_father_and_his_daughter_are_full_siblings(self):
        # A and B are children of P and of P's daughter Q: they share both parents, though P is also above Q
        data = tree([man('P'), woman('PW'), woman('Q'), man('A'), woman('B')],
                    [('P', 'PW', ['Q']), ('P', 'Q', ['A', 'B'])])
        row = facts(data, 'A', 'B')
        self.assertEqual(row['kind'][3], 'siblings')
        self.assertEqual([g for g, _, _ in row['common']], ['Q'])

    def test_a_birth_mother_in_a_later_family_makes_maternal_half_siblings(self):
        # A's first parent family is the birth father F with a stepmother S; the birth mother M is in the second
        data = tree([man('F'), woman('S'), woman('M'), man('G'), man('A'), woman('B')],
                    [('F', 'S', ['A']), (None, 'M', ['A']), ('G', 'M', ['B'])])
        data['objects']['families'][0]['child_ref_list'][0]['mrel'] = 'Stepchild'
        row = facts(data, 'A', 'B')
        self.assertEqual((row['phi'], row['kind'][3]), (Fraction(1, 8), 'half siblings'))

    def test_a_line_thousands_of_generations_deep_needs_no_recursion(self):
        ids = [f'L{n}' for n in range(1200)]
        data = tree([man(gid) for gid in ids] + [man('A'), woman('B')],
                    [(ids[n + 1], None, [ids[n]]) for n in range(len(ids) - 1)] + [(ids[0], None, ['A', 'B'])])
        path = write(data)
        self.addCleanup(os.remove, path)
        code, out, err = run('couple', path, 'A', 'B', '--csv', '--lang', 'en')
        self.assertEqual((code, err), (0, ''))
        self.assertTrue(out.splitlines()[1].endswith(',half siblings,medio hermanos,L0:1/1,1/8,12.5'))

    def test_a_cycle_exits_2(self):
        data = tree([man('A'), woman('B')], [('A', 'B', ['A'])])
        path = write(data)
        self.addCleanup(os.remove, path)
        code, _, err = run('couple', path, 'A', 'B')
        self.assertEqual((code, 'cycle' in err), (2, True))


class DepthTest(unittest.TestCase):
    def test_an_ancestor_met_twice_keeps_the_fewest_generations(self):
        path = write(TWICE)
        self.addCleanup(os.remove, path)
        _, parents = K.C.tree(K.C.load(path))
        self.assertEqual(K.ancestor_depths(parents, 'D')['X'], 2)

    def test_only_the_lowest_common_ancestors_are_listed_its_fewest_generations_and_only_the_lowest_are_listed(self):
        path = write(DEEP)
        self.addCleanup(os.remove, path)
        _, parents = K.C.tree(K.C.load(path))
        a, b = K.ancestor_depths(parents, 'Z0'), K.ancestor_depths(parents, 'Z1')
        self.assertEqual((a['X'], b['X'], K.lowest_common(parents, a, b)), (2, 2, ['X', 'XW']))


class CliTest(unittest.TestCase):
    def setUp(self):
        self.path = write(SIB)
        self.addCleanup(os.remove, self.path)

    def test_text_for_a_couple_is_spanish_by_default_and_english_on_request(self):
        code, out, _ = run('couple', self.path, 'S1', 'S2')
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines()[1:3], ['  hermanos', '  ancestro común P1 Luis P1 Zorvalo: 1 generación desde el primero, 1 desde el segundo'])
        self.assertIn('coeficiente de consanguinidad de un hijo 1/4 = 25%', out)
        out = run('couple', self.path, 'S1', 'S2', '--lang', 'en')[1]
        self.assertIn('child inbreeding coefficient 1/4 = 25%', out)
        code, _, err = run('couple', self.path, 'S1', 'S2', '--lang', 'fr')
        self.assertEqual((code, 'es or en' in err), (2, True))

    def test_a_person_against_themselves_is_an_error(self):
        code, out, err = run('couple', self.path, 'S1', 'S1')
        self.assertEqual((code, out, 'same' in err), (2, '', True))

    def test_csv_for_a_couple(self):
        _, out, _ = run('couple', self.path, 'S1', 'S2', '--csv')
        self.assertEqual(out.splitlines()[1], ',S1,Luis S1 Zorvalo,S2,Eva S2 Zorvalo,,0,siblings,hermanos,P1:1/1 P2:1/1,1/4,25')

    def test_couples_lists_only_related_spouses_unless_every(self):
        code, out, err = run('couples', self.path, '--csv')
        self.assertEqual((code, len(out.splitlines()), err), (0, 2, 'couples listed: 1\n'))
        self.assertIn('F1,S1', out)
        self.assertEqual(len(run('couples', self.path, '--csv', '--every')[1].splitlines()), 5)

    def test_couples_are_listed_closest_kin_first(self):
        path = write(SORT)
        self.addCleanup(os.remove, path)
        out = run('couples', path, '--csv')[1].splitlines()
        self.assertEqual([line.split(',')[0] for line in out[1:]], ['F4', 'F3'])

    def test_unknown_person_and_a_non_dump_exit_2(self):
        self.assertEqual(run('couple', self.path, 'S1', 'Q9')[0], 2)
        bad = write({'objects': {}})
        self.addCleanup(os.remove, bad)
        self.assertEqual(run('couples', bad)[0], 2)

    def test_the_dump_file_is_not_changed_by_a_run(self):
        with open(self.path, 'rb') as stream:
            before = stream.read()
        self.assertEqual(run('couples', self.path)[0], 0)
        with open(self.path, 'rb') as stream:
            self.assertEqual(stream.read(), before)


if __name__ == '__main__':
    unittest.main()
