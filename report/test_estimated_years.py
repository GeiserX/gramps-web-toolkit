import io
import json
import tempfile
import unittest
from unittest.mock import patch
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
        self.T['citations']['c'] = {'handle': 'c', 'source_handle': 'src'}
        self.T['sources']['src'] = {'handle': 'src'}

    def ev(self, key, kind, year=None, cited=False, age=None):
        e = {'handle': key, 'type': kind}
        if year:
            e['date'] = date(year)
        if cited:
            e['citation_list'] = ['c']
        if age:
            e['attribute_list'] = [{'type': 'Edad en acta', 'value': age}]
        self.T['events'][key] = e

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
    def test_one_scan_per_row_and_no_reuse_between_views_or_trees(self):
        t = base(['bp'])
        t.ev('bp', 'Baptism', 1860)
        t.T['events']['bp']['private'] = True
        private = E.report_view(t.T, include_private=True)
        public = E.report_view(t.T)
        with patch.object(E, 'own_events', wraps=E.own_events) as events, \
                patch.object(E, 'children', wraps=E.children) as children:
            row = E.person_row(private, private['people']['f'], 2)
            self.assertEqual(row, {
                'person': 'F', 'generation': 2,
                'birth': {'cls': 'estimated', 'rule': 'baptism', 'year': 1860,
                          'candidates': {'baptism': 1860, 'child-25': 1875, 'event-25': 1835}},
                'death': {'cls': 'estimated', 'rule': 'last-event', 'year': 1860,
                          'candidates': {'last-event': 1860, 'children-born': 1900}}})
            self.assertEqual([call.args[1]['handle'] for call in events.call_args_list], ['f', 'r'])
            self.assertEqual(children.call_count, 1)
        self.assertEqual(E.person_row(public, public['people']['f'], 2)['birth']['year'], 1875)
        other = base()
        other.ev('rb', 'Birth', 1880)
        self.assertEqual(E.person_row(other.T, other.T['people']['f'], 2)['birth']['year'], 1855)

    def test_the_birth_event_alone_is_acta_and_an_uncited_one_is_not(self):
        t = base(['b'])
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

    def test_a_sibling_in_two_parent_families_counts_once_in_the_median(self):
        t = base(dad_families=())
        for k, y in (('s1', 1800), ('s2', 1810), ('s3', 1820)):
            t.ev('e' + k, 'Birth', y)
            t.person(k, ['e' + k], parents=['fd', 'fd2'] if k == 's1' else ['fd'])
        t.T['people']['f']['parent_family_list'] = ['fd', 'fd2']
        t.family('fd', None, None, ['f', 's1', 's2', 's3'])
        t.family('fd2', None, None, ['f', 's1'])
        b = E.person_row(t.T, t.T['people']['f'], 2)['birth']
        self.assertEqual((b['rule'], b['year']), ('siblings', 1810))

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
        for text in ('56 [antes 91]', 'ochenta', '0 años', '150 años', '', '18 meses', '3 días', '-6', '2 weeks'):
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
        t.ev('dd', 'Death', 1890, True)
        self.assertEqual(E.person_row(t.T, t.T['people']['f'], 2)['death']['cls'], 'acta')


class Report(unittest.TestCase):
    def test_possibly_living_ancestors_are_only_counted(self):
        t = base(['oc'])
        t.ev('oc', 'Occupation', 1985)
        t.T['events']['rb']['date'] = date(2000)
        r = E.report(t.T, 'r', 3, True)
        self.assertEqual(r['excluded_possibly_living'], 2)
        self.assertEqual(r['people'], [])

    def test_deceased_by_a_death_fact_or_birth_up_to_1900_stay_in(self):
        t = base(['dd'], mom_events=['mb'])
        t.ev('dd', 'Death', None)
        t.ev('mb', 'Birth', 1900, True)
        r = E.report(t.T, 'r', 3, True)
        self.assertEqual(sorted(p['person'] for p in r['people']), ['F', 'M'])
        t.T['events']['mb']['date'] = date(1901)
        self.assertEqual(E.report(t.T, 'r', 3, True)['excluded_possibly_living'], 1)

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
            self.assertEqual(json.loads(out.getvalue())['schema_version'], 3)
            self.assertEqual(sorted(p.name for p in Path(d).iterdir()), ['dump.json'])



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



