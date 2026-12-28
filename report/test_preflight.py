import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from test_estimated_years import Tree
import gwt_report as R
import gwt_preflight as F


def named(t, key, first, surname):
    t.T['people'][key]['primary_name'] = {'first_name': first, 'surname_list': [{'surname': surname}]}
    return t


def tree():
    """Invented: root r, child of f and m; f is the child of g and h. Nothing is cited yet."""
    t = Tree()
    t.ev('rb', 'Birth', 1900)
    t.ev('fb', 'Birth', 1870)
    t.ev('mk', 'Marriage', 1895)
    t.ev('gb', 'Birth', 1840)
    t.person('r', ['rb'], parents=['fr'])
    t.person('f', ['fb'], families=['fr'], parents=['fg'])
    t.ev('mb', 'Birth', 1875)
    t.person('m', ['mb'], families=['fr'], parents=['fm'])
    t.person('g', ['gb'], families=['fg'])
    t.person('h', [], families=['fg'])
    t.family('fr', 'f', 'm', ['r'], ['mk'])
    t.family('fg', 'g', 'h', ['f'])
    t.person('n', [], families=['fm'])
    t.person('o', [], families=['fm'])
    t.family('fm', 'n', 'o', ['m'])
    t.cite()
    named(t, 'g', 'Gadro', 'Kalvo')
    named(t, 'h', 'Marvera', 'Beltro')
    return t


def audit(t, lines, root='r'):
    """Run the report over a TSV written from these lines."""
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder, 'filas.tsv')
        path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
        return F.report(t.T, root, str(path))


HEADER = 'nombre\tid_gramps\tsosa\tacta\tanios\tparroquia\tnombrados\tvia_gratuita'


def one(t, *cells, root='r'):
    return audit(t, [HEADER, '\t'.join(cells)], root)['acts'][0]


