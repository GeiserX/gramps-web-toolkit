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
        queries = [('u1', 's1', 'Almarzo', '', ''), ('u1', 's2', '', 'Brineda', '')]
        self.rows[2] = ('u1', 's2', 'vista', 'apellido', 'B', '7', '10')
        code, out, _ = self.run_case(queries)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)['coincidencias'], [])
        self.rows[2] = ('u1', 's2', 'vista', 'apellido', 'B', '5', '10')
        code, out, _ = self.run_case(queries)
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual([row['tramo'] for row in data['consultas']], [[4, 6], [5, 10]])
        self.assertEqual(data['coincidencias'], [{'consultas': [1, 2], 'tramo': [5, 6], 'tipo': 'solapamiento'}])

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

    def test_an_editorial_placeholder_gives_no_initial(self):
        for section, criterion, column in (('p1', 'nombre', 2), ('p2', 'apellido', 3), ('p3', 'cabeza_nombre', 4)):
            self.rows = [('u1', section, 'vista', criterion, initial, str(n), str(n + 1))
                         for n, initial in enumerate('ISNLUD', 10)]
            for value in ('ídem', 'Ídem fila anterior', 'i\u0301dem', 'id.', 'igual que arriba', 'lo mismo', 'sin nombre', 'Sin  nombre',
                          'sin apellido', 'N. N.', 'NN', 'no consta', 's/d', 'desconocida', 'sense nom', 'unknown', '[ilegible]', ''):
                with self.subTest(criterion=criterion, value=value):
                    # the other two columns hold a name, and neither one may stand in for the missing one
                    queries = [['u1', section, 'Isauro', 'Isauro', 'Isauro'] for _ in range(2)]
                    for query in queries:
                        query[column] = value
                    code, out, _ = self.run_case(queries)
                    self.assertEqual(code, 0)
                    self.assertEqual(json.loads(out), {'coincidencias': [], 'consultas': [
                        {'consulta': n, 'criterio': criterion, 'estado': 'falta_dato'} for n in (1, 2)]})

    def test_a_name_that_resembles_a_placeholder_keeps_its_initial(self):
        self.rows = [('u1', 's1', 'vista', 'nombre', initial, str(n), str(n)) for n, initial in enumerate('ISNLUDM', 10)]
        names = {'Idoya': 10, 'Igual': 10, 'Ignacia': 10, 'Sinforiano': 11, 'Noralvo': 12, 'N. Zorvalo': 12, 'Lope': 13, 'Unax': 14,
                 'Desiderio': 15, 'María?': 16}
        code, out, _ = self.run_case([('u1', 's1', name, '', '') for name in names])
        self.assertEqual(code, 0)
        self.assertEqual([row.get('tramo') for row in json.loads(out)['consultas']], [[n, n] for n in names.values()])
