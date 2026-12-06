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

VARIANT_INDEX = """given\tsurname\tfather\tmother\tdate_iso\ttype\tplace\tref
Ana\tTebar Miral\tTibo Tebar\tRosa Miral\t1730-03-02\tbautismo\tVillarreal Inventada\tv1
Luis\tTovar Miral\tTibo Tovar\tRosa Miral\t1733-05-02\tbautismo\tVillarreal Inventada\tv2
Eva\tTevar Miral\tTibo Tevar\tRosa Miral\t1736-05-02\tbautismo\tVillarreal Inventada\tv3
Ines\tTebar Miral\tPedro Tebar\tRosa Miral\t1731-05-02\tbautismo\tVillarreal Inventada\tv4
Rut\tOtro Miral\tTibo Otro\tRosa Miral\t1732-05-02\tbautismo\tVillarreal Inventada\tv5
Noa\tTebar Sola\tTibo Tebar\tRosa Sola\t1734-05-02\tbautismo\tVillarreal Inventada\tv6
"""
TABLE = '{"Tevar": ["Tevar", "Tebar", "Tobar", "Tovar"], "Otro": ["Otra"]}'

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

class Variantes(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, 'index.tsv')
        with open(self.path, 'w', encoding='utf-8') as fh:
            fh.write(VARIANT_INDEX)
        self.table = os.path.join(self.dir, 'v.json')
        with open(self.table, 'w', encoding='utf-8') as fh:
            fh.write(TABLE)

    def refs(self, *extra):
        code, out, _ = run([self.path, '--padre', 'Tibo Tevar', '--madre', 'Rosa Miral', *extra])
        return code, [w for w in out.split() if w.startswith('v') and w[1:].isdigit()]

    def test_without_a_table_only_the_exact_surname_matches(self):
        self.assertEqual(self.refs(), (0, ['v3']))

    def test_with_a_table_the_variants_match(self):
        code, refs = self.refs('--variantes', self.table)
        self.assertEqual(code, 0)
        self.assertEqual(sorted(refs), ['v1', 'v2', 'v3'])

    def test_the_given_name_must_still_match(self):
        _, refs = self.refs('--variantes', self.table)
        self.assertNotIn('v4', refs)

    def test_the_other_parent_must_still_match(self):
        _, refs = self.refs('--variantes', self.table)
        self.assertNotIn('v6', refs)

    def test_a_surname_not_in_the_table_is_not_widened(self):
        code, out, _ = run([self.path, '--padre', 'Tibo Otro', '--madre', 'Rosa Miral', '--variantes', self.table])
        self.assertEqual(out.count('v5'), 1)
        self.assertNotIn('v1', out)

    def test_table_key_ignores_case_and_accents(self):
        with open(self.table, 'w', encoding='utf-8') as fh:
            fh.write('{"TEVÁR": ["Tebar"]}')
        _, refs = self.refs('--variantes', self.table)
        self.assertIn('v1', refs)

    def test_bad_table_exits_2(self):
        for text in ('[1]', '{"Tevar": "Tebar"}', '{"Tevar": [1]}', 'no json'):
            with open(self.table, 'w', encoding='utf-8') as fh:
                fh.write(text)
            code, out, err = run([self.path, '--padre', 'Tibo Tevar', '--madre', 'Rosa Miral', '--variantes', self.table])
            self.assertEqual((code, out), (2, ''), text)
            self.assertIn('gwt-fsindex', err)

    def test_missing_table_exits_2(self):
        code, _, _ = run([self.path, '--padre', 'Tibo Tevar', '--madre', 'Rosa Miral', '--variantes', '/nonexistent/v.json'])
        self.assertEqual(code, 2)

    def test_json_output_uses_the_table(self):
        _, out, _ = run([self.path, '--padre', 'Tibo Tevar', '--madre', 'Rosa Miral', '--variantes', self.table, '--json'])
        self.assertEqual(len(json.loads(out)['hijos']), 3)


if __name__ == '__main__':
    unittest.main()
