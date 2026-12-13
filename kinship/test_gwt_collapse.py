"""gwt-collapse: pedigree collapse and Sosa numbers on invented trees. Every name and number here is invented."""
import contextlib
import gzip
import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwt_collapse as C


def dump(people, families):
    """A dump from people [(id, gender, name, birth year)] and families [(father, mother, [children])]."""
    persons = []
    for gid, gender, name, born in people:
        persons.append({'gramps_id': gid, 'handle': 'h' + gid, 'gender': gender, 'parent_family_list': [],
                        'primary_name': {'first_name': name, 'surname_list': [{'surname': 'Zorvalo'}]},
                        'birth_ref_index': 0 if born else -1,
                        'event_ref_list': [{'ref': 'e' + gid}] if born else []})
    events = [{'handle': 'e' + gid, 'date': {'dateval': [1, 1, born, False]}} for gid, _, _, born in people if born]
    fams = []
    by_id = {p['gramps_id']: p for p in persons}
    for number, (father, mother, children) in enumerate(families):
        fams.append({'handle': f'f{number}', 'father_handle': 'h' + father if father else None,
                     'mother_handle': 'h' + mother if mother else None,
                     'child_ref_list': [{'ref': 'h' + c, 'frel': 'Birth', 'mrel': 'Birth'} for c in children]})
        for child in children:
            by_id[child]['parent_family_list'].append(f'f{number}')
    return {'objects': {'people': persons, 'families': fams, 'events': events}}


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = C.main(list(argv))
    return code, out.getvalue(), err.getvalue()


def man(gid, born=None):
    return (gid, 1, 'Luis ' + gid, born)


def woman(gid, born=None):
    return (gid, 0, 'Eva ' + gid, born)


# I1's parents I2 (his father) and I3 are first cousins: I4 and I6 are brothers, sons of I8 and I9.
COUSINS = dump([man('I1'), man('I2'), woman('I3'), man('I4'), woman('I5'), man('I6'), woman('I7'),
                man('I8'), woman('I9')],
               [('I2', 'I3', ['I1']), ('I4', 'I5', ['I2']), ('I6', 'I7', ['I3']), ('I8', 'I9', ['I4', 'I6'])])

# I20 stands at sosa 8 and again at sosa 120, three generations further up.
FAR = dump([man('I1'), man('I2'), woman('I3'), man('I4'), woman('I5'), man('I6'), woman('I7'), man('I20'),
            woman('I21'), man('I22'), woman('I23'), man('I24'), woman('I25'), man('I27'), woman('I28'), woman('I29')],
           [('I2', 'I3', ['I1']), ('I4', 'I5', ['I2']), ('I6', 'I7', ['I3']), ('I20', 'I21', ['I4']),
            ('I22', 'I23', ['I7']), ('I24', 'I25', ['I23']), ('I27', 'I28', ['I24']), ('I20', 'I29', ['I27'])])


def positions_of(data, root='I1', **kwargs):
    _, parents = C.tree(data['objects'])
    return C.positions(parents, root, **kwargs)


