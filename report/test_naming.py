import unittest
from test_estimated_years import Tree
import gwt_naming as N


def tree(kids, grand=True):
    """Invented. Couple F+M (both dead) with children in order; F's parents G+H, M's parents are not in the tree.
    kids: list of (key, gender 1 male 0 female, birth year, dead)."""
    t = Tree()
    t.ev('d', 'Death', 1900, True)
    t.person('r', ['rb'], parents=['fr'])
    t.ev('rb', 'Birth', 1900, True)
    t.ev('fb', 'Birth', 1820, True)
    t.person('f', ['d', 'fb'], families=['fr'], parents=['fg'] if grand else [])
    t.person('m', ['d'], families=['fr'])
    t.person('g', ['d'], families=['fg'])
    t.person('h', ['d'], families=['fg'])
    t.family('fg', 'g', 'h', ['f'])
    names = {'g': 'Juan', 'h': 'Maria', 'f': 'Pedro', 'm': 'Ana', 'r': 'Zeta'}
    ids = []
    for key, sex, year, dead in kids:
        t.ev('b' + key, 'Birth', year, True)
        t.person(key, ['b' + key] + (['d'] if dead else []), parents=['fr'])
        t.T['people'][key]['gender'] = sex
        ids.append(key)
    for key, name in names.items():
        t.T['people'][key]['primary_name']['first_name'] = name
    for key, name in (('g', 'Juan'), ('h', 'Maria')):
        t.T['people'][key]['gender'] = 1 if key == 'g' else 0
    t.family('fr', 'f', 'm', ids + ['r'])
    t.T['people']['r']['gender'] = 1
    t.T['people']['f']['gender'] = 1
    t.T['people']['r']['event_ref_list'] = [{'ref': 'rb', 'role': 'Primary'}]
    return t


def name(t, key, first):
    t.T['people'][key]['primary_name']['first_name'] = first


def run(t):
    return N.report(t.T, 'r')


def slots(result):
    return {r['slot']: r for c in result['couples'] if c['family'] == 'fr' for r in c['slots']}


def kids4():
    return [('k1', 1, 1850, True), ('k2', 0, 1852, True), ('k3', 1, 1854, True), ('k4', 0, 1856, True)]


