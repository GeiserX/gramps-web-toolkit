import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
import gwt_report as R
import gwt_estimated_years as E


def date(year):
    return {'calendar': 0, 'modifier': 0, 'dateval': [1, 1, year, False]}


class Tree:
    """Invented trees: ev(id, type, year, cited, age) then person(id, events, families, parent_family)."""

    def __init__(self):
        self.T = {name: {} for name in R.CLASSES.values()}

    def ev(self, key, kind, year=None, cited=False, age=None):
        e = {'handle': key, 'type': kind}
        if year:
            e['date'] = date(year)
        if cited:
            e['citation_list'] = ['c']
        if age:
            e['attribute_list'] = [{'type': 'Edad en acta', 'value': age}]
        self.T['events'][key] = e

    def cite(self, key='c', source='s'):
        self.T['sources'][source] = {'handle': source, 'gramps_id': source.upper()}
        self.T['citations'][key] = {'handle': key, 'source_handle': source}

    def person(self, key, events=(), families=(), parents=()):
        self.T['people'][key] = {'handle': key, 'gramps_id': key.upper(), 'primary_name': {'first_name': 'Invented ' + key},
                                 'event_ref_list': [{'ref': e, 'role': 'Primary'} for e in events],
                                 'family_list': list(families), 'parent_family_list': list(parents)}

    def family(self, key, father=None, mother=None, children=(), events=()):
        self.T['families'][key] = {'handle': key, 'father_handle': father, 'mother_handle': mother,
                                   'child_ref_list': [{'ref': c, 'frel': 'Birth'} for c in children],
                                   'event_ref_list': [{'ref': e, 'role': 'Family'} for e in events]}


def base(dad_events=(), dad_families=('fd',), extra_kids=(), marriage=None, mom_events=()):
    """root R is the child of dad F and mom M, who are the parents in family 'fr'."""
    t = Tree()
    t.ev('rb', 'Birth', 1900, True)
    t.person('r', ['rb'], parents=['fr'])
    t.person('f', dad_events, families=['fr'], parents=['fd'] if 'fd' in dad_families else [])
    t.person('m', mom_events, families=['fr'])
    t.family('fr', 'f', 'm', ['r'] + list(extra_kids), [marriage] if marriage else [])
    return t


