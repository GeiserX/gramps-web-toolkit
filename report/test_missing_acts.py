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
    t.cite()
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


def test_marriage_from_a_different_pair_never_suppresses_the_direct_gap():
    t = tree(marriage_cited=False)
    t.person('x')
    t.ev('mx', 'Marriage', 1889, True)
    t.family('prior', 'f', 'x', ['r'], ['mx'])
    t.T['families']['prior']['child_ref_list'][0]['mrel'] = 'Adopted'
    t.T['people']['r']['parent_family_list'].insert(0, 'prior')
    assert ['F', 'M'] in [r['couple'] for r in run_report(t)['couples']]


def test_a_second_visible_family_with_the_same_pair_can_hold_the_citation():
    t = tree(marriage_cited=False)
    t.ev('same', 'Marriage', 1895, True)
    t.family('other', 'f', 'm', ['r'], ['same'])
    t.T['people']['r']['parent_family_list'].append('other')
    assert ['F', 'M'] not in [r['couple'] for r in run_report(t)['couples']]
    t.T['families']['other']['private'] = 'unknown'
    # The ancestry report may withhold disputed slots. The selector must never borrow the hidden citation.
    families = list(M.couple_families(t.T, t.T['people']['r'], ('f', 'm'), False))
    assert [family['handle'] for family in families] == ['fr']


def test_family_without_reciprocal_child_link_does_not_close_the_gap():
    t = tree(marriage_cited=False)
    t.ev('same', 'Marriage', 1895, True)
    t.family('other', 'f', 'm', [], ['same'])
    t.T['people']['r']['parent_family_list'].insert(0, 'other')
    assert ['F', 'M'] in [r['couple'] for r in run_report(t)['couples']]


def test_a_dangling_citation_never_closes_a_gap():
    t = tree(marriage_cited=False)
    t.T['events']['mk']['citation_list'] = ['ghost']
    assert ['F', 'M'] in [r['couple'] for r in run_report(t)['couples']]
    t.T['citations']['ghost'] = {'handle': 'ghost'}
    assert ['F', 'M'] in [r['couple'] for r in run_report(t)['couples']]
    t.T['citations']['ghost']['source_handle'] = 's'
    assert ['F', 'M'] not in [r['couple'] for r in run_report(t)['couples']]


def test_a_private_citation_or_source_counts_only_in_the_private_run():
    t = tree()
    t.T['citations']['c']['private'] = True
    assert ['F', 'M'] in [r['couple'] for r in run_report(t)['couples']]
    assert ['F', 'M'] not in [r['couple'] for r in run_report(t, include_private=True)['couples']]
    t.T['citations']['c'].pop('private')
    t.T['sources']['s']['private'] = True
    assert ['F', 'M'] in [r['couple'] for r in run_report(t)['couples']]


def test_a_private_marriage_event_counts_only_in_the_private_run():
    t = tree()
    t.T['events']['mk']['private'] = True
    assert ['F', 'M'] in [r['couple'] for r in run_report(t)['couples']]
    assert ['F', 'M'] not in [r['couple'] for r in run_report(t, include_private=True)['couples']]


def test_a_duplicate_family_where_the_child_is_not_birth_linked_does_not_close_the_gap():
    t = tree(marriage_cited=False)
    t.ev('same', 'Marriage', 1895, True)
    t.family('other', 'f', 'm', ['r'], ['same'])
    t.T['people']['r']['parent_family_list'].insert(0, 'other')
    for relation in ('Adopted', 'Stepchild'):
        t.T['families']['other']['child_ref_list'][0]['mrel'] = relation
        assert ['F', 'M'] in [r['couple'] for r in run_report(t)['couples']]


def test_a_persons_dangling_birth_citation_does_not_count_as_an_act():
    t = tree()
    t.T['events']['fb']['citation_list'] = ['ghost']
    assert 'birth' in by_person(run_report(t))['F']['missing']


def test_a_rival_union_of_the_only_known_parent_is_not_the_couples_family():
    t = tree(marriage_cited=False)
    t.person('x')
    t.ev('mx2', 'Marriage', 1889)
    t.family('prior', 'f', 'x', ['r'], ['mx2'])
    t.T['tags']['ct'] = {'handle': 'ct', 'name': 'conflicto'}
    t.T['people']['x']['tag_list'] = ['ct']
    t.T['people']['r']['parent_family_list'] = ['prior']
    couples = [r['couple'] for r in run_report(t)['couples']]
    assert ['F'] not in couples


