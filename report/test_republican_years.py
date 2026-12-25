"""A year written in another calendar than the Gregorian one, on invented trees: 5 Brumaire of the year 8 is
1799, not the year 8."""
import unittest
from test_estimated_years import Tree
import gwt_report as R
import gwt_estimated_batch as B
import gwt_estimated_years as E

BRUMAIRE_YEAR_8 = 2378431      # the serial day of 27 October 1799, which is 5 Brumaire of the year 8


def republican(serial=BRUMAIRE_YEAR_8):
    date = {'calendar': 3, 'dateval': [5, 2, 8, False]}
    if serial is not None:
        date['sortval'] = serial
    return date


def event(date):
    return {'handle': 'e', 'type': 'Death', 'date': date}


class RepublicanYear(unittest.TestCase):
    def test_a_republican_year_is_read_as_the_gregorian_year_of_its_day(self):
        self.assertEqual(R.year_of(event(republican())), 1799)
        self.assertEqual(R.year_of(event(dict(republican(), year=8))), 1799)

    def test_a_gregorian_year_is_never_changed_by_the_serial_day(self):
        self.assertEqual(R.year_of(event({'calendar': 0, 'dateval': [1, 1, 1850, False], 'sortval': BRUMAIRE_YEAR_8})), 1850)
        self.assertEqual(R.year_of(event({'dateval': [0, 0, 1850, False], 'sortval': BRUMAIRE_YEAR_8})), 1850)
        self.assertEqual(R.year_of(event({'year': 1850})), 1850)

    def test_a_republican_year_with_no_serial_day_is_no_year_at_all(self):
        self.assertIsNone(R.year_of(event(republican(None))))
        self.assertIsNone(R.year_of(event(republican(0))))
        self.assertIsNone(R.year_of(event(republican('soon'))))

    def test_a_julian_year_with_no_serial_day_stands(self):
        self.assertEqual(R.year_of(event({'calendar': 1, 'dateval': [3, 2, 1580, False]})), 1580)

    def test_an_undated_event_has_no_year(self):
        self.assertIsNone(R.year_of(event({'calendar': 3, 'dateval': [0, 0, 0, False], 'sortval': BRUMAIRE_YEAR_8})))
        self.assertIsNone(R.year_of(None))

    def test_the_estimate_from_an_age_at_a_republican_death_is_a_gregorian_year(self):
        t = Tree()
        t.ev('d', 'Death', 1799, True, age='60 ans')
        t.T['events']['d']['date'] = republican()
        t.person('x', ['d'])
        row = B.person_entry(t.T, t.T['people']['x'])
        self.assertEqual((row['birth_year'], row['rule'], row['sources']), (1739, 'age-in-act', ['d']))

    def test_no_estimate_comes_from_a_republican_death_with_no_serial_day(self):
        t = Tree()
        t.ev('d', 'Death', 1799, True, age='60 ans')
        t.T['events']['d']['date'] = republican(None)
        t.person('x', ['d'])
        self.assertIsNone(B.person_entry(t.T, t.T['people']['x']))

    def test_a_republican_birth_with_no_serial_day_is_dated_and_gets_no_estimate(self):
        t = Tree()
        t.ev('b', 'Birth')
        t.ev('d', 'Death', 1860, True, age='60 ans')
        t.person('x', ['b', 'd'])
        self.assertEqual(B.person_entry(t.T, t.T['people']['x'])['action'], 'fill-date')  # no date at all: fill it
        t.T['events']['b']['date'] = republican(None)
        self.assertIsNone(B.person_entry(t.T, t.T['people']['x']))

    def test_a_date_nobody_can_convert_keeps_the_class_of_a_dated_event(self):
        t = Tree()
        t.ev('b', 'Birth', 1799, True)
        t.ev('d', 'Death', 1860, True, age='60 ans')
        t.person('x', ['b', 'd'])
        for kind, key in (('birth', 'b'), ('death', 'd')):
            t.T['events'][key]['date'] = republican(None)
            self.assertEqual(E.person_row(t.T, t.T['people']['x'], 2)[kind], {'cls': 'acta'})
            del t.T['events'][key]['citation_list']
            self.assertEqual(E.person_row(t.T, t.T['people']['x'], 2)[kind], {'cls': 'no-citation'})
        t.T['events']['b']['date'] = {'calendar': 3, 'dateval': [0, 0, 0, False]}
        self.assertEqual(E.date_class(t.T, t.T['people']['x'], 'Birth'), 'none')  # no year written: no date

    def test_a_birth_nobody_can_convert_does_not_make_an_old_ancestor_possibly_living(self):
        t = Tree()
        t.ev('b', 'Birth', 1799, True)
        t.T['events']['b']['date'] = republican(None)
        t.ev('m', 'Marriage', 1825)
        t.person('r', parents=['fr'])
        t.person('f', ['b'], families=['fr'])
        t.family('fr', 'f', None, ['r'], ['m'])
        out = E.report(t.T, 'r')
        self.assertEqual([(p['person'], p['birth']) for p in out['people']], [('F', {'cls': 'acta'})])
        self.assertEqual(out['excluded_possibly_living'], 0)

    def test_the_digest_names_the_gregorian_birth_year(self):
        T = {name: {} for name in R.CLASSES.values()}
        T['events']['b'] = {'handle': 'b', 'type': 'Birth', 'date': republican()}
        p = {'handle': 'p', 'primary_name': {'first_name': 'Ada'}, 'event_ref_list': [{'ref': 'b'}], 'birth_ref_index': 0}
        self.assertEqual(R.describe(T, 'people', p, 'es'), 'persona nueva: Ada, n. 1799')
        self.assertIn('1799', R.describe(T, 'events', T['events']['b']))


if __name__ == '__main__':
    unittest.main()
