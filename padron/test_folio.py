import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from contextlib import redirect_stdout, redirect_stderr

from gwt_padron import main


class Folio(unittest.TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.index = Path(root.name, 'indice.tsv')
        self.queries = Path(root.name, 'consultas.tsv')
        self.rows = [
            ('u1', 's1', 'vista', 'nombre', 'A', '4', '6'),
            ('u1', 's1', 'vista', 'nombre', 'B', '7', '9'),
            ('u1', 's2', 'vista', 'apellido', 'B', '5', '8'),
            ('u1', 's3', 'vista', 'cabeza_nombre', 'C', '7', '9'),
            ('u1', 's4', 'vista', '', 'A', '1', '4'),
            ('u2', 's1', 'vista', 'nombre', 'A', '4', '6'),
            ('u1', 's5', 'folio', 'nombre', 'A', '4', '6'),
        ]

    def run_case(self, queries):
        for path, header, rows in (
            (self.index, 'unidad\tseccion\tsistema\tmapa\tcriterio\tinicial\tdesde\thasta',
             [row[:3] + ((row[7] if len(row) > 7 else 'mapa-local'),) + row[3:7] for row in self.rows]),
            (self.queries, 'unidad\tseccion\tnombre\tapellido\tnombre_cabeza', queries),
        ):
            path.write_text(header + '\n' + ''.join('\t'.join(row) + '\n' for row in rows), encoding='utf-8')
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(['localizar', str(self.index), str(self.queries)])
        return code, out.getvalue(), err.getvalue()

    def test_criterios_distintos_sin_reusar_nombre_del_buscado(self):
        q = [('u1', sec, 'Álmorel', 'Brineda', head) for sec, head in
             [('s1', 'Cézoral'), ('s2', 'Cézoral'), ('s3', 'Cézoral'), ('s3', ''), ('s4', ''), ('s8', '')]]
        code, out, _ = self.run_case(q)
        self.assertEqual(code, 0)
        rows = json.loads(out)['consultas']
        self.assertEqual([r['criterio'] for r in rows],
                         ['nombre', 'apellido', 'cabeza_nombre', 'cabeza_nombre', 'desconocido', 'desconocido'])
        self.assertEqual([r['estado'] for r in rows], ['tramo', 'tramo', 'tramo', 'falta_dato', 'sin_criterio', 'sin_seccion'])
        self.assertEqual([r.get('tramo') for r in rows], [[4, 6], [5, 8], [7, 9], None, None, None])
        self.assertNotIn('Álmorel', out)
        self.assertNotIn('Brineda', out)
        self.assertNotIn('Cézoral', out)

    def test_solapamientos_solo_misma_unidad_y_sistema_incluye_extremos(self):
        self.rows[2] = ('u1', 's2', 'vista', 'apellido', 'B', '6', '8')
        q = [(unit, sec, given, 'Brineda', '') for unit, sec, given in
             [('u1', 's1', 'Almorel'), ('u1', 's1', 'Almarzo'), ('u1', 's2', 'Almorel'),
              ('u2', 's1', 'Almorel'), ('u1', 's5', 'Almorel'), ('u1', 's1', 'Zorvalo')]]
        code, out, _ = self.run_case(q)
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data['consultas'][-1]['estado'], 'sin_tramo')
        self.assertEqual(data['coincidencias'], [
            {'consultas': [1, 2], 'tramo': [4, 6], 'tipo': 'mismo_tramo'},
            {'consultas': [1, 3], 'tramo': [6, 6], 'tipo': 'solapamiento'},
            {'consultas': [2, 3], 'tramo': [6, 6], 'tipo': 'solapamiento'},
        ])

    def test_rechaza_evidencia_conflictiva_o_mal_formada(self):
        for row in [('u1', 's1', 'vista', 'apellido', 'D', '11', '12'),
                    ('u1', 's1', 'vista', 'nombre', 'A', '11', '12'),
                    ('u3', 's1', 'vista', 'apellido', 'A', '12', '11'),
                    ('u3', 's1', 'vista', 'apellido', 'AA', '11', '12'),
                    ('u3', 's1', 'vista', 'sin_verificar', 'A', '11', '12'),
                    ('u3', 's1', 'vista', 'apellido', 'A', '0', '4'),
                    ('u3', 's1', 'pagina', 'apellido', 'A', '1', '4')]:
            with self.subTest(row=row):
                self.rows.append(row)
                code, out, err = self.run_case([('u1', 's1', 'Almorel', '', '')])
                self.assertEqual((code, out), (2, ''))
                self.assertTrue(err)
                self.rows.pop()

    def test_misma_unidad_no_implica_misma_numeracion_entre_portales(self):
        self.rows.append(('u1', 's6', 'vista', 'nombre', 'A', '4', '6', 'otro-mapa'))
        code, out, _ = self.run_case([('u1', sec, 'Almarzo', '', '') for sec in ['s1', 's6']])
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual([row['tramo'] for row in data['consultas']], [[4, 6], [4, 6]])
        self.assertEqual(data['coincidencias'], [])
        self.assertNotIn('otro-mapa', out)

    def test_distingue_separacion_real_y_recorta_a_la_interseccion(self):
        self.rows[2] = ('u1', 's2', 'vista', 'apellido', 'B', '7', '10')
        code, out, _ = self.run_case([('u1', 's1', 'Almarzo', '', ''), ('u1', 's2', '', 'Brineda', '')])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)['coincidencias'], [])

    def test_no_publica_id_de_unidad_ni_inicial(self):
        code, out, _ = self.run_case([('u1', 's1', 'Almarzo', '', '')])
        self.assertEqual(code, 0)
        self.assertEqual(set(json.loads(out)['consultas'][0]), {'consulta', 'criterio', 'estado', 'sistema', 'tramo'})

    def test_rechaza_mapa_vacio(self):
        self.rows.append(('u1', 's6', 'vista', 'nombre', 'A', '4', '6', ''))
        code, out, _ = self.run_case([('u1', 's1', 'Almarzo', '', '')])
        self.assertEqual((code, out), (2, ''))

    def test_indice_no_presume_agrupacion_de_enie_en_ene(self):
        self.rows = [('u1', 's1', 'vista', 'apellido', 'N', '2', '3')]
        code, out, _ = self.run_case([('u1', 's1', '', 'Noralvo', ''), ('u1', 's1', '', 'N\u0303oralvo', '')])
        self.assertEqual(code, 0)
        rows = json.loads(out)['consultas']
        self.assertEqual(rows[0]['tramo'], [2, 3])
        self.assertEqual(rows[1]['estado'], 'sin_tramo')

    def test_enie_descompuesta_en_indice_y_consulta(self):
        self.rows = [('u1', 's1', 'vista', 'apellido', 'N', '2', '3'),
                     ('u1', 's1', 'vista', 'apellido', 'N\u0303', '4', '5'),
                     ('u1', 's1', 'vista', 'apellido', 'A', '6', '7')]
        queries = [('u1', 's1', '', surname, '') for surname in ('Noralvo', 'Ñoralvo', 'n\u0303oralvo', 'A\u0301lmorel')]
        code, out, _ = self.run_case(queries)
        self.assertEqual(code, 0)
        self.assertEqual([row['tramo'] for row in json.loads(out)['consultas']], [[2, 3], [4, 5], [4, 5], [6, 7]])

    def test_editorial_markers_do_not_turn_into_initials(self):
        for section, criterion, column in [('p1', 'nombre', 2), ('p2', 'apellido', 3),
                                           ('p3', 'cabeza_nombre', 4)]:
            with self.subTest(criterion=criterion):
                self.rows = [('u1', section, 'vista', criterion, 'N', '20', '21'),
                             ('u1', section, 'vista', criterion, 'S', '29', '30')]
                queries = []
                for value in ('no consta', 's/d', '[ilegible]', '', 'Noralvo', 'Sinforiano'):
                    q = ['u1', section, 'Nerio', 'Sabelo', 'Sabelo']
                    q[column] = value
                    queries.append(q)
                code, out, _ = self.run_case(queries)
                self.assertEqual(code, 0)
                data = json.loads(out)
                self.assertEqual([row['estado'] for row in data['consultas']], ['falta_dato']*4 + ['tramo']*2)
                self.assertEqual(data['coincidencias'], [])
                self.assertEqual([row['tramo'] for row in data['consultas'][-2:]], [[20, 21], [29, 30]])

    def test_surname_markers_use_no_initial_without_removing_valid_ranges(self):
        for marker, marker_initial in (('sin apellido', 'S'), ('lo mismo', 'L')):
            with self.subTest(marker=marker):
                self.rows = [('u1', 's2', 'vista', 'apellido', marker_initial, '1', '2'),
                             ('u1', 's2', 'vista', 'apellido', 'D', '10', '12'),
                             ('u1', 's2', 'vista', 'apellido', 'Ñ', '20', '22')]
                code, out, err = self.run_case([('u1', 's2', '', value, '') for value in
                                                (marker, 'D.', 'de', 'De Almarzo', 'Ñ.', 'Ñoralvo')])
                self.assertEqual((code, err), (0, ''))
                got = json.loads(out)
                self.assertEqual([row['estado'] for row in got['consultas']], ['falta_dato'] + ['tramo'] * 5)
                self.assertNotIn('tramo', got['consultas'][0])
                self.assertEqual([row['tramo'] for row in got['consultas'][1:]],
                                 [[10, 12]] * 3 + [[20, 22]] * 2)
                self.assertEqual([row['consultas'] for row in got['coincidencias']],
                                 [[2, 3], [2, 4], [3, 4], [5, 6]])

    def test_surname_specific_markers_do_not_change_other_folio_criteria(self):
        self.rows = [('u1', 's1', 'vista', 'nombre', 'S', '1', '2'),
                     ('u1', 's3', 'vista', 'cabeza_nombre', 'L', '10', '12')]
        code, out, err = self.run_case([('u1', 's1', 'sin apellido', '', ''),
                                        ('u1', 's3', '', '', 'lo mismo')])
        self.assertEqual((code, err), (0, ''))
        got = json.loads(out)
        self.assertEqual([row['tramo'] for row in got['consultas']], [[1, 2], [10, 12]])