class Verdicts(unittest.TestCase):
    def test_a_person_who_is_not_in_the_tree_is_no_pagar(self):
        row = one(tree(), 'Manuel Pardo', '', '', 'bautismo', '1725', 'San Pedro')
        self.assertEqual(row['veredicto'], F.NO)
        self.assertIn('Manuel Pardo', row['motivos'][0])

    def test_an_id_that_is_not_in_the_tree_is_no_pagar(self):
        row = one(tree(), '', 'I9999', '', 'bautismo', '1725', 'San Pedro')
        self.assertEqual((row['veredicto'], row['motivos']), (F.NO, ['el id I9999 no está en el árbol']))

    def test_a_collateral_person_is_no_pagar(self):
        t = tree()
        t.person('x', [], families=['fx'], parents=['fg'])
        row = one(t, '', 'X', '', 'bautismo', '1840', 'San Pedro')
        self.assertEqual(row['veredicto'], F.NO)
        self.assertIn('ascendente directo', row['motivos'][0])

    def test_an_act_already_cited_in_the_tree_is_no_pagar(self):
        t = tree()
        t.T['events']['fb']['citation_list'] = ['c']
        row = one(t, '', 'F', '', 'bautismo', '1870', 'San Pedro')
        self.assertEqual(row['veredicto'], F.NO)
        self.assertIn('ya está en el árbol', row['motivos'][0])

    def test_a_birth_act_that_opens_both_parents_is_pagar(self):
        t = tree()
        t.T['people']['g']['parent_family_list'] = []
        row = one(t, '', 'G', '', 'bautismo', '1840', 'San Pedro')
        self.assertEqual((row['veredicto'], row['directos_nuevos'], row['motivos']), (F.PAY, 2, []))

    def test_an_act_that_only_confirms_is_still_pagar_and_says_so(self):
        row = one(tree(), '', 'F', '', 'matrimonio', '1895', 'San Pedro')
        self.assertEqual((row['veredicto'], row['directos_nuevos']), (F.PAY, 0))
        self.assertIn('confirma', row['notas'][0])

    def test_a_marriage_already_cited_on_the_family_is_no_pagar(self):
        t = tree()
        t.T['events']['mk']['citation_list'] = ['c']
        row = one(t, '', 'F', '', 'matrimonio', '1895', 'San Pedro')
        self.assertEqual(row['veredicto'], F.NO)
        self.assertIn('ya está en el árbol', row['motivos'][0])

    def test_a_marriage_that_names_a_wife_the_tree_does_not_have_is_not_pagar(self):
        t = tree()
        t.T['people']['g']['family_list'] = []
        row = one(t, '', 'G', '', 'matrimonio', '1865', 'San Pedro', 'conyuge:Lumbre Villazul')
        self.assertEqual(row['veredicto'], F.DOUBT)
        self.assertIn('cónyuge', row['motivos'][0])

    def test_a_wife_the_act_names_that_is_not_the_one_in_the_tree_is_duda(self):
        row = one(tree(), '', 'G', '', 'matrimonio', '1865', 'San Pedro', 'conyuge:Lumbre Villazul')
        self.assertEqual(row['veredicto'], F.DOUBT)
        self.assertIn('Marvera Beltro', row['motivos'][0])

    def test_a_birth_act_that_opens_only_the_missing_parent_counts_one(self):
        t = tree()
        t.T['families']['fg']['father_handle'] = None
        row = one(t, '', 'F', '', 'bautismo', '1870', 'San Pedro')
        self.assertEqual((row['veredicto'], row['directos_nuevos']), (F.PAY, 1))

    def test_a_marriage_that_names_the_wife_the_tree_has_is_pagar(self):
        row = one(tree(), '', 'G', '', 'matrimonio', '1865', 'San Pedro', 'conyuge:Marvera Beltro')
        self.assertEqual(row['veredicto'], F.PAY)

    def test_a_parent_the_act_names_and_the_tree_does_not_have_is_duda(self):
        t = tree()
        t.T['families']['fg']['father_handle'] = None
        row = one(t, '', 'F', '', 'bautismo', '1870', 'San Pedro', 'padre:Kalvo')
        self.assertEqual(row['veredicto'], F.DOUBT)
        self.assertIn('padre', row['motivos'][0])

    def test_a_birth_year_that_does_not_fit_the_tree_is_duda(self):
        row = one(tree(), '', 'G', '', 'bautismo', '1800', 'San Pedro')
        self.assertEqual(row['veredicto'], F.DOUBT)
        self.assertIn('1840', row['motivos'][0])

    def test_a_marriage_before_the_person_could_marry_is_duda(self):
        row = one(tree(), '', 'F', '', 'matrimonio', '1875', 'San Pedro')
        self.assertEqual(row['veredicto'], F.DOUBT)
        self.assertIn('1870', row['motivos'][0])

    def test_a_birth_year_range_that_contains_the_tree_year_is_pagar(self):
        row = one(tree(), '', 'G', '', 'bautismo', '1838-1842', 'San Pedro')
        self.assertEqual(row['veredicto'], F.PAY)

    def test_a_birth_year_range_that_leaves_the_tree_year_out_is_duda(self):
        row = one(tree(), '', 'G', '', 'bautismo', '1850-1856', 'San Pedro')
        self.assertEqual(row['veredicto'], F.DOUBT)
        self.assertIn('1850-1856', row['motivos'][0])

    def test_a_bound_before_is_not_read_as_exactly_that_year(self):
        t = tree()
        t.T['events']['gb']['date']['dateval'][2] = 1760
        row = one(t, '', 'G', '', 'matrimonio', 'antes de 1796', 'San Pedro')
        self.assertEqual(row['veredicto'], F.PAY)

    def test_a_bound_after_that_starts_inside_the_marriage_window_is_pagar(self):
        row = one(tree(), '', 'F', '', 'matrimonio', 'después de 1880', 'San Pedro')
        self.assertEqual(row['veredicto'], F.PAY)

    def test_a_bound_that_cannot_reach_the_marriage_window_is_duda(self):
        row = one(tree(), '', 'F', '', 'matrimonio', 'antes de 1880', 'San Pedro')
        self.assertEqual(row['veredicto'], F.DOUBT)

    def test_a_bound_is_open_on_the_side_the_word_says(self):
        # «antes de» deja el año como tope superior y «después de» como suelo: sin esto, el año se lee exacto
        self.assertEqual(F.act_span('antes de 1796'), (None, 1796))
        self.assertEqual(F.act_span('después de 1880'), (1880, None))
        self.assertEqual(F.act_span('1778-1780'), (1778, 1780))

    def test_an_approximate_year_widens_by_one(self):
        self.assertEqual((F.act_span('c. 1796'), F.act_span('hacia 1778-1780')), ((1795, 1797), (1777, 1781)))

    def test_a_birth_parish_that_does_not_match_the_tree_is_duda(self):
        t = tree()
        t.T['places']['p1'] = {'handle': 'p1', 'name': 'San Pedro'}
        t.T['events']['gb']['place'] = 'p1'
        row = one(t, '', 'G', '', 'bautismo', '1840', 'Villazul')
        self.assertEqual(row['veredicto'], F.DOUBT)
        self.assertIn('Villazul', row['motivos'][0])

    def test_a_free_route_makes_it_duda(self):
        row = one(tree(), '', 'G', '', 'bautismo', '1840', 'San Pedro', '', 'índice abierto')
        self.assertEqual(row['veredicto'], F.DOUBT)
        self.assertIn('índice abierto', row['motivos'][0])

    def test_a_row_without_a_year_or_a_parish_is_duda(self):
        row = one(tree(), '', 'G', '', 'bautismo', '', '')
        self.assertEqual(row['veredicto'], F.DOUBT)
        self.assertEqual(len(row['motivos']), 2)

    def test_an_unknown_act_type_is_duda(self):
        row = one(tree(), '', 'G', '', 'padrón', '1840', 'San Pedro')
        self.assertEqual(row['veredicto'], F.DOUBT)
        self.assertIn('padrón', row['motivos'][0])

    def test_a_name_that_matches_two_people_is_duda(self):
        t = tree()
        named(t, 'g', 'Gadro', 'Kalvo')
        named(t, 'h', 'Gadro', 'Kalvo')
        row = one(t, 'Gadro Kalvo', '', '', 'bautismo', '1840', 'San Pedro')
        self.assertEqual(row['veredicto'], F.DOUBT)
        self.assertIn('falta el id', row['motivos'][0])


