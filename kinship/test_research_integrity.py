"""Kinship on dumps that are shaped or dated another way than the usual one: a relation written as an object, a
year in the French Republican calendar, a step or foster family listed before the birth one, an age in months,
a dump cut short. Every name, id and number here is invented."""
import contextlib
import copy
import gzip
import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwt_collapse as C
import gwt_consulta
import gwt_couple
import gwt_fan as F
import gwt_siblings as sib
import gwt_sosa
import gwt_ventanas as V
import gwt_warn
from test_gwt_collapse import COUSINS, positions_of

BRUMAIRE_YEAR_8 = 2378431      # the serial day of 27 October 1799, which is 5 Brumaire of the year 8
THERMIDOR_YEAR_2 = 2376513     # the serial day of 27 July 1794, which is 9 Thermidor of the year 2


def as_objects(data):
    """The same dump with every child relation written as {"string": ...}, the way some exports write it."""
    data = copy.deepcopy(data)
    for family in data['objects']['families']:
        for ref in family['child_ref_list']:
            for key in ('frel', 'mrel'):
                ref[key] = {'_class': 'ChildRefType', 'string': ref[key]}
    return data


class ObjectShapedRelationTest(unittest.TestCase):
    def test_a_birth_relation_written_as_an_object_still_names_the_parents(self):
        found, cycles = positions_of(as_objects(COUSINS))
        self.assertEqual(cycles, [])
        self.assertEqual(dict(found), dict(positions_of(COUSINS)[0]))
        self.assertEqual(dict(found)[8], 'I8')
        self.assertEqual(dict(found)[12], 'I8')

    def test_a_step_relation_written_as_an_object_still_names_nobody(self):
        data = as_objects(COUSINS)
        data['objects']['families'][0]['child_ref_list'][0]['frel'] = {'string': 'Stepchild'}
        found = dict(positions_of(data)[0])
        self.assertNotIn(2, found)
        self.assertEqual(found[3], 'I3')

    def test_a_relation_with_no_text_is_not_a_birth_relation(self):
        self.assertEqual(C.text_of(None), '')
        self.assertEqual(C.text_of({'string': None}), '')
        self.assertEqual(C.text_of({}), '')
        self.assertEqual(C.text_of('Birth'), 'Birth')


def born(date):
    person = {'birth_ref_index': 0, 'event_ref_list': [{'ref': 'e1'}]}
    return C.year_of(person, {'e1': {'handle': 'e1', 'date': date}})


class RepublicanYearTest(unittest.TestCase):
    def test_a_republican_year_is_read_as_the_gregorian_year_of_its_day(self):
        self.assertEqual(born({'calendar': 3, 'dateval': [5, 2, 8, False], 'sortval': BRUMAIRE_YEAR_8}), 1799)
        self.assertEqual(born({'calendar': 3, 'dateval': [9, 11, 2, False], 'sortval': THERMIDOR_YEAR_2}), 1794)

    def test_a_gregorian_year_is_never_changed_by_the_serial_day(self):
        self.assertEqual(born({'calendar': 0, 'dateval': [1, 1, 1850, False], 'sortval': BRUMAIRE_YEAR_8}), 1850)
        self.assertEqual(born({'dateval': [1, 1, 1850, False]}), 1850)

    def test_a_republican_year_with_no_serial_day_is_no_year_at_all(self):
        self.assertIsNone(born({'calendar': 3, 'dateval': [5, 2, 8, False]}))
        self.assertIsNone(born({'calendar': 3, 'dateval': [5, 2, 8, False], 'sortval': 0}))
        self.assertIsNone(born({'calendar': 3, 'dateval': [5, 2, 8, False], 'sortval': 'soon'}))

    def test_a_julian_year_with_no_serial_day_stands(self):
        self.assertEqual(born({'calendar': 1, 'dateval': [3, 2, 1580, False]}), 1580)

    def test_a_date_with_no_year_has_none_in_any_calendar(self):
        self.assertIsNone(born({'calendar': 3, 'dateval': [0, 0, 0, False], 'sortval': BRUMAIRE_YEAR_8}))
        self.assertIsNone(born({'dateval': [0, 0, 0, False]}))

    def test_the_sibling_search_reads_the_same_year(self):
        date = {'calendar': 3, 'dateval': [5, 2, 8, False], 'sortval': BRUMAIRE_YEAR_8}
        self.assertEqual(sib.year_of({'date': date}), 1799)
        self.assertEqual(sib.year_of({'date': dict(date, year=8)}), 1799)
        self.assertIsNone(sib.year_of({'date': {'calendar': 3, 'year': 8}}))
        self.assertEqual(sib.year_of({'date': {'year': 1850}}), 1850)

    def test_a_death_window_uses_the_gregorian_year(self):
        objs = {'people': [{'handle': 'hP', 'gramps_id': 'P1', 'event_ref_list': [{'ref': 'b'}]}],
                'events': [{'handle': 'b', 'type': 'Birth',
                            'date': {'calendar': 3, 'dateval': [5, 2, 8, False], 'sortval': BRUMAIRE_YEAR_8}}]}
        tree = sib.Tree(objs)
        self.assertEqual(tree.event_years(tree.people['P1'], ('Birth',)), [('Birth', 1799)])