class Rules(unittest.TestCase):
    def test_the_birth_event_alone_is_acta_and_an_uncited_one_is_not(self):
        t = base(['b'])
        t.cite()
        t.ev('b', 'Birth', 1850, True)
        self.assertEqual(E.person_row(t.T, t.T['people']['f'], 2)['birth']['cls'], 'acta')
        t.T['events']['b'].pop('citation_list')
        self.assertEqual(E.person_row(t.T, t.T['people']['f'], 2)['birth']['cls'], 'no-citation')

    def test_baptism_year_is_the_first_rule(self):
        t = base(['bp'])
        t.ev('bp', 'Baptism', 1851)
        b = E.person_row(t.T, t.T['people']['f'], 2)['birth']
        self.assertEqual((b['cls'], b['rule'], b['year']), ('estimated', 'baptism', 1851))

    def test_marriage_year_minus_25(self):
        t = base(marriage='mar')
        t.ev('mar', 'Marriage', 1875)
        b = E.person_row(t.T, t.T['people']['f'], 2)['birth']
        self.assertEqual((b['rule'], b['year']), ('marriage-25', 1850))

    def test_earliest_child_minus_25(self):
        t = base()
        b = E.person_row(t.T, t.T['people']['f'], 2)['birth']
        self.assertEqual((b['rule'], b['year']), ('child-25', 1875))

    def test_median_of_dated_siblings(self):
        t = base()
        for k, y in (('s1', 1840), ('s2', 1846), ('s3', 1860)):
            t.ev('e' + k, 'Birth', y)
            t.person(k, ['e' + k], parents=['fd'])
        t.family('fd', None, None, ['f', 's1', 's2', 's3'])
        b = E.person_row(t.T, t.T['people']['f'], 2)['birth']
        self.assertEqual((b['rule'], b['year']), ('siblings', 1846))

    def test_a_sibling_with_a_birth_and_a_baptism_counts_once_in_the_median(self):
        t = base()
        t.ev('b1', 'Birth', 1840)
        t.ev('p1', 'Baptism', 1840)
        t.ev('b2', 'Birth', 1850)
        t.ev('b3', 'Birth', 1860)
        t.person('s1', ['b1', 'p1'], parents=['fd'])
        t.person('s2', ['b2'], parents=['fd'])
        t.person('s3', ['b3'], parents=['fd'])
        t.family('fd', None, None, ['f', 's1', 's2', 's3'])
        b = E.person_row(t.T, t.T['people']['f'], 2)['birth']
        self.assertEqual((b['rule'], b['year']), ('siblings', 1850))
        self.assertEqual(E.born_years(t.T, [t.T['people']['s1']]), [1840])

    def test_mean_of_the_parents_birth_years_plus_30(self):
        t = base()
        t.ev('gb', 'Birth', 1800)
        t.ev('hb', 'Birth', 1810)
        t.person('g', ['gb'])
        t.person('h', ['hb'])
        t.family('fd', 'g', 'h', ['f'])
        t.T['families']['fr']['child_ref_list'] = []
        b = E.person_row(t.T, t.T['people']['f'], 2)['birth']
        self.assertEqual((b['rule'], b['year']), ('parents-30', 1835))

    def test_age_written_in_the_death_act(self):
        t = base(['dd'])
        t.ev('dd', 'Death', 1900, True, '70 ans')
        b = E.person_row(t.T, t.T['people']['f'], 2)['birth']
        self.assertEqual((b['rule'], b['year']), ('age-in-act', 1830))

    def test_an_ambiguous_or_absurd_age_is_ignored(self):
        for text in ('56 [antes 91]', 'ochenta', '0 años', '150 años', ''):
            t = base(['dd'])
            t.ev('dd', 'Death', 1900, True, text)
            self.assertNotIn('age-in-act', E.birth_candidates(t.T, t.T['people']['f']), text)

    def test_a_baptism_as_padrino_bounds_birth_and_death(self):
        t = base()
        t.ev('bp', 'Baptism', 1780, True)
        t.ev('bp2', 'Baptism', 1795, True)
        t.T['families']['fr']['child_ref_list'] = []
        t.T['people']['f']['event_ref_list'].append({'ref': 'bp', 'role': 'Padrino'})
        t.T['people']['f']['event_ref_list'].append({'ref': 'bp2', 'role': 'Padrino'})
        row = E.person_row(t.T, t.T['people']['f'], 2)
        self.assertEqual((row['birth']['rule'], row['birth']['year']), ('padrino', 1765))
        self.assertEqual((row['death']['rule'], row['death']['year']), ('padrino-alive', 1795))

    def test_madrina_counts_and_a_witness_does_not(self):
        t = base()
        t.ev('bp', 'Baptism', 1790, True)
        t.ev('wt', 'Baptism', 1770, True)
        t.T['families']['fr']['child_ref_list'] = []
        refs = t.T['people']['f']['event_ref_list']
        refs.append({'ref': 'wt', 'role': 'Witness'})
        refs.append({'ref': 'bp', 'role': 'Madrina'})
        row = E.person_row(t.T, t.T['people']['f'], 2)
        self.assertEqual((row['birth']['rule'], row['birth']['year']), ('padrino', 1775))

    def test_the_padrino_bound_beats_the_earliest_event_guess(self):
        t = base(['oc'])
        t.ev('oc', 'Occupation', 1790)
        t.ev('bp', 'Baptism', 1770, True)
        t.T['families']['fr']['child_ref_list'] = []
        t.T['people']['f']['event_ref_list'].append({'ref': 'bp', 'role': 'Padrino'})
        b = E.person_row(t.T, t.T['people']['f'], 2)['birth']
        self.assertEqual((b['rule'], b['year']), ('padrino', 1755))

    def test_a_godparent_role_on_a_non_baptism_does_not_count(self):
        t = base()
        t.ev('m', 'Marriage', 1780, True)
        t.T['families']['fr']['child_ref_list'] = []
        t.T['people']['f']['event_ref_list'].append({'ref': 'm', 'role': 'Padrino'})
        self.assertEqual(E.person_row(t.T, t.T['people']['f'], 2)['birth']['cls'], 'no-date')

    def test_own_dated_event_minus_25_is_the_last_birth_rule(self):
        t = base(['oc'])
        t.ev('oc', 'Occupation', 1880)
        t.T['families']['fr']['child_ref_list'] = []
        b = E.person_row(t.T, t.T['people']['f'], 2)['birth']
        self.assertEqual((b['rule'], b['year']), ('event-25', 1855))

    def test_nothing_dated_is_no_date(self):
        t = base()
        t.T['families']['fr']['child_ref_list'] = []
        self.assertEqual(E.person_row(t.T, t.T['people']['f'], 2)['birth']['cls'], 'no-date')

    def test_death_rules_burial_then_last_event_then_children(self):
        t = base(['bu'])
        t.ev('bu', 'Burial', 1890)
        d = E.person_row(t.T, t.T['people']['f'], 2)['death']
        self.assertEqual((d['rule'], d['year']), ('burial', 1890))
        t = base(['oc'])
        t.ev('oc', 'Occupation', 1885)
        d = E.person_row(t.T, t.T['people']['f'], 2)['death']
        self.assertEqual((d['rule'], d['year']), ('last-event', 1885))
        d = E.person_row(base().T, base().T['people']['f'], 2)['death']
        self.assertEqual((d['rule'], d['year']), ('children-born', 1900))

    def test_the_latest_of_several_events_and_children_is_used_for_death(self):
        t = base(['o1', 'o2'])
        t.ev('o1', 'Occupation', 1860)
        t.ev('o2', 'Residence', 1880)
        self.assertEqual(E.person_row(t.T, t.T['people']['f'], 2)['death']['year'], 1880)
        t = base()
        t.ev('k2', 'Birth', 1905)
        t.person('k2n', ['k2'], parents=['fr'])
        t.T['families']['fr']['child_ref_list'].append({'ref': 'k2n', 'frel': 'Birth'})
        self.assertEqual(E.person_row(t.T, t.T['people']['f'], 2)['death']['year'], 1905)

    def test_the_death_event_is_acta_when_cited(self):
        t = base(['dd'])
        t.cite()
        t.ev('dd', 'Death', 1890, True)
        self.assertEqual(E.person_row(t.T, t.T['people']['f'], 2)['death']['cls'], 'acta')


