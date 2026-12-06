import json, os, tempfile, unittest
from gwt_padron import main

PADRON = "hogar\tnombre\trol\tedad\n1\tTibo Arnal\tcabeza\t45\n1\tRosa Miral\tesposa\t40\n1\tPere Arnal\thijo\t12\n1\tMarta Arnal\thija\t8\n2\tGuillem Ferrer\tcabeza\t60\n2\tJoana Ferrer\thija\t\n"

CARDS = "card\ttype\tgiven\tsurname\tdate_iso\tfather\tmother\n7\tbautismo\tPere\tArnal\t1739-03-02\tTibo Arnal\tRosa Miral\n9\tbautismo\tPere\tArnal\t1745-01-01\tOtro Padre\tOtra Madre\n11\tdefuncion\tTibo\tArnal\t1705-02-02\t\t\n13\tbautismo\tTibo\tArnal\t1704-11-20\tGuillem Arnal\tAgnes Vidal\n"

HOJAS = "imagen\tacta\tfecha\tnovio\tpadres_novio\tnovia\tpadres_novia\ndifunto\tdispensa\tnotas\tconfianza\n12\t4\t1733-05-10\tTibo Arnal\tGuillem Arnal y Agnes\tRosa Miral\tPere Miral y Joana\t\t\t\talta\n15\t9\t1741-02-02\tTibo Arnal\tOtro\tSegunda Mujer\t\t\t\t\talta\n"

def run(argv):
    import io
    from contextlib import redirect_stderr, redirect_stdout
    out, err = io.StringIO(), io.StringIO()
    with redirect_stderr(err), redirect_stdout(out):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()

class Padron(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.padron = self._write('padron.tsv', PADRON)
        self.cards = self._write('cards.tsv', CARDS)
        self.hojas = self._write('hojas.tsv', HOJAS)
    def _write(self, name, text):
        path = os.path.join(self.dir, name)
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write(text)
        return path

    def test_birth_windows_from_the_census_year(self):
        code, out, _ = run([self.padron, '--anio', '1750'])
        self.assertEqual(code, 0)
        self.assertIn('Tibo Arnal (cabeza, 45) -> nac. 1704-1706', out)
        self.assertIn('Rosa Miral (esposa, 40) -> nac. 1709-1711', out)

    def test_marriage_window_runs_six_to_one_years_before_the_eldest_child(self):
        code, out, _ = run([self.padron, '--anio', '1750'])
        self.assertIn('matrimonio de Tibo Arnal: ventana 1731-1736', out)

    def test_a_member_without_age_has_no_window(self):
        code, out, _ = run([self.padron, '--anio', '1750'])
        self.assertIn('Joana Ferrer (hijo) -> sin edad, sin ventana', out)

    def test_cards_cross_finds_the_baptism_in_window_only(self):
        code, out, _ = run([self.padron, '--anio', '1750', '--cards', self.cards])
        self.assertIn('candidato: card 7 1739-03-02 padres Tibo Arnal y Rosa Miral', out)
        self.assertNotIn('card 9', out)
        self.assertNotIn('card 11', out)  # defuncion is not a birth
        self.assertIn('Tibo Arnal (cabeza, 45) -> nac. 1704-1706 | candidato: card 13', out)

    def test_missing_cross_marks_buscar(self):
        code, out, _ = run([self.padron, '--anio', '1750', '--cards', self.cards])
        self.assertIn('Rosa Miral (esposa, 40) -> nac. 1709-1711 | buscar', out)

    def test_hojas_cross_finds_the_marriage_in_window_only(self):
        code, out, _ = run([self.padron, '--anio', '1750', '--hojas', self.hojas])
        self.assertIn('candidato: acta 4 1733-05-10 con Rosa Miral', out)
        self.assertNotIn('acta 9', out)  # 1741 is outside 1731-1736

    def test_json_shape(self):
        code, out, _ = run([self.padron, '--anio', '1750', '--cards', self.cards, '--json'])
        data = json.loads(out)
        self.assertEqual(data['anio'], 1750)
        self.assertEqual(data['hogares'][0]['miembros'][0]['nacimiento'], [1704, 1706])
        self.assertEqual(data['hogares'][0]['matrimonio']['ventana'], [1731, 1736])

    def test_names_match_without_case_or_accents(self):
        path = self._write('p2.tsv', "hogar\tnombre\trol\tedad\n1\ttibo arnal\tcabeza\t45\n")
        code, out, _ = run([path, '--anio', '1750', '--cards', self.cards])
        self.assertIn('candidato: card 13', out)

    def test_missing_file_is_bad_input(self):
        code, _, err = run(['/no/such.tsv', '--anio', '1750'])
        self.assertEqual(code, 2)
        self.assertIn('no such file', err)

    def test_missing_column_is_bad_input(self):
        path = self._write('bad.tsv', "hogar\tnombre\n1\tTibo Arnal\n")
        code, _, err = run([path, '--anio', '1750'])
        self.assertEqual(code, 2)
        self.assertIn('missing column', err)

    def test_header_without_rows_is_bad_input(self):
        path = self._write('empty.tsv', "hogar\tnombre\trol\tedad\n")
        code, _, err = run([path, '--anio', '1750'])
        self.assertEqual(code, 2)
        self.assertIn('header without rows', err)

if __name__ == '__main__':
    unittest.main()