def person(gid, parents=()):
    return {'handle': 'h' + gid, 'gramps_id': gid, 'parent_family_list': list(parents), 'family_list': [],
            'event_ref_list': [{'ref': 'eb'}, {'ref': 'ed'}],
            'primary_name': {'first_name': 'Nilo ' + gid, 'surname_list': [{'surname': 'Zorvalo'}]}}


def family(handle, father, mother, child, frel='Birth', mrel='Birth'):
    ref = {'ref': 'h' + child}
    if frel is not None:
        ref['frel'] = frel
    if mrel is not None:
        ref['mrel'] = mrel
    return {'handle': handle, 'gramps_id': handle.upper(), 'father_handle': 'h' + father if father else None,
            'mother_handle': 'h' + mother if mother else None, 'child_ref_list': [ref]}


def raised_by(frel, mrel='Birth'):
    """C1 was raised in family f1 (S1 and M1) and born in family f2 (B1 and B2); G1 is the father of S1."""
    return {'objects': {
        'people': [person('C1', ['f1', 'f2']), person('S1', ['f3']), person('M1'), person('B1'), person('B2'),
                   person('G1')],
        'families': [family('f1', 'S1', 'M1', 'C1', frel, mrel), family('f2', 'B1', 'B2', 'C1'),
                     family('f3', 'G1', None, 'S1')],
        'events': [{'handle': 'eb', 'type': 'Birth', 'date': {'year': 1750, 'dateval': [1, 1, 1750, False]}},
                   {'handle': 'ed', 'type': 'Death', 'date': {'year': 1800, 'dateval': [1, 1, 1800, False]}}]}}


