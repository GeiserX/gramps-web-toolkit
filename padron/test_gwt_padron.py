import json, os, tempfile, unittest
from gwt_padron import main

PADRON = "hogar\tnombre\trol\tedad\n1\tTibo Arnal\tcabeza\t45\n1\tRosa Miral\tesposa\t40\n1\tPere Arnal\thijo\t12\n1\tMarta Arnal\thija\t8\n2\tGuillem Ferrer\tcabeza\t60\n2\tJoana Ferrer\thija\t\n"

CARDS = "card\ttype\tgiven\tsurname\tdate_iso\tfather\tmother\n7\tbautismo\tPere\tArnal\t1739-03-02\tTibo Arnal\tRosa Miral\n9\tbautismo\tPere\tArnal\t1745-01-01\tOtro Padre\tOtra Madre\n11\tdefuncion\tTibo\tArnal\t1705-02-02\t\t\n13\tbautismo\tTibo\tArnal\t1704-11-20\tGuillem Arnal\tAgnes Vinol\n"

HOJAS = "imagen\tacta\tfecha\tnovio\tpadres_novio\tnovia\tpadres_novia\tdifunto\tdispensa\tnotas\tconfianza\n12\t4\t1733-05-10\tTibo Arnal\tGuillem Arnal y Agnes\tRosa Miral\tPere Miral y Joana\t\t\t\talta\n15\t9\t1741-02-02\tTibo Arnal\tOtro\tSegunda Mujer\t\t\t\t\talta\n"

def run(argv):
    import io
    from contextlib import redirect_stderr, redirect_stdout
    out, err = io.StringIO(), io.StringIO()
    with redirect_stderr(err), redirect_stdout(out):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()

class Padron(unittest.TestCase):
    def setUp(self):
        self.dir = self.enterContext(tempfile.TemporaryDirectory())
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

    def test_no_wedding_is_invented_when_the_head_is_missing(self):
        path = self._write('p.tsv', PADRON.replace('cabeza', 'otro'))
        code, out, _ = run([path, '--anio', '1750', '--json'])
        self.assertEqual(code, 0)
        self.assertNotIn('matrimonio', json.loads(out)['hogares'][0])

    def test_parent_names_ending_in_y_are_preserved(self):
        path = self._write('cards.tsv', CARDS.replace('Rosa Miral', 'Rosy'))
        self.assertIn('padres Tibo Arnal y Rosy', run([self.padron, '--anio', '1750', '--cards', path])[1])

    def test_negative_age_gives_no_birth_window(self):
        path = self._write('p.tsv', PADRON.replace('45', '-1'))
        self.assertIn('Tibo Arnal (cabeza, -1) -> sin ventana | edad fuera de rango\n', run([path, '--anio', '1750'])[1])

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

    def test_sheet_dates_in_day_month_year_cross_the_marriage(self):
        path = self._write('h.tsv', HOJAS.replace('1733-05-10', '10/05/1733'))
        code, out, _ = run([self.padron, '--anio', '1750', '--hojas', path])
        self.assertIn('candidato: acta 4 10/05/1733 con Rosa Miral', out)

    def test_bounded_card_dates_are_not_exact_years(self):
        for qual in ('bef', 'aft', 'abt'):
            path = self._write('c.tsv', CARDS.replace('1739-03-02', qual + ' 1739-03-02'))
            out = run([self.padron, '--anio', '1750', '--cards', path])[1]
            self.assertNotIn('card 7', out, qual)
            self.assertIn('Pere Arnal (hijo, 12) -> nac. 1737-1739 | buscar', out, qual)
        path = self._write('c.tsv', CARDS.replace('1739-03-02', '1739'))
        self.assertIn('candidato: card 7 1739', run([self.padron, '--anio', '1750', '--cards', path])[1])

    def test_seguir_apellido_needs_surname_data_in_the_simple_layout(self):
        path = self._write('p.tsv', "hogar\tnombre\trol\tedad\n1\tJose Luis Arnal\tcabeza\t40\n")
        code, out, err = run(['seguir', path, '--anio', '1750', '--nombre', 'Jose', '--apellido', 'Luis',
                              '--nacido-esperado', '1710'])
        self.assertEqual((code, out), (2, ''))
        self.assertIn('apellidos column', err)
        path = self._write('q.tsv', "hogar\tnombre\trol\tedad\tapellidos\n1\tJose Luis Arnal\tcabeza\t40\tArnal\n")
        for word, want in (('Luis', 1), ('Arnal', 0)):
            code, out, _ = run(['seguir', path, '--anio', '1750', '--nombre', 'Jose', '--apellido', word,
                                '--nacido-esperado', '1710'])
            self.assertEqual(code, want, word)
        self.assertEqual(run(['seguir', path, '--anio', '1750', '--nombre', 'Jose', '--nacido-esperado', '1710'])[0], 0)

    def test_header_without_rows_is_bad_input(self):
        path = self._write('empty.tsv', "hogar\tnombre\trol\tedad\n")
        code, _, err = run([path, '--anio', '1750'])
        self.assertEqual(code, 2)
        self.assertIn('header without rows', err)


