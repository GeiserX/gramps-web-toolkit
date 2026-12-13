import gzip, io, json, os, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
from gwt_consulta import main, name_of, fold

def person(pid, handle, first, surnames, events=(), families=(), parents=(), private=False, gender=1):
    return {'gramps_id': pid, 'handle': handle, 'gender': gender, 'private': private,
            'primary_name': {'first_name': first,
                             'surname_list': [{'surname': s, 'primary': True} for s in surnames]},
            'event_ref_list': [{'ref': h, 'role': 'Primary'} for h in events],
            'family_list': list(families), 'parent_family_list': list(parents)}

def event(handle, kind, year, place=None, citations=()):
    return {'handle': handle, 'type': kind,
            'date': {'year': year, 'dateval': [1, 1, year, False], 'text': str(year)},
            'place': place, 'citation_list': list(citations)}

DUMP = {'objects': {
    'people': [
        person('I0001', 'h1', 'Juan', ['García', 'López'], events=['e1', 'e2'], families=['f1'], parents=['f0']),
        person('I0002', 'h2', 'María', ['Pérez'], events=['e3'], families=['f1']),
        person('I0003', 'h3', 'Pedro', ['García', 'Pérez'], events=['e4'], parents=['f1']),
        person('I0004', 'h4', 'Padre', ['García'], events=['e8'], families=['f0']),
        person('I0005', 'h5', 'Madre', ['Ruiz'], events=['e9'], families=['f0']),
        person('I0006', 'h6', 'Nadie', ['García']),
        person('I0007', 'h7', 'Joven', ['García'], events=['e5']),
    ],
    'families': [
        {'handle': 'f0', 'father_handle': 'h4', 'mother_handle': 'h5', 'child_ref_list': [{'ref': 'h1'}],
         'event_ref_list': [{'ref': 'e6'}]},
        {'handle': 'f1', 'father_handle': 'h1', 'mother_handle': 'h2', 'child_ref_list': [{'ref': 'h3'}],
         'event_ref_list': [{'ref': 'e7'}, {'ref': 'e10'}]},
    ],
    'events': [
        event('e1', 'Birth', 1780, place='p1'),
        event('e2', 'Death', 1850, citations=['c1']),
        event('e3', 'Birth', 1785),
        event('e4', 'Birth', 1810),
        event('e5', 'Birth', 1995),
        event('e8', 'Birth', 1755),
        event('e9', 'Birth', 1758),
        event('e10', 'Divorce', 1830),
        event('e6', 'Marriage', 1779),
        event('e7', 'Marriage', 1809, citations=['c2']),
    ],
    'places': [{'handle': 'p1', 'name': {'value': 'Pueblo Inventado'}, 'title': 'Pueblo Inventado'}],
    'citations': [{'handle': 'c1', 'source_handle': 's1', 'page': 'fol. 12'},
                  {'handle': 'c2', 'source_handle': 's1', 'page': 'acta 34'}],
    'sources': [{'handle': 's1', 'title': 'Libro inventado de bautismos'}],
    'media': [], 'notes': [], 'repositories': [], 'tags': [],
}}

def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stderr(err), redirect_stdout(out):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()

