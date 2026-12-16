import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from test_estimated_years import Tree
import gwt_report as R
import gwt_missing_acts as M


def tree(f_events=('fb', 'fd'), g_events=('gb', 'gd'), marriage_cited=True, private=False):
    """Invented: root r, child of f (father) and m (mother); f is the child of g and h. Birth acts: cited."""
    t = Tree()
    t.ev('rb', 'Birth', 1900, True)
    t.ev('fb', 'Birth', 1870, True)
    t.ev('fd', 'Death', 1930, True)
    t.ev('gb', 'Birth', 1840, True)
    t.ev('gd', 'Death', 1900)
    t.ev('mk', 'Marriage', 1895, marriage_cited)
    t.person('r', ['rb'], parents=['fr'])
    t.person('f', list(f_events), families=['fr'], parents=['fg'])
    t.person('m', ['fd'], families=['fr'])
    t.person('g', list(g_events), families=['fg'])
    t.person('h', ['fd'], families=['fg'])
    t.family('fr', 'f', 'm', ['r'], ['mk'])
    t.family('fg', 'g', 'h', ['f'])
    if private:
        t.T['people']['f']['private'] = True
    return t


def run_report(t, **kw):
    return M.report(t.T, 'r', **kw)


def by_person(result):
    return {r['person']: r for r in result['people']}


class Missing(unittest.TestCase):
    def test_a_missing_birth_act_with_parents_in_the_tree_is_link_unproven(self):
        t = tree(f_events=('fd',))
        row = by_person(run_report(t))['F']
        self.assertEqual((row['missing'], row['priority'], row['parents_in_tree']), (['birth'], 'link-unproven', True))

    def test_the_report_depth_does_not_hide_recorded_parents(self):
        t = tree(f_events=('fd',))
        row = by_person(run_report(t, max_generation=1))['F']
        self.assertEqual((row['priority'], row['parents_in_tree']), ('link-unproven', True))
        t.T['families']['fg']['private'] = True
        row = by_person(run_report(t, max_generation=1))['F']
        self.assertEqual((row['priority'], row['parents_in_tree']), ('dead-end', False))
        t.T['families']['fg'].pop('private')
        t.T['families']['fg']['child_ref_list'][0].update(frel='Adopted', mrel='Adopted')
        self.assertEqual(by_person(run_report(t, max_generation=1))['F']['priority'], 'dead-end')

    def test_a_missing_birth_act_without_parents_is_a_dead_end(self):
        t = tree(g_events=('fd',))
        t.T['families']['fg']['father_handle'] = 'g'
        row = by_person(run_report(t))['G']
        self.assertEqual((row['missing'], row['priority'], row['parents_in_tree']), (['birth'], 'dead-end', False))

    def test_only_a_missing_death_act_is_other(self):
        row = by_person(run_report(tree()))['G']
        self.assertEqual((row['missing'], row['priority']), (['death'], 'other-act'))

    def test_people_with_both_acts_are_not_listed_and_the_root_is_never_listed(self):
        names = by_person(run_report(tree()))
        self.assertNotIn('F', names)
        self.assertNotIn('R', names)

    def test_one_known_parent_is_enough_to_make_the_link_unproven(self):
        t = tree(f_events=('fd',))
        t.T['families']['fg']['mother_handle'] = None
        self.assertEqual(by_person(run_report(t))['F']['priority'], 'link-unproven')

    def test_the_root_is_not_listed_even_when_it_is_deceased_and_lacks_acts(self):
        t = tree()
        t.T['people']['r']['event_ref_list'] = [{'ref': 'gd', 'role': 'Primary'}]
        self.assertNotIn('R', by_person(run_report(t)))

    def test_a_couple_with_a_possibly_living_member_is_skipped(self):
        t = tree(marriage_cited=False)
        t.ev('mb', 'Birth', 1990, True)
        t.T['people']['m']['event_ref_list'] = [{'ref': 'mb', 'role': 'Primary'}]
        self.assertEqual([c['couple'] for c in run_report(t)['couples']], [['G', 'H']])

    def test_the_rows_are_ordered_link_unproven_first(self):
        t = tree(f_events=('fd',))
        order = [r['priority'] for r in run_report(t)['people']]
        self.assertEqual(order, sorted(order, key=lambda p: M.PRIORITY[p]))
        self.assertEqual(order[0], 'link-unproven')

    def test_a_couple_without_a_cited_marriage_act_is_listed(self):
        r = run_report(tree(marriage_cited=False))
        self.assertEqual([c['couple'] for c in r['couples']], [['F', 'M'], ['G', 'H']])
        self.assertEqual([c['couple'] for c in run_report(tree())['couples']], [['G', 'H']])

    def test_private_people_are_left_out_unless_the_local_flag_is_given(self):
        t = tree(f_events=('fd',), private=True)
        self.assertNotIn('F', by_person(run_report(t)))
        self.assertIn('F', by_person(run_report(t, include_private=True)))

    def test_the_year_hint_comes_from_the_estimate_rules(self):
        t = tree(f_events=('fd',))
        t.ev('mb', 'Birth', 1872, True)
        self.assertIsNotNone(by_person(run_report(t))['F']['hint']['year'])

    def test_counts_match_the_rows(self):
        r = run_report(tree(f_events=('fd',)))
        self.assertEqual((r['people_missing_acts'], sum(r['by_priority'].values())), (len(r['people']),) * 2)

    def test_the_command_prints_json_without_names(self):
        t = tree(f_events=('fd',))
        with tempfile.TemporaryDirectory() as d:
            dump = Path(d) / 'dump.json'
            dump.write_text(json.dumps({k: list(v.values()) for k, v in t.T.items()}))
            out = io.StringIO()
            with redirect_stdout(out):
                code = R.main(['missing-acts', str(dump), '--root', 'R'])
            self.assertEqual(code, 0)
            self.assertNotIn('Invented', out.getvalue())
            self.assertEqual(json.loads(out.getvalue())['root'], 'R')


