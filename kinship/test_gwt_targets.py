"""gwt-targets on an invented tree.
I1 has no family. I2 and I3 are a couple with no Marriage event. I4 and I5 are a couple with a Marriage event.
I6 has two families: one with a Marriage (I7) and one without (I8). I9 is possibly living (born 1990, no death).
I10 and I11 are a couple, I11 possibly living, with no Marriage event."""
import contextlib, io, json, os, tempfile, unittest
import gwt_targets as T


def person(n, born, death=True, families=()):
    refs = [{'ref': f'b{n}'}] + ([{'ref': f'd{n}'}] if death else [])
    ev = [{'handle': f'b{n}', 'type': 'Birth', 'date': {'year': born, 'dateval': [1, 1, born, False]}}]
    if death:
        ev.append({'handle': f'd{n}', 'type': 'Death', 'date': {'year': born + 60, 'dateval': [1, 1, born + 60, False]}})
    return {'gramps_id': n, 'handle': f'h{n}', 'event_ref_list': refs, 'family_list': list(families), 'parent_family_list': []}, ev


def fam(handle, father, mother, married):
    return {'handle': handle, 'father_handle': f'h{father}' if father else None, 'mother_handle': f'h{mother}' if mother else None,
            'child_ref_list': [], 'event_ref_list': [{'ref': 'm' + handle}] if married else []}


def dump():
    specs = [('I1', 1700, True, []), ('I2', 1701, True, ['fa']), ('I3', 1703, True, ['fa']), ('I4', 1710, True, ['fb']),
             ('I5', 1712, True, ['fb']), ('I6', 1720, True, ['fc', 'fd']), ('I7', 1722, True, ['fc']), ('I8', 1724, True, ['fd']),
             ('I9', 1990, False, []), ('I10', 1730, True, ['fe']), ('I11', 1990, False, ['fe']),
             ('I12', 1740, True, ['ff']), ('I13', 1741, True, ['ff'])]
    people, events = [], []
    for n, born, death, fams in specs:
        p, e = person(n, born, death, fams)
        people.append(p)
        events += e
    events += [{'handle': 'mfb', 'type': 'Marriage', 'date': {'year': 1735}}, {'handle': 'mfc', 'type': 'Marriage', 'date': {}},
               {'handle': 'mff', 'type': 'Divorce', 'date': {'year': 1770}}]
    families = [fam('fa', 'I2', 'I3', False), fam('fb', 'I4', 'I5', True), fam('fc', 'I6', 'I7', True), fam('fd', 'I6', 'I8', False),
                fam('fe', 'I10', 'I11', False), fam('ff', 'I12', 'I13', True)]
    return {'objects': {'people': people, 'families': families, 'events': events}}


class Targets(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, 'd.json')
        json.dump(dump(), open(self.path, 'w'))

    def cli(self, *extra):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = T.main(['--dump', self.path, *extra])
        return code, out.getvalue(), err.getvalue()

    def rows(self, *extra):
        code, out, _ = self.cli(*extra)
        lines = out.splitlines()
        return code, lines[0], [l.split('\t') for l in lines[1:]]

    def test_header_and_a_person_with_no_family(self):
        code, head, rows = self.rows('--ids', 'I1')
        self.assertEqual((code, head, rows), (0, 'id\tobjetivo\tconyuge_id\testado', [['I1', 'I1', '', 'sin-familia']]))

    def test_a_family_without_marriage_names_the_spouse(self):
        _, _, rows = self.rows('--ids', 'I2,I3')
        self.assertEqual(rows, [['I2', 'I2', 'I3', 'sin-acta'], ['I3', 'I3', 'I2', 'sin-acta']])

    def test_a_family_with_a_marriage_is_left_out_without_all(self):
        code, _, rows = self.rows('--ids', 'I4')
        self.assertEqual((code, rows), (1, []))

    def test_all_marks_it_completo(self):
        _, _, rows = self.rows('--ids', 'I4', '--all')
        self.assertEqual(rows, [['I4', 'I4', 'I5', 'completo']])

    def test_two_families_are_two_rows_and_only_the_missing_one_prints_by_default(self):
        _, _, rows = self.rows('--ids', 'I6')
        self.assertEqual(rows, [['I6', 'I6', 'I8', 'sin-acta']])
        _, _, rows = self.rows('--ids', 'I6', '--all')
        self.assertEqual(rows, [['I6', 'I6', 'I7', 'completo'], ['I6', 'I6', 'I8', 'sin-acta']])

    def test_a_living_person_is_not_listed_and_is_only_counted(self):
        code, out, err = self.cli('--ids', 'I9,I1')
        self.assertNotIn('I9', out)
        self.assertIn('1 possibly living left out', err)

    def test_a_living_spouse_is_not_named(self):
        _, _, rows = self.rows('--ids', 'I10')
        self.assertEqual(rows, [['I10', 'I10', '', 'sin-acta']])

    def test_only_living_people_gives_exit_1(self):
        self.assertEqual(self.rows('--ids', 'I9')[0], 1)

    def test_an_ids_file_and_repeated_ids(self):
        path = os.path.join(self.dir, 'ids.txt')
        open(path, 'w').write('I2\n\n I1 \nI2\n')
        _, _, rows = self.rows('--ids-file', path, '--ids', 'I1')
        self.assertEqual([r[0] for r in rows], ['I1', 'I2'])

    def test_an_unknown_id_or_no_ids_or_a_bad_dump_is_exit_2(self):
        code, out, err = self.cli('--ids', 'I1,Z99')
        self.assertEqual((code, out), (2, ''))
        self.assertIn('Z99', err)
        self.assertEqual(self.cli()[0], 2)
        self.assertEqual(self.cli('--ids', ' , ')[0], 2)
        self.assertEqual(T.main(['--dump', os.path.join(self.dir, 'none.json'), '--ids', 'I1']), 2)

    def test_json_carries_the_rows_and_the_living_count(self):
        code, out, _ = self.cli('--ids', 'I9,I2', '--json')
        doc = json.loads(out)
        self.assertEqual((code, doc['vivos_omitidos'], doc['indicio']), (0, 1, True))
        self.assertEqual(doc['rows'][0], dict(id='I2', objetivo='I2', conyuge_id='I3', estado='sin-acta'))

    def test_an_event_that_is_not_a_marriage_does_not_make_a_family_complete(self):
        _, _, rows = self.rows('--ids', 'I12')
        self.assertEqual(rows, [['I12', 'I12', 'I13', 'sin-acta']])

    def test_a_family_that_does_not_name_the_person_is_inconsistente(self):
        data = dump()
        for p in data['objects']['people']:
            if p['gramps_id'] == 'I1':
                p['family_list'] = ['fa']
        json.dump(data, open(self.path, 'w'))
        _, _, rows = self.rows('--ids', 'I1')
        self.assertEqual(rows, [['I1', 'I1', '', 'inconsistente']])
        _, _, rows = self.rows('--ids', 'I2')
        self.assertEqual(rows, [['I2', 'I2', 'I3', 'sin-acta']])

    def test_a_wrapped_marriage_type_makes_a_family_complete(self):
        data = dump()
        for e in data['objects']['events']:
            if e['handle'] == 'mfb':
                e['type'] = {'string': 'Marriage'}
        json.dump(data, open(self.path, 'w'))
        self.assertEqual(self.rows('--ids', 'I4', '--all')[2], [['I4', 'I4', 'I5', 'completo']])

    def test_the_stderr_count_is_the_number_of_rows(self):
        _, _, err = self.cli('--ids', 'I2,I3')
        self.assertIn('2 row(s)', err)


if __name__ == '__main__':
    unittest.main()
