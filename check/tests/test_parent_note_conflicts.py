from contextlib import redirect_stdout, redirect_stderr
import copy
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from gwt_check.parent_note_conflicts import parent_note_report
from gwt_check.tree import TYPES, Tree


def specimen():
    data = {t: [] for t in TYPES}
    data['people'] = [{'handle': f'person-{n}', 'gramps_id': f'I908{n}'} for n in range(1, 6)]
    data['families'] = [{'handle': 'family-fixture', 'gramps_id': 'F9081', 'father_handle': 'person-1',
                         'mother_handle': 'person-2', 'note_list': ['family-note'],
                         'child_ref_list': [{'ref': f'person-{n}', 'frel': {'string': 'Birth'}, 'mrel': 'Birth'}
                                            for n in (3, 4, 5)]}]
    data['notes'] = [{'handle': 'family-note', 'text': {'string': 'Filiación I9083 con I9081: DESCARTADA.'}},
                     {'handle': 'edge-wrong', 'text': '[wrong link] Texto de prueba.'},
                     {'handle': 'edge-confirmed', 'text': '[confirmed] Texto de prueba.'}]
    data['citations'] = [{'handle': 'synthetic-cite', 'page': 'Sólo se prueba la presencia de la referencia.'}]
    data['families'][0]['child_ref_list'][2]['citation_list'] = ['synthetic-cite']
    return data


