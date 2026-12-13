"""gwt-warn death checks on invented trees. Every name and year here is invented."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwt_warn_death as D
from test_gwt_collapse import dump, man, woman
from test_gwt_warn import run, codes


def with_deaths(data, years):
    """The dump with a death event of the given year on each person named."""
    objects = data['objects']
    for person in objects['people']:
        year = years.get(person['gramps_id'])
        if year:
            person['death_ref_index'] = len(person['event_ref_list'])
            person['event_ref_list'].append({'ref': 'd' + person['gramps_id']})
            objects['events'].append({'handle': 'd' + person['gramps_id'], 'date': {'dateval': [1, 1, year, False]}})
    return data


def family(deaths, born=(1800, 1805, 1830)):
    father, mother, child = born
    return with_deaths(dump([man('F', father), woman('M', mother), man('K', child)], [('F', 'M', ['K'])]), deaths)


class OwnLifeTest(unittest.TestCase):
    def test_a_normal_life_is_quiet(self):
        self.assertEqual(codes(run(family({'F': 1870, 'M': 1880, 'K': 1900}))[1]), [])

    def test_death_before_birth_is_an_error(self):
        code, rows, _ = run(family({'K': 1829}))
        self.assertEqual((code, codes(rows)), (1, [('death-before-birth', 'K')]))
        self.assertIn('born 1830, died 1829', rows[0][4])

    def test_death_in_the_birth_year_is_fine(self):
        self.assertEqual(codes(run(family({'K': 1830}))[1]), [])

    def test_a_life_over_the_limit_is_a_warning(self):
        rows = run(family({'F': 1906}))[1]
        self.assertEqual(codes(rows), [('life-too-long', 'F')])

    def test_the_limit_is_inclusive_and_set_by_an_option(self):
        self.assertEqual(codes(run(family({'F': 1905}))[1]), [])
        self.assertEqual(codes(run(family({'F': 1905}), '--max-age', '104')[1]), [('life-too-long', 'F')])

    def test_a_person_without_a_birth_year_is_not_judged(self):
        data = with_deaths(dump([man('F')], []), {'F': 1700})
        self.assertEqual(codes(run(data)[1]), [])


class ParentDeathTest(unittest.TestCase):
    def test_a_birth_after_the_mothers_death_is_an_error(self):
        code, rows, _ = run(family({'M': 1829}))
        self.assertEqual((code, codes(rows)), (1, [('born-after-parent-death', 'K')]))
        self.assertIn('mother M died 1829', rows[0][4])

    def test_a_birth_in_the_year_of_the_mothers_death_is_fine(self):
        self.assertEqual(codes(run(family({'M': 1830}))[1]), [])

    def test_a_posthumous_birth_the_next_year_is_fine(self):
        self.assertEqual(codes(run(family({'F': 1829}))[1]), [])

    def test_a_birth_two_years_after_the_fathers_death_is_an_error(self):
        rows = run(family({'F': 1828}))[1]
        self.assertEqual(codes(rows), [('born-after-parent-death', 'K')])
        self.assertIn('father F died 1828', rows[0][4])



def dated(data, gid, kind, year, modifier, end=0):
    """The birth or death event of a person given a modifier: 1 before, 2 after, 3 about, 4 range, 5 span."""
    objects = data['objects']
    person = [p for p in objects['people'] if p['gramps_id'] == gid][0]
    ref = 'e' + gid if kind == 'birth' else 'd' + gid
    event = [e for e in objects['events'] if e['handle'] == ref][0]
    event['date'] = {'dateval': [1, 1, year, False] + ([1, 1, end, False] if end else []), 'modifier': modifier}
    return person


class ModifierTest(unittest.TestCase):
    def test_a_death_after_a_year_is_only_a_lower_bound_for_a_birth_check(self):
        data = family({'M': 1800})
        dated(data, 'M', 'death', 1778, 2)
        self.assertEqual(codes(run(data)[1]), [])

    def test_a_death_before_a_year_is_an_upper_bound_and_an_error(self):
        data = family({'M': 1800})
        dated(data, 'M', 'death', 1820, 1)
        self.assertEqual(codes(run(data)[1]), [('born-after-parent-death', 'K')])
        self.assertEqual(run(data)[1][0][0], 'error')

    def test_an_after_death_cannot_show_death_before_birth(self):
        data = family({'K': 1900})
        dated(data, 'K', 'death', 1800, 2)
        self.assertEqual(codes(run(data)[1]), [])

    def test_a_before_death_can_show_death_before_birth(self):
        data = family({'K': 1900})
        dated(data, 'K', 'death', 1800, 1)
        self.assertEqual(codes(run(data)[1]), [('death-before-birth', 'K')])

    def test_an_about_death_makes_a_warning_not_an_error(self):
        data = family({'M': 1820})
        dated(data, 'M', 'death', 1820, 3)
        rows = run(data)[1]
        self.assertEqual((rows[0][0], rows[0][1]), ('warn', 'born-after-parent-death'))

    def test_a_span_death_makes_a_warning_and_uses_its_end_year(self):
        data = family({'M': 1820})
        dated(data, 'M', 'death', 1815, 5, 1820)
        rows = run(data)[1]
        self.assertEqual((rows[0][0], rows[0][1]), ('warn', 'born-after-parent-death'))
        self.assertIn('1815-1820', rows[0][4])

    def test_a_range_death_that_could_still_follow_the_birth_is_quiet(self):
        data = family({'M': 1820})
        dated(data, 'M', 'death', 1815, 4, 1835)
        self.assertEqual(codes(run(data)[1]), [])

    def test_an_about_birth_makes_the_finding_a_warning(self):
        data = family({'M': 1820})
        dated(data, 'K', 'birth', 1830, 3)
        rows = run(data)[1]
        self.assertEqual((rows[0][0], rows[0][1]), ('warn', 'born-after-parent-death'))

    def test_a_before_birth_is_no_lower_bound(self):
        data = family({'M': 1820})
        dated(data, 'K', 'birth', 1830, 1)
        self.assertEqual(codes(run(data)[1]), [])

    def test_an_after_birth_is_a_lower_bound_so_the_finding_stands(self):
        data = family({'M': 1820})
        dated(data, 'K', 'birth', 1830, 2)
        self.assertEqual(codes(run(data)[1]), [('born-after-parent-death', 'K')])

    def test_a_before_death_is_no_lower_bound_for_a_long_life(self):
        data = family({'F': 1920})
        dated(data, 'F', 'death', 1920, 1)
        self.assertEqual(codes(run(data)[1]), [])

    def test_an_after_death_is_a_lower_bound_for_a_long_life(self):
        data = family({'F': 1920})
        dated(data, 'F', 'death', 1920, 2)
        self.assertEqual(codes(run(data)[1]), [('life-too-long', 'F')])

    def test_a_before_birth_is_an_upper_bound_for_a_long_life(self):
        data = family({'F': 1920})
        dated(data, 'F', 'birth', 1800, 1)
        self.assertEqual(codes(run(data)[1]), [('life-too-long', 'F')])

    def test_an_after_birth_is_no_upper_bound_for_a_long_life(self):
        data = family({'F': 1920})
        dated(data, 'F', 'birth', 1800, 2)
        self.assertEqual(codes(run(data)[1]), [])

    def test_a_birth_before_a_parent_with_an_after_date_is_not_an_error(self):
        data = family({}, born=(1850, 1805, 1830))
        dated(data, 'F', 'birth', 1850, 2)
        self.assertEqual(codes(run(data)[1]), [('born-before-parent', 'K')])
        self.assertEqual(run(data)[1][0][0], 'error')
        data = family({}, born=(1850, 1805, 1830))
        dated(data, 'F', 'birth', 1850, 1)
        self.assertEqual(codes(run(data)[1]), [])

    def test_an_about_parent_birth_before_the_child_is_a_warning(self):
        data = family({}, born=(1850, 1805, 1830))
        dated(data, 'F', 'birth', 1850, 3)
        rows = run(data)[1]
        self.assertEqual((rows[0][0], rows[0][1]), ('warn', 'born-before-parent'))

    def test_bounds_of_a_date_without_a_year(self):
        self.assertEqual(D.bounds({'dateval': [1, 1, 0, False], 'modifier': 0}), (None, None, False))
        self.assertEqual(D.bounds(None), (None, None, False))

    def test_a_text_only_date_has_no_bounds(self):
        self.assertEqual(D.bounds({'dateval': [0, 0, 0, False], 'modifier': 6}), (None, None, False))

    def test_french_republican_death_after_gregorian_birth_is_valid(self):
        # 26 Frimaire An V = 1796-12-16; born 1780 -> valid lifespan, not death-before-birth.
        data = family({'K': 5}, born=(1740, 1745, 1780))
        ev = [e for e in data['objects']['events'] if e['handle'] == 'dK'][0]
        ev['date'] = {'calendar': 3, 'modifier': 0, 'dateval': [26, 3, 5, False]}
        code, rows, _ = run(data)
        self.assertEqual((code, codes(rows)), (0, []))
        self.assertEqual(D.bounds({'calendar': 3, 'dateval': [26, 3, 5, False]}), (1796, 1796, False))
        self.assertEqual(D.bounds({'calendar': 3, 'dateval': [0, 0, 5, False]}), (1796, 1797, False))
        self.assertEqual(D.bounds({'calendar': 1, 'dateval': [25, 12, 1700, False]}), (1701, 1701, False))

    def test_unsupported_calendar_returns_unknown_bounds(self):
        self.assertEqual(D.bounds({'calendar': 2, 'dateval': [1, 1, 5550, False]}), (None, None, False))

    def test_estimated_and_calculated_quality_make_warnings_not_errors(self):
        for quality in (1, 2):
            data = family({'K': 1829})
            ev = [e for e in data['objects']['events'] if e['handle'] == 'eK'][0]
            ev['date'] = {'dateval': [1, 1, 1830, False], 'modifier': 0, 'quality': quality}
            code, rows, _ = run(data)
            self.assertEqual((code, rows[0][0], rows[0][1]), (0, 'warn', 'death-before-birth'), quality)


class LivesTest(unittest.TestCase):
    def test_life_bounds_read_both_events(self):
        got = D.life_bounds(family({'F': 1870})['objects'])
        self.assertEqual(got['F'], {'birth': (1800, 1800, False), 'death': (1870, 1870, False)})

    def test_a_death_index_outside_the_events_is_ignored(self):
        data = family({})
        data['objects']['people'][0]['death_ref_index'] = 7
        self.assertEqual(D.life_bounds(data['objects'])['F']['death'], (None, None, False))

    def test_a_negative_index_is_no_event(self):
        data = family({'F': 1870})
        data['objects']['people'][0]['death_ref_index'] = -1
        self.assertEqual(D.life_bounds(data['objects'])['F']['death'], (None, None, False))


if __name__ == '__main__':
    unittest.main()
