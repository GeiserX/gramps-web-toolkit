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
        self.dir = tempfile.mkdtemp()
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
        self.assertEqual(ops[1]['attach'], [{'person': 'key:hipotesis-1-tibo-arnal'}])
        self.assertTrue(all(o['ruling'] == 'r99' for o in ops))

    def test_cargar_missing_column_is_bad_input(self):
        path = self._write('bad.tsv', "first_name\tsurname\nTibo\tArnal\n")
        code, _, err = run(['cargar', path, '--ruling', 'r99'])
        self.assertEqual(code, 2)
        self.assertIn('missing column', err)

    def test_cargar_rejects_blank_evidence_or_act_before_any_output(self):
        header = 'first_name\tsurname\tgender\tevidencia\tacta_que_confirma\n'
        good = ['Zorvalo', 'Brineda', 'M', 'censo inventado', 'bautismo inventado']
        blanks = {'missing': None, 'empty': '', 'spaces': '   ', 'unicode': '\u00a0\u2003\u3000'}
        for column, field in ((3, 'evidencia'), (4, 'acta_que_confirma')):
            for kind, blank in blanks.items():
                bad = ['Quirell', 'Brineda', 'F', 'censo inventado', 'bautismo inventado']
                if blank is None:
                    del bad[column:]
                else:
                    bad[column] = blank
                for number, rows in ((2, [good, bad]), (1, [bad, good])):
                    with self.subTest(field=field, kind=kind, row=number):
                        path = self._write('blank.tsv', header + ''.join('\t'.join(r) + '\n' for r in rows))
                        code, out, err = run(['cargar', path, '--ruling', 'r99'])
                        self.assertEqual((code, out), (2, ''))
                        self.assertEqual(err, f'gwt-hipotesis: row {number}: blank {field}\n')

    def test_cargar_rejects_repeated_headers_even_with_valid_values(self):
        fields = ['first_name','surname','gender','evidencia','acta_que_confirma','optional']
        row = ['Zorvalo','Brineda','M','fictional census','fictional act','text']
        for column in (0,3,4,5):
            with self.subTest(column=column):
                path = self._write('repeated.tsv','\t'.join(fields+[fields[column]])+'\n'
                                   +'\t'.join(row+['not the same value'])+'\n')
                code, out, err = run(['cargar',path,'--ruling','r99'])
                self.assertEqual((code,out,err),(2,'','gwt-hipotesis: duplicate TSV headers\n'))

    def test_cargar_bad_shape_or_invalid_quote_cannot_emit_partial_plan(self):
        header = 'first_name\tsurname\tgender\tevidencia\tacta_que_confirma\toptional\n'
        good = 'Zorvalo\tBrineda\tM\tcensus\tbaptism\t\n'
        for label,bad,diagnostic in (
            ('truncated','Quirell\tBrineda\tF\tcensus\tbaptism\n','wrong number of fields'),
            ('surplus','Quirell\tBrineda\tF\tcensus\tbaptism\t\textra\n','wrong number of fields'),
            ('unclosed','Quirell\tBrineda\tF\tcensus\tbaptism\t"first line\n','invalid or unreadable TSV'),
        ):
            for pos,rows in ((1,bad+good),(2,good+bad)):
                with self.subTest(label=label,pos=pos):
                    path = self._write('bad-shape.tsv',header+rows)
                    code,out,err = run(['cargar',path,'--ruling','r99'])
                    expected = diagnostic if label == 'unclosed' else f'row {pos}: {diagnostic}'
                    self.assertEqual((code,out,err),(2,'',f'gwt-hipotesis: {expected}\n'))

    def test_cargar_valid_rows_keep_the_exact_plan(self):
        path = self._write('ok.tsv', 'first_name\tsurname\tgender\tevidencia\tacta_que_confirma\n'
                                     'Zorvalo\tBrineda\tM\t padrón inventado \tbautismo inventado\n'
                                     'Quirell\tBrineda\t\tmisma hoja\tmatrimonio inventado\n')
        code, out, err = run(['cargar', path, '--ruling', 'r99', '--etiqueta', 'Duda'])
        self.assertEqual((code, err), (0, ''))
        expected = []
        for key, first, gender, text in (
                ('hipotesis-1-zorvalo-brineda', 'Zorvalo', 'M',
                 'HIPÓTESIS. Evidencia: padrón inventado\nActa que confirmaría: bautismo inventado'),
                ('hipotesis-2-quirell-brineda', 'Quirell', 'U',
                 'HIPÓTESIS. Evidencia: misma hoja\nActa que confirmaría: matrimonio inventado')):
            expected.append({'op': 'add_person', 'key': key, 'ruling': 'r99', 'tag': 'Duda',
                             'first_name': first, 'surname': 'Brineda', 'gender': gender})
            expected.append({'op': 'add_note', 'key': f'{key}-nota', 'ruling': 'r99', 'type': 'Research',
                             'text': text, 'attach': [{'person': f'key:{key}'}]})
        self.assertEqual(out, ''.join(json.dumps(o, ensure_ascii=False) + '\n' for o in expected))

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
        self.assertIn('agente del servidor', err)

    def _promover_rejects_missing_evidence(self, flag, other_flag, other_value):
        argv = ['promover', '--persona', 'I9001', '--ruling', 'r100', other_flag, other_value]
        for value in (None, '', ' \t', '\u00a0\u2003\u3000'):
            with self.subTest(flag=flag, value=value):
                code, out, err = run(argv if value is None else argv + [flag, value])
                self.assertEqual((code, out), (2, ''))
                self.assertIn(flag, err)

    def test_promover_rejects_missing_act_with_valid_reason(self):
        self._promover_rejects_missing_evidence('--acta', '--motivo', 'filiazione esplicita')

    def test_promover_rejects_missing_reason_with_valid_act(self):
        self._promover_rejects_missing_evidence('--motivo', '--acta', 'atto inventato')

    def test_promover_trims_nonblank_act_and_reason_without_changing_plan(self):
        def plan(acta, motivo):
            return run(['promover', '--persona', 'I9001', '--acta', acta, '--motivo', motivo, '--ruling', 'r100'])
        bare = plan('atto inventato', 'filiazione esplicita')
        padded = plan('\u00a0atto inventato  ', '\tfiliazione esplicita\u2003')
        self.assertEqual(padded, bare)
        self.assertEqual(bare[0], 0)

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

    def test_json_output(self):
        code, out, _ = run(['listar', '--dump', self.dump, '--json'])
        data = json.loads(out)
        self.assertEqual(len(data['hipotesis']), 2)
        self.assertEqual(data['hipotesis'][0]['acta_que_confirma'], 'bautismo Villaverde 1704')

    def test_unknown_command(self):
        code, _, _ = run(['borrar'])
        self.assertEqual(code, 2)

if __name__ == '__main__':
    unittest.main()
