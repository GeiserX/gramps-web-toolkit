"""gwt-sosa: the Sosa numbering rule and assigned numbers on invented trees. Every name and number is invented."""
import contextlib
import copy
import json
import io
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwt_sosa as S
from test_gwt_collapse import COUSINS

# COUSINS positions of I1: 1 I1, 2 I2, 3 I3, 4 I4, 5 I5, 6 I6, 7 I7, 8 I8, 9 I9, 12 I8, 13 I9.
GOOD = {'I1': [1], 'I2': [2], 'I3': [3], 'I4': [4], 'I5': [5], 'I6': [6], 'I7': [7], 'I8': [8, 12], 'I9': [9, 13]}

GOOD_ROWS = [(gid, ' '.join(map(str, numbers))) for gid, numbers in GOOD.items()]


def write_dump(data):
    handle, path = tempfile.mkstemp(suffix='.json')
    with os.fdopen(handle, 'w') as out:
        json.dump(data, out)
    return path


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = S.main(list(argv))
    return code, out.getvalue(), err.getvalue()


def sosa_csv(rows):
    handle, path = tempfile.mkstemp(suffix='.csv')
    with os.fdopen(handle, 'w') as out:
        out.write('id,sosa\n' + ''.join(f'{gid},{numbers}\n' for gid, numbers in rows))
    return path


class Case:
    """Shared set-up of the test classes below: the dump file and the CSV runner."""

    def setUp(self):
        self.path = write_dump(COUSINS)
        self.addCleanup(os.remove, self.path)

    def check(self, rows, *extra):
        csv_path = sosa_csv(rows)
        self.addCleanup(os.remove, csv_path)
        return run('check', self.path, 'I1', '--sosa', csv_path, '--csv', *extra)

    @staticmethod
    def codes(out):
        return sorted(line.split(',')[1] for line in out.splitlines()[1:])


class ComputedTest(Case, unittest.TestCase):
    def test_a_coherent_tree_has_no_findings(self):
        self.assertEqual(run('check', self.path, 'I1'), (0, '', 'findings: 0, errors: 0\n'))

    def test_a_woman_at_an_even_number_is_an_error(self):
        data = copy.deepcopy(COUSINS)
        data['objects']['people'][1]['gender'] = 0
        path = write_dump(data)
        self.addCleanup(os.remove, path)
        code, out, _ = run('check', path, 'I1')
        self.assertEqual((code, out), (1, 'error sex-parity  I2 Luis I2 Zorvalo  sosa 2 gen 1  '
                                          'even number but the person is a woman\n'))

    def test_unknown_sex_at_a_position_is_a_warning_not_an_error(self):
        data = copy.deepcopy(COUSINS)
        data['objects']['people'][2]['gender'] = 2
        path = write_dump(data)
        self.addCleanup(os.remove, path)
        code, out, _ = run('check', path, 'I1')
        self.assertEqual((code, out.split()[:2]), (0, ['warn', 'sex-unknown']))

    def test_errors_are_listed_before_warnings(self):
        data = copy.deepcopy(COUSINS)
        data['objects']['people'][1]['gender'] = 2
        data['objects']['people'][2]['gender'] = 1
        path = write_dump(data)
        self.addCleanup(os.remove, path)
        out = run('check', path, 'I1', '--csv')[1]
        self.assertEqual([line.split(',')[0] for line in out.splitlines()], ['severity', 'error', 'warn'])

    def test_unknown_root_and_both_sources_exit_2(self):
        self.assertEqual(run('check', self.path, 'I99')[0], 2)
        path = sosa_csv(list(GOOD_ROWS))
        self.addCleanup(os.remove, path)
        self.assertEqual(run('check', self.path, 'I1', '--sosa', path, '--sosa-attribute', 'X')[0], 2)