if __name__ == '__main__':
    unittest.main()


def test_a_person_in_two_pedigree_slots_is_listed_once_with_the_lowest_slot():
    t = tree()
    t.T['families']['fg']['mother_handle'] = 'm'
    t.T['people']['m']['parent_family_handles'] = []
    result = run_report(t)
    ids = [r['person'] for r in result['people']]
    assert len(ids) == len(set(ids))
    slots = [n for n, h in P_slots(t) if h == 'm']
    assert len(slots) == 2
    assert by_person(result)['M']['slot'] == min(slots)
    assert result['people_missing_acts'] == len(result['people'])


def P_slots(t):
    import gwt_pedigree_reports as P
    return sorted(P.ancestry(t.T, 'r', 12, False)[0].items())


def hint_reports(t):
    """Read the full CLI result in both modes, using only an invented dump."""
    with tempfile.TemporaryDirectory() as d:
        dump = Path(d) / 'dump.json'
        dump.write_text(json.dumps({k: list(v.values()) for k, v in t.T.items()}))
        results = []
        for extra in ([], ['--include-private-deceased']):
            out = io.StringIO()
            with redirect_stdout(out):
                assert R.main(['missing-acts', str(dump), '--root', 'R', *extra]) == 0
            results.append(json.loads(out.getvalue()))
        return results


def test_year_hint_ignores_another_couples_marriage():
    t = tree(f_events=('fd',))
    t.person('x', families=['other'])
    t.person('y', families=['other'])
    t.ev('mp', 'Marriage', 1850)
    t.family('other', 'x', 'y', events=['mp'])
    clean = hint_reports(t)
    for report in clean:  # a recorded mother keeps her own marriage as a hint
        assert by_person(report)['M']['hint'] == dict(year=1870, rule='marriage-25', place=None)
    t.T['people']['f']['family_list'].append('other')
    assert hint_reports(t) == clean
    t.ev('mp', 'Marriage', 1860)
    assert hint_reports(t) == clean
    t.T['families']['other']['father_handle'] = 'f'
    for report, baseline in zip(hint_reports(t), clean):
        assert by_person(report)['F']['hint'] == dict(year=1835, rule='marriage-25', place=None)
        assert report['couples'] == baseline['couples']
    t.T['tags']['conflict'] = {'handle': 'conflict', 'name': 'conflict'}
    t.T['families']['other']['tag_list'] = ['conflict']
    assert hint_reports(t) == clean


def test_year_hint_ignores_a_child_without_a_reverse_link():
    t = tree(f_events=('fd',))
    t.T['families']['fr']['event_ref_list'] = []
    t.person('x', ['xb'])
    t.ev('xb', 'Birth', 1860)
    clean = hint_reports(t)
    child = {'ref': 'x', 'frel': 'Birth', 'mrel': 'Birth'}
    t.T['families']['fr']['child_ref_list'].append(child)
    assert hint_reports(t) == clean
    t.ev('xb', 'Birth', 1861)
    assert hint_reports(t) == clean
    t.T['people']['x']['parent_family_list'] = ['fr']
    for report, baseline in zip(hint_reports(t), clean):
        assert by_person(report)['F']['hint'] == dict(year=1836, rule='child-25', place=None)
        assert report['couples'] == baseline['couples']


def test_year_hint_ignores_a_sibling_without_a_reverse_link():
    t = tree(f_events=('fd',))
    t.person('s', ['sb'])
    t.ev('sb', 'Birth', 1868)
    clean = hint_reports(t)
    t.T['families']['fg']['child_ref_list'].append({'ref': 's', 'frel': 'Birth', 'mrel': 'Birth'})
    assert hint_reports(t) == clean
    t.T['people']['s']['parent_family_list'] = ['fg']
    for report in hint_reports(t):
        assert by_person(report)['F']['hint'] == dict(year=1868, rule='siblings', place=None)


def test_year_hint_skips_malformed_family_links():
    t = tree(f_events=('fd',))
    clean = hint_reports(t)
    t.T['people']['f']['family_list'].append(['fr'])
    t.T['families']['fr']['child_ref_list'].append({'frel': 'Birth', 'mrel': 'Birth'})
    assert hint_reports(t) == clean