class Report(unittest.TestCase):
    def test_possibly_living_ancestors_are_left_out_and_listed(self):
        t = base(['oc'])
        t.ev('oc', 'Occupation', 1985)
        t.T['events']['rb']['date'] = date(2000)
        r = E.report(t.T, 'r', 3, True)
        self.assertEqual(r['excluded_possibly_living'], ['F', 'M'])
        self.assertEqual(r['people'], [])

    def test_deceased_by_a_death_fact_or_birth_up_to_1900_stay_in(self):
        t = base(['dd'], mom_events=['mb'])
        t.ev('dd', 'Death', None)
        t.ev('mb', 'Birth', 1900, True)
        r = E.report(t.T, 'r', 3, True)
        self.assertEqual(sorted(p['person'] for p in r['people']), ['F', 'M'])
        t.T['events']['mb']['date'] = date(1901)
        self.assertEqual(E.report(t.T, 'r', 3, True)['excluded_possibly_living'], ['M'])

    def test_gain_counts_who_each_rule_colours_alone_and_first(self):
        t = base(marriage='mar')
        t.ev('mar', 'Marriage', 1875)
        r = E.report(t.T, 'r', 3, True)
        birth = r['gain']['birth']
        self.assertEqual(birth['alone']['marriage-25'], 2)  # both spouses
        self.assertEqual(birth['alone']['child-25'], 2)
        self.assertEqual(birth['new_colours']['marriage-25'], 2)  # the earlier rule takes both
        self.assertEqual(birth['new_colours']['child-25'], 0)
        self.assertEqual(birth['classes'], {'estimated': 2})
        self.assertEqual(r['by_generation'][1]['birth_estimated'], 2)

    def test_run_prints_json_and_never_writes(self):
        t = base()
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'dump.json'
            path.write_text(json.dumps({'objects': {k: list(v.values()) for k, v in t.T.items()}}), encoding='utf-8')
            args = R.build_parser().parse_args(['estimated-years', str(path), '--root', 'R', '--include-private-deceased'])
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(E.run(args), 0)
            self.assertEqual(json.loads(out.getvalue())['schema_version'], 2)
            self.assertEqual(sorted(p.name for p in Path(d).iterdir()), ['dump.json'])


