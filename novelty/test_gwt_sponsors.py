import io, os, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
import gwt_sponsors as s

HEADER = 'child\tfather\tmother\tgodfather\tgodmother\tdate\tbook\timage\n'
ROWS = [
    ('Ana', 'Jos\u00e9 del Tolle', 'Mar\u00eda de la Fuente', 'Pedro Rold\u00e1n', 'Luc\u00eda Sandoval', '1790-03-04', 'Bautismos 1788-1799', '12'),
    ('Luis', 'Jos\u00e9 del Tolle', 'Mar\u00eda de la Fuente', 'Pedro Rold\u00e1n', 'Luc\u00eda Sandoval', '1792-07-11', 'Bautismos 1788-1799', '30'),
    ('Jos\u00e9', 'Jos\u00e9 del Tolle', 'Mar\u00eda de la Fuente', 'Pedro Roldan', 'lucia  Sandoval', '1795-01-20', 'Bautismos 1788-1799', '51'),
    ('Mart\u00edn', 'Andr\u00e9s Gadro', 'Elena Ormes', 'Pedro Rold\u00e1n', '', '1791-05-02', 'Bautismos 1788-1799', '22'),
    ('Juana', 'Andr\u00e9s GADRO', ' elena Ormes', 'pedro rold\u00e1n', 'Luc\u00eda Sandoval', '1794-09-09', 'Bautismos 1788-1799', '48'),
    ('Tom\u00e1s', 'Andr\u00e9s Gadro', 'Elena Ormes', '', '', 'folio 1234, 1798', 'Bautismos 1788-1799', '70'),
    ('Marta', 'Felipe Cudo', 'Rosa Gero', '', 'Ana Beltr\u00e1n', '1793', 'Bautismos 1788-1799', '40'),
]


def write(tmp, lines, header=HEADER):
    p = os.path.join(tmp, 'rows.tsv')
    with open(p, 'w', encoding='utf-8') as f:
        f.write(header)
        for r in lines:
            f.write('\t'.join(r) + '\n')
    return p


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = s.main(argv)
    return code, out.getvalue(), err.getvalue()


