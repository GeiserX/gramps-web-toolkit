import io, json, os, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
from gwt_hipotesis import main

def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stderr(err), redirect_stdout(out):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()

DUMP = {"objects": {
    "tags": [{"handle": "t1", "name": "Hipotesis"}, {"handle": "t2", "name": "r12"}],
    "notes": [{"handle": "n1", "text": "HIPÓTESIS. Evidencia: padrón de 1750, hogar 3\nActa que confirmaría: bautismo Villaverde 1704"}],
    "events": [{"handle": "e1", "type": "Birth", "date": {"dateval": [0, 0, 1704, False]}}],
    "people": [
        {"handle": "h1", "gramps_id": "I9001", "tag_list": [{"ref": "t1"}], "note_list": [{"ref": "n1"}],
         "primary_name": {"first_name": "Tibo", "surname_list": [{"surname": "Arnal"}]},
         "event_ref_list": [{"ref": "e1"}]},
        {"handle": "h2", "gramps_id": "I9002", "tag_list": [{"ref": "t1"}], "note_list": [],
         "primary_name": {"first_name": "Rosa", "surname_list": [{"surname": "Miral"}]}},
        {"handle": "h3", "gramps_id": "I0001", "tag_list": [{"ref": "t2"}], "note_list": [],
         "primary_name": {"first_name": "Pere", "surname_list": [{"surname": "Arnal"}]}}
    ],
    "families": [{"handle": "f1", "father_handle": "h2", "mother_handle": None}]
}}

TSV = "first_name\tsurname\tgender\tevidencia\tacta_que_confirma\nTibo\tArnal\tM\tpadrón 1750 hogar 3\tbautismo Villaverde 1704\nRosa\tMiral\tF\tmisma hoja\tmatrimonio 1733\n"

