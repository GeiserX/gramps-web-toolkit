import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from test_estimated_years import Tree
import gwt_report as R
import gwt_estimated_batch as B


def tree(death_year=1860, cited=True, child_year=1830, with_baptism=None):
    """Invented: person x has a Death (cited or not) and a child born child_year; x has no Birth."""
    t = Tree()
    t.ev('d', 'Death', death_year, cited)
    t.ev('kb', 'Birth', child_year, True)
    evs = ['d'] + ([] if not with_baptism else ['bp'])
    if with_baptism:
        t.ev('bp', 'Baptism', with_baptism, True)
    t.person('x', evs, families=['f'])
    t.person('k', ['kb'], parents=['f'])
    t.family('f', 'x', None, ['k'])
    return t


def row_of(t):
    return B.person_entry(t.T, t.T['people']['x'])


class Batch(unittest.TestCase):
    def test_a_child_year_gives_a_low_estimate_with_its_source_event(self):
        r = row_of(tree())
        self.assertEqual((r['birth_year'], r['rule'], r['confidence']), (1805, 'child-25', 'low'))
        self.assertEqual((r['range'], r['sources']), ([1785, 1815], ['kb']))

    def test_a_padrino_role_gives_a_born_before_estimate(self):
        t = Tree()
        t.ev('d', 'Death', 1860, True)
        t.ev('bp', 'Baptism', 1780, True)
        t.person('x', ['d'])
        t.T['people']['x']['event_ref_list'].append({'ref': 'bp', 'role': 'Padrino'})
        r = B.person_entry(t.T, t.T['people']['x'])
        self.assertEqual((r['rule'], r['birth_year'], r['confidence']), ('padrino', 1765, 'low'))
        self.assertEqual((r['range'], r['sources']), ([1720, 1765], ['bp']))

    def test_the_parents_rule_gives_the_generation_span_as_its_range(self):
        t = Tree()
        t.ev('d', 'Death', 1860, True)
        t.ev('p1', 'Birth', 1760, True)
        t.ev('p2', 'Birth', 1770, True)
        t.person('x', ['d'], parents=['fp'])
        t.person('pf', ['p1'], families=['fp'])
        t.person('pm', ['p2'], families=['fp'])
        t.family('fp', 'pf', 'pm', ['x'])
        r = B.person_entry(t.T, t.T['people']['x'])
        self.assertEqual((r['rule'], r['birth_year'], r['range']), ('parents-30', 1795, [1780, 1810]))
        self.assertEqual(r['sources'], ['p1', 'p2'])

    def test_the_first_source_is_the_earliest_event_that_gave_the_year(self):
        t = Tree()
        t.ev('a', 'Residence', 1744, True)
        t.ev('b', 'Residence', 1740, True)
        t.person('x', ['a', 'b'])
        r = row_of(t)
        self.assertEqual((r['birth_year'], r['sources']), (1715, ['b', 'a']))

    def test_an_undated_birth_event_means_fill_the_date_not_create_one(self):
        t = tree()
        self.assertEqual(row_of(t)['action'], 'create-event')
        t.T['events']['ub'] = {'handle': 'ub', 'type': 'Birth'}
        t.T['people']['x']['event_ref_list'].append({'ref': 'ub', 'role': 'Primary'})
        self.assertEqual(row_of(t)['action'], 'fill-date')

    def test_the_sibling_rule_names_the_events_at_the_median(self):
        t = Tree()
        for key, year in (('e1', 1700), ('e2', 1706), ('e3', 1710), ('e4', 1730)):
            t.ev(key, 'Birth', year, True)
        t.ev('d', 'Death', 1780, True)
        t.person('x', ['d'], parents=['f'])
        for n, key in enumerate(('e1', 'e2', 'e3', 'e4')):
            t.person(f's{n}', [key], parents=['f'])
        t.family('f', None, None, ['x', 's0', 's1', 's2', 's3'])
        r = row_of(t)
        self.assertEqual((r['rule'], r['birth_year'], r['sources']), ('siblings', 1708, ['e2', 'e3']))

    def test_a_sibling_with_a_birth_and_a_baptism_gives_only_the_earliest_event(self):
        t = Tree()
        t.ev('b1', 'Birth', 1740, True)
        t.ev('p1', 'Baptism', 1741, True)
        t.ev('b2', 'Birth', 1750, True)
        t.ev('b3', 'Birth', 1760, True)
        t.ev('d', 'Death', 1800, True)
        t.person('x', ['d'], parents=['f'])
        t.person('s1', ['p1', 'b1'], parents=['f'])
        t.person('s2', ['b2'], parents=['f'])
        t.person('s3', ['b3'], parents=['f'])
        t.family('f', None, None, ['x', 's1', 's2', 's3'])
        r = row_of(t)
        self.assertEqual((r['rule'], r['birth_year'], r['sources']), ('siblings', 1750, ['b2']))
        t.T['families']['f']['child_ref_list'] = t.T['families']['f']['child_ref_list'][:3]
        self.assertEqual(row_of(t)['sources'], ['b1', 'b2'])
        t.T['families']['f']['child_ref_list'] = t.T['families']['f']['child_ref_list'][:2]
        self.assertEqual(row_of(t)['sources'], ['b1'])
        t.T['families']['f']['child_ref_list'] = [{'ref': k, 'frel': 'Birth'} for k in ('x', 's1', 's2', 's3')]
        t.person('s4', [], parents=['f'])
        t.T['families']['f']['child_ref_list'].append({'ref': 's4', 'frel': 'Birth'})
        t.ev('b4', 'Birth', 1745, True)
        t.T['people']['s4']['event_ref_list'] = [{'ref': 'b4', 'role': 'Primary'}]
        self.assertEqual(row_of(t)['sources'], ['b4', 'b2'])

    def test_a_baptism_beats_the_child_and_is_high(self):
        r = row_of(tree(with_baptism=1802))
        self.assertEqual((r['rule'], r['birth_year'], r['confidence'], r['range']), ('baptism', 1802, 'high', [1801, 1802]))

    def test_a_dated_birth_is_never_replaced(self):
        t = tree()
        t.ev('b', 'Birth', 1800, True)
        t.T['people']['x']['event_ref_list'].append({'ref': 'b', 'role': 'Primary'})
        self.assertIsNone(row_of(t))

    def test_possibly_living_and_private_people_get_nothing(self):
        t = tree(child_year=1990)
        t.T['people']['x']['event_ref_list'] = []
        self.assertIsNone(row_of(t))
        t = tree()
        t.T['people']['x']['private'] = True
        self.assertIsNone(row_of(t))

    def test_an_estimate_after_an_own_event_is_a_conflict(self):
        t = tree(child_year=1850, death_year=1810)
        r = row_of(t)
        self.assertEqual((r['confidence'], r['conflict']), ('conflict', 'after-own-event'))

    def test_a_parent_less_than_14_years_older_is_a_conflict(self):
        t = tree()
        t.ev('pb', 'Birth', 1795, True)
        t.person('p', ['pb'])
        t.family('fp', 'p', None, ['x'])
        t.T['people']['x']['parent_family_list'] = ['fp']
        self.assertEqual(row_of(t)['conflict'], 'parent-too-close')

    def test_a_parent_exactly_14_years_older_is_allowed(self):
        t = tree()
        t.ev('pb', 'Birth', 1791, True)
        t.person('p', ['pb'])
        t.family('fp', 'p', None, ['x'])
        t.T['people']['x']['parent_family_list'] = ['fp']
        self.assertIsNone(row_of(t)['conflict'])

    def test_a_death_in_1920_counts_and_a_conflict_stays_out(self):
        t = tree(death_year=1920, child_year=1890)
        rows = B.report(t.T)['rows']
        self.assertEqual(len(B.server_rows(t.T, rows)), 1)
        self.assertEqual(B.server_rows(t.T, [dict(rows[0], confidence='conflict')]), [])

    def test_min_confidence_filters_rows_and_counts_and_rejects_other_values(self):
        t = tree()
        t.ev('bp', 'Baptism', 1802, True)
        t.person('y', ['bp', 'd'], families=['f'])
        t.person('z', ['d'], parents=['f'])
        t.T['families']['f']['child_ref_list'].append({'ref': 'z', 'frel': 'Birth'})
        low, med, high = (B.report(t.T, c) for c in ('low', 'medium', 'high'))
        self.assertEqual((len(low['rows']), len(med['rows']), len(high['rows'])), (3, 2, 1))
        self.assertEqual((low['covered'], high['covered'], high['by_rule']), (3, 1, {'baptism': 1}))
        self.assertEqual(high['min_confidence'], 'high')
        for bad in ('bogus', 'conflict'):
            with self.assertRaises(ValueError):
                B.report(t.T, bad)

    def test_old_batch_files_are_removed_before_new_ones_are_written(self):
        t = tree()
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / 'lote-007.csv').write_text('old')
            (Path(d) / 'keep.txt').write_text('mine')
            dump = Path(d) / 'dump.json'
            dump.write_text(json.dumps({k: list(v.values()) for k, v in t.T.items()}))
            with redirect_stdout(io.StringIO()):
                R.main(['estimated-batch', str(dump), '--csv-dir', d])
            self.assertEqual(sorted(p.name for p in Path(d).iterdir()), ['dump.json', 'keep.txt', 'lote-001.csv'])

    def test_the_default_batch_size_is_40(self):
        rows = [dict(person=f'I{n}', birth_year=1800, rule='child-25', sources=['E1']) for n in range(41)]
        self.assertEqual(len(B.csv_batches(rows)), 2)

    def test_the_server_rows_need_a_cited_death_up_to_1920(self):
        for kw, expect in (({}, 1), (dict(cited=False), 0), (dict(death_year=1950, child_year=1920), 0)):
            t = tree(**kw)
            rows = B.report(t.T)['rows']
            self.assertEqual(len(B.server_rows(t.T, rows)), expect, kw)

    def test_csv_batches_hold_at_most_the_size_and_repeat_the_header(self):
        rows = [dict(person=f'I{n}', birth_year=1800, rule='child-25', sources=['E1']) for n in range(5)]
        parts = B.csv_batches(rows, 2)
        self.assertEqual([p.count('\n') for p in parts], [3, 3, 2])
        self.assertTrue(parts[0].startswith('id_persona,campo,anio_estimado,regla,id_evento\nI0,Birth,1800,child-25,E1\n'))

    def test_the_command_prints_json_and_writes_the_batch_files(self):
        t = tree()
        with tempfile.TemporaryDirectory() as d:
            dump = Path(d) / 'dump.json'
            dump.write_text(json.dumps({k: list(v.values()) for k, v in t.T.items()}))
            out = io.StringIO()
            with redirect_stdout(out):
                code = R.main(['estimated-batch', str(dump), '--csv-dir', d])
            self.assertEqual(code, 0)
            self.assertEqual(json.loads(out.getvalue())['covered'], 1)
            self.assertIn('X,Birth,1805,child-25,kb', (Path(d) / 'lote-001.csv').read_text())