if __name__ == '__main__':
    unittest.main()


class Bounds(unittest.TestCase):
    def _grandfather_died(self, t, year):
        t.ev('fd', 'Death', year)
        t.person('gp', ['fd'], families=['fd'])
        t.family('fd', 'gp', None, ['f'])
        t.T['events']['rb'].pop('date')  # no dated child of f: no child rule, no child cap

    def test_a_birth_after_the_fathers_death_is_dropped_and_marked(self):
        t = base()
        self._grandfather_died(t, 1897)
        t.ev('mar', 'Marriage', 1926)
        t.T['people']['f']['event_ref_list'] = [{'ref': 'mar', 'role': 'Primary'}]
        b = E.person_row(t.T, t.T['people']['f'], 2)['birth']
        self.assertEqual(b['cls'], 'no-date')
        self.assertEqual(b['dropped'], {'event-25': "1901 (after the father's death)"})

    def test_a_posthumous_birth_within_a_year_stands(self):
        t = base()
        self._grandfather_died(t, 1897)
        t.ev('mar', 'Marriage', 1923)
        t.T['people']['f']['event_ref_list'] = [{'ref': 'mar', 'role': 'Primary'}]
        b = E.person_row(t.T, t.T['people']['f'], 2)['birth']
        self.assertEqual((b['cls'], b['year']), ('estimated', 1898))

    def test_a_birth_too_late_for_a_dated_child_falls_back_to_a_consistent_rule(self):
        t = base(marriage='mar', extra_kids=('k',))
        t.ev('mar', 'Marriage', 1739)
        t.ev('kb', 'Birth', 1699, True)
        t.person('k', ['kb'])
        b = E.person_row(t.T, t.T['people']['m'], 2)['birth']
        self.assertEqual((b['cls'], b['rule'], b['year']), ('estimated', 'child-25', 1674))
        self.assertEqual(b['dropped'], {'marriage-25': '1714 (after a child)'})

    def test_a_birth_a_lifespan_before_the_burial_is_dropped(self):
        t = base(['bu', 'bp'])
        t.ev('bu', 'Burial', 1900)
        t.ev('bp', 'Baptism', 1780)
        t.T['events']['rb'].pop('date')
        b = E.person_row(t.T, t.T['people']['f'], 2)['birth']
        self.assertEqual(b['cls'], 'no-date')
        self.assertEqual(b['dropped'], {'baptism': '1780 (more than 110 before the burial)',
                                        'event-25': '1755 (more than 110 before the burial)'})

    def test_an_estimate_inside_the_bounds_keeps_its_rule(self):
        t = base(['bp'])
        t.ev('bp', 'Baptism', 1851)
        b = E.person_row(t.T, t.T['people']['f'], 2)['birth']
        self.assertEqual((b['cls'], b['rule'], b['year']), ('estimated', 'baptism', 1851))
        self.assertNotIn('dropped', b)

    def test_a_birth_after_the_own_death_falls_back_to_a_consistent_rule(self):
        t = base(['bp', 'dd'])
        t.ev('bp', 'Baptism', 1810)
        t.ev('dd', 'Death', 1800)
        t.T['events']['rb'].pop('date')
        b = E.person_row(t.T, t.T['people']['f'], 2)['birth']
        self.assertEqual((b['cls'], b['rule'], b['year']), ('estimated', 'event-25', 1775))
        self.assertEqual(b['dropped'], {'baptism': '1810 (after own death or burial)'})


