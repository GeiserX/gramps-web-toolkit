"""gwt-fan --states, --no-ids and --private on an invented tree. Every name, id and reason is invented."""
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwt_fan as F
from test_gwt_fan import build
import gwt_siblings as sib

STATES = ('sosa\tgen\tpersona\testado\tmotivo\n'
          '4\t3\tabuelo paterno\tGUARDADA\tbautismo 1780, libro de Zorvalo\n'
          '6-7\t3\tabuelos maternos\tHIPOTESIS\tindicio sin acta propia\n'
          '5\t3\tabuela paterna\tLIMITE DE ARCHIVO\tserie conservada empieza despues\n')


class StatesTest(unittest.TestCase):
    def setUp(self):
        self.tree = sib.Tree(build()['objects'])
        self.sosa = F.ancestors(self.tree, 'I1', 4)
        F.LOOK['no_ids'] = False
        F.LOOK['private'] = False
        F.LOOK['title'] = None

    def _write(self, text):
        d = tempfile.mkdtemp()
        path = os.path.join(d, 'estados.tsv')
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write(text)
        return path

    def test_a_range_paints_every_sosa_number_in_it(self):
        states, unplaced = F.load_states(self._write(STATES))
        self.assertEqual(unplaced, [])
        self.assertEqual(states[4], 'guardada')
        self.assertEqual(states[6], 'hipotesis')
        self.assertEqual(states[7], 'hipotesis')
        self.assertEqual(states[5], 'limite')

    def test_the_states_of_the_coordinator_table_map_to_a_colour(self):
        path = self._write('sosa\testado\n4\tFALTA SU PROPIA ACTA\n5\tACTA PROPIA LEIDA\n6\tSOLO INDICIO\n')
        states, _ = F.load_states(path)
        self.assertEqual(states[4], 'sinacta')
        self.assertEqual(states[5], 'leida')       # su propio color, no el de «vinculo probado»
        self.assertEqual(states[6], 'hipotesis')
        self.assertIn('leida', F.STATE_FILL)
        self.assertEqual(F.STATE_LABEL['leida'], 'Acta propia leída')

    def test_a_digit_that_is_not_ascii_is_reported_not_crashed(self):
        states, unplaced = F.load_states(self._write('sosa\testado\n\u0664\tHIPOTESIS\n\u0664-\u0666\tHIPOTESIS\n'))
        self.assertEqual(states, {})
        self.assertEqual(unplaced, ['\u0664', '\u0664-\u0666'])

    def test_an_unknown_state_stops_the_run(self):
        path = self._write('sosa\testado\n4\tINVENTADO\n')
        with self.assertRaises(SystemExit):
            F.load_states(path)

    def test_a_cell_without_a_number_is_reported_not_painted(self):
        states, unplaced = F.load_states(self._write('sosa\testado\n\tHIPOTESIS\n'))
        self.assertEqual(states, {})
        self.assertEqual(unplaced, [''])

    def test_the_tip_carries_the_state_colour_and_the_legend_counts_it(self):
        states, _ = F.load_states(self._write(STATES))
        svg = F.render(self.tree, self.sosa, set(), 'I1', 4, 'dark', '2026-12-27', False, None, None,
                       F.NAMES_FROM, states=states)
        self.assertIn('fill="' + F.STATE_FILL['guardada'] + '" stroke="#14171f" stroke-width="1.5"><title>Sosa 4</title>', svg)
        self.assertGreaterEqual(svg.count('fill="url(#hyp-dots)" stroke="none"'), 2)   # la casilla y el anillo de la punta
        self.assertGreaterEqual(svg.count('fill="url(#file-stripe)" stroke="none"'), 2)
        self.assertIn('url(#file-stripe)', svg)
        self.assertIn('Vínculo probado con acta (1)', svg)
        self.assertIn('Hipótesis (1)', svg)
        self.assertIn('Límite de archivo (1)', svg)
        self.assertIn('Colores de estado solo en las puntas', svg)

    def test_without_states_nothing_of_the_state_view_appears(self):
        svg = F.render(self.tree, self.sosa, set(), 'I1', 4, 'dark', '2026-12-27')
        self.assertNotIn('url(#hyp-dots)', svg)
        self.assertNotIn('Vínculo probado con acta', svg)
        self.assertNotIn('Colores de estado solo en las puntas', svg)

    def test_no_ids_keeps_every_tree_id_out_of_the_cells(self):
        svg = F.render(self.tree, self.sosa, set(), 'I1', 4, 'dark', '2026-12-27')
        self.assertIn('>I3<', svg)
        F.LOOK['no_ids'] = True
        svg = F.render(self.tree, self.sosa, set(), 'I1', 4, 'dark', '2026-12-27')
        self.assertNotIn('>I3<', svg)
        self.assertIn('Ninguna casilla lleva el id del árbol', svg)

    def test_private_names_a_living_person_and_the_default_does_not(self):
        plain = F.render(self.tree, self.sosa, set(), 'I1', 4, 'dark', '2026-12-27')
        self.assertIn('>I5<', plain)
        self.assertNotIn('Mara Vinol</tspan>', plain)
        F.LOOK['private'] = True
        named = F.render(self.tree, self.sosa, set(), 'I1', 4, 'dark', '2026-12-27')
        self.assertIn('Mara Vinol</tspan>', named)

    def test_the_root_label_is_the_legend_title_without_compact(self):
        F.LOOK['title'] = 'Demo Zorvalo'
        svg = F.render(self.tree, self.sosa, set(), 'I1', 4, 'dark', '2026-12-27',
                       center_label='Demo Zorvalo')
        self.assertIn('Abanico de ascendientes: Demo Zorvalo', svg)

    def test_the_command_works_as_documented(self):
        dump = os.path.join(tempfile.mkdtemp(), 'dump.json')
        with open(dump, 'w', encoding='utf-8') as fh:
            json.dump(build(), fh)
        out = os.path.join(tempfile.mkdtemp(), 'fan.svg')
        err = io.StringIO()
        with redirect_stdout(io.StringIO()), redirect_stderr(err):
            code = F.main(['--dump', dump, '--root', 'I1', '--out', out, '--generations', '4',
                           '--states', self._write(STATES), '--no-ids', '--private',
                           '--root-label', 'Demo Zorvalo'])
        self.assertEqual(code, 0)
        with open(out, encoding='utf-8') as fh:
            svg = fh.read()
        self.assertIn('Hipótesis (1)', svg)
        self.assertIn('Demo Zorvalo', svg)
        self.assertNotIn('>I2<', svg)      # --no-ids llega hasta la casilla

    def test_a_position_with_parents_is_not_a_tip_and_is_left_unpainted(self):
        # Sosa 4 has a father in this invented tree (I8), so a state there would colour the middle of a branch.
        dump = os.path.join(tempfile.mkdtemp(), 'dump.json')
        with open(dump, 'w', encoding='utf-8') as fh:
            json.dump(build(), fh)
        out = os.path.join(tempfile.mkdtemp(), 'fan.svg')
        err = io.StringIO()
        path = self._write('sosa\testado\n4\tHIPOTESIS\n8\tGUARDADA\n')
        with redirect_stdout(io.StringIO()), redirect_stderr(err):
            code = F.main(['--dump', dump, '--root', 'I1', '--out', out, '--generations', '4', '--states', path])
        self.assertEqual(code, 0)
        self.assertIn('Sosa 4: has parents', err.getvalue())
        with open(out, encoding='utf-8') as fh:
            svg = fh.read()
        self.assertNotIn('Sosa 4: Hipótesis', svg)
        self.assertIn('Sosa 8: Vínculo probado con acta', svg)

    def test_a_new_file_that_is_a_table_reads_its_id_column_only(self):
        # a coordinator's table has a sosa column too: counting it as tree ids turned 74 new into 80
        path = os.path.join(tempfile.mkdtemp(), 'nuevos.tsv')
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write('# sosa\tgeneracion\tgramps_id\tnombre\n2\t1\tI2\tDemo Uno\n8\t3\tI8\tDemo Dos\n')
        tree = sib.Tree(build()['objects'])
        sosa = F.ancestors(tree, 'I1', 4)
        got = F.read_new(path, tree, sosa)
        self.assertEqual(got, {n for n in sosa if sosa[n] in ('I2', 'I8')})

    def test_a_new_file_with_columns_and_no_header_is_refused(self):
        path = os.path.join(tempfile.mkdtemp(), 'raro.tsv')
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write('I2\tuno\nI3\tdos\n')
        tree = sib.Tree(build()['objects'])
        with self.assertRaises(SystemExit) as caught:
            F.read_new(path, tree, F.ancestors(tree, 'I1', 4))
        self.assertIn('no gramps_id column', str(caught.exception))

    def test_a_new_table_without_a_header_exits_2(self):
        dump = os.path.join(tempfile.mkdtemp(), 'dump.json')
        with open(dump, 'w', encoding='utf-8') as fh:
            json.dump(build(), fh)
        bad = os.path.join(tempfile.mkdtemp(), 'raro.tsv')
        with open(bad, 'w', encoding='utf-8') as fh:
            fh.write('I2\tuno\nI3\tdos\n')
        out = os.path.join(tempfile.mkdtemp(), 'fan.svg')
        err = io.StringIO()
        with redirect_stdout(io.StringIO()), redirect_stderr(err):
            code = F.main(['--dump', dump, '--root', 'I1', '--out', out, '--new', bad])
        self.assertEqual(code, 2)
        self.assertIn('no gramps_id column', err.getvalue())

    def test_an_unreadable_states_table_exits_2(self):
        dump = os.path.join(tempfile.mkdtemp(), 'dump.json')
        with open(dump, 'w', encoding='utf-8') as fh:
            json.dump(build(), fh)
        out = os.path.join(tempfile.mkdtemp(), 'fan.svg')
        err = io.StringIO()
        with redirect_stdout(io.StringIO()), redirect_stderr(err):
            code = F.main(['--dump', dump, '--root', 'I1', '--out', out,
                           '--states', os.path.join(tempfile.mkdtemp(), 'no-existe.tsv')])
        self.assertEqual(code, 2)
        self.assertIn('cannot read --states', err.getvalue())