class Consulta(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.NamedTemporaryFile(suffix='.json.gz', delete=False)
        cls.tmp.write(gzip.compress(json.dumps(DUMP).encode()))
        cls.tmp.close()
        cls.path = cls.tmp.name
    @classmethod
    def tearDownClass(cls):
        os.unlink(cls.path)

    def test_person_card(self):
        code, out, _ = run(['--dump', self.path, '--persona', 'I0001'])
        self.assertEqual(code, 0)
        self.assertIn('I0001\tJuan García López', out)
        self.assertIn('\tBirth\t1780\tPueblo Inventado', out)
        self.assertIn('\tDeath\t1850\t\tLibro inventado de bautismos / fol. 12', out)
        self.assertIn('\tpadre/madre\tI0004\tPadre García', out)
        self.assertIn('\tpadre/madre\tI0005\tMadre Ruiz', out)
        self.assertIn('\tpareja\tI0002\tMaría Pérez', out)
        self.assertIn('\tboda\t1809\t\tLibro inventado de bautismos / acta 34', out)
        self.assertIn('\thijo/a\tI0003\tPedro García Pérez', out)
        self.assertNotIn('pareja\tI0001', out)
        self.assertNotIn('1830', out)
    def test_person_missing(self):
        code, _, err = run(['--dump', self.path, '--persona', 'I9999'])
        self.assertEqual(code, 1)
        self.assertIn('I9999', err)
    def test_surname_search(self):
        code, out, err = run(['--dump', self.path, '--apellido', 'garcia'])
        self.assertEqual(code, 0)
        self.assertIn('I0001\tJuan García López\t1780', out)
        self.assertIn('5 personas', err)
    def test_surname_partial_does_not_match(self):
        code, out, _ = run(['--dump', self.path, '--apellido', 'garci'])
        self.assertEqual(code, 1)
        self.assertEqual(out, '')
    def table(self, data):
        fd, path = tempfile.mkstemp(suffix='.json')
        with os.fdopen(fd, 'w', encoding='utf-8') as fh:
            fh.write(data if isinstance(data, str) else json.dumps(data))
        self.addCleanup(os.remove, path)
        return path
    def test_variants_widen_the_surname(self):
        path = self.table({'PÉREZ': ['Ruiz']})
        code, out, err = run(['--dump', self.path, '--apellido', 'perez', '--variantes', path])
        self.assertEqual(code, 0)
        self.assertIn('I0002\tMaría Pérez', out)
        self.assertIn('I0005\tMadre Ruiz', out)
        self.assertIn('3 personas', err)
    def test_variants_rows_are_ordered_by_id(self):
        path = self.table({'Ruiz': ['Perez']})
        _, out, _ = run(['--dump', self.path, '--apellido', 'ruiz', '--variantes', path])
        ids = [line.split('\t')[0] for line in out.splitlines()]
        self.assertEqual(ids, sorted(ids))
        self.assertGreater(len(ids), 1)

    def test_without_a_table_the_surname_is_exact(self):
        _, out, err = run(['--dump', self.path, '--apellido', 'perez'])
        self.assertNotIn('Ruiz', out)
        self.assertIn('2 personas', err)
    def test_variants_of_another_surname_do_not_apply(self):
        path = self.table({'Lopez': ['Ruiz']})
        _, out, _ = run(['--dump', self.path, '--apellido', 'perez', '--variantes', path])
        self.assertNotIn('Ruiz', out)
    def test_variants_keep_living_redacted(self):
        path = self.table({'Garcia': ['Ruiz']})
        _, out, _ = run(['--dump', self.path, '--apellido', 'garcia', '--variantes', path])
        self.assertIn('I0007\t(posiblemente vivo)', out)
        self.assertNotIn('Joven', out)
    def test_bad_table_exits_2(self):
        for data in ('not json', '["Perez"]', '{"Perez": "Ruiz"}', '{"Perez": [1]}', '{"Perez": [null]}'):
            code, out, _ = run(['--dump', self.path, '--apellido', 'perez', '--variantes', self.table(data)])
            self.assertEqual((code, out), (2, ''))
        code, _, _ = run(['--dump', self.path, '--apellido', 'perez', '--variantes', '/nonexistent/v.json'])
        self.assertEqual(code, 2)
    def test_variants_need_apellido(self):
        code, out, err = run(['--dump', self.path, '--persona', 'I0001', '--variantes', self.table({})])
        self.assertEqual((code, out), (2, ''))
        self.assertIn('--apellido', err)
    def test_a_compound_surname_matches_whole_and_by_its_words_but_not_in_part(self):
        data = json.loads(json.dumps(DUMP))
        data['objects']['people'].append(person('I0020', 'h20', 'Rosa', ['de la Inventada'], events=['e20']))
        data['objects']['events'].append(event('e20', 'Birth', 1700))
        path = self.table(data)
        code, out, _ = run(['--dump', path, '--apellido', 'de la Inventada'])
        self.assertEqual((code, out), (0, 'I0020\tRosa de la Inventada\t1700\n'))
        self.assertEqual(run(['--dump', path, '--apellido', 'inventada'])[0], 0)
        self.assertEqual(run(['--dump', path, '--apellido', 'la invent'])[0], 1)
        variants = self.table({'Invent': ['De La Inventada']})
        code, out, _ = run(['--dump', path, '--apellido', 'invent', '--variantes', variants])
        self.assertEqual((code, out), (0, 'I0020\tRosa de la Inventada\t1700\n'))
    def test_surname_none(self):
        code, _, err = run(['--dump', self.path, '--apellido', 'Mengano'])
        self.assertEqual(code, 1)
        self.assertIn('0 personas', err)
    def test_living_redacted(self):
        _, out, _ = run(['--dump', self.path, '--apellido', 'garcia'])
        self.assertIn('I0006\t(posiblemente vivo)', out)
        self.assertIn('I0007\t(posiblemente vivo)', out)
        self.assertNotIn('Nadie', out)
        self.assertNotIn('Joven', out)
    def test_living_card_has_no_events_nor_relatives(self):
        code, out, _ = run(['--dump', self.path, '--persona', 'I0007'])
        self.assertEqual((code, out), (0, 'I0007\t(posiblemente vivo)\n'))
    def test_living_surname_row_has_no_year(self):
        _, out, _ = run(['--dump', self.path, '--apellido', 'garcia'])
        self.assertIn('I0007\t(posiblemente vivo)\t\n', out)
        self.assertNotIn('1995', out)
    def test_pareja_of_strangers_is_refused(self):
        code, out, err = run(['--dump', self.path, '--pareja', 'I0001', 'I0003'])
        self.assertEqual((code, out), (1, ''))
        self.assertIn('no comparten familia', err)
    def test_pareja(self):
        code, out, _ = run(['--dump', self.path, '--pareja', 'I0001', 'I0002'])
        self.assertEqual(code, 0)
        self.assertIn('I0001\tJuan García López', out)
        self.assertIn('I0002\tMaría Pérez', out)
    def test_pareja_missing(self):
        code, _, _ = run(['--dump', self.path, '--pareja', 'I0001', 'I9999'])
        self.assertEqual(code, 1)
    def test_bad_dump(self):
        bad = tempfile.NamedTemporaryFile(suffix='.json', delete=False, mode='w')
        bad.write('{"no": "dump"}')
        bad.close()
        try:
            code, _, _ = run(['--dump', bad.name, '--persona', 'I0001'])
            self.assertEqual(code, 2)
        finally:
            os.unlink(bad.name)
    def test_need_one_query(self):
        code, _, _ = run(['--dump', self.path])
        self.assertEqual(code, 2)
        code, _, _ = run(['--dump', self.path, '--persona', 'I0001', '--apellido', 'x'])
        self.assertEqual(code, 2)
    def test_name_helpers(self):
        self.assertEqual(fold('García'), 'garcia')
        self.assertEqual(name_of({'primary_name': {'first_name': 'Ana', 'surname_list': []}}), 'Ana')

if __name__ == '__main__':
    unittest.main()