def cli_result(t, private=False):
    with tempfile.TemporaryDirectory() as d:
        dump = Path(d) / 'dump.json'
        dump.write_text(json.dumps({k: list(v.values()) for k, v in t.T.items()}))
        out = io.StringIO()
        with redirect_stdout(out):
            assert R.main(['estimated-years', str(dump), '--root', 'R', *(
                ['--include-private-deceased'] if private else [])]) == 0
        return json.loads(out.getvalue())


def test_cli_invalid_alternative_is_equivalent_to_absence_in_both_modes():
    for record in ('family', 'link'):
        for father in ('f', 'x'):
            t = base(['b'], mom_events=['mb'])
            t.ev('b', 'Birth', 1850)
            t.ev('mb', 'Birth', 1851)
            t.person('x', ['xb'])
            t.ev('xb', 'Birth', 1848)
            clean = [cli_result(t, private) for private in (False, True)]
            assert all([p['person'] for p in r['people']] == ['F', 'M'] for r in clean)
            t.family('alt', father, 'm', ['r'])
            t.T['people']['r']['parent_family_list'].insert(0, 'alt')
            fam = t.T['families']['alt']
            target = fam if record == 'family' else fam['child_ref_list'][0]
            for bad in (0, 1, 'unknown', None):
                target['private'] = bad
                assert [cli_result(t, private) for private in (False, True)] == clean
            target['private'] = True
            assert cli_result(t)['people'] == []
            valid_private = cli_result(t, True)
            if father == 'f':
                assert valid_private == clean[1]
            else:
                assert [p['person'] for p in valid_private['people']] == ['M']


def test_cli_invalid_child_link_does_not_contribute_to_estimate_or_ancestry():
    t = base()
    t.person('x', ['xb'])
    t.ev('xb', 'Birth', 1800)
    clean = [cli_result(t, private) for private in (False, True)]
    t.family('alt', 'x', None, ['f'])
    t.T['families']['alt']['child_ref_list'][0]['private'] = 0
    t.T['people']['f']['parent_family_list'].append('alt')
    assert [cli_result(t, private) for private in (False, True)] == clean


def test_cli_strict_visibility_and_resolvable_acta_in_both_modes():
    t = base(['b'])
    t.ev('b', 'Birth', 1850, True)
    t.cite()

    def birth(private):
        return next(r['birth'] for r in cli_result(t, private)['people'] if r['person'] == 'F')

    for record in (t.T['citations']['c'], t.T['sources']['s']):
        for bad in (0, 'unknown'):
            record['private'] = bad
            assert [birth(p)['cls'] for p in (False, True)] == ['no-citation'] * 2
        record['private'] = True
        assert [birth(p)['cls'] for p in (False, True)] == ['no-citation', 'acta']
        record.pop('private')
    for refs in (7, {'c': 1}, 'c', ['missing'], [['c']]):
        t.T['events']['b']['citation_list'] = refs
        assert birth(False)['cls'] == 'no-citation'
    t.T['events']['b']['citation_list'] = ['c']
    for source in (['s'], {'ref': 's'}, 'absent', None):
        t.T['citations']['c']['source_handle'] = source
        assert birth(False)['cls'] == 'no-citation'
    t.T['citations']['c']['source_handle'] = 's'
    assert birth(False)['cls'] == 'acta'
    t.T['events']['b']['private'] = True
    assert [birth(p)['cls'] for p in (False, True)] == ['estimated', 'acta']
    t.T['events']['b']['private'] = 'unknown'
    assert [birth(p)['cls'] for p in (False, True)] == ['estimated', 'estimated']
    t.T['people']['f']['private'] = 0
    for private in (False, True):
        result = cli_result(t, private)
        assert 'F' not in [r['person'] for r in result['people']]
        assert 'F' not in result['excluded_possibly_living']
    t.T['people']['f']['private'] = True
    assert 'F' not in [r['person'] for r in cli_result(t)['people']]
    assert birth(True)['cls'] == 'estimated'


