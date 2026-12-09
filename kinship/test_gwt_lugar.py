"""gwt-lugar on an invented tree.
P000001 <- I10 (father, no place) and I11 (mother, has a place).
I10 has: siblings I12 (born Quarvan) and I13 (born Quarvan), I14 (born Delmor); a wife I15 (born Brenta);
children P000001 (no place), I16 (born Harlo) and I17 (living, born 1960, Harlo)."""
import contextlib, io, json, os, tempfile, unittest
import gwt_lugar as L


def ev(handle, kind, year, place=None):
    out = {'handle': handle, 'type': kind, 'date': {'year': year, 'dateval': [1, 1, year, False]}}
    if place:
        out['place'] = place
    return out


def person(n, born, place=None, death=True, parents=(), families=()):
    refs = [{'ref': f'b{n}'}] + ([{'ref': f'd{n}'}] if death else [])
    return {'gramps_id': n, 'handle': f'h{n}', 'event_ref_list': refs, 'parent_family_list': list(parents), 'family_list': list(families),
            'primary_name': {'first_name': 'X', 'surname_list': [{'surname': 'Invented'}]}}, \
        [ev(f'b{n}', 'Birth', born, place)] + ([ev(f'd{n}', 'Death', born + 60)] if death else [])


def fam(handle, father, mother, kids):
    return {'handle': handle, 'father_handle': f'h{father}' if father else None, 'mother_handle': f'h{mother}' if mother else None,
            'child_ref_list': [{'ref': f'h{k}'} for k in kids], 'event_ref_list': []}


def dump(extra_places=None):
    specs = [
        ('P000001', 1990, None, False, ['fr'], []),
        ('I10', 1760, None, True, ['f10'], ['fm']), ('I11', 1762, 'pl-v', True, [], []),
        ('I12', 1758, 'pl-q', True, ['f10'], []), ('I13', 1764, 'pl-q', True, ['f10'], []), ('I14', 1766, 'pl-d', True, ['f10'], []),
        ('I15', 1765, 'pl-b', True, [], ['fm']), ('I16', 1795, 'pl-h', True, ['fm'], []), ('I17', 1960, 'pl-h', False, ['fm'], []),
        ('I20', 1730, None, True, [], ['f10']), ('I21', 1735, None, True, [], ['f10']),
        ('I19', 1985, 'pl-v', True, ['fr'], []),
    ]
    people, events = [], []
    for n, born, place, death, parents, families in specs:
        p, e = person(n, born, place, death, parents, families)
        people.append(p)
        events += e
    families = [fam('fr', 'I10', 'I11', ['P000001', 'I19']), fam('f10', 'I20', 'I21', ['I10', 'I12', 'I13', 'I14']),
                fam('fm', 'I10', 'I15', ['I16', 'I17', 'ghost'])]
    places = [{'handle': 'pl-q', 'name': {'value': 'Quarvan'}}, {'handle': 'pl-d', 'name': {'value': 'Delmor'}},
              {'handle': 'pl-b', 'title': 'Brenta'}, {'handle': 'pl-h', 'name': 'Harlo'}, {'handle': 'pl-v', 'name': {'value': 'Vexa'}}]
    return {'objects': {'people': people, 'families': families, 'events': events, 'places': places + (extra_places or [])}}