class SosaTest(unittest.TestCase):
    def test_father_is_2n_mother_is_2n_plus_1_and_the_generation_is_floor_log2(self):
        found, cycles = positions_of(COUSINS)
        self.assertEqual(cycles, [])
        self.assertEqual(dict(found), {1: 'I1', 2: 'I2', 3: 'I3', 4: 'I4', 5: 'I5', 6: 'I6', 7: 'I7',
                                       8: 'I8', 9: 'I9', 12: 'I8', 13: 'I9'})
        self.assertEqual([C.generation(n) for n in (1, 2, 3, 4, 7, 8, 15, 16)], [0, 1, 1, 2, 2, 3, 3, 4])

    def test_the_first_cousins_child_has_two_positions_for_each_shared_grandparent_and_it_is_an_origin(self):
        found, _ = positions_of(COUSINS)
        rows = C.collapses(found)
        self.assertEqual([(r['id'], r['sosas'], r['generations'], r['origin']) for r in rows],
                         [('I8', [8, 12], [3], True), ('I9', [9, 13], [3], True)])

    def test_an_ancestor_repeated_only_because_the_child_above_is_repeated_is_inherited(self):
        data = dump([man('I1'), man('I2'), woman('I3'), man('I4'), woman('I5'), man('I6'), woman('I7'),
                     man('I8'), woman('I9'), man('I10'), woman('I11')],
                    [('I2', 'I3', ['I1']), ('I4', 'I5', ['I2']), ('I6', 'I7', ['I3']), ('I8', 'I9', ['I4', 'I6']),
                     ('I10', 'I11', ['I8'])])
        rows = C.collapses(positions_of(data)[0])
        self.assertEqual([(r['id'], r['origin']) for r in rows],
                         [('I8', True), ('I9', True), ('I10', False), ('I11', False)])
        self.assertEqual(rows[2]['sosas'], [16, 24])

    def test_the_same_ancestor_in_generations_more_than_span_apart_is_flagged(self):
        rows = C.collapses(positions_of(FAR)[0], span=2)
        self.assertEqual([(r['id'], r['sosas'], r['generations'], r['span_warning']) for r in rows],
                         [('I20', [8, 120], [3, 6], True)])
        self.assertFalse(C.collapses(positions_of(FAR)[0], span=3)[0]['span_warning'])

    def test_an_ancestor_with_one_position_under_a_repeated_child_and_one_elsewhere_is_an_origin(self):
        data = dump([man('I1'), man('I2'), woman('I3'), man('I4'), woman('I5'), man('I6'), woman('I7'),
                     man('I8'), woman('I9'), man('I10'), woman('I11')],
                    [('I2', 'I3', ['I1']), ('I4', 'I5', ['I2']), ('I6', 'I7', ['I3']), ('I8', 'I9', ['I4', 'I6']),
                     ('I10', 'I11', ['I8']), ('I10', 'I11', ['I5'])])
        rows = {r['id']: r for r in C.collapses(positions_of(data)[0])}
        self.assertEqual((rows['I10']['sosas'], rows['I10']['origin']), ([10, 16, 24], True))

    def test_a_person_who_is_their_own_ancestor_is_a_cycle_not_an_endless_walk(self):
        data = dump([man('I1'), man('I2'), woman('I3')], [('I2', 'I3', ['I1']), ('I1', None, ['I2'])])
        found, cycles = positions_of(data)
        self.assertEqual(cycles, [(4, 'I1')])
        self.assertEqual(dict(found), {1: 'I1', 2: 'I2', 3: 'I3'})

    def test_max_gen_stops_the_walk(self):
        found, _ = positions_of(COUSINS, max_gen=2)
        self.assertEqual(max(n for n, _ in found), 7)  # the grandparents are read, their parents are not

    def test_only_birth_relations_make_a_parent(self):
        data = dump([man('I1'), man('I2'), woman('I3')], [('I2', 'I3', ['I1'])])
        data['objects']['families'][0]['child_ref_list'][0]['frel'] = 'Adopted'
        self.assertEqual(dict(positions_of(data)[0]), {1: 'I1', 3: 'I3'})
        data['objects']['families'][0]['child_ref_list'][0].update(frel='Birth', mrel='Adopted')
        self.assertEqual(dict(positions_of(data)[0]), {1: 'I1', 2: 'I2'})

    def test_birth_father_and_birth_mother_are_found_in_different_parent_families(self):
        # I1's first parent family has the birth father with a stepmother; the birth mother is in the second
        data = dump([man('I1'), man('I2'), woman('I3'), woman('I4')], [('I2', 'I4', ['I1']), (None, 'I3', ['I1'])])
        data['objects']['families'][0]['child_ref_list'][0]['mrel'] = 'Stepchild'
        self.assertEqual(dict(positions_of(data)[0]), {1: 'I1', 2: 'I2', 3: 'I3'})
        # and the other way round: the birth mother first, with a stepfather, the birth father later
        data = dump([man('I1'), man('I2'), woman('I3'), man('I5')], [('I5', 'I3', ['I1']), ('I2', None, ['I1'])])
        data['objects']['families'][0]['child_ref_list'][0]['frel'] = 'Stepchild'
        self.assertEqual(dict(positions_of(data)[0]), {1: 'I1', 2: 'I2', 3: 'I3'})

    def test_a_line_thousands_of_generations_long_is_walked_without_recursion(self):
        ids = [f'I{n}' for n in range(1, 3002)]
        data = dump([man(gid) for gid in ids], [(ids[n + 1], None, [ids[n]]) for n in range(len(ids) - 1)])
        found, cycles = positions_of(data, max_gen=4000)
        self.assertEqual((len(found), cycles, found[-1]), (3001, [], (2 ** 3000, 'I3001')))

    def test_more_positions_than_the_budget_is_an_error_not_a_silent_cut(self):
        # COUSINS has 11 positions within 3 generations: 11 fit, 10 do not
        self.addCleanup(setattr, C, 'MAX_POSITIONS', C.MAX_POSITIONS)
        C.MAX_POSITIONS = 11
        self.assertEqual(len(positions_of(COUSINS, max_gen=3)[0]), 11)
        C.MAX_POSITIONS = 10
        with self.assertRaisesRegex(ValueError, 'more than 10 ancestry positions within 3 generations'):
            positions_of(COUSINS, max_gen=3)

    def test_generation_table_counts_possible_filled_and_distinct(self):
        self.assertEqual(C.per_generation(positions_of(COUSINS)[0]),
                         [(0, 1, 1, 1), (1, 2, 2, 2), (2, 4, 4, 4), (3, 8, 4, 2)])


class ReportTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, 'dump.json')
        with open(self.path, 'w', encoding='utf-8') as stream:
            json.dump(COUSINS, stream)

    def tearDown(self):
        self.dir.cleanup()

    def test_text_report_gives_totals_the_table_and_each_collapse(self):
        code, out, _ = run('ancestors', self.path, 'I1')
        self.assertEqual(code, 0)
        self.assertIn('positions 11, distinct people 9, repeated people 2 (2 origins)', out)
        self.assertIn('origin  I8 Luis I8 Zorvalo  sosa 8,12  generations 3', out)
        self.assertIn('         3         8       4         2', out)

    def test_csv_lists_the_repeated_ancestors_or_every_position(self):
        _, out, _ = run('ancestors', self.path, 'I1', '--csv')
        self.assertEqual(out.splitlines()[:2], ['id,name,sosas,generations,kind,warning', 'I8,Luis I8 Zorvalo,8 12,3,origin,'])
        _, out, _ = run('ancestors', self.path, 'I1', '--csv', '--all')
        lines = out.splitlines()
        self.assertEqual((len(lines), lines[0], lines[1][-4:], lines[10]), (12, 'sosa,generation,id,name,repeated', 'alo,', '12,3,I8,Luis I8 Zorvalo,yes'))

    def test_a_gzip_dump_is_read_and_a_far_collapse_prints_its_warning(self):
        gz = os.path.join(self.dir.name, 'dump.json.gz')
        with gzip.open(gz, 'wt', encoding='utf-8') as stream:
            json.dump(FAR, stream)
        _, out, _ = run('ancestors', gz, 'I1')
        self.assertIn('WARNING: generations 3 to 6 differ by more than 2', out)

    def test_a_cycle_is_named_on_stderr_in_csv_mode_and_the_csv_stays_clean(self):
        data = dump([man('I1'), man('I2'), woman('I3')], [('I2', 'I3', ['I1']), ('I1', None, ['I2'])])
        with open(self.path, 'w', encoding='utf-8') as stream:
            json.dump(data, stream)
        code, out, err = run('ancestors', self.path, 'I1', '--csv', '--all')
        self.assertEqual((code, out.splitlines()[0], 'CYCLE' in out), (0, 'sosa,generation,id,name,repeated', False))
        self.assertEqual(err, 'gwt-collapse: CYCLE: I1 Luis I1 Zorvalo is its own ancestor at sosa 4\n')

    def test_an_ancestry_past_the_position_budget_exits_2_with_the_reason(self):
        self.addCleanup(setattr, C, 'MAX_POSITIONS', C.MAX_POSITIONS)
        C.MAX_POSITIONS = 5
        code, out, err = run('ancestors', self.path, 'I1')
        self.assertEqual((code, out), (2, ''))
        self.assertIn('more than 5 ancestry positions within 25 generations; give a smaller --max-gen', err)

    def test_errors_exit_2_never_an_empty_report(self):
        self.assertEqual(run('ancestors', self.path, 'I99')[0], 2)
        self.assertEqual(run('ancestors', os.path.join(self.dir.name, 'none.json'), 'I1')[0], 2)
        bad = os.path.join(self.dir.name, 'bad.json')
        with open(bad, 'w', encoding='utf-8') as stream:
            stream.write('{"tree": 1}')
        self.assertEqual(run('ancestors', bad, 'I1')[0], 2)


if __name__ == '__main__':
    unittest.main()


class MalformedDump(unittest.TestCase):
    def test_a_file_that_is_not_utf8_or_not_json_is_named(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 't.json')
            with open(p, 'wb') as fh:
                fh.write(b'\xff\xfe\x00')
            with self.assertRaises(ValueError) as ctx:
                C.load(p)
            self.assertIn('not UTF-8 text', str(ctx.exception))
            with open(p, 'w') as fh:
                fh.write('{no es json')
            with self.assertRaises(ValueError) as ctx:
                C.load(p)
            self.assertIn('not JSON', str(ctx.exception))