def test_cli_public_estimates_ignore_hidden_year_inputs():
    t = base(['dd'])
    t.ev('dd', 'Death', 1930, age='40')
    t.T['events']['dd']['attribute_list'][0]['private'] = True
    t.ev('bp', 'Baptism', 1850)
    t.T['events']['bp']['private'] = True
    t.T['people']['f']['event_ref_list'].append({'ref': 'bp', 'role': 'Primary'})
    t.ev('bq', 'Baptism', 1849)
    t.T['people']['f']['event_ref_list'].append({'ref': 'bq', 'role': 'Primary', 'private': True})
    t.person('s', ['sb'], parents=['fd'])
    t.T['people']['s']['private'] = True
    t.ev('sb', 'Birth', 1850)
    t.person('s2', ['s2b'], parents=['fd'])
    t.ev('s2b', 'Birth', 1850)
    t.person('x')
    t.family('fd', 'x', None, ['f', 's', 's2'])
    t.T['families']['fd']['child_ref_list'][-1]['private'] = True
    t.ev('mp', 'Marriage', 1870)
    t.family('fp', 'f', 'x', [], ['mp'])
    t.T['families']['fp']['private'] = True
    t.T['people']['f']['family_list'].append('fp')
    before = cli_result(t)
    assert before['people'][0]['birth']['year'] == 1875
    for handle in ('bp', 'bq', 'sb', 's2b', 'mp'):
        t.T['events'][handle]['date'] = date(1801)
        assert cli_result(t) == before
    t.T['events']['dd']['attribute_list'][0]['value'] = '41'
    assert cli_result(t) == before


def test_cli_malformed_refs_off_branch_do_not_abort():
    t = base()
    before = [cli_result(t, p) for p in (False, True)]
    t.person('z', families=[['fr']], parents=[{}])
    t.T['people']['z']['event_ref_list'] = [{'ref': ['rb']}]
    t.family('fz', [], {}, ['z'], [['rb']])
    t.T['families']['fz']['child_ref_list'].append({'ref': ['z']})
    assert [cli_result(t, p) for p in (False, True)] == before


def test_cli_other_couples_marriage_cannot_change_either_report():
    t = base()
    t.person('x', families=['rogue'])
    t.person('y', families=['rogue'])
    t.ev('rm', 'Marriage', 1850)
    t.family('rogue', 'x', 'y', [], ['rm'])
    modes = (False, True)
    before = [cli_result(t, p) for p in modes]
    t.T['people']['f']['family_list'].append('rogue')
    assert [cli_result(t, p) for p in modes] == before
    t.T['events']['rm']['date'] = date(1860)
    assert [cli_result(t, p) for p in modes] == before
    t.T['families']['rogue']['father_handle'] = 'f'
    for mode in modes:
        f = next(row for row in cli_result(t, mode)['people'] if row['person'] == 'F')
        assert (f['birth']['rule'], f['birth']['year']) == ('marriage-25', 1835)


def test_cli_child_without_reverse_link_cannot_change_either_report():
    t = base()
    t.person('x', ['xb'])
    t.ev('xb', 'Birth', 1860)
    modes = (False, True)
    before = [cli_result(t, p) for p in modes]
    t.T['families']['fr']['child_ref_list'].append({'ref': 'x', 'frel': 'Birth'})
    assert [cli_result(t, p) for p in modes] == before
    t.T['events']['xb']['date'] = date(1861)
    assert [cli_result(t, p) for p in modes] == before
    t.T['people']['x']['parent_family_list'] = ['fr']
    for mode in modes:
        f = next(row for row in cli_result(t, mode)['people'] if row['person'] == 'F')
        assert (f['birth']['rule'], f['birth']['year']) == ('child-25', 1836)