class LineageTest(unittest.TestCase):
    def test_a_step_foster_or_sponsor_father_is_not_an_ancestor(self):
        for relation in ('Stepchild', 'Foster', 'Sponsored', {'string': 'Foster'}):
            with self.subTest(relation=relation):
                tree = sib.Tree(raised_by(relation)['objects'])
                self.assertEqual(sib.lineage_parents(tree, 'C1', 'f1'), (None, 'M1'))
                self.assertEqual(sib.direct_ancestors(tree, 'C1', 5), {'C1': 0, 'M1': 1, 'B1': 1, 'B2': 1})

    def test_a_step_mother_is_not_an_ancestor_either(self):
        tree = sib.Tree(raised_by('Birth', 'Stepchild')['objects'])
        self.assertEqual(sib.lineage_parents(tree, 'C1', 'f1'), ('S1', None))
        self.assertNotIn('M1', sib.direct_ancestors(tree, 'C1', 5))
        self.assertEqual(sib.direct_ancestors(tree, 'C1', 5)['G1'], 2)

    def test_an_adopted_birth_or_unstated_relation_still_counts(self):
        for relation in ('Adopted', 'Birth', 'Unknown', '', None):
            with self.subTest(relation=relation):
                tree = sib.Tree(raised_by(relation)['objects'])
                self.assertEqual(sib.lineage_parents(tree, 'C1', 'f1'), ('S1', 'M1'))
                self.assertEqual(sib.direct_ancestors(tree, 'C1', 5)['G1'], 2)

    def test_a_family_that_does_not_list_the_child_still_gives_its_parents(self):
        data = raised_by('Foster')
        data['objects']['families'][0]['child_ref_list'] = []
        self.assertEqual(sib.lineage_parents(sib.Tree(data['objects']), 'C1', 'f1'), ('S1', 'M1'))

    def test_the_relation_read_is_the_one_of_this_child_not_of_a_sibling(self):
        data = raised_by('Birth')
        data['objects']['people'].append(person('C2', ['f1']))
        data['objects']['families'][0]['child_ref_list'].insert(0, {'ref': 'hC2', 'frel': 'Foster', 'mrel': 'Foster'})
        tree = sib.Tree(data['objects'])
        self.assertEqual(sib.lineage_parents(tree, 'C1', 'f1'), ('S1', 'M1'))
        self.assertEqual(sib.lineage_parents(tree, 'C2', 'f1'), (None, None))

    def test_the_fan_draws_the_birth_parents_when_the_foster_family_comes_first(self):
        tree = sib.Tree(raised_by('Foster', 'Foster')['objects'])
        self.assertEqual(F.parents_of(tree, 'C1'), ('B1', 'B2'))
        self.assertEqual(F.ancestors(tree, 'C1', 4), {1: 'C1', 2: 'B1', 3: 'B2'})

    def test_the_fan_keeps_the_first_family_when_it_is_a_birth_one(self):
        tree = sib.Tree(raised_by('Birth')['objects'])
        self.assertEqual(F.ancestors(tree, 'C1', 4), {1: 'C1', 2: 'S1', 3: 'M1', 4: 'G1'})

    def test_the_ancestor_question_does_not_go_up_through_a_step_father(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'dump.json')
            with open(path, 'w', encoding='utf-8') as out:
                json.dump(raised_by('Stepchild'), out)
            code, text, _ = talk(gwt_consulta.main, ['--dump', path, '--ancestro', 'G1', '--raiz', 'C1'])
            self.assertEqual(code, 1)
            self.assertNotIn('F3', text)
            self.assertNotIn('DIRECTO', text)
            birth = talk(gwt_consulta.main, ['--dump', path, '--ancestro', 'B1', '--raiz', 'C1'])
            self.assertEqual(birth[0], 0)
            self.assertIn('F2', birth[1])
            with open(path, 'w', encoding='utf-8') as out:
                json.dump(raised_by('Birth'), out)
            direct = talk(gwt_consulta.main, ['--dump', path, '--ancestro', 'G1', '--raiz', 'C1'])
            self.assertEqual(direct[0], 0)
            self.assertIn('F3', direct[1])
            self.assertNotEqual(text, direct[1])


def household(*children):
    """Family f1 of S1 and M1 with these (id, frel, mrel) children; R1 is a child of C1. All died long ago."""
    father, mother = person('S1'), person('M1')
    father['family_list'] = mother['family_list'] = ['f1']
    first = person('C1', ['f1'])
    first['family_list'] = ['f9']
    return {'people': [father, mother, first, person('R1', ['f9'])] + [person(c, ['f1']) for c, _, _ in children[1:]],
            'families': [{'handle': 'f1', 'gramps_id': 'F1', 'father_handle': 'hS1', 'mother_handle': 'hM1',
                          'child_ref_list': [{'ref': 'h' + c, 'frel': f, 'mrel': m} for c, f, m in children]},
                         family('f9', 'C1', None, 'R1')],
            'events': [{'handle': 'eb', 'type': 'Birth', 'date': {'year': 1750, 'dateval': [1, 1, 1750, False]}},
                       {'handle': 'ed', 'type': 'Death', 'date': {'year': 1800, 'dateval': [1, 1, 1800, False]}}]}