if __name__ == '__main__':
    unittest.main()


class OwnActStateTest(unittest.TestCase):
    """El estado de una punta sin nota privada sale de su propia acta, y la fuente se busca en la Citation.

    El volcado guarda citation_list como handles: si la fuente se busca en la referencia del evento, ninguna punta
    puede salir nunca como «tiene acta; padres sin enlazar» y todo lo citado cae en «sin revisar».
    """

    def _case(self, with_source=True, cited=True):
        person = {'handle': 'h1', 'gramps_id': 'I1',
                  'primary_name': {'first_name': 'Hugo', 'surname_list': [{'surname': 'Fota'}]},
                  'event_ref_list': [{'ref': 'e1'}], 'family_list': [], 'parent_family_list': []}
        event = {'handle': 'e1', 'gramps_id': 'E1', 'type': 'Baptism',
                 'citation_list': ['c1'] if cited else []}
        citation = {'handle': 'c1', 'gramps_id': 'C1'}
        if with_source:
            citation['source_handle'] = 's1'
        objs = {'people': [person], 'events': [event], 'families': [], 'citations': [citation]}
        return sib.Tree(objs), person, objs

    def test_a_cited_act_with_a_source_reads_tiene_acta(self):
        tree, person, objs = self._case()
        self.assertEqual(F.own_act_state(tree, person, F.citations_with_source(objs)), 'conacta')

    def test_a_citation_without_a_source_reads_sin_revisar(self):
        tree, person, objs = self._case(with_source=False)
        self.assertEqual(F.own_act_state(tree, person, F.citations_with_source(objs)), 'sinrevisar')

    def test_an_act_with_no_citation_reads_falta_su_propia_acta(self):
        tree, person, objs = self._case(cited=False)
        self.assertEqual(F.own_act_state(tree, person, F.citations_with_source(objs)), 'sinacta')

    def test_without_the_index_the_reference_alone_cannot_carry_the_source(self):
        tree, person, _ = self._case()
        self.assertEqual(F.own_act_state(tree, person), 'sinrevisar')

    def test_the_index_reads_the_citation_whatever_the_key_case_of_the_dump(self):
        _, _, objs = self._case()
        upper = {'Citation': objs['citations']}
        self.assertEqual(F.citations_with_source(upper), {'c1'})
        self.assertEqual(F.citations_with_source(objs), {'c1'})