class NewConflicts(unittest.TestCase):
    def test_a_birth_after_the_fathers_death_is_a_conflict(self):
        t = tree()
        t.ev('fd', 'Death', 1797)
        t.person('gp', ['fd'], families=['fd'])
        t.family('fd', 'gp', None, ['x'])
        t.T['people']['x']['parent_family_list'] = ['fd']
        r = row_of(t)
        self.assertEqual((r['confidence'], r['conflict']), ('conflict', 'after-father-death'))

    def test_a_birth_too_late_for_a_dated_child_is_a_conflict(self):
        t = tree(child_year=1699, with_baptism=1720)
        r = row_of(t)
        self.assertEqual((r['confidence'], r['conflict']), ('conflict', 'after-child-birth'))

    def test_a_birth_a_lifespan_before_the_burial_is_a_conflict(self):
        t = tree(with_baptism=1500)
        t.T['events']['d']['type'] = 'Burial'
        r = row_of(t)
        self.assertEqual((r['confidence'], r['conflict']), ('conflict', 'too-old-at-burial'))


def x_rows(t):
    """The batch rows of person x, read through the whole-dump report."""
    return [r for r in B.report(t.T)['rows'] if r['person'] == 'X']


class OneSidedLinks(unittest.TestCase):
    """The batch reads the same two-sided family links as estimated-years."""

    def test_another_couples_marriage_is_ignored_and_a_mother_keeps_her_own(self):
        t = tree()
        t.T['families']['f'].update(father_handle=None, mother_handle='x')
        t.ev('mk', 'Marriage', 1820, True)
        t.T['families']['f']['event_ref_list'] = [{'ref': 'mk', 'role': 'Family'}]
        clean = x_rows(t)
        self.assertEqual([(r['rule'], r['birth_year'], r['sources']) for r in clean], [('marriage-25', 1795, ['mk'])])
        t.ev('mo', 'Marriage', 1780, True)
        t.person('a', families=['other'])
        t.person('b', families=['other'])
        t.family('other', 'a', 'b', events=['mo'])
        t.T['people']['x']['family_list'].append('other')
        self.assertEqual(x_rows(t), clean)

    def test_a_child_without_a_reverse_link_is_ignored(self):
        t = tree()
        clean = x_rows(t)
        t.ev('cb', 'Birth', 1810, True)
        t.person('c', ['cb'])
        t.T['families']['f']['child_ref_list'].append({'ref': 'c', 'frel': 'Birth'})
        self.assertEqual(x_rows(t), clean)
        t.T['people']['c']['parent_family_list'] = ['f']
        r = row_of(t)
        self.assertEqual((r['rule'], r['birth_year'], r['sources']), ('child-25', 1785, ['cb', 'kb']))


if __name__ == '__main__':
    unittest.main()