class AssignedTest(Case, unittest.TestCase):
    @staticmethod
    def rows(**changes):
        merged = {**GOOD, **changes}
        return [(gid, ' '.join(map(str, numbers))) for gid, numbers in merged.items() if numbers]

    def test_numbers_that_follow_the_rule_are_clean_and_a_collapse_is_not_an_error(self):
        code, out, _ = self.check(self.rows())
        self.assertEqual((code, out.count('\n')), (0, 1))

    def test_a_wrong_number_is_reported_with_the_computed_ones(self):
        code, out, _ = self.check(self.rows(I5=[11]))
        self.assertEqual((code, self.codes(out)), (1, ['wrong-number']))
        self.assertIn('computed 5, assigned 11', out)

    def test_a_missing_number_is_a_hole(self):
        code, out, _ = self.check(self.rows(I7=[]))
        self.assertEqual((code, self.codes(out)), (1, ['missing-number']))
        self.assertIn('error,missing-number,7,2,I7', out)

    def test_a_number_given_to_two_people_is_a_duplicate(self):
        _, out, _ = self.check(self.rows(I5=[4]))
        self.assertEqual(self.codes(out), ['duplicate-number', 'sex-parity', 'wrong-number'])
        self.assertIn('I4 I5', out)

    def test_a_number_against_the_sex_is_an_error(self):
        _, out, _ = self.check(self.rows(I2=[3], I3=[2]))
        self.assertEqual(self.codes(out), ['sex-parity', 'sex-parity', 'wrong-number', 'wrong-number'])

    def test_a_repeated_ancestor_with_one_of_its_numbers_is_info(self):
        code, out, _ = self.check(self.rows(I8=[8]))
        self.assertEqual((code, self.codes(out)), (0, ['partial-collapse']))

    def test_an_unknown_id_and_a_person_outside_the_ancestry(self):
        data = copy.deepcopy(COUSINS)
        data['objects']['people'].append(copy.deepcopy(data['objects']['people'][0]))
        data['objects']['people'][-1].update(gramps_id='I50', handle='h50', parent_family_list=[])
        path = write_dump(data)
        self.addCleanup(os.remove, path)
        csv_path = sosa_csv(self.rows() + [('I50', '14'), ('I77', '15')])
        self.addCleanup(os.remove, csv_path)
        _, out, _ = run('check', path, 'I1', '--sosa', csv_path, '--csv')
        self.assertEqual(self.codes(out), ['not-an-ancestor', 'unknown-person'])

    def test_max_gen_stops_the_missing_check(self):
        code, _, _ = self.check(self.rows(I8=[], I9=[]), '--max-gen', '2')
        self.assertEqual(code, 0)
        self.assertEqual(self.check(self.rows(I8=[], I9=[]))[0], 1)

    def test_the_last_generation_read_is_checked_for_missing_numbers(self):
        # --max-gen 3 reads I8 and I9 (generation 3), so their missing numbers are errors, as the sex check is
        code, out, _ = self.check(self.rows(I8=[], I9=[]), '--max-gen', '3')
        self.assertEqual((code, self.codes(out)), (1, ['missing-number'] * 4))
        code, out, _ = self.check(self.rows(I2=[], I3=[]), '--max-gen', '1')
        self.assertEqual((code, self.codes(out)), (1, ['missing-number', 'missing-number']))

    def test_an_empty_assignment_is_a_missing_number(self):
        code, out, _ = self.check(self.rows(I7=[]) + [('I7', '')])
        self.assertEqual((code, self.codes(out)), (1, ['missing-number']))
        self.assertIn('error,missing-number,7,2,I7', out)

    def test_numbers_deeper_than_max_gen_are_judged_not_called_strangers(self):
        code, out, _ = self.check(self.rows(), '--max-gen', '1')
        self.assertEqual((code, out.count('\n')), (0, 1))
        code, out, _ = self.check(self.rows(I8=[8, 14]), '--max-gen', '1')
        self.assertEqual((code, self.codes(out)), (1, ['partial-collapse', 'wrong-number']))

    def test_the_attribute_source_reads_one_or_several_numbers(self):
        data = copy.deepcopy(COUSINS)
        for person in data['objects']['people']:
            person['attribute_list'] = [{'type': 'Sosa', 'value': ', '.join(map(str, GOOD[person['gramps_id']]))}]
        path = write_dump(data)
        self.addCleanup(os.remove, path)
        self.assertEqual(run('check', path, 'I1', '--sosa-attribute', 'Sosa')[0], 0)
        self.assertEqual(run('check', path, 'I1', '--sosa-attribute', 'Other')[0], 1)

    def test_a_bad_cell_or_csv_exits_2(self):
        path = sosa_csv([('I1', 'abc')])
        self.addCleanup(os.remove, path)
        self.assertEqual(run('check', self.path, 'I1', '--sosa', path)[0], 2)
        self.assertEqual(S.parse_numbers('6, 12;7'), [6, 12, 7])
        for bad in ('0', '-3', '2.5'):
            with self.assertRaises(ValueError):
                S.parse_numbers(bad)


if __name__ == '__main__':
    unittest.main()


class MalformedCsv(unittest.TestCase):
    def test_a_file_that_is_not_utf8_names_the_file(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'sosa.csv')
            with open(p, 'wb') as fh:
                fh.write(b'id,sosa\nI1,\xff\xfe\n')
            with self.assertRaises(ValueError) as ctx:
                S.read_csv(p)
            self.assertIn('not UTF-8 text', str(ctx.exception))
            self.assertIn(p, str(ctx.exception))

    def test_a_bad_number_names_file_and_line(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'sosa.csv')
            with open(p, 'w') as fh:
                fh.write('id,sosa\nI1,4\nI2,abc\n')
            with self.assertRaises(ValueError) as ctx:
                S.read_csv(p)
            self.assertIn('line 3', str(ctx.exception))