MURCIA_TSV = """# fixture sintetica, nombres inventados
distrito\tseccion_pedania\tparaje\tnum_familia\tnum_almas\trol\tnombre\tapellido1\tapellido2\tfecha_dia\tfecha_mes\tfecha_anio\tedad\tpueblo\tprovincia\testado\tprofesion\tobservaciones
D1\tVillarreal Inventada\tCaserio Alto\t1\t3\tcabeza\tTibo\tArnal\tVinol\t12\tmarzo\t1850\t51\tVillarreal Inventada\tMurcia\tcasado\tjornalero\t
D1\tVillarreal Inventada\tCaserio Alto\t1\t3\thijo\tPere\tArnal\tPliego\t\t\t1894\t\tVillarreal Inventada\tMurcia\tsoltero\t\t
D1\tVillarreal Inventada\tCaserio Bajo\t2\t2\tcabeza\tPere\tMiral\tSaorin\t\t\t1895\t\tVillarreal Inventada\tMurcia\tsoltero\t\t
D1\tVillarreal Inventada\tCaserio Alto\t1\t3\thija\tMarta\tArnal\tPliego\t\t\t\t7\tVillarreal Inventada\tMurcia\tsoltera\t\t
"""

class Murcia(unittest.TestCase):
    def setUp(self):
        self.dir = self.enterContext(tempfile.TemporaryDirectory())
        self.path = os.path.join(self.dir, 'p1901.tsv')
        with open(self.path, 'w', encoding='utf-8') as fh:
            fh.write(MURCIA_TSV)

    def test_murcia_layout_reads_households_names_and_ages(self):
        code, out, _ = run([self.path, '--anio', '1901'])
        self.assertEqual(code, 0)
        self.assertIn('Tibo Arnal Vinol (cabeza, 51) -> nac. 1849-1851', out)
        self.assertIn('hogar D1 / Villarreal Inventada / Caserio Alto 1', out)
        self.assertIn('hogar D1 / Villarreal Inventada / Caserio Bajo 2', out)

    def test_birth_year_comes_from_fecha_anio_when_age_is_empty(self):
        code, out, _ = run([self.path, '--anio', '1901'])
        self.assertIn('Pere Arnal Pliego (hijo, ) -> nac. 1893-1895', out)

    def test_seguir_finds_the_same_child_in_another_census(self):
        code, out, _ = run(['seguir', self.path, '--anio', '1901', '--nombre', 'Pere', '--nacido-esperado', '1894'])
        self.assertEqual(code, 0)
        self.assertIn('Pere Arnal Pliego', out)
        self.assertIn('Pere Miral Saorin', out)  # born 1895, inside the window

    def test_seguir_with_surname_narrows(self):
        code, out, _ = run(['seguir', self.path, '--anio', '1901', '--nombre', 'Pere',
                            '--apellido', 'Arnal', '--nacido-esperado', '1894'])
        self.assertIn('Pere Arnal Pliego', out)
        self.assertNotIn('Pere Miral Saorin', out)

    def test_interleaved_rows_belong_to_the_same_household(self):
        code, out, _ = run([self.path, '--anio', '1901', '--json'])
        self.assertEqual(code, 0)
        homes = json.loads(out)['hogares']
        self.assertEqual([len(h['miembros']) for h in homes], [3, 1])

    def test_same_hamlet_and_number_in_other_district_or_section_is_another_household(self):
        head = 'distrito\tseccion_pedania\tparaje\tnum_familia\trol\tnombre\tapellido1\tedad\n'
        rows = ('D1\tSeccion A\tCaserio Alto\t1\tcabeza\tTibo\tArnal\t50\n'
                'D2\tSeccion A\tCaserio Alto\t1\tcabeza\tLuis\tMiral\t40\n'
                'D1\tSeccion B\tCaserio Alto\t1\tcabeza\tPere\tVinol\t30\n'
                'D1\tSeccion A\tCaserio Alto\t1\thijo\tJoan\tArnal\t10\n')
        path = os.path.join(self.dir, 'twin.tsv')
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write(head + rows)
        code, out, _ = run([path, '--anio', '1901', '--json'])
        self.assertEqual(code, 0)
        homes = json.loads(out)['hogares']
        self.assertEqual([(h['hogar'], len(h['miembros'])) for h in homes],
                         [('D1 / Seccion A / Caserio Alto 1', 2), ('D2 / Seccion A / Caserio Alto 1', 1),
                          ('D1 / Seccion B / Caserio Alto 1', 1)])

    def test_seguir_does_not_match_a_given_name_or_a_fragment_as_a_surname(self):
        for word in ('Pere', 'Arn'):
            code, out, _ = run(['seguir', self.path, '--anio', '1901', '--nombre', 'Pere',
                                '--apellido', word, '--nacido-esperado', '1894'])
            self.assertEqual((code, out), (1, ''))

    def test_empty_given_name_never_takes_a_surname(self):
        head = 'distrito\tseccion_pedania\tparaje\tnum_familia\trol\tnombre\tapellido1\tapellido2\tedad\n'
        rows = ('D1\tS\tCaserio Alto\t1\tcabeza\tTibo\tArnal\tVinol\t45\n'
                'D1\tS\tCaserio Alto\t1\tesposa\tRosa\tMiral\t\t40\n'
                'D1\tS\tCaserio Alto\t1\thijo\t\tArnal\tMiral\t12\n')
        path = os.path.join(self.dir, 'blank.tsv')
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write(head + rows)
        cards = os.path.join(self.dir, 'cards.tsv')
        with open(cards, 'w', encoding='utf-8') as fh:
            fh.write(CARDS + '15\tbautismo\tArnal\tX\t1738-01-01\t\t\n')
        code, out, _ = run([path, '--anio', '1750', '--cards', cards])
        self.assertIn('Arnal Miral (hijo, 12) -> nac. 1737-1739 | buscar', out)  # the name still shows the surnames
        self.assertNotIn('card 15', out)
        self.assertIn('Tibo Arnal Vinol (cabeza, 45) -> nac. 1704-1706 | candidato: card 13', out)
        code, out, _ = run(['seguir', path, '--anio', '1750', '--nombre', 'Arnal', '--nacido-esperado', '1738'])
        self.assertEqual((code, out), (1, ''))

    def test_murcia_head_marries_on_the_given_name(self):
        head = 'distrito\tseccion_pedania\tparaje\tnum_familia\trol\tnombre\tapellido1\tapellido2\tedad\n'
        rows = ('D1\tS\tCaserio Alto\t1\tcabeza\t\tTibo\tArnal\t45\n'
                'D1\tS\tCaserio Alto\t1\tesposa\tRosa\tMiral\t\t40\n'
                'D1\tS\tCaserio Alto\t1\thijo\tPere\tArnal\t\t12\n')
        path = os.path.join(self.dir, 'nohead.tsv')
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write(head + rows)
        hojas = os.path.join(self.dir, 'hojas.tsv')
        with open(hojas, 'w', encoding='utf-8') as fh:
            fh.write(HOJAS)
        out = run([path, '--anio', '1750', '--hojas', hojas])[1]
        self.assertIn('matrimonio de Tibo Arnal: ventana 1731-1736 | buscar', out)

    def test_seguir_exit_1_when_nobody_fits(self):
        code, out, _ = run(['seguir', self.path, '--anio', '1901', '--nombre', 'Pere', '--nacido-esperado', '1880'])
        self.assertEqual((code, out), (1, ''))

    def test_seguir_needs_nombre_and_year(self):
        code, _, err = run(['seguir', self.path, '--anio', '1901'])
        self.assertEqual(code, 2)
        self.assertIn('--nombre', err)

    def test_synthetic_fixture_reads(self):
        fixture = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'fixture_1901_sintetico.tsv')
        code, out, _ = run([fixture, '--anio', '1901'])
        self.assertEqual(code, 0)
        self.assertIn('hogar Distrito Ficticio / Altaria de la Risca (inventada) / Caser\u00edo Alto 1', out)