class SiblingDescentTest(unittest.TestCase):
    def test_a_step_foster_or_sponsored_child_is_no_sibling_to_read(self):
        tree = sib.Tree(household(('C1', 'Birth', 'Birth'), ('C2', 'Foster', 'Foster'), ('C3', 'Stepchild', 'Stepchild'),
                                  ('C4', 'Sponsored', 'Sponsored'), ('C5', 'Birth', 'Birth'),
                                  ('C6', {'string': 'Foster'}, {'string': 'Foster'})))
        self.assertEqual(tree.siblings('C1'), ['C5'])
        self.assertEqual(tree.siblings('C5'), ['C1'])

    def test_a_person_only_fostered_in_a_family_has_no_sibling_there(self):
        tree = sib.Tree(household(('C1', 'Foster', 'Foster'), ('C2', 'Birth', 'Birth'), ('C3', 'Foster', 'Foster')))
        self.assertEqual(tree.siblings('C1'), [])
        self.assertEqual(tree.siblings('C2'), [])

    def test_two_children_who_share_one_parent_by_descent_are_siblings(self):
        tree = sib.Tree(household(('C1', 'Birth', 'Birth'), ('C2', 'Stepchild', 'Birth'), ('C3', 'Birth', 'Stepchild')))
        self.assertEqual(tree.siblings('C1'), ['C2', 'C3'])
        self.assertEqual(tree.siblings('C2'), ['C1'])  # C2 and C3 have no parent in common
        self.assertEqual(tree.siblings('C3'), ['C1'])

    def test_an_adopted_or_unstated_link_still_makes_a_sibling(self):
        tree = sib.Tree(household(('C1', 'Birth', 'Birth'), ('C2', 'Adopted', 'Adopted'), ('C3', None, None),
                                  ('C4', 'Unknown', '')))
        self.assertEqual(tree.siblings('C1'), ['C2', 'C3', 'C4'])
        data = household(('C1', 'Birth', 'Birth'), ('C2', 'Foster', 'Foster'))
        data['families'][0]['child_ref_list'].pop(0)  # the family does not list C1 as a child: as before
        self.assertEqual(sib.Tree(data).siblings('C1'), [])

    def test_foster_step_or_sponsor_parents_alone_leave_the_parents_to_find(self):
        for relation in ('Foster', 'Stepchild', 'Sponsored', {'string': 'Foster'}):
            with self.subTest(relation=relation):
                tree = sib.Tree(household(('C1', relation, relation), ('C2', 'Birth', 'Birth')))
                self.assertFalse(sib.parents_known(tree, 'C1'))
                self.assertTrue(sib.parents_known(tree, 'C2'))
                listed = {pid: siblings for pid, _n, _rows, _blocked, siblings in sib.blocked_queue(tree, 'R1', [], 5)}
                self.assertEqual(listed, {'C1': []})  # C1 is blocked, and S1 and M1 are not its ancestors

    def test_one_parent_by_descent_is_a_known_parent(self):
        for frel, mrel in (('Stepchild', 'Birth'), ('Birth', 'Foster'), ('Adopted', 'Adopted'), (None, None)):
            with self.subTest(frel=frel, mrel=mrel):
                tree = sib.Tree(household(('C1', frel, mrel)))
                self.assertTrue(sib.parents_known(tree, 'C1'))
                self.assertNotIn('C1', [row[0] for row in sib.blocked_queue(tree, 'R1', [], 5)])
        data = household(('C1', 'Birth', 'Birth'))
        data['families'][0].update(father_handle=None, mother_handle='hX9')  # no parent of the family is in the dump
        self.assertFalse(sib.parents_known(sib.Tree(data), 'C1'))

    def test_the_baptism_of_a_foster_child_of_a_sibling_is_not_a_place_to_look(self):
        tree = sib.Tree(household(('C1', 'Birth', 'Birth'), ('C2', 'Foster', 'Birth'), ('C3', 'Foster', 'Foster'),
                                  ('C4', 'Birth', 'Stepchild')))
        father, mother = tree.people['S1'], tree.people['M1']
        self.assertEqual([row[3] for row in sib.child_windows(tree, father, (1700, 1800))], ['C1', 'C4'])
        self.assertEqual([row[3] for row in sib.child_windows(tree, mother, (1700, 1800))], ['C1', 'C2'])