def test_cli_year_review_flags_a_shared_citation_without_changing_the_report():
    t = echo_fixture()
    standard = cli_result(t)
    reviewed = cli_echo(t)
    assert reviewed.pop('birth_year_review') == [dict(person='F', birth_year=1843,
        age_window=[1842, 1843], reason='shared-citation-and-compatible-age')]
    assert reviewed == standard


def echo_fixture():
    t = base(['b', 'd'])
    t.ev('b', 'Birth', 1843, True)
    t.T['events']['b']['date']['dateval'] = [0, 0, 1843, False]
    t.ev('d', 'Death', 1880, True, age='37')
    t.cite()
    return t


def cli_echo(t):
    with tempfile.TemporaryDirectory() as d:
        file = Path(d) / 'dump.json'
        file.write_text(json.dumps({k: list(v.values()) for k, v in t.T.items()}))
        before = file.read_bytes()
        out = io.StringIO()
        with redirect_stdout(out):
            assert R.main(['estimated-years', str(file), '--root', 'R', '--review-birth-years']) == 0
        assert file.read_bytes() == before
        return json.loads(out.getvalue())


def test_cli_year_review_does_not_assert_that_independent_or_exact_dates_are_echoes():
    for update in ('independent', 'exact-day', 'different-year', 'no-citation', 'bad-age', 'conflict', 'year-only-death'):
        t = echo_fixture()
        birth, death = (t.T['events'][k] for k in ('b', 'd'))
        if update == 'independent':
            t.cite('independent', 'other')
            birth['citation_list'].append('independent')
        elif update == 'exact-day':
            birth['date'] = date(1843)
        elif update == 'different-year':
            birth['date']['dateval'][2] = 1841
        elif update == 'no-citation':
            birth['citation_list'] = []
        elif update == 'bad-age':
            death['attribute_list'][0]['value'] = '37 months'
        elif update == 'conflict':
            t.T['tags']['cv'] = {'handle': 'cv', 'name': 'conflict'}
            death['tag_list'] = ['cv']
        else:
            death['date']['dateval'][:2] = [0, 0]
        assert cli_echo(t)['birth_year_review'] == [], update


def test_cli_year_review_never_emits_hidden_citations_ages_or_recent_people():
    for key in ('age', 'source', 'birth', 'recent'):
        t = echo_fixture()
        if key == 'age':
            t.T['events']['d']['attribute_list'][0]['private'] = True
        elif key == 'source':
            t.T['sources']['s']['private'] = True
        elif key == 'birth':
            t.T['events']['b']['private'] = True
        else:
            t.T['events']['b']['date']['dateval'][2] = 1970
            t.T['events']['d']['date'] = date(2007)
        assert cli_echo(t)['birth_year_review'] == [], key


def test_birth_year_review_refuses_the_private_override():
    t = echo_fixture()
    with tempfile.TemporaryDirectory() as d:
        file = Path(d) / 'dump.json'
        file.write_text(json.dumps({k: list(v.values()) for k, v in t.T.items()}))
        out = io.StringIO()
        with redirect_stdout(out):
            code = R.main(['estimated-years', str(file), '--root', 'R', '--review-birth-years',
                           '--include-private-deceased'])
        assert code == 2 and out.getvalue() == ''


def test_cli_year_review_rejects_non_civil_year_conventions_on_either_event():
    for handle in ('b', 'd'):
        for newyear in (1, 2, '0', None):
            t = echo_fixture()
            event = t.T['events'][handle]
            event['date']['newyear'] = newyear
            assert cli_echo(t)['birth_year_review'] == [], (handle, newyear)
            event['date']['newyear'] = 0
            assert len(cli_echo(t)['birth_year_review']) == 1


def test_cli_year_review_keeps_malformed_tag_metadata_out_of_the_cue():
    for kind in ('event-null', 'event-list', 'ref-list', 'tag-name'):
        t = echo_fixture()
        death = t.T['events']['d']
        if kind == 'event-null':
            death['tag_list'] = None
        elif kind == 'event-list':
            death['tag_list'] = [['x']]
        elif kind == 'ref-list':
            t.T['people']['f']['event_ref_list'][1]['tag_list'] = [{'ref': 'x'}]
        else:
            t.T['tags']['x'] = {'handle': 'x', 'name': ['conflict']}
            death['tag_list'] = ['x']
        baseline = cli_result(t)
        reviewed = cli_echo(t)
        assert reviewed.pop('birth_year_review') == [], kind
        assert reviewed == baseline