class Sponsors(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.rows = write(self.d, ROWS)

    def test_a_pair_is_counted_across_acts_and_spellings(self):
        got = s.sponsors(s.read_rows(self.rows))
        pair = got[('pedro roldan', 'lucia sandoval')]
        self.assertEqual(len(pair['acts']), 4)
        self.assertEqual(pair['godfather'], 'Pedro Roldán')
        self.assertEqual(pair['doubt'], [])

    def test_a_sponsor_alone_is_a_pair_with_an_empty_half(self):
        got = s.sponsors(s.read_rows(self.rows))
        self.assertEqual(len(got[('pedro roldan', '')]['acts']), 1)

    def test_a_row_with_no_godparents_is_skipped(self):
        got = s.sponsors(s.read_rows(self.rows))
        self.assertNotIn(('', ''), got)
        self.assertEqual(sum(len(g['acts']) for g in got.values()), 6)

    def test_an_act_with_only_a_godmother_still_counts_her(self):
        got = s.sponsors(s.read_rows(self.rows))
        self.assertEqual(len(got[('', 'ana beltran')]['acts']), 1)

    def test_godfather_and_godmother_are_never_swapped(self):
        lines = [('A', 'f', 'm', 'Pedro Roldán', 'Lucía Sandoval', '1790', 'b', '1'),
                 ('B', 'f', 'm', 'Lucía Sandoval', 'Pedro Roldán', '1791', 'b', '2')]
        got = s.sponsors(s.read_rows(write(self.d, lines)))
        self.assertEqual(len(got), 2)

    def test_min_count_is_inclusive(self):
        code, out, _ = run(['sponsors', '--rows', self.rows, '--min', '4'])
        self.assertEqual(code, 1)
        self.assertIn('Pedro Roldán x Lucía Sandoval', out)
        code, out, _ = run(['sponsors', '--rows', self.rows, '--min', '5'])
        self.assertEqual(code, 0)
        self.assertNotIn('Roldán', out)

    def test_header_columns_match_folded(self):
        p = write(self.d, ROWS, header='NOMBRE\tPadre\tMádre\tPADRINO\tMadrina\tFECHA\tLibro\tVue\n')
        got = s.sponsors(s.read_rows(p))
        self.assertIn(('pedro roldan', 'lucia sandoval'), got)


class Siblings(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.rows = write(self.d, ROWS)

    def test_children_of_one_couple_group_folded_and_sorted(self):
        got = s.siblings(s.read_rows(self.rows))
        tolle = got[('jose del tolle', 'maria de la fuente')]
        self.assertEqual([c['child'] for c in tolle['children']], ['Ana', 'Luis', 'Jos\u00e9'])
        gadro = got[('andres gadro', 'elena ormes')]
        self.assertEqual([c['child'] for c in gadro['children']], ['Mart\u00edn', 'Juana', 'Tom\u00e1s'])

    def test_a_row_with_no_child_is_not_a_sibling(self):
        lines = [('', 'Andr\u00e9s Gadro', 'Elena Ormes', '', '', '1790', 'b', '1')] + ROWS
        got = s.siblings(s.read_rows(write(self.d, lines)))
        self.assertEqual(len(got[('andres gadro', 'elena ormes')]['children']), 3)

    def test_a_gap_of_exactly_gap_years_is_flagged(self):
        got = s.siblings(s.read_rows(self.rows))
        gaps = s.year_gaps(got[('jose del tolle', 'maria de la fuente')]['children'], 3)
        self.assertEqual([(x['child'], y['child'], n) for x, y, n in gaps], [('Luis', 'José', 3)])
        self.assertEqual(s.year_gaps(got[('jose del tolle', 'maria de la fuente')]['children'], 4), [])
        gadro = got[('andres gadro', 'elena ormes')]['children']
        self.assertEqual([n for _, _, n in s.year_gaps(gadro, 3)], [3, 4])

    def test_a_year_is_plausible_not_any_four_digits(self):
        got = s.siblings(s.read_rows(self.rows))
        tomas = got[('andres gadro', 'elena ormes')]['children'][-1]
        self.assertEqual(tomas['year'], 1798)

    def test_a_child_without_a_date_sorts_last(self):
        lines = ROWS + [('Zoe', 'Andr\u00e9s Gadro', 'Elena Ormes', '', '', 'sin fecha', 'b', '99')]
        got = s.siblings(s.read_rows(write(self.d, lines)))
        children = got[('andres gadro', 'elena ormes')]['children']
        self.assertEqual(children[-1]['child'], 'Zoe')
        self.assertEqual([c['child'] for c in children[:3]], ['Martín', 'Juana', 'Tomás'])

    def test_cli_reports_gap_lines_and_exit_codes(self):
        code, out, _ = run(['siblings', '--rows', self.rows, '--gap', '3'])
        self.assertEqual(code, 1)
        self.assertIn('GAP 3 years between Luis (1792) and José (1795)', out)
        code, out, _ = run(['siblings', '--rows', self.rows, '--min', '4'])
        self.assertEqual(code, 0)

    def test_json_output(self):
        code, out, _ = run(['siblings', '--rows', self.rows, '--json'])
        self.assertEqual(code, 1)
        import json as j
        data = j.loads(out)
        self.assertEqual(data[0]['gaps'][0]['years'], 3)


class Doubt(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()

    def test_a_doubtful_reading_groups_with_the_clean_name_and_is_listed(self):
        lines = [('A', 'f', 'María Navarro (lectura dudosa)', 'g', 'h', '1873', 'b', '1'),
                 ('B', 'f', 'María Navarro', 'g', 'h', '1877', 'b', '2')]
        got = s.siblings(s.read_rows(write(self.d, lines)))
        grp = got[('f', 'maria navarro')]
        self.assertEqual(len(grp['children']), 2)
        self.assertEqual(grp['mother'], 'María Navarro')
        self.assertEqual(grp['doubt'], ['María Navarro (lectura dudosa)'])

    def test_the_same_marked_name_in_two_acts_is_listed_once(self):
        lines = [('A', 'f', 'María Navarro (lectura dudosa)', 'g', 'h', '1873', 'b', '1'),
                 ('B', 'f', 'María Navarro (lectura dudosa)', 'g', 'h', '1877', 'b', '2')]
        got = s.siblings(s.read_rows(write(self.d, lines)))
        self.assertEqual(got[('f', 'maria navarro')]['doubt'], ['María Navarro (lectura dudosa)'])

    def test_a_trailing_question_mark_groups_and_flags(self):
        lines = [('A', 'f', 'm', 'Pedro Roldán?', 'g', '1873', 'b', '1'),
                 ('B', 'f', 'm', 'Pedro Roldán', 'g', '1877', 'b', '2')]
        got = s.sponsors(s.read_rows(write(self.d, lines)))
        grp = got[('pedro roldan', 'g')]
        self.assertEqual(len(grp['acts']), 2)
        self.assertEqual(grp['doubt'], ['Pedro Roldán?'])

    def test_an_unreadable_letter_flags_but_does_not_merge(self):
        lines = [('A', 'f', 'm', 'T_var', 'g', '1873', 'b', '1'),
                 ('B', 'f', 'm', 'Zorvalo', 'g', '1877', 'b', '2')]
        got = s.sponsors(s.read_rows(write(self.d, lines)))
        self.assertIn(('t_var', 'g'), got)
        self.assertIn(('zorvalo', 'g'), got)
        self.assertEqual(got[('t_var', 'g')]['doubt'], ['T_var'])

    def test_the_cli_prints_the_doubt_field(self):
        lines = [('A', 'f', 'María Navarro (lectura dudosa)', 'g', 'h', '1873', 'b', '1'),
                 ('B', 'f', 'María Navarro', 'g', 'h', '1877', 'b', '2')]
        code, out, _ = run(['siblings', '--rows', write(self.d, lines)])
        self.assertEqual(code, 1)
        self.assertIn('María Navarro (lectura dudosa)', out)


class Input(unittest.TestCase):
    def test_a_header_with_no_known_column_is_refused(self):
        d = tempfile.mkdtemp()
        p = write(d, [('1', '2')], header='foo\tbar\n')
        code, _, err = run(['sponsors', '--rows', p])
        self.assertEqual(code, 2)
        self.assertIn('no known column', err)

    def test_an_empty_file_is_refused(self):
        d = tempfile.mkdtemp()
        p = os.path.join(d, 'e.tsv')
        open(p, 'w').close()
        code, _, _ = run(['siblings', '--rows', p])
        self.assertEqual(code, 2)


if __name__ == '__main__':
    unittest.main()