class NotByBirth(unittest.TestCase):
    def test_an_adopted_child_is_no_evidence_of_a_parent_age(self):
        t = base(['bp'])
        t.ev('bp', 'Baptism', 1800)
        t.ev('ab', 'Birth', 1805)
        t.person('a', ['ab'], parents=['fr'])
        t.T['families']['fr']['child_ref_list'].append({'ref': 'a', 'frel': 'Adopted', 'mrel': 'Adopted'})
        b = E.person_row(t.T, t.T['people']['f'], 2)['birth']
        self.assertEqual((b['rule'], b['year'], 'dropped' in b), ('baptism', 1800, False))
        self.assertEqual(E.siblings(t.T, t.T['people']['r']), [])
        self.assertEqual((E.parents(t.T, t.T['people']['a']), E.father(t.T, t.T['people']['a'])), ([], None))

    def test_each_parent_reads_its_own_relation(self):
        t = base()
        t.person('s', parents=['fr'])
        t.T['families']['fr']['child_ref_list'].append({'ref': 's', 'frel': 'Stepchild', 'mrel': 'Birth'})
        s = t.T['people']['s']
        self.assertEqual([p['handle'] for p in E.parents(t.T, s)], ['m'])
        self.assertIsNone(E.father(t.T, s))
        self.assertEqual([p['handle'] for p in E.siblings(t.T, s)], ['r'])
        self.assertEqual([c['handle'] for c in E.children(t.T, t.T['people']['m'])], ['r', 's'])
        self.assertEqual([c['handle'] for c in E.children(t.T, t.T['people']['f'])], ['r'])


def both_modes(t):
    """The estimated-years report without and with --include-private-deceased."""
    return [E.report(t.T, 'r', 3, private) for private in (False, True)]


def birth_of(report, person):
    birth = next(p for p in report['people'] if p['person'] == person)['birth']
    return birth.get('rule'), birth.get('year')


class OneSidedLinks(unittest.TestCase):
    """A family link is evidence for an estimate only when both the person and the family record it."""

    def test_another_couples_marriage_is_ignored_and_a_mother_keeps_her_own(self):
        t = base(marriage='mar')
        t.ev('mar', 'Marriage', 1880)
        clean = both_modes(t)
        for report in clean:
            self.assertEqual((birth_of(report, 'F'), birth_of(report, 'M')), (('marriage-25', 1855),) * 2)
        t.ev('mo', 'Marriage', 1850)
        t.person('x', families=['other'])
        t.person('y', families=['other'])
        t.family('other', 'x', 'y', events=['mo'])
        t.T['people']['f']['family_list'].append('other')
        self.assertEqual(both_modes(t), clean)

    def test_a_child_without_a_reverse_link_is_ignored(self):
        t = base()
        clean = both_modes(t)
        t.ev('xb', 'Birth', 1860)
        t.person('x', ['xb'])
        t.T['families']['fr']['child_ref_list'].append({'ref': 'x', 'frel': 'Birth'})
        self.assertEqual(both_modes(t), clean)
        t.T['people']['x']['parent_family_list'] = 'fr2'  # malformed: one string that contains the handle
        self.assertEqual(both_modes(t), clean)
        t.T['people']['x']['parent_family_list'] = ['fr']
        for report in both_modes(t):
            self.assertEqual(birth_of(report, 'F'), ('child-25', 1835))

    def test_a_sibling_without_a_reverse_link_is_ignored(self):
        t = base()
        t.family('fd', None, None, ['f'])
        clean = both_modes(t)
        t.ev('sb', 'Birth', 1868)
        t.person('s', ['sb'])
        t.T['families']['fd']['child_ref_list'].append({'ref': 's', 'frel': 'Birth'})
        self.assertEqual(both_modes(t), clean)
        t.T['people']['s']['parent_family_list'] = ['fd']
        for report in both_modes(t):
            self.assertEqual(birth_of(report, 'F'), ('siblings', 1868))


if __name__ == '__main__':
    unittest.main()