def test_hints_never_reveal_what_only_private_records_say():
    t = tree()
    t.T['events']['fb']['private'] = True
    t.T['events']['fb']['date'] = {'calendar': 0, 'modifier': 0, 'dateval': [1, 1, 1865, False]}
    t.T['places']['pl'] = {'handle': 'pl', 'name': {'string': 'Villazul'}}
    t.T['events']['fb']['place'] = 'pl'
    t.T['families']['fr']['event_ref_list'] = []
    t.T['people']['r']['event_ref_list'] = []
    t.T['families']['fg']['child_ref_list'] = []
    t.T['people']['f']['parent_family_list'] = []
    result = run_report(t)
    assert by_person(result)['F']['hint'] == {'year': 1905, 'rule': 'event-25', 'place': None}
    assert 'Villazul' not in json.dumps(result, ensure_ascii=False)
    t2 = tree()
    t2.T['places']['pl'] = {'handle': 'pl', 'name': {'string': 'Villazul'}}
    t2.T['events']['fb']['place'] = 'pl'
    t2.T['people']['f']['event_ref_list'][0]['private'] = True
    assert by_person(run_report(t2))['F']['hint']['place'] is None


def test_a_private_place_never_leaks_into_a_hint():
    t = tree(f_events=('fd',))
    t.ev('fx', 'Birth', 1865)
    t.T['places']['pl'] = {'handle': 'pl', 'private': True, 'name': {'string': 'Villazul'}}
    t.T['events']['fx']['place'] = 'pl'
    t.T['people']['f']['event_ref_list'].append({'ref': 'fx', 'role': 'Primary'})
    assert by_person(run_report(t))['F']['hint']['place'] is None


def test_a_malformed_source_handle_keeps_the_gap_listed():
    t = tree()
    for bad in (['s'], {'handle': 's'}):
        t.T['citations']['c']['source_handle'] = bad
        assert ['F', 'M'] in [r['couple'] for r in run_report(t)['couples']]


def test_the_public_report_ignores_every_change_to_private_records():
    t = tree(f_events=('fd',))
    t.person('s')
    t.T['people']['s']['private'] = True
    t.ev('sb', 'Birth', 1811)
    t.T['people']['s']['event_ref_list'] = [{'ref': 'sb', 'role': 'Primary'}]
    t.T['families']['fg']['child_ref_list'].append({'ref': 's', 'frel': 'Birth'})
    t.person('s2')
    t.ev('s2b', 'Birth', 1650)
    t.T['people']['s2']['event_ref_list'] = [{'ref': 's2b', 'role': 'Primary'}]
    t.T['families']['fg']['child_ref_list'].append({'ref': 's2', 'frel': 'Birth', 'private': True})
    t.person('m2')
    t.ev('mp', 'Marriage', 1766)
    t.family('fp', 'f', 'm2', [], ['mp'])
    t.T['families']['fp']['private'] = True
    t.T['people']['f']['family_list'].append('fp')
    t.T['places']['pl'] = {'handle': 'pl', 'private': True, 'name': {'string': 'Villazul'}}
    t.T['events']['fd']['place'] = 'pl'
    t.T['events']['fd']['attribute_list'] = [{'type': 'Edad en acta', 'value': '30', 'private': True}]
    before = json.dumps(run_report(t), ensure_ascii=False, sort_keys=True)
    assert by_person(json.loads(before))['F']['hint'] == {'year': 1870, 'rule': 'marriage-25', 'place': None}
    t.T['events']['sb']['date'] = {'calendar': 0, 'modifier': 0, 'dateval': [1, 1, 1500, False]}
    t.T['events']['s2b']['date'] = {'calendar': 0, 'modifier': 0, 'dateval': [1, 1, 1400, False]}
    t.T['events']['mp']['date'] = {'calendar': 0, 'modifier': 0, 'dateval': [1, 1, 1350, False]}
    t.T['places']['pl']['name'] = {'string': 'Otrolugar'}
    t.T['events']['fd']['attribute_list'][0]['value'] = '29'
    after = json.dumps(run_report(t), ensure_ascii=False, sort_keys=True)
    assert after == before


def test_a_visible_age_in_act_still_feeds_the_hint_but_a_private_one_does_not():
    t = tree(f_events=('fd',))
    t.T['events']['fd']['attribute_list'] = [{'type': 'Edad en acta', 'value': '75'}]
    assert by_person(run_report(t))['F']['hint']['year'] == 1855
    t.T['events']['fd']['attribute_list'][0]['private'] = True
    assert by_person(run_report(t))['F']['hint']['year'] == 1870