class Naming(unittest.TestCase):
    def test_first_son_with_the_fathers_fathers_name_is_a_match_and_another_is_a_miss(self):
        t = tree(kids4())
        name(t, 'k1', 'Juan')
        name(t, 'k2', 'Rosa')
        got = slots(run(t))
        self.assertEqual(got['father-father']['result'], 'match')
        self.assertEqual(got['father-mother']['result'], 'miss')
        self.assertEqual(got['father-mother']['grandparent'], 'H')

    def test_a_grandparent_outside_the_tree_gives_the_name_to_search(self):
        t = tree(kids4())
        name(t, 'k3', 'Tomas')
        name(t, 'k4', 'Lucia')
        got = slots(run(t))
        self.assertEqual((got['mother-father']['result'], got['mother-father']['given']), ('predicted', 'tomas'))
        self.assertEqual(got['mother-mother']['given'], 'lucia')

    def test_accents_and_case_do_not_make_a_miss(self):
        t = tree(kids4())
        name(t, 'k1', 'JUÁN')
        self.assertEqual(slots(run(t))['father-father']['result'], 'match')

    def test_a_shared_given_name_word_is_a_match(self):
        t = tree(kids4())
        name(t, 'k1', 'Jose Juan')
        name(t, 'g', 'Juan Antonio')
        self.assertEqual(slots(run(t))['father-father']['result'], 'match')

    def test_order_is_by_birth_year_not_list_order(self):
        t = tree([('k3', 1, 1860, True), ('k1', 1, 1850, True)])
        name(t, 'k1', 'Juan')
        got = slots(run(t))
        self.assertEqual(got['father-father']['child'], 'K1')
        self.assertEqual(got['mother-father']['child'], 'K3')

    def test_same_year_births_are_ordered_by_month_and_day_not_by_handle(self):
        t = tree([('a', 1, 1850, True), ('z', 1, 1850, True)])
        t.T['events']['ba']['date']['dateval'] = [3, 12, 1850, False]
        t.T['events']['bz']['date']['dateval'] = [9, 1, 1850, False]
        got = slots(run(t))
        self.assertEqual((got['father-father']['child'], got['mother-father']['child']), ('Z', 'A'))

    def test_same_year_births_the_dates_cannot_order_leave_the_slots_unknown(self):
        t = tree([('a', 1, 1850, True), ('z', 1, 1850, True), ('k2', 0, 1852, True)])
        t.T['events']['ba']['date']['dateval'] = [0, 0, 1850, False]
        got = slots(run(t))
        self.assertNotIn('father-father', got)
        self.assertNotIn('mother-father', got)
        self.assertIn('father-mother', got)

    def test_a_birth_before_a_year_does_not_order_the_children(self):
        t = tree([('a', 1, 1850, True), ('b', 1, 1840, True)])
        t.T['events']['ba']['date']['modifier'] = 1  # before 1850: maybe 1830
        got = slots(run(t))
        self.assertNotIn('father-father', got)
        self.assertNotIn('mother-father', got)

    def test_an_exact_baptism_orders_a_child_whose_birth_is_modified(self):
        t = tree([('a', 1, 1850, True), ('b', 1, 1840, True)])
        t.T['events']['ba']['date']['modifier'] = 3  # about 1850
        t.ev('pa', 'Baptism', 1851, True)
        t.T['people']['a']['event_ref_list'].append({'ref': 'pa', 'role': 'Primary'})
        got = slots(run(t))
        self.assertEqual((got['father-father']['child'], got['mother-father']['child']), ('B', 'A'))

    def test_a_julian_date_is_not_ordered_against_a_gregorian_one(self):
        t = tree([('a', 1, 1752, True), ('b', 1, 1752, True)])
        t.T['events']['ba']['date'].update(calendar=1, dateval=[2, 9, 1752, False])  # Gregorian 13 September
        t.T['events']['bb']['date']['dateval'] = [10, 9, 1752, False]
        got = slots(run(t))
        self.assertNotIn('father-father', got)
        self.assertNotIn('mother-father', got)

    def test_an_older_child_of_unknown_sex_blocks_the_slots_it_could_hold(self):
        t = tree([('u', 2, 1840, True), ('s1', 1, 1850, True), ('s2', 1, 1860, True), ('d1', 0, 1870, True)])
        got = slots(run(t))
        self.assertNotIn('father-father', got)
        self.assertNotIn('mother-father', got)
        self.assertNotIn('father-mother', got)
        t = tree([('s1', 1, 1850, True), ('u', 2, 1855, True), ('s2', 1, 1860, True)])
        got = slots(run(t))
        self.assertEqual(got['father-father']['child'], 'S1')
        self.assertNotIn('mother-father', got)

    def test_a_disputed_child_link_skips_the_couple(self):
        t = tree(kids4())
        t.T['tags']['tc'] = {'handle': 'tc', 'name': 'Conflicto'}
        t.T['families']['fr']['child_ref_list'][0]['tag_list'] = ['tc']
        self.assertEqual(slots(run(t)), {})

    def test_a_living_child_in_a_slot_leaves_it_out(self):
        t = tree([('k1', 1, 1850, False), ('k2', 0, 1852, True)])
        got = slots(run(t))
        self.assertNotIn('father-father', got)
        self.assertIn('father-mother', got)

    def test_one_child_without_a_dated_birth_skips_the_couple_and_counts_it(self):
        t = tree(kids4())
        t.T['people']['k2']['event_ref_list'] = [{'ref': 'd', 'role': 'Primary'}]
        result = run(t)
        self.assertEqual((result['couples_checked'], result['couples_children_without_dates']), (1, 1))

    def test_a_couple_with_a_living_parent_is_not_read(self):
        t = tree(kids4())
        t.T['people']['m']['event_ref_list'] = []
        self.assertEqual([c['family'] for c in run(t)['couples']], ['fg'])

    def test_counts(self):
        t = tree(kids4())
        name(t, 'k1', 'Juan')
        result = run(t)
        self.assertEqual(result['results'], {'match': 1, 'miss': 1, 'predicted': 3})

    def test_a_second_family_for_the_father_is_read_by_its_own_children_only(self):
        t = tree([('k1', 1, 1850, True)])
        t.T['people']['f']['parent_family_list'] = ['fg']
        t.person('w', ['d'], families=['fx'])
        t.family('fx', 'f', 'w', [])
        t.T['people']['f']['family_list'] = ['fr', 'fx']
        self.assertEqual(run(t)['couples_checked'], 2)


if __name__ == '__main__':
    unittest.main()