class Lugar(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, 'd.json')
        json.dump(dump(), open(self.path, 'w'))

    def cli(self, *extra):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = L.main(['--dump', self.path, *extra])
        return code, out.getvalue(), err.getvalue()

    def rows(self, *extra):
        code, out, _ = self.cli(*extra)
        return code, [l.split('\t') for l in out.splitlines()[1:] if not l.startswith('#')]

    def test_places_come_from_siblings_spouse_and_children_with_their_support(self):
        code, rows = self.rows()
        mine = [r for r in rows if r[0] == 'I10']
        self.assertEqual(code, 0)
        self.assertEqual(mine, [['I10', '1', 'Quarvan', '2', 'hermano:2', 'indicio'],
                                ['I10', '1', 'Brenta', '1', 'conyuge:1', 'indicio'],
                                ['I10', '1', 'Delmor', '1', 'hermano:1', 'indicio'],
                                ['I10', '1', 'Harlo', '1', 'hijo:1', 'indicio']])

    def test_a_living_child_is_not_support(self):
        _, rows = self.rows()
        harlo = [r for r in rows if r[0] == 'I10' and r[2] == 'Harlo'][0]
        self.assertEqual(harlo[3], '1')

    def test_an_ancestor_with_a_place_is_not_listed(self):
        _, rows = self.rows()
        self.assertNotIn('I11', [r[0] for r in rows])

    def test_the_root_and_a_possibly_living_person_are_not_listed(self):
        _, rows = self.rows()
        self.assertNotIn('P000001', [r[0] for r in rows])
        self.assertNotIn('I17', [r[0] for r in rows])

    def test_the_parents_of_I10_are_read_from_their_children_and_spouse(self):
        _, rows = self.rows()
        self.assertEqual([r for r in rows if r[0] == 'I20'], [['I20', '2', 'Quarvan', '2', 'hijo:2', 'indicio'],
                                                              ['I20', '2', 'Delmor', '1', 'hijo:1', 'indicio']])
        self.assertEqual([r for r in rows if r[0] == 'I21'], [['I21', '2', 'Quarvan', '2', 'hijo:2', 'indicio'],
                                                              ['I21', '2', 'Delmor', '1', 'hijo:1', 'indicio']])

    def test_header_and_every_row_are_marked_indicio(self):
        _, out, _ = self.cli()
        self.assertEqual(out.splitlines()[0], 'person\tgen\tlugar\tapoyos\tfuentes\tindicio')
        self.assertTrue(all(l.endswith('\tindicio') for l in out.splitlines()))

    def test_json_says_indicio(self):
        _, out, _ = self.cli('--json')
        data = json.loads(out)
        self.assertTrue(data['indicio'])
        self.assertEqual(data['rows'][0]['person'], 'I10')

    def test_max_gen_stops_the_walk(self):
        code, rows = self.rows('--max-gen', '1')
        self.assertEqual({r[0] for r in rows}, {'I10'})

    def test_a_place_is_one_even_when_written_with_accents_or_case(self):
        data = dump([{'handle': 'pl-q2', 'name': {'value': 'QUARVAN'}}])
        for e in data['objects']['events']:
            if e['handle'] == 'bI13':
                e['place'] = 'pl-q2'
        json.dump(data, open(self.path, 'w'))
        _, rows = self.rows()
        self.assertEqual([r for r in rows if r[0] == 'I10' and r[2].lower() == 'quarvan'][0][3], '2')

    def test_nothing_to_say_exits_1_and_bad_input_exits_2(self):
        data = dump()
        data['objects']['events'] = [e for e in data['objects']['events'] if e.get('place') is None]
        json.dump(data, open(self.path, 'w'))
        self.assertEqual(self.cli()[0], 1)
        self.assertEqual(self.cli('--root', 'I999')[0], 2)
        self.assertEqual(self.cli('--max-gen', '0')[0], 2)
        self.assertEqual(L.main(['--dump', os.path.join(self.dir, 'missing.json')]), 2)

    def test_an_event_that_is_not_a_birth_is_ignored(self):
        data = dump()
        for e in data['objects']['events']:
            if e['handle'] == 'bI12':
                e['type'] = 'Residence'
        json.dump(data, open(self.path, 'w'))
        _, rows = self.rows()
        self.assertEqual([r for r in rows if r[0] == 'I10' and r[2] == 'Quarvan'][0][3], '1')

    def test_a_christening_counts_as_a_birth_place(self):
        data = dump()
        for e in data['objects']['events']:
            if e['handle'] == 'bI12':
                e['type'] = 'Christening'
        json.dump(data, open(self.path, 'w'))
        _, rows = self.rows()
        self.assertEqual([r for r in rows if r[0] == 'I10' and r[2] == 'Quarvan'][0][3], '2')

    def test_the_first_birth_event_without_a_place_does_not_hide_a_baptism_with_one(self):
        data = dump()
        data['objects']['events'].append(ev('bap12', 'Baptism', 1758, 'pl-d'))
        for e in data['objects']['events']:
            if e['handle'] == 'bI12':
                e.pop('place')
        for p in data['objects']['people']:
            if p['gramps_id'] == 'I12':
                p['event_ref_list'].append({'ref': 'bap12'})
        json.dump(data, open(self.path, 'w'))
        _, rows = self.rows()
        self.assertEqual([r for r in rows if r[0] == 'I10' and r[2] == 'Delmor'][0][3], '2')

    def test_an_ancestor_that_already_has_a_birth_place_is_not_listed(self):
        data = dump()
        data['objects']['events'].append(ev('bI20', 'Birth', 1730, 'pl-q'))
        for p in data['objects']['people']:
            if p['gramps_id'] == 'I20':
                p['event_ref_list'].append({'ref': 'bI20'})
        json.dump(data, open(self.path, 'w'))
        _, rows = self.rows()
        self.assertNotIn('I20', [r[0] for r in rows])
        self.assertIn('I21', [r[0] for r in rows])

    def test_the_ancestor_is_never_his_own_spouse(self):
        self.assertEqual(L.relatives(L.Tree(dump()['objects']), 'I10').count(('conyuge', 'I10')), 0)
        self.assertIn(('conyuge', 'I15'), L.relatives(L.Tree(dump()['objects']), 'I10'))

    def test_a_possibly_living_ancestor_is_not_listed_even_with_support(self):
        _, rows = self.rows('--max-gen', '1')
        self.assertNotIn('P000001', [r[0] for r in rows])

    def test_a_baptism_counts_as_a_birth_place(self):
        data = dump()
        for e in data['objects']['events']:
            if e['handle'] == 'bI12':
                e['type'] = 'Baptism'
        json.dump(data, open(self.path, 'w'))
        _, rows = self.rows()
        self.assertEqual([r for r in rows if r[0] == 'I10' and r[2] == 'Quarvan'][0][3], '2')


if __name__ == '__main__':
    unittest.main()