def test_malformed_references_do_not_break_the_public_view():
    t = tree(f_events=('fd',))
    t.T['people']['z'] = {'handle': 'z', 'gramps_id': 'Z', 'event_ref_list': [{'ref': ['zz'], 'role': 'Primary'}, 'junk'],
                          'family_list': [['fr'], None], 'parent_family_list': [{'x': 1}]}
    t.T['people']['f']['family_list'].append(['fr'])
    t.T['families']['fg']['child_ref_list'].append({'ref': ['z'], 'frel': 'Birth'})
    t.T['families']['fz'] = {'handle': 'fz', 'father_handle': [], 'mother_handle': {}, 'child_ref_list': [{'ref': 'z'}]}
    assert json.dumps(run_report(t)) == json.dumps(run_report(tree(f_events=('fd',))))


def cli_hints(t, include_private):
    with tempfile.TemporaryDirectory() as d:
        dump = Path(d) / 'dump.json'
        dump.write_text(json.dumps({k: list(v.values()) for k, v in t.T.items()}))
        out = io.StringIO()
        args = ['missing-acts', str(dump), '--root', 'R']
        if include_private:
            args.append('--include-private-deceased')
        with redirect_stdout(out):
            assert R.main(args) == 0
        return json.loads(out.getvalue())


def test_cli_marriage_hint_requires_the_person_to_be_a_recorded_partner():
    t = tree(f_events=('fd',))
    t.person('x', families=['other'])
    t.person('y', families=['other'])
    t.ev('other-marriage', 'Marriage', 1850, True)
    t.family('other', 'x', 'y', events=['other-marriage'])
    modes = (False, True)
    before = [cli_hints(t, p) for p in modes]
    for report in before:
        assert by_person(report)['M']['hint'] == dict(year=1870, rule='marriage-25', place=None)
    t.T['people']['f']['family_list'].append('other')
    assert [cli_hints(t, p) for p in modes] == before
    t.ev('other-marriage', 'Marriage', 1860, True)
    assert [cli_hints(t, p) for p in modes] == before
    t.T['families']['other']['father_handle'] = 'f'
    for p, baseline in zip(modes, before):
        report = cli_hints(t, p)
        assert by_person(report)['F']['hint'] == dict(year=1835, rule='marriage-25', place=None)
        assert report['couples'] == baseline['couples']


def test_cli_child_hint_requires_the_child_to_link_back_to_the_family():
    t = tree(f_events=('fd',))
    t.T['families']['fr']['event_ref_list'] = []
    t.person('x', ['xb'])
    t.ev('xb', 'Birth', 1860)
    modes = (False, True)
    before = [cli_hints(t, p) for p in modes]
    t.T['families']['fr']['child_ref_list'].append({'ref': 'x', 'frel': 'Birth'})
    assert [cli_hints(t, p) for p in modes] == before
    t.ev('xb', 'Birth', 1861)
    assert [cli_hints(t, p) for p in modes] == before
    t.T['people']['x']['parent_family_list'] = ['fr']
    for p, baseline in zip(modes, before):
        report = cli_hints(t, p)
        assert by_person(report)['F']['hint'] == dict(year=1836, rule='child-25', place=None)
        assert report['couples'] == baseline['couples']


def test_cli_parent_hint_requires_the_family_to_link_back_to_the_person():
    t = tree(f_events=('fd',))
    t.T['families']['fr']['event_ref_list'] = []
    t.T['events']['rb'].pop('date')
    t.T['people']['f']['parent_family_list'] = []
    t.person('x', ['xb'])
    t.ev('xb', 'Birth', 1800)
    t.family('other', 'x')
    modes = (False, True)
    before = [cli_hints(t, p) for p in modes]
    t.T['people']['f']['parent_family_list'].append('other')
    assert [cli_hints(t, p) for p in modes] == before
    t.ev('xb', 'Birth', 1801)
    assert [cli_hints(t, p) for p in modes] == before
    t.T['families']['other']['child_ref_list'].append({'ref': 'f', 'frel': 'Birth'})
    for p in modes:
        assert by_person(cli_hints(t, p))['F']['hint'] == dict(year=1831, rule='parents-30', place=None)


def test_cli_hint_does_not_fall_back_to_a_record_removed_from_the_view():
    t = tree(f_events=('fd',))
    t.T['people']['f']['private'] = 0
    t.person('x', families=['other'])
    t.person('y', families=['other'])
    t.ev('other-marriage', 'Marriage', 1850)
    t.family('other', 'x', 'y', events=['other-marriage'])
    t.T['people']['f']['family_list'].append('other')
    before = cli_hints(t, False)
    assert by_person(before)['F']['hint'] == dict(year=None, rule=None, place=None)
    t.ev('other-marriage', 'Marriage', 1860)
    assert cli_hints(t, False) == before


