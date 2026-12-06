import io, json, os, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
from gwt_fsindex import main

INDEX = """given\tsurname\tfather\tmother\tdate_iso\ttype\tplace\tref
Pere\tArnal Miral\tTibo Arnal\tRosa Miral\t1730-03-02\tbautismo\tVillarreal Inventada\tr1
Marta\tArnal Miral\tTibo Arnal\tRosa Miral\t1732-01-15\tbautismo\tVillarreal Inventada\tr2
Joana\tArnal Miral\tTibo Arnal\tRosa Miral\t1732-06-20\tbautismo\tVillarreal Inventada\tr3
Tibo\tArnal Miral\tTibo Arnal Vidal\tRosa Miral Saorin\t1737-11-05\tbautismo\tVillarreal Inventada\tr4
Ana\tFerrer Vidal\tGuillem Ferrer\tJoana Vidal\t1731-05-10\tbautismo\tVillarreal Inventada\tr5
Sin Fecha\tArnal Miral\tTibo Arnal\tRosa Miral\t\tbautismo\tVillarreal Inventada\tr6
"""

def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()

class Fsindex(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, 'index.tsv')
        with open(self.path, 'w', encoding='utf-8') as fh:
            fh.write(INDEX)

    def test_children_of_the_couple_in_date_order(self):
        code, out, _ = run([self.path, '--padre', 'Tibo Arnal', '--madre', 'Rosa Miral'])
        self.assertEqual(code, 0)
        self.assertLess(out.index('Pere Arnal Miral'), out.index('Marta Arnal Miral'))
        self.assertIn('1737-11-05\tTibo Arnal Miral', out)
        self.assertNotIn('Ferrer', out)

    def test_names_match_without_accents_and_extra_surnames(self):
        code, out, _ = run([self.path, '--padre', 'tibo arnal', '--madre', 'ROSA miral'])
        self.assertEqual(code, 0)
        self.assertIn('Tibo Arnal Miral', out)  # father recorded with a second surname still matches

    def test_a_wide_gap_between_siblings_is_a_lead(self):
        code, out, _ = run([self.path, '--padre', 'Tibo Arnal', '--madre', 'Rosa Miral'])
        self.assertIn('hueco 1732-06-20..1737-11-05 (65 meses): posible hijo no indexado', out)

    def test_under_nine_months_flags_the_dates(self):
        code, out, _ = run([self.path, '--padre', 'Tibo Arnal', '--madre', 'Rosa Miral'])
        self.assertIn('revisar fechas: 5 meses entre 1732-01-15 y 1732-06-20', out)

    def test_a_year_only_date_sorts_mid_year(self):
        code, out, _ = run([self.path, '--padre', 'Tibo Arnal', '--madre', 'Rosa Miral'])
        self.assertIn('Sin Fecha Arnal Miral', out)

    def test_a_gap_of_exactly_the_limit_is_no_lead(self):
        with open(self.path, 'w', encoding='utf-8') as fh:
            fh.write(INDEX + 'Borras\tArnal Miral\tTibo Arnal\tRosa Miral\t1735-06-20\tbautismo\tVillarreal Inventada\tr7\n')
        code, out, _ = run([self.path, '--padre', 'Tibo Arnal', '--madre', 'Rosa Miral'])
        self.assertNotIn('hueco 1732-06-20..1735-06-20', out)  # exactly 36 months: not wider than the limit

    def test_exactly_nine_months_apart_is_fine(self):
        with open(self.path, 'w', encoding='utf-8') as fh:
            fh.write('given\tsurname\tfather\tmother\tdate_iso\ttype\tplace\tref\n'
                     'Un\tArnal Miral\tTibo Arnal\tRosa Miral\t1732-01-15\tbautismo\tVillarreal Inventada\tr8\n'
                     'Dous\tArnal Miral\tTibo Arnal\tRosa Miral\t1732-10-15\tbautismo\tVillarreal Inventada\tr9\n')
        code, out, _ = run([self.path, '--padre', 'Tibo Arnal', '--madre', 'Rosa Miral'])
        self.assertNotIn('revisar', out)

    def test_exit_1_when_the_couple_has_no_children(self):
        code, out, _ = run([self.path, '--padre', 'Nadie Perez', '--madre', 'Rosa Miral'])
        self.assertEqual((code, out), (1, ''))

    def test_json(self):
        code, out, _ = run([self.path, '--padre', 'Tibo Arnal', '--madre', 'Rosa Miral', '--json'])
        data = json.loads(out)
        self.assertEqual(len(data['hijos']), 5)
        self.assertEqual([a['tipo'] for a in data['avisos']], ['revisar', 'hueco'])

    def test_gap_limit_is_configurable_but_never_under_nine_months(self):
        code, _, err = run([self.path, '--padre', 'Tibo Arnal', '--madre', 'Rosa Miral', '--hueco-meses', '5'])
        self.assertEqual(code, 2)
        self.assertIn('hueco-meses', err)

    def test_missing_file_and_missing_column(self):
        code, _, err = run([os.path.join(self.dir, 'no.tsv'), '--padre', 'a b', '--madre', 'c d'])
        self.assertEqual((code, 'no such file' in err), (2, True))
        bad = os.path.join(self.dir, 'bad.tsv')
        with open(bad, 'w', encoding='utf-8') as fh:
            fh.write('given\tfather\tdate_iso\na\tb\t1730\n')
        code, _, err = run([bad, '--padre', 'a b', '--madre', 'c d'])
        self.assertEqual(code, 2)
        self.assertIn('mother', err)

if __name__ == '__main__':
    unittest.main()