def test_cli_year_review_ignores_changes_to_hidden_tag_names():
    t = echo_fixture()
    t.T['tags']['hidden'] = {'handle': 'hidden', 'name': 'editorial', 'private': True}
    t.T['events']['d']['tag_list'] = ['hidden']
    t.T['people']['f']['event_ref_list'][1]['tag_list'] = ['hidden']
    before = cli_echo(t)
    assert len(before['birth_year_review']) == 1
    t.T['tags']['hidden']['name'] = 'conflicto'
    assert cli_echo(t) == before
    t.T['tags']['hidden']['name'] = ['unreadable']
    assert cli_echo(t) == before
    t.T['tags']['hidden'].update(name='conflicto', private=False)
    assert cli_echo(t)['birth_year_review'] == []


def test_cli_year_review_requires_a_nonempty_visible_tag_name():
    for extra in ({}, {'name': ''}, {'name': '  '}, {'name': {'string': ''}}):
        t = echo_fixture()
        t.T['tags']['cv'] = {'handle': 'cv', **extra}
        t.T['events']['d']['tag_list'] = ['cv']
        assert cli_echo(t)['birth_year_review'] == []
        t.T['tags']['cv']['name'] = 'editorial'
        assert len(cli_echo(t)['birth_year_review']) == 1


def test_cli_year_review_does_not_include_a_year_zero():
    t = echo_fixture()
    t.T['events']['b']['date']['dateval'] = [0, 0, 1, False]
    t.T['events']['d']['date']['dateval'] = [1, 1, 38, False]
    assert cli_echo(t)['birth_year_review'] == [dict(person='F', birth_year=1,
        age_window=[1, 1], reason='shared-citation-and-compatible-age')]


def test_person_row_reads_own_and_children_once_in_its_own_view(monkeypatch):
    t = base(['bur'], extra_kids=['s2'])
    t.ev('bur', 'Burial', 1943, age='70')
    t.ev('other-child', 'Birth', 1898)
    t.person('s2', ['other-child'], parents=['fr'])
    person = t.T['people']['f']
    original_own, original_children = E.own_events, E.children
    own, kids = [], []

    def read_own(view, p):
        own.append((id(view), p['handle']))
        return original_own(view, p)

    def read_children(view, p):
        kids.append((id(view), p['handle']))
        return original_children(view, p)

    monkeypatch.setattr(E, 'own_events', read_own)
    monkeypatch.setattr(E, 'children', read_children)
    row = E.person_row(t.T, person, 2)
    assert own == [(id(t.T), 'f'), (id(t.T), 'r'), (id(t.T), 's2')]
    assert kids == [(id(t.T), 'f')]
    assert row['birth']['candidates']['age-in-act'] == 1873 and row['birth']['candidates']['child-25'] == 1873
    assert row['death']['year'] == 1943
    # A later report on a different (potentially redacted) view recomputes the same person's evidence.
    import copy
    view = copy.deepcopy(t.T)
    del view['events']['bur']
    assert 'age-in-act' not in E.person_row(view, view['people']['f'], 2)['birth']['candidates']
    assert len(kids) == 2 and kids[-1] == (id(view), 'f')


def test_dated_person_does_not_compute_child_hints(monkeypatch):
    t = base(['birth', 'death'])
    t.cite()
    t.ev('birth', 'Birth', 1850, True)
    t.ev('death', 'Death', 1923, True)

    def unused(*args):
        raise AssertionError('a person with both acts dated needs no child hints')

    monkeypatch.setattr(E, 'children', unused)
    row = E.person_row(t.T, t.T['people']['f'], 2)
    assert row['birth'] == row['death'] == {'cls': 'acta'}