class Line(unittest.TestCase):
    def test_without_a_root_the_sosa_column_still_makes_a_row_direct(self):
        t = tree()
        t.person('x', [], families=['fx'], parents=['fg'])
        result = audit(t, [HEADER, '\t'.join(['', 'X', '7', 'bautismo', '1840', 'San Pedro'])], root=None)
        self.assertEqual(result['acts'][0]['veredicto'], F.PAY)
        self.assertIn('sin --root', result['note'])

    def test_without_a_root_and_without_sosa_a_row_is_no_pagar(self):
        t = tree()
        t.person('x', [], families=['fx'], parents=['fg'])
        result = audit(t, [HEADER, '\t'.join(['', 'X', '', 'bautismo', '1840', 'San Pedro'])], root=None)
        self.assertEqual(result['acts'][0]['veredicto'], F.NO)

    def test_the_report_counts_one_verdict_per_row(self):
        t = tree()
        result = audit(t, [HEADER, '\t'.join(['', 'G', '', 'bautismo', '1840', 'San Pedro']),
                           '\t'.join(['Manuel Pardo', '', '', 'bautismo', '1725', 'San Pedro'])])
        self.assertEqual((result['rows'], result['by_verdict']), (2, {F.PAY: 1, F.DOUBT: 0, F.NO: 1}))


class Sheet(unittest.TestCase):
    def test_columns_are_read_in_spanish_and_in_english(self):
        self.assertEqual(F.columns(['nombre', 'acta', 'año', 'parroquia']),
                         {'nombre': 0, 'acta': 1, 'anios': 2, 'parroquia': 3})
        self.assertEqual(F.columns(['name', 'type', 'year', 'parish']),
                         {'nombre': 0, 'acta': 1, 'anios': 2, 'parroquia': 3})

    def test_a_sheet_without_a_name_or_an_id_column_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, 'filas.tsv')
            path.write_text('acta\tanios\nbautismo\t1840\n', encoding='utf-8')
            with self.assertRaises(ValueError):
                F.rows(str(path))

    def test_blank_lines_are_skipped(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, 'filas.tsv')
            path.write_text('nombre\tacta\n\t\nGadro Kalvo\tbautismo\n', encoding='utf-8')
            self.assertEqual(len(F.rows(str(path))), 1)


class Output(unittest.TestCase):
    def test_the_text_shows_one_line_per_row_with_its_motives_and_a_summary(self):
        t = tree()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, 'filas.tsv')
            path.write_text('\n'.join([HEADER, '\t'.join(['Manuel Pardo', '', '', 'bautismo', '1725', 'San Pedro'])])
                            + '\n', encoding='utf-8')
            result = F.report(t.T, 'r', str(path))
            out = io.StringIO()
            with redirect_stdout(out):
                F.show(result)
        text = out.getvalue()
        self.assertIn('→ no pagar', text)
        self.assertIn('   - ', text)
        self.assertIn('resumen: 0 pagar, 0 duda, 1 no pagar', text)

    def test_json_keeps_every_field_of_a_row(self):
        row = one(tree(), '', 'G', '', 'bautismo', '1840', 'San Pedro')
        self.assertEqual(sorted(row), sorted(['nombre', 'acta', 'anios', 'parroquia', 'motivos', 'notas',
                                              'veredicto', 'id_gramps', 'directos_nuevos']))
        json.dumps(row)


if __name__ == '__main__':
    unittest.main()