class ShortAgeTest(unittest.TestCase):
    def ages(self, text):
        return [m['age'] for m in V.mentions(text)]

    def test_an_age_in_months_weeks_days_or_hours_is_not_an_age_in_years(self):
        for text in ('Nilo Zorvalo, edad de 5 meses', 'Nilo Zorvalo edad 20 dias', 'Nilo Zorvalo, age de 3 mois',
                     'Nilo Zorvalo, edad de 2 semanas', 'Nilo Zorvalo, age de 8 jours', 'Nilo Zorvalo, edad de 6 horas',
                     'Nilo Zorvalo, edad de 9  meses', 'Nilo Zorvalo, edad de 4 months',
                     'Nilo Zorvalo age de 6 semaines', 'Nilo Zorvalo, age de 1 semaine', 'Nilo Zorvalo, edad de 3 weeks',
                     'Nilo Zorvalo, edad de 1 semana', 'Nilo Zorvalo, age de 2 heures'):
            with self.subTest(text=text):
                self.assertEqual(self.ages(text), [])

    def test_an_age_in_years_or_with_no_unit_still_counts(self):
        self.assertEqual(self.ages('Nilo Zorvalo, edad de 5 anos'), [5])
        self.assertEqual(self.ages('Nilo Zorvalo, edad de 37'), [37])
        self.assertEqual(self.ages('Nilo Zorvalo, age de 41 ans'), [41])
        self.assertEqual(self.ages('Nilo Zorvalo, edad de 30, mesonero'), [30])

    def test_a_word_that_only_starts_like_a_unit_is_no_unit(self):
        for text in ('Nilo Zorvalo, edad de 40 mesonero', 'Nilo Zorvalo, edad de 40 diacono',
                     'Nilo Zorvalo, age de 40 journalier', 'Nilo Zorvalo, edad de 40 semanero'):
            with self.subTest(text=text):
                self.assertEqual(self.ages(text), [40])

    def test_one_of_a_unit_is_a_unit_too(self):
        for unit in ('mes', 'month', 'dia', 'day', 'jour', 'hora', 'hour', 'heure', 'week', 'days', 'hours'):
            with self.subTest(unit=unit):
                self.assertEqual(self.ages('Nilo Zorvalo, edad de 1 ' + unit), [])