class ParentNoteConflictsTests(unittest.TestCase):
    def report(self, data):
        original = copy.deepcopy(data)
        report = parent_note_report(Tree(data))
        self.assertEqual(data, original)
        return report

    def test_three_distinct_states_and_no_text_or_parent_ids(self):
        result = self.report(specimen())
        self.assertEqual(result['counts'], {'descarte_explicito': 1, 'con_cita_directa_visible': 1,
                                           'sin_cita_directa_visible': 1})
        rows = result['rows']
        self.assertEqual([(r['child'], r['status'], r['family_ruling_sides']) for r in rows],
                         [('I9083', 'descarte_explicito', ['father']), ('I9084', 'sin_cita_directa_visible', []),
                          ('I9085', 'con_cita_directa_visible', [])])
        self.assertNotIn('Texto', json.dumps(result))
        self.assertNotIn('I9081', json.dumps(result))

    def test_pair_statement_does_not_apply_to_siblings(self):
        data = specimen()
        data['notes'][0]['text'] = 'La hipótesis I9082 y I9081 como padres de I9083 queda DESCARTADA.'
        self.assertEqual([r['family_ruling_sides'] for r in self.report(data)['rows']], [['father', 'mother'], [], []])

    def test_weak_or_unrelated_text_stays_unresolved(self):
        for text in ('Filiación I9999 con I9081: descartada.', 'Filiación I9083 con I9081 y I9999: descartada.',
                     'Filiación I9083 con I9081: no descartada.', '¿Filiación I9083 con I9081: descartada?',
                     'Filiación I9083 con I9081: descartada si se comprueba.', '[wrong link]',
                     'Se descartó una hipótesis distinta', 'Filiación I9083 con I9081 y I9081: descartada.',
                     'La hipótesis I9082 y I9081 como padres de I9083 no queda descartada.'):
            with self.subTest(text=text):
                data = specimen()
                data['notes'][0]['text'] = text
                self.assertEqual(self.report(data)['counts']['descarte_explicito'], 0)

    def test_quote_of_draft_is_not_an_independent_ruling(self):
        for line in ('Filiación I9083 con I9081: descartada.',
                     'La hipótesis I9081 y I9082 como padres de I9083 queda descartada.'):
            for surroundings in ('Cito un borrador:\n{}', '{}\nCopia no validada de un borrador.'):
                with self.subTest(line=line, surroundings=surroundings):
                    data = specimen()
                    data['notes'][0]['text'] = surroundings.format(line)
                    self.assertEqual(self.report(data)['counts']['descarte_explicito'], 0)

    def test_private_or_indeterminate_typed_relation_suppresses_the_entire_row(self):
        for private in (True, None, 0, 'false'):
            for relation in ('frel', 'mrel'):
                with self.subTest(private=private, relation=relation):
                    data = specimen()
                    row = data['families'][0]['child_ref_list'][0]
                    row[relation] = {'string': 'Birth', 'private': private}
                    result = self.report(data)
                    self.assertEqual(result['counts'], {'descarte_explicito': 0, 'con_cita_directa_visible': 1,
                                                       'sin_cita_directa_visible': 1})
                    self.assertNotIn('I9083', [r['child'] for r in result['rows']])

    def test_indeterminate_privacy_and_nested_note_text(self):
        for key, i in (('people', 2), ('families', 0), ('notes', 0), ('citations', 0)):
            with self.subTest(key=key):
                data = specimen()
                data[key][i]['private'] = None
                result = self.report(data)
                if key == 'citations':
                    self.assertEqual(result['counts']['con_cita_directa_visible'], 0)
                else:
                    self.assertEqual(result['counts']['descarte_explicito'], 0)
        data = specimen()
        data['notes'][0]['text']['private'] = None
        self.assertEqual(self.report(data)['counts']['descarte_explicito'], 0)
        data = specimen()
        data['families'][0]['child_ref_list'][0]['private'] = None
        self.assertNotIn('I9083', [r['child'] for r in self.report(data)['rows']])
        data['families'][0]['child_ref_list'][0]['private'] = False
        data['families'][0]['child_ref_list'][0]['frel']['private'] = False
        self.assertEqual(self.report(data)['counts']['descarte_explicito'], 1)

    def test_only_explicit_birth_counts(self):
        for value in ('Unknown', '', 'Adopted', 3):
            with self.subTest(value=value):
                data = specimen()
                edge = data['families'][0]['child_ref_list'][0]
                edge['frel'] = value
                row = self.report(data)['rows'][0]
                self.assertEqual((row['birth_sides'], row['status']), (['mother'], 'sin_cita_directa_visible'))
                edge['mrel'] = value
                self.assertNotIn('I9083', [r['child'] for r in self.report(data)['rows']])

    def test_link_mark_does_not_guess_a_side_or_overrule_a_confirmation(self):
        data = specimen()
        edge = data['families'][0]['child_ref_list'][1]
        edge['note_list'], edge['citation_list'] = ['edge-confirmed', 'edge-wrong'], ['synthetic-cite']
        r = self.report(data)['rows'][1]
        self.assertEqual((r['status'], r['family_ruling_sides']), ('descarte_explicito', []))
        self.assertIs(r['child_link_wrong_mark'], True)
        self.assertIs(r['child_link_confirmed_mark'], True)
        data['notes'][1]['text'] = 'No usar [wrong link] sin leer.'
        self.assertEqual(self.report(data)['rows'][1]['status'], 'con_cita_directa_visible')

    def test_private_notes_or_citations_never_supply_a_status(self):
        data = specimen()
        data['notes'][0]['private'] = data['notes'][1]['private'] = data['citations'][0]['private'] = True
        data['families'][0]['child_ref_list'][1]['note_list'] = ['edge-wrong', 'missing-note', {}]
        self.assertEqual(self.report(data)['counts'], {'descarte_explicito': 0, 'con_cita_directa_visible': 0,
                                                     'sin_cita_directa_visible': 3})

    def test_private_objects_and_ambiguous_identifiers_are_skipped(self):
        data = specimen()
        family = data['families'][0]
        data['people'][2]['private'] = True
        family['child_ref_list'][1]['private'] = True
        family['child_ref_list'].append(copy.deepcopy(family['child_ref_list'][2]))
        self.assertEqual(self.report(data)['rows'], [])
        for key, value in [('private', True), ('gramps_id', 'Contenido privado'), ('father_handle', 'missing')]:
            data = specimen()
            data['families'][0][key] = value
            self.assertEqual(self.report(data)['rows'], [])
        data = specimen()
        data['people'].append({'handle': 'duplicate', 'gramps_id': 'I9081', 'private': True})
        self.assertEqual(self.report(data)['rows'], [])

    def test_cli_reads_only_local_complete_snapshot_without_mutation(self):
        from gwt_check.cli import main
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / 'synthetic.json'
            source = json.dumps({'objects': specimen()}).encode()
            f.write_bytes(source)
            with patch('gwt_check.cli.live_dump', side_effect=AssertionError('live')), redirect_stdout(StringIO()) as output:
                self.assertEqual(main(['parent-note-conflicts', str(f), '--json']), 0)
            self.assertEqual(json.loads(output.getvalue())['counts']['descarte_explicito'], 1)
            self.assertEqual(f.read_bytes(), source)
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as exc:
            main(['parent-note-conflicts'])
        self.assertEqual(exc.exception.code, 2)
        with patch('gwt_check.cli.load', return_value=Tree(specimen(), partial=True)), redirect_stderr(StringIO()) as err:
            self.assertEqual(main(['parent-note-conflicts', 'synthetic.gramps']), 2)
        self.assertIn('volcado JSON', err.getvalue())