def test_year_hint_does_not_use_a_sibling_without_a_reverse_link():
    t = tree(f_events=('fd',))
    t.person('s', ['sb'])
    t.ev('sb', 'Birth', 1868)
    modes = (False, True)
    clean = [cli_hints(t, p) for p in modes]
    t.T['families']['fg']['child_ref_list'].append({'ref': 's', 'frel': 'Birth', 'mrel': 'Birth'})
    assert [cli_hints(t, p) for p in modes] == clean
    t.T['people']['s']['parent_family_list'] = ['fg']
    for p in modes:
        assert by_person(cli_hints(t, p))['F']['hint'] == dict(year=1868, rule='siblings', place=None)


def test_private_hint_view_skips_malformed_family_links():
    t = tree(f_events=('fd',))
    clean = cli_hints(t, True)
    t.T['people']['f']['family_list'].append(['fr'])
    t.T['families']['fr']['child_ref_list'].append({'frel': 'Birth', 'mrel': 'Birth'})
    assert cli_hints(t, True) == clean


def test_hidden_person_and_hidden_child_ref_do_not_supply_sibling_year_in_default_mode():
    for hide in ('person', 'child_ref'):
        t = tree(f_events=('fd',))
        t.T['families']['fr']['event_ref_list'] = []
        t.T['events']['rb'].pop('date')
        baseline = cli_hints(t, False)
        t.ev('sb', 'Birth', 1846)
        t.person('s', ['sb'], parents=['fg'])
        link = {'ref': 's', 'frel': 'Birth', 'mrel': 'Birth'}
        t.T['families']['fg']['child_ref_list'].append(link)
        hidden = t.T['people']['s'] if hide == 'person' else link
        hidden['private'] = True
        assert cli_hints(t, False) == baseline
        assert by_person(cli_hints(t, True))['F']['hint'] == dict(year=1846, rule='siblings', place=None)


class SharedVisibility(unittest.TestCase):
    def test_both_reports_use_the_same_guard(self):
        self.assertIs(M.visible_link, M.E.visible)

    def test_visibility_for_each_shape_and_scope(self):
        for include_private in (False, True):
            for record, allowed in ((None, False), ([], False), ({}, True), ({'private': False}, True),
                                    ({'private': True}, include_private), ({'private': None}, False),
                                    ({'private': 0}, False), ({'private': ''}, False), ({'private': 'yes'}, False)):
                with self.subTest(record=record, include_private=include_private):
                    self.assertIs(M.visible_link(record, include_private), allowed)

    def test_invalid_private_flags_on_a_citation_or_source_never_close_the_gap(self):
        for record_kind in ('citations', 'sources'):
            for include_private in (False, True):
                with self.subTest(record_kind=record_kind, include_private=include_private):
                    t = tree()
                    record = next(iter(t.T[record_kind].values()))
                    record['private'] = 'yes'
                    self.assertFalse(M.cited(t.T, t.T['people']['f'], M.BIRTH, include_private))


def private_tree():
    """Both parents of the root are private, so the default privacy setting hides the whole line."""
    t = tree(private=True)
    t.T['people']['m']['private'] = True
    return t


class PrivacyZeros(unittest.TestCase):
    """A tree whose parents are all private: the report lists nobody, and it must say why."""

    def test_a_parent_hidden_by_privacy_is_named_as_privacy_and_not_as_ambiguity(self):
        result = run_report(private_tree())
        self.assertEqual((result['ancestors_listed'], result['people']), (0, []))
        self.assertIn('private-link-excluded', result['excluded_links'])
        self.assertNotIn('ambiguous-parents-excluded', result['excluded_links'])

    def test_it_says_how_many_links_it_excluded_and_which_flag_opens_them(self):
        result = run_report(private_tree())
        self.assertEqual(result['excluded_links'], {'private-link-excluded': 2})
        self.assertIn('--include-private-deceased', result['note'])

    def test_with_the_private_flag_the_same_tree_is_listed_and_says_nothing(self):
        result = run_report(private_tree(), include_private=True)
        self.assertEqual(result['ancestors_listed'], 4)
        self.assertEqual((result['excluded_links'], result['note']), ({}, ''))

    def test_a_tree_that_still_lists_someone_says_nothing_about_the_links_it_dropped(self):
        result = run_report(tree(private=True))
        self.assertEqual((result['ancestors_listed'], result['excluded_links']),
                         (1, {'private-link-excluded': 1}))
        self.assertEqual(result['note'], '')

    def test_two_families_naming_different_fathers_are_ambiguous_and_said_so(self):
        t = tree()
        t.person('f2', ['fd'])
        t.family('fr2', 'f2', 'm', ['r'])
        t.T['people']['r']['parent_family_list'] = ['fr', 'fr2']
        result = run_report(t)
        self.assertEqual(result['excluded_links'], {'ambiguous-parents-excluded': 1})
        self.assertEqual(result['note'], '')