def talk(main, argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(list(argv))
    return code, out.getvalue(), err.getvalue()


class BrokenDumpTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)

    def commands(self, path):
        return (('gwt-collapse', C.main, ['ancestors', path, 'I1']), ('gwt-sosa', gwt_sosa.main, ['check', path, 'I1']),
                ('gwt-couple', gwt_couple.main, ['couple', path, 'I2', 'I3']),
                ('gwt-couple', gwt_couple.main, ['couples', path]), ('gwt-warn', gwt_warn.main, ['check', path]))

    def refused(self, path, word):
        for name, main, argv in self.commands(path):
            with self.subTest(command=name, argv=argv[0]):
                code, out, err = talk(main, argv)
                self.assertEqual(code, 2)
                self.assertEqual(out, '')
                self.assertEqual(len(err.splitlines()), 1)
                self.assertTrue(err.startswith(name + ': '), err)
                self.assertIn(word, err)
                self.assertNotIn('Traceback', err)

    def test_a_gzip_dump_cut_short_is_refused_in_one_line(self):
        path = os.path.join(self.dir.name, 'dump.json.gz')
        whole = gzip.compress(json.dumps(COUSINS).encode())
        with open(path, 'wb') as out:
            out.write(whole[:len(whole) // 2])
        self.refused(path, 'cut short or damaged')

    def test_a_gzip_dump_damaged_inside_is_refused_in_one_line(self):
        path = os.path.join(self.dir.name, 'dump.json.gz')
        whole = bytearray(gzip.compress(json.dumps(COUSINS).encode()))
        for at in range(12, 40):
            whole[at] ^= 0xFF
        with open(path, 'wb') as out:
            out.write(bytes(whole))
        self.refused(path, 'dump.json.gz')

    def test_a_file_that_is_not_an_object_is_refused_in_one_line(self):
        for number, text in enumerate(('null', '[]', '7', '"dump"', '{"objects": null}', '{"objects": [1]}')):
            path = os.path.join(self.dir.name, f'dump{number}.json')
            with open(path, 'w', encoding='utf-8') as out:
                out.write(text)
            with self.subTest(text=text):
                self.refused(path, 'not a gwt-check dump')

    def test_a_dump_with_a_null_or_a_number_where_a_list_belongs_is_refused_in_one_line(self):
        def changed(change):
            data = copy.deepcopy(COUSINS)
            change(data['objects'])
            return data

        shapes = [{'objects': {'people': None, 'families': []}}, {'objects': {'people': [], 'families': None}},
                  {'objects': {'people': [], 'families': [], 'events': None}},
                  {'objects': {'people': [None], 'families': []}}, {'objects': {'people': [], 'families': [7]}},
                  {'objects': {'people': {}, 'families': []}}, {'objects': {'people': [], 'families': [], 'events': ['e']}},
                  changed(lambda o: o['people'][0].update(handle=None)),
                  changed(lambda o: o['people'][0].pop('gramps_id')),
                  changed(lambda o: o['people'][0].update(parent_family_list=None)),
                  changed(lambda o: o['people'][0].update(family_list=3)),
                  changed(lambda o: o['people'][0].update(event_ref_list=None)),
                  changed(lambda o: o['people'][0].update(event_ref_list=[None])),
                  changed(lambda o: o['people'][0].update(event_ref_list=[{'ref': None}])),
                  changed(lambda o: o['people'][0].update(primary_name=None)),
                  changed(lambda o: o['people'][0].update(primary_name={'surname_list': [None]})),
                  changed(lambda o: o['people'][0].update(primary_name={'first_name': 'Ana', 'surname_list': ['Vega']})),
                  changed(lambda o: o['people'][-1]['primary_name'].update(surname_list=[{'surname': 'Vega'}, 7])),
                  changed(lambda o: o['people'][0].update(primary_name={'surname_list': 7})),
                  changed(lambda o: o['people'][0].update(primary_name={'surname_list': {'surname': 'Vega'}})),
                  changed(lambda o: o['families'][0].update(handle=5)),
                  changed(lambda o: o['families'][0].update(child_ref_list=None)),
                  changed(lambda o: o['families'][0].update(child_ref_list=[{'frel': 'Birth'}])),
                  changed(lambda o: o.update(events=[{'handle': 'e1', 'date': None}])),
                  changed(lambda o: o.update(events=[{'handle': 'e1', 'date': {'dateval': 5}}])),
                  changed(lambda o: o.update(events=[{'handle': 'e1', 'date': {'dateval': [1, 1]}}])),
                  changed(lambda o: o.update(events=[{'date': {}}]))]
        for number, data in enumerate(shapes):
            path = os.path.join(self.dir.name, f'shape{number}.json')
            with open(path, 'w', encoding='utf-8') as out:
                json.dump(data, out)
            with self.subTest(number=number):
                self.refused(path, 'not a gwt-check dump (')

    def test_a_dump_without_the_optional_parts_is_still_read(self):
        data = copy.deepcopy(COUSINS)
        data['objects'].pop('events', None)
        for row in data['objects']['people']:
            for key in ('family_list', 'primary_name', 'event_ref_list'):
                row.pop(key, None)
        self.assertEqual(C.shape_problem(data['objects']), '')
        self.assertEqual(C.shape_problem(COUSINS['objects']), '')
        path = os.path.join(self.dir.name, 'plain.json')
        with open(path, 'w', encoding='utf-8') as out:
            json.dump(data, out)
        code, out, err = talk(C.main, ['ancestors', path, 'I1'])
        self.assertEqual(code, 0, err)

    def test_a_name_with_no_surnames_is_still_read_by_every_command(self):
        for number, surnames in enumerate(([], None, [{}], [{'surname': None}])):
            data = copy.deepcopy(COUSINS)
            for row in data['objects']['people']:
                row['primary_name'] = {'first_name': 'Ana', 'surname_list': surnames}
            data['objects']['people'][0]['primary_name'] = {}
            data['objects']['events'] = [{'handle': 'e%d' % n, 'date': date}
                                         for n, date in enumerate(({}, {'dateval': None}, {'dateval': []}))]
            self.assertEqual(C.shape_problem(data['objects']), '')
            path = os.path.join(self.dir.name, f'names{number}.json')
            with open(path, 'w', encoding='utf-8') as out:
                json.dump(data, out)
            for name, main, argv in self.commands(path):
                with self.subTest(surnames=surnames, command=name, argv=argv[0]):
                    code, _out, err = talk(main, argv)
                    self.assertIn(code, (0, 1), err)  # read: 1 is a finding, 2 would be a refusal
                    self.assertNotIn('not a gwt-check dump', err)

    def test_a_whole_gzip_dump_is_still_read(self):
        path = os.path.join(self.dir.name, 'dump.json.gz')
        with gzip.open(path, 'wt', encoding='utf-8') as out:
            json.dump(COUSINS, out)
        code, out, _ = talk(C.main, ['ancestors', path, 'I1'])
        self.assertEqual(code, 0)
        self.assertIn('I8', out)


if __name__ == '__main__':
    unittest.main()