class Hipotesis(unittest.TestCase):
    def setUp(self):
        self.dir = self.enterContext(tempfile.TemporaryDirectory())
        self.dump = self._write('dump.json', json.dumps(DUMP))
        self.tsv = self._write('cand.tsv', TSV)
    def _write(self, name, text):
        path = os.path.join(self.dir, name)
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write(text)
        return path

    def test_listar_shows_only_tagged_people_with_evidence(self):
        code, out, _ = run(['listar', '--dump', self.dump])
        self.assertEqual(code, 0)
        self.assertIn('I9001\tTibo Arnal (1704)', out)
        self.assertIn('acta que confirma: bautismo Villaverde 1704', out)
        self.assertNotIn('Pere Arnal', out)

    def test_listar_flags_no_note_and_parent_link(self):
        code, out, _ = run(['listar', '--dump', self.dump])
        self.assertIn('I9002\tRosa Miral [SIN-NOTA ENLAZADA-COMO-PADRE]', out)

    def test_listar_exit_1_when_none(self):
        path = self._write('empty.json', json.dumps({"objects": {"people": [], "tags": [], "notes": [], "events": [], "families": []}}))
        code, out, _ = run(['listar', '--dump', path])
        self.assertEqual((code, out), (1, ''))

    def test_listar_missing_file_is_bad_input(self):
        code, _, err = run(['listar', '--dump', '/no/such.json'])
        self.assertEqual(code, 2)
        self.assertIn('no such file', err)

    def test_cargar_writes_tagged_person_plus_research_note(self):
        code, out, _ = run(['cargar', self.tsv, '--ruling', 'r99'])
        self.assertEqual(code, 0)
        ops = [json.loads(l) for l in out.splitlines()]
        self.assertEqual([o['op'] for o in ops], ['add_person', 'add_note', 'add_person', 'add_note'])
        self.assertEqual(ops[0]['tag'], 'Hipotesis')
        self.assertEqual(ops[0]['first_name'], 'Tibo')
        self.assertIn('Acta que confirmaría: bautismo Villaverde 1704', ops[1]['text'])
        self.assertRegex(ops[0]['key'], r'^hipotesis-1-tibo-arnal-[0-9a-f]{10}$')
        self.assertEqual(ops[1]['attach'], [{'person': 'key:' + ops[0]['key']}])
        self.assertEqual(ops[1]['key'], ops[0]['key'] + '-nota')
        self.assertTrue(all(o['ruling'] == 'r99' for o in ops))

    def test_cargar_missing_column_is_bad_input(self):
        path = self._write('bad.tsv', "first_name\tsurname\nTibo\tArnal\n")
        code, _, err = run(['cargar', path, '--ruling', 'r99'])
        self.assertEqual(code, 2)
        self.assertIn('missing column', err)

    def test_cargar_needs_ruling(self):
        code, _, err = run(['cargar', self.tsv])
        self.assertEqual(code, 2)
        self.assertIn('--ruling', err)

    def test_promover_removes_the_tag_and_records_the_act(self):
        code, out, err = run(['promover', '--persona', 'I9001', '--acta', 'bautismo Villaverde 1704',
                              '--motivo', 'padres y fecha cuadran', '--ruling', 'r100'])
        self.assertEqual(code, 0)
        ops = [json.loads(l) for l in out.splitlines()]
        self.assertEqual(ops[0], {'op': 'remove_tag', 'key': 'promocion-I9001-tag', 'ruling': 'r100',
                                  'target': {'person': 'I9001'}, 'name': 'Hipotesis', 'expect': 'present'})
        self.assertIn('Confirmada por bautismo Villaverde 1704: padres y fecha cuadran', ops[1]['text'])
        self.assertIn('update_citation', err)

    def test_promover_needs_all_fields(self):
        code, _, err = run(['promover', '--persona', 'I9001'])
        self.assertEqual(code, 2)
        self.assertIn('--acta', err)

    def test_the_real_dump_keys_are_taken(self):
        import copy
        dump = copy.deepcopy(DUMP)
        objs = dump['objects']
        for singular, plural in (('Person', 'people'), ('Family', 'families'), ('Note', 'notes'),
                                 ('Tag', 'tags'), ('Event', 'events')):
            objs[singular] = objs.pop(plural)
        path = self._write('singular.json', json.dumps(dump))
        code, out, _ = run(['listar', '--dump', path])
        self.assertEqual(code, 0)
        self.assertIn('I9001\tTibo Arnal (1704)', out)

    def test_apply_snapshot_handles_and_styled_text_in_compressed_dump(self):
        import gzip
        objs = json.loads(json.dumps(DUMP))['objects']
        objs['people'][0].update(tag_list=['t1'], note_list=['n1'])
        note = objs['notes'][0]
        note['text'] = {'_class': 'StyledText', 'string': note['text'], 'tags': []}
        path = os.path.join(self.dir, 'dump.json.gz')
        with gzip.open(path, 'wt') as f:
            json.dump(objs, f)
        code, out, _ = run(['listar', '--dump', path, '--json'])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)['hipotesis'][0]['acta_que_confirma'], 'bautismo Villaverde 1704')

    def test_malformed_dumps_are_errors(self):
        for bad in ([], {}, {'objects': None}, {'people': {}}, {'people': [None]}):
            path = self._write('bad.json', json.dumps(bad))
            self.assertEqual(run(['listar', '--dump', path])[:2], (2, ''))

    def test_refuse_invalid_candidates_without_emitting_partial_changes(self):
        for bad in ('A\tB\tM', 'A\tB\tM\t \tact', 'A\tB\tF\tproof\t',
                    'A\tB\tX\tproof\tact', '\t\tF\tproof\tact', 'A\tB\tM\tproof\tact\toops'):
            path = self._write('bad.tsv', TSV + bad + '\n')
            self.assertEqual(run(['cargar', path, '--ruling', 'r1'])[:2], (2, ''), bad)
        self.assertEqual(run(['cargar', self.tsv, '--ruling', 'r1', '--etiqueta', ' '])[:2], (2, ''))
        self.assertEqual(run(['promover', '--persona', 'I1', '--acta', ' ', '--motivo', 'ok',
                              '--ruling', 'r1'])[:2], (2, ''))

    def test_json_output(self):
        code, out, _ = run(['listar', '--dump', self.dump, '--json'])
        data = json.loads(out)
        self.assertEqual(len(data['hipotesis']), 2)
        self.assertEqual(data['hipotesis'][0]['acta_que_confirma'], 'bautismo Villaverde 1704')

    def test_cargar_keys_differ_across_files_and_repeat_on_retry(self):
        head = TSV.splitlines()[0] + '\n'
        a = self._write('a.tsv', head + 'Tibo\tArnal\tM\tpadrón 1750\tbautismo 1704\n')
        b = self._write('b.tsv', head + 'Tibo\tArnal\tM\tpadrón 1760\tbautismo 1705\n')
        keys = lambda path: [json.loads(l)['key'] for l in run(['cargar', path, '--ruling', 'r1'])[1].splitlines()]
        self.assertTrue(set(keys(a)).isdisjoint(keys(b)))
        self.assertEqual(keys(a), keys(a))

    def test_listar_years_skip_events_of_other_people(self):
        import copy
        dump = copy.deepcopy(DUMP)
        objs = dump['objects']
        objs['events'] += [{'handle': 'e2', 'type': 'Baptism', 'date': {'dateval': [0, 0, 1740, False]}},
                           {'handle': 'e3', 'type': 'Death', 'date': {'dateval': [0, 0, 1770, False]}}]
        objs['people'][0]['event_ref_list'] += [{'ref': 'e2', 'role': 'Witness'},
                                                {'ref': 'e3', 'role': {'string': 'Godparent'}}]
        objs['people'][1]['event_ref_list'] = [{'ref': 'e3', 'role': {'string': 'Primary'}}]
        path = self._write('roles.json', json.dumps(dump))
        code, out, _ = run(['listar', '--dump', path])
        self.assertIn('I9001\tTibo Arnal (1704)\n', out)
        self.assertIn('I9002\tRosa Miral (1770)', out)

    def test_etiqueta_is_stripped_for_load_and_promotion(self):
        out = run(['cargar', self.tsv, '--ruling', 'r1', '--etiqueta', ' Hipotesis '])[1]
        self.assertEqual(json.loads(out.splitlines()[0])['tag'], 'Hipotesis')
        out = run(['promover', '--persona', 'I1', '--acta', 'a', '--motivo', 'm', '--ruling', 'r1',
                   '--etiqueta', ' Hipotesis '])[1]
        self.assertEqual(json.loads(out.splitlines()[0])['name'], 'Hipotesis')

    def test_unknown_command(self):
        code, _, _ = run(['borrar'])
        self.assertEqual(code, 2)

if __name__ == '__main__':
    unittest.main()
