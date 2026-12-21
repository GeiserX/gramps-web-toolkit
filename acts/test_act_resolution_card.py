import io
import json
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import gwt_transcription_review as review


def card():
    return {
        'schema_version': 1,
        'acta': {'cita': 'Libro sintético de Villazul, vista 3', 'tipo_fuente': 'cuerpo-acta',
                 'texto_literal': 'Comparecen Inés Quirell y Leo Zorvalo.\n'
                                  'Asiste Hugo Zorvalo, padre del novio.\n'
                                  'Firma Hugo Zorvalo, testigo.'},
        'roles': [
            {'mencion': 'padre', 'cita_literal': 'Hugo Zorvalo, padre del novio',
             'rol_anotado': 'padre del novio'},
            {'mencion': 'testigo', 'cita_literal': 'Hugo Zorvalo, testigo',
             'rol_anotado': 'testigo'},
        ],
        'inferencias': [
            {'propuesta': 'El testigo es hermano del novio.', 'estado': 'no-resuelto',
             'menciones': ['testigo'], 'motivo': 'El asiento no declara ese parentesco.'},
            {'propuesta': 'El padre es el de otra acta.', 'estado': 'hipotesis',
             'menciones': ['padre'], 'motivo': 'Coincide el nombre, falta contrastar el otro documento.'},
        ],
    }


class ResolutionCardTest(unittest.TestCase):
    def test_keeps_identical_names_separate_and_an_unresolved_claim_open(self):
        doc = card()
        out = review.resolution_card(doc)
        self.assertEqual(out['acta'], doc['acta'])
        self.assertEqual(out['roles_anotados_por_lector'], doc['roles'])
        self.assertEqual(out['inferencias_del_lector'], doc['inferencias'])
        self.assertEqual(out['estado'], 'revision-humana')
        self.assertIs(out['identidades_verificadas'], False)

    def test_reader_supported_is_not_tool_verified(self):
        doc = card()
        doc['inferencias'][1]['estado'] = 'respaldada-por-lector'
        out = review.resolution_card(doc)
        self.assertEqual(out['inferencias_del_lector'][1]['estado'], 'respaldada-por-lector')
        self.assertIs(out['identidades_verificadas'], False)

    def test_hypothesis_needs_real_references_but_open_can_have_none(self):
        for refs in ([], ['otro'], ['padre', 'padre'], [{}]):
            doc = card()
            doc['inferencias'][1]['menciones'] = refs
            with self.subTest(refs=refs), self.assertRaises(review.ReviewError):
                review.resolution_card(doc)
        doc = card()
        doc['inferencias'][0]['menciones'] = []
        self.assertEqual(review.resolution_card(doc)['inferencias_del_lector'][0]['menciones'], [])

    def test_literal_passage_must_be_distinct_exact_and_unambiguous(self):
        for quote in ('Hugo Zorvalo', 'HUGO ZORVALO, TESTIGO', 'Hugo Zorvalo, padre del novio', 'Asiste Hugo Zorvalo, padre del novio'):
            doc = card()
            doc['roles'][1]['cita_literal'] = quote
            with self.subTest(quote=quote), self.assertRaises(review.ReviewError):
                review.resolution_card(doc)
        doc = card()
        doc['roles'][1]['mencion'] = 'padre'
        with self.assertRaises(review.ReviewError):
            review.resolution_card(doc)

    def test_single_mention_still_cannot_use_a_repeated_phrase(self):
        doc = card()
        doc['roles'] = [{'mencion': 'testigo', 'cita_literal': 'Hugo Zorvalo', 'rol_anotado': 'testigo'}]
        doc['inferencias'] = []
        with self.assertRaises(review.ReviewError):
            review.resolution_card(doc)

    def test_rejects_false_provenance_and_bad_shape(self):
        for section, field, value in ((None, 'schema_version', True), ('acta', 'tipo_fuente', 'indice'),
                                       ('acta', 'cita', 'A\u202eB'), (None, 'roles', [{}] * 65),
                                       ('acta', 'gramp_id', 'I0001'), ('acta', 'texto_literal', ' '),
                                       ('inferencias', 'estado', 'verificado')):
            doc = card()
            target = doc if section is None else (doc[section][0] if isinstance(doc[section], list) else doc[section])
            target[field] = value
            with self.subTest(field=field, value=value), self.assertRaises(review.ReviewError):
                review.resolution_card(doc)

    def test_cli_is_offline_and_invalid_input_does_not_leak(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / 'sintetico.json'
            path.write_text(json.dumps(card()), encoding='utf-8')
            with patch('socket.socket', side_effect=AssertionError('no network')), redirect_stdout(io.StringIO()) as out:
                self.assertEqual(review.main(['resolution', str(path)]), 0)
            self.assertEqual(json.loads(out.getvalue())['acta']['texto_literal'], card()['acta']['texto_literal'])
            path.write_text('{"schema_version":1,"schema_version":2,"secret":"not emitted"}', encoding='utf-8')
            with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()) as err:
                self.assertEqual(review.main(['resolution', str(path)]), 2)
            self.assertEqual(out.getvalue(), '')
            self.assertNotIn('not emitted', err.getvalue())
            self.assertEqual(list(Path(td).iterdir()), [path])
