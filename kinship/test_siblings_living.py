"""gwt-siblings: one recent birth event keeps a deathless person possibly living, whatever an older one says. The
people are invented."""
import unittest

import gwt_fan as F
import gwt_siblings as S

OPEN_ENDED = ({'modifier': 7, 'dateval': [0, 0, 1950, False]},                       # from 1950
              {'modifier': 2, 'dateval': [0, 0, 1950, False]},                       # after 1950
              {'modifier': 4, 'dateval': [0, 0, 1950, False, 0, 0, 0, False]})       # a range with no end


def year(y):
    return {'dateval': [0, 0, y, False]}


def event(handle, kind, date):
    return {'handle': handle, 'type': kind, 'date': date}


def tree(*events, private=False):
    """I1 (born 1800) and I2, two children of one family; I2 has `events`, a list of (type, date)."""
    evs = [event(f'e{i}', kind, date) for i, (kind, date) in enumerate(events)]
    other = {'gramps_id': 'I2', 'handle': 'p2', 'parent_family_list': ['f1'], 'family_list': [], 'private': private,
             'event_ref_list': [{'ref': e['handle']} for e in evs]}
    root = {'gramps_id': 'I1', 'handle': 'p1', 'parent_family_list': ['f1'], 'family_list': [],
            'event_ref_list': [{'ref': 'root'}]}
    return S.Tree({'people': [root, other], 'events': [event('root', 'Birth', year(1800)), *evs],
                   'families': [{'handle': 'f1', 'child_ref_list': [{'ref': 'p1'}, {'ref': 'p2'}], 'event_ref_list': []}]})


class Living(unittest.TestCase):
    def check(self, living, *events, **kw):
        for order in (events, events[::-1]):  # the order of the events decides nothing
            with self.subTest(events=order):
                t = tree(*order, **kw)
                self.assertIs(t.living(t.people['I2']), living)
                self.assertEqual(S.queue(t, 'I1', [])[2], [] if living else ['I2'])

    def test_a_recent_birth_outweighs_an_older_birth_event(self):
        for recent, old in (('Birth', 'Baptism'), ('Baptism', 'Birth'), ('Christening', 'Birth'), ('Birth', 'Birth')):
            self.check(True, (recent, year(1950)), (old, year(1850)))
        self.check(True, ('Birth', year(S.LIVING_FROM)), ('Baptism', year(1850)))

    def test_a_recent_birth_with_no_last_year_outweighs_an_older_birth_event(self):
        for date in OPEN_ENDED:
            self.check(True, ('Birth', date), ('Baptism', year(1850)))

    def test_a_range_that_can_end_in_a_recent_year_outweighs_an_older_birth_event(self):
        self.check(True, ('Birth', {'modifier': 4, 'dateval': [0, 0, 1890, False, 0, 0, 1910, False]}),
                   ('Baptism', year(1850)))

    def test_a_private_person_follows_the_same_rule(self):
        self.check(True, ('Birth', year(1950)), ('Baptism', year(1850)), private=True)

    def test_only_old_birth_events_still_mean_an_old_birth(self):
        self.check(False, ('Birth', year(1849)), ('Baptism', year(1850)))
        self.check(False, ('Birth', year(1899)), ('Baptism', {}))

    def test_a_death_still_ends_the_question(self):
        self.check(False, ('Birth', year(1950)), ('Baptism', year(1850)), ('Death', year(1990)))

    def test_an_older_birth_event_unlocks_no_name_in_the_fan_chart(self):
        for date in (year(1950), *OPEN_ENDED):
            t = tree(('Birth', date), ('Baptism', year(1850)))
            t.people['I1']['event_ref_list'] = []  # I1 stands for the father of I2, with no event of his own
            self.assertFalse(F.unlocked(t, {1: 'I2', 2: 'I1'}, 2, 1))
        t = tree(('Birth', year(1850)))
        t.people['I1']['event_ref_list'] = []
        self.assertTrue(F.unlocked(t, {1: 'I2', 2: 'I1'}, 2, 1))


if __name__ == '__main__':
    unittest.main()


def test_from_1900_exact_boundary_keeps_person_living_despite_old_birth():
    t = tree(('Baptism', year(1850)), ('Birth', {'modifier': 7, 'dateval': [0, 0, 1900, False]}))
    assert t.living(t.people['I2']) is True