PLACES = ("hogar\tnombre\trol\tedad\tresidencia\tparcela\tjurisdiccion\n"
          "1\tTibo Arnal\tcabeza\t45\t\t\t\n"
          "1\tRosa Miral\tesposa\t40\tCalle Inventada 4\tParcela Roja\tParroquia Falsa\n"
          "1\tPere Arnal\thijo\t12\tOtra Calle 9\t\t\n"
          "2\tGuillem Ferrer\tcabeza\t60\t\t\t\n")

MURCIA_PLACES = ("distrito\tseccion_pedania\tparaje\tnum_familia\tnum_almas\trol\tnombre\tapellido1\tapellido2\tfecha_dia\tfecha_mes\tfecha_anio\tedad\tresidencia\tparcela\tjurisdiccion\n"
                 "Distrito Falso\tPedania Falsa\tCaserio Bajo\t3\t2\tcabeza\tLuis\tOrtega\tPrado\t\t\t\t30\t  Calle Falsa 2  \t \tDistrito Septimo\n"
                 "Distrito Falso\tPedania Falsa\tCaserio Bajo\t3\t2\tesposa\tAna\tRuiz\tMora\t\t\t1890\t\t\t\t\n")


class PadronPlaces(unittest.TestCase):
    def setUp(self):
        self.dir = self.enterContext(tempfile.TemporaryDirectory())

    def _write(self, name, text):
        path = os.path.join(self.dir, name)
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write(text)
        return path

    def test_household_shows_the_first_non_empty_place_values(self):
        path = self._write('p.tsv', PLACES)
        code, out, _ = run([path, '--anio', '1900'])
        self.assertEqual(code, 0)
        self.assertIn('hogar 1 | residencia: Calle Inventada 4 / Otra Calle 9 (no coinciden) | parcela: Parcela Roja | jurisdiccion: Parroquia Falsa', out)

    def test_household_without_places_prints_as_before(self):
        path = self._write('p.tsv', PLACES)
        code, out, _ = run([path, '--anio', '1900'])
        self.assertIn('hogar 2\n', out)

    def test_file_without_place_columns_reads_the_same(self):
        path = self._write('old.tsv', PADRON)
        code, out, _ = run([path, '--anio', '1750'])
        self.assertEqual(code, 0)
        self.assertIn('hogar 1\n', out)
        self.assertNotIn('residencia', out)

    def test_json_has_place_keys_only_when_present(self):
        path = self._write('p.tsv', PLACES)
        code, out, _ = run([path, '--anio', '1900', '--json'])
        homes = json.loads(out)['hogares']
        self.assertEqual(homes[0]['residencia'], 'Calle Inventada 4')
        self.assertEqual(homes[0]['jurisdiccion'], 'Parroquia Falsa')
        self.assertNotIn('residencia', homes[1])

    def test_murcia_layout_carries_places_trimmed_and_skips_blank_ones(self):
        path = self._write('m.tsv', MURCIA_PLACES)
        code, out, _ = run([path, '--anio', '1900'])
        self.assertEqual(code, 0)
        self.assertIn('hogar Distrito Falso / Pedania Falsa / Caserio Bajo 3 | residencia: Calle Falsa 2 | jurisdiccion: Distrito Septimo', out)
        self.assertNotIn('parcela', out)  # a blank cell is not a value

    def test_places_never_change_the_windows(self):
        path = self._write('p.tsv', PLACES)
        code, out, _ = run([path, '--anio', '1900'])
        self.assertIn('Tibo Arnal (cabeza, 45) -> nac. 1854-1856', out)
        self.assertIn('matrimonio de Tibo Arnal: ventana 1881-1886', out)


if __name__ == '__main__':
    unittest.main()
