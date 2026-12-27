"""gwt-catalogue: the drafts it writes from the toolkit's own catalogue notes. Every book is invented."""
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO

import gwt_catalogue as C

TODAY = '2026-12-27'


def note(kind, book, declared, seen, images='', url='', ts='2026-12-20T10:00:00+00:00'):
    return '\t'.join([ts, kind, book, declared, seen, images, url])


class CatalogueTest(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.state = os.path.join(self._dir.name, 'state')
        self.out = os.path.join(self._dir.name, 'out')
        os.makedirs(self.state)

    def tearDown(self):
        self._dir.cleanup()

    def write(self, *lines):
        with open(os.path.join(self.state, 'catalogue.tsv'), 'w', encoding='utf-8') as fh:
            for line in lines:
                fh.write(line + '\n')

    def run_drafts(self, *argv):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = C.main(['drafts', '--state-dir', self.state, '--out', self.out, '--today', TODAY, *argv])
        return code, out.getvalue(), err.getvalue()

    def proposals(self):
        with open(os.path.join(self.out, 'atlas-fuentes-propuesta.json'), encoding='utf-8') as fh:
            return json.load(fh)

    def test_a_span_the_readings_contradict_gets_a_correction_and_a_notice(self):
        self.write(note('span', 'demo-greffe-120/1', '1743-1746', '1743-1750', '44,52',
                        'https://example.invalid/ficha/120-1'))
        code, out, err = self.run_drafts()
        self.assertEqual(code, 0)
        prop = self.proposals()[0]
        self.assertEqual((prop['signatura'], prop['desde'], prop['hasta']), ('demo-greffe-120/1', '1743', '1750'))
        self.assertEqual(prop['antes'], {'desde': '1743', 'hasta': '1746'})
        self.assertEqual(prop['fecha_cotejo'], TODAY)
        self.assertEqual(prop['imagenes'], ['44', '52'])
        text = open(os.path.join(self.out, 'aviso-demo-greffe-120-1.md'), encoding='utf-8').read()
        self.assertIn('La ficha declara: 1743-1746', text)
        self.assertIn('Las imágenes leídas muestran: 1743-1750 (vistas 44, 52)', text)
        self.assertIn('https://example.invalid/ficha/120-1', text)
        self.assertIn('BORRADOR', text)  # nothing goes out without a person reading it

    def test_a_lacuna_another_copy_covers_is_not_a_correction(self):
        self.write(note('lacuna', 'demo-comunal-3/6', '1709-1736', '1709-1729', '', 'https://example.invalid/f/3'))
        code, out, err = self.run_drafts()
        self.assertEqual(code, 0)
        self.assertFalse(os.path.exists(os.path.join(self.out, 'atlas-fuentes-propuesta.json')))
        self.assertFalse([f for f in os.listdir(self.out) if f.startswith('aviso-')])
        text = open(os.path.join(self.out, 'lacunas.md'), encoding='utf-8').read()
        self.assertIn('no son correcciones', text)
        self.assertIn('Lo cubre otra copia', text)

    def test_years_that_do_not_read_as_years_are_refused_never_defaulted(self):
        self.write(note('span', 'demo-greffe-9', 's. XVIII', 'sin datos', '1', 'https://example.invalid/f/9'),
                   note('span', 'demo-greffe-8', '1750-1740', '1750-1740', '1', 'https://example.invalid/f/8'))
        code, out, err = self.run_drafts()
        self.assertEqual(code, 0)
        self.assertFalse(os.path.exists(os.path.join(self.out, 'atlas-fuentes-propuesta.json')))
        self.assertIn('no se leen como años', err)
        self.assertIn('demo-greffe-8', err)  # a span that ends before it starts is not a span either

    def test_the_last_note_for_a_book_wins(self):
        self.write(note('span', 'demo-greffe-1', '1743-1746', '1743-1750', '44', 'https://example.invalid/f/1'),
                   note('span', 'demo-greffe-1', '1743-1746', '1743-1751', '44,60', 'https://example.invalid/f/1'))
        self.run_drafts()
        proposals = self.proposals()
        self.assertEqual(len(proposals), 1)
        self.assertEqual(proposals[0]['hasta'], '1751')

    def test_a_span_the_readings_agree_with_is_no_correction(self):
        self.write(note('span', 'demo-greffe-2', '1743-1750', '1743-1750', '44', 'https://example.invalid/f/2'))
        code, out, err = self.run_drafts()
        self.assertEqual(code, 0)
        self.assertFalse(os.path.exists(os.path.join(self.out, 'atlas-fuentes-propuesta.json')))
        self.assertIn('no hay nada que corregir', out)

    def test_the_proposal_names_what_the_notes_do_not_prove(self):
        self.write(note('span', 'demo-greffe-120/1', '1743-1746', '1743-1750', '44', 'https://example.invalid/f/1'))
        self.run_drafts()
        prop = self.proposals()[0]
        self.assertEqual(prop['archivo'], '')                    # empty, never invented and never null
        self.assertIn('archivo', prop['faltan'])
        for field in ('codigo_territorio', 'relacion_territorial', 'siguiente_paso', 'acceso', 'nivel', 'ine'):
            self.assertIn(field, prop['faltan'])
        self.assertFalse(prop['fecha_apta_para_filtro'])         # a span read from images is not continuous coverage

    def test_the_json_shape_and_a_bad_today(self):
        self.write(note('span', 'demo-greffe-120/1', '1743-1746', '1743-1750', '44', 'https://example.invalid/f/1'))
        code, out, err = self.run_drafts('--json')
        data = json.loads(out)
        self.assertEqual(len(data['proposals']), 1)
        self.assertEqual(data['refusals'], [])
        self.assertEqual(len(data['written']), 2)
        self.assertEqual(C.main(['drafts', '--state-dir', self.state, '--out', self.out, '--today', '27/12/2026']), 2)

    def test_a_row_filled_from_faltan_loads_as_a_fuentes_entry(self):
        # the shape has to be the one gwt_fetch reads: every text field present, nothing null, and `faltan`
        # naming exactly what a person still has to fill from the archive's own ficha
        self.write(note('span', 'demo-greffe-120/1', '1743-1746', '1743-1750', '44', 'https://example.invalid/f/1'))
        self.run_drafts()
        prop = self.proposals()[0]
        filled = dict(prop, codigo_territorio='30', ine='30030', archivo='Archivo de prueba', nivel='Libro',
                      acceso='Sólo ficha', relacion_territorial='municipio de la ficha',
                      siguiente_paso='Abrir el acceso que indica la ficha.', municipio='Murcia', punto='Lugar')
        self.assertEqual([k for k in filled['faltan'] if not filled[k]], [])  # every named field was filled
        path = os.path.join(self.out, 'fila.json')
        with open(path, 'w', encoding='utf-8') as fh:
            json.dump([filled], fh)
        import hashlib
        sha = hashlib.sha256(open(path, 'rb').read()).hexdigest()
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'fetch'))
        from gwt_fetch.catalogo_fuentes import load_snapshot
        rows = load_snapshot(path, sha)
        self.assertEqual(rows[0]['signatura'], 'demo-greffe-120/1')
        self.assertFalse(rows[0]['fecha_apta_para_filtro'])

    def test_two_labels_that_fold_to_one_slug_never_overwrite_a_notice(self):
        self.write(note('span', 'MS/12', '1743-1746', '1743-1750', '44', 'https://example.invalid/a'),
                   note('span', 'MS 12', '1751-1753', '1751-1756', '9', 'https://example.invalid/b'))
        self.run_drafts()
        notices = sorted(f for f in os.listdir(self.out) if f.startswith('aviso-'))
        self.assertEqual(len(notices), 2)

    def test_one_book_with_two_fichas_gets_one_notice_each(self):
        self.write(note('span', 'demo-greffe-120/1', '1743-1746', '1743-1750', '44', 'https://example.invalid/a'),
                   note('span', 'demo-greffe-120/1', '1743-1746', '1743-1751', '44,60', 'https://example.invalid/b'))
        self.run_drafts()
        self.assertEqual(len(self.proposals()), 2)               # two fichas, two corrections
        notices = sorted(f for f in os.listdir(self.out) if f.startswith('aviso-'))
        self.assertEqual(len(notices), 2)                        # and two notices, never one overwriting the other
        written = json.loads(self.run_drafts('--json')[1])['written']
        self.assertEqual(len(written), len(set(written)))        # the list never repeats a path

    def test_a_book_with_one_bad_row_still_gets_its_good_correction(self):
        self.write(note('span', 'demo-greffe-7', 's. XVIII', 'sin datos', '1', 'https://example.invalid/7'),
                   note('span', 'demo-greffe-7', '1743-1746', '1743-1750', '44', 'https://example.invalid/7'))
        code, out, err = self.run_drafts('--json')
        data = json.loads(out)
        self.assertEqual(len(data['proposals']), 1)
        self.assertEqual(len(data['refusals']), 1)
        self.assertIn('sin datos', data['refusals'][0]['seen'])   # the refused row says which row it was

    def test_unreadable_lines_are_counted_never_guessed(self):
        self.write(note('span', 'demo-greffe-120/1', '1743-1746', '1743-1750', '44', 'https://example.invalid/f/1'),
                   'solo\tdos')
        code, out, err = self.run_drafts()
        self.assertEqual(code, 0)
        self.assertIn('1 líneas de catalogue.tsv', err)


if __name__ == '__main__':
    unittest.main()
