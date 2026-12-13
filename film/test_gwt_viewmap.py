import io, os, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
from gwt_viewmap import main, direction, contradictions, year_in

SHEET = ('libro\tseccion\tvue\tano\n'
         'LIBRO-INVENTADO\tbautismos\t21\t1646\n'
         'LIBRO-INVENTADO\tbautismos\t81\t1650\n'
         'LIBRO-INVENTADO\tbautismos\t161\t1655\n'
         'LIBRO-INVENTADO\tbautismos\t261\t1663\n'
         'LIBRO-INVENTADO\tmatrimonios\t285\t1663\n'
         'LIBRO-INVENTADO\tmatrimonios\t303\t1658\n'
         'LIBRO-INVENTADO\tmatrimonios\t316\t1656\n'
         'LIBRO-INVENTADO\tmatrimonios\t321\t1655\n'
         'LIBRO-INVENTADO\tmatrimonios\t100\t1655?\n'
         'OTRO-LIBRO\tentierros\t5\t1700\n')

def run(argv):
    out = io.StringIO()
    with redirect_stderr(io.StringIO()), redirect_stdout(out):
        code = main(argv)
    return code, out.getvalue()

def run_err(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stderr(err), redirect_stdout(out):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()

class Viewmap(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix='.tsv', delete=False, mode='w')
        self.tmp.write(SHEET)
        self.tmp.close()
    def tearDown(self):
        os.unlink(self.tmp.name)

    def test_mapa_directions(self):
        code, out = run(['mapa', '--lecturas', self.tmp.name])
        self.assertEqual(code, 0)
        self.assertIn('LIBRO-INVENTADO\tbautismos\tdirecto\t4 anclas', out)
        self.assertIn('LIBRO-INVENTADO\tmatrimonios\tinverso\t4 anclas', out)
        self.assertIn('OTRO-LIBRO\tentierros\tsin direccion\t1 anclas', out)
    def test_doubtful_is_no_anchor(self):
        _, out = run(['mapa', '--lecturas', self.tmp.name])
        self.assertNotIn('v100=', out)
    def test_contradiction_listed(self):
        with open(self.tmp.name, 'a') as fh:
            fh.write('LIBRO-INVENTADO\tbautismos\t100\t1700\n')
        _, out = run(['mapa', '--lecturas', self.tmp.name])
        self.assertIn('CONTRADICCION vue 100 ano 1700', out)
    def test_full_date_gives_its_year(self):
        with open(self.tmp.name, 'a') as fh:
            fh.write('LIBRO-INVENTADO\tentierros\t10\t1670-03-01\n')
            fh.write('LIBRO-INVENTADO\tentierros\t20\t1672\n')
        code, out = run(['mapa', '--lecturas', self.tmp.name])
        self.assertEqual(code, 0)
        self.assertIn('LIBRO-INVENTADO\tentierros\tdirecto\t2 anclas\tv10=1670 v20=1672', out)
    def test_contradiction_in_inverse_section(self):
        with open(self.tmp.name, 'a') as fh:
            fh.write('LIBRO-INVENTADO\tmatrimonios\t400\t1700\n')
        _, out = run(['mapa', '--lecturas', self.tmp.name])
        self.assertIn('CONTRADICCION vue 400 ano 1700', out)
    def test_siguiente_direct_section(self):
        code, out = run(['siguiente', '--lecturas', self.tmp.name, '--libro', 'LIBRO-INVENTADO',
                         '--seccion', 'bautismos', '--ano', '1652'])
        self.assertEqual((code, out.strip()), (0, '121'))
    def test_siguiente_inverse_section(self):
        code, out = run(['siguiente', '--lecturas', self.tmp.name, '--libro', 'LIBRO-INVENTADO',
                         '--seccion', 'matrimonios', '--ano', '1657'])
        self.assertEqual((code, out.strip()), (0, '309'))
    def test_siguiente_exact_anchor(self):
        code, out = run(['siguiente', '--lecturas', self.tmp.name, '--libro', 'LIBRO-INVENTADO',
                         '--seccion', 'bautismos', '--ano', '1655'])
        self.assertEqual((code, out.strip()), (0, '161'))
    def test_siguiente_before_all(self):
        code, out = run(['siguiente', '--lecturas', self.tmp.name, '--libro', 'LIBRO-INVENTADO',
                         '--seccion', 'bautismos', '--ano', '1600'])
        self.assertEqual((code, out.strip()), (1, ''))
    def test_before_all_says_where_to_extrapolate_from(self):
        _, _, err = run_err(['siguiente', '--lecturas', self.tmp.name, '--libro', 'LIBRO-INVENTADO',
                             '--seccion', 'bautismos', '--ano', '1600'])
        self.assertIn('fuera de lo leido (anos 1646-1663)', err)
        self.assertIn('extrapola desde vue 21', err)
    def test_siguiente_after_all(self):
        code, out = run(['siguiente', '--lecturas', self.tmp.name, '--libro', 'LIBRO-INVENTADO',
                         '--seccion', 'bautismos', '--ano', '1700'])
        self.assertEqual((code, out.strip()), (1, ''))
        _, _, err = run_err(['siguiente', '--lecturas', self.tmp.name, '--libro', 'LIBRO-INVENTADO',
                             '--seccion', 'bautismos', '--ano', '1700'])
        self.assertIn('extrapola desde vue 261', err)
    def test_siguiente_gap_of_one(self):
        with open(self.tmp.name, 'a') as fh:
            fh.write('LIBRO-INVENTADO\tbautismos\t82\t1652\n')
        code, _ = run(['siguiente', '--lecturas', self.tmp.name, '--libro', 'LIBRO-INVENTADO',
                       '--seccion', 'bautismos', '--ano', '1651'])
        self.assertEqual(code, 1)
    def test_siguiente_unknown_book(self):
        code, _ = run(['siguiente', '--lecturas', self.tmp.name, '--libro', 'NO-HAY',
                       '--seccion', 'bautismos', '--ano', '1655'])
        self.assertEqual(code, 1)
    def test_siguiente_no_direction(self):
        code, out = run(['siguiente', '--lecturas', self.tmp.name, '--libro', 'OTRO-LIBRO',
                         '--seccion', 'entierros', '--ano', '1700'])
        self.assertEqual((code, out.strip()), (0, '5'))
    def test_single_anchor_other_year_is_out_of_range(self):
        code, out, err = run_err(['siguiente', '--lecturas', self.tmp.name, '--libro', 'OTRO-LIBRO',
                                  '--seccion', 'entierros', '--ano', '1750'])
        self.assertEqual((code, out), (1, ''))
        self.assertIn('extrapola desde vue 5', err)
    def test_contradictory_anchor_is_not_used(self):
        with open(self.tmp.name, 'w') as fh:
            fh.write('libro\tseccion\tvue\tano\n'
                     'L\tbautismos\t10\t1655\nL\tbautismos\t60\t1650\nL\tbautismos\t100\t1660\n'
                     'L\tbautismos\t120\t1670\n')
        code, out, err = run_err(['siguiente', '--lecturas', self.tmp.name, '--libro', 'L',
                                  '--seccion', 'bautismos', '--ano', '1657'])
        self.assertEqual((code, out.strip()), (0, '55'))
        self.assertIn('vue 60 ano 1650 se contradice', err)
    def test_alta_rejects_bad_vue_and_year(self):
        for vue, ano in (('0', '1650'), ('5', '1200'), ('5', '2100')):
            code, _, _ = run_err(['alta', '--lecturas', self.tmp.name, '--libro', 'L',
                                  '--seccion', 'bautismos', '--vue', vue, '--ano', ano])
            self.assertEqual(code, 2)
        with open(self.tmp.name) as fh:
            self.assertNotIn('\tL\t', fh.read())
    def test_alta_warns_when_it_contradicts(self):
        code, _, err = run_err(['alta', '--lecturas', self.tmp.name, '--libro', 'LIBRO-INVENTADO',
                                '--seccion', 'bautismos', '--vue', '300', '--ano', '1640'])
        self.assertEqual(code, 0)
        self.assertIn('contradice la direccion', err)
    def test_alta_quiet_when_consistent(self):
        _, _, err = run_err(['alta', '--lecturas', self.tmp.name, '--libro', 'LIBRO-INVENTADO',
                             '--seccion', 'bautismos', '--vue', '300', '--ano', '1670'])
        self.assertEqual(err, '')
    def test_alta_appends_with_header(self):
        path = self.tmp.name + '.nuevo'
        try:
            code, _ = run(['alta', '--lecturas', path, '--libro', 'L', '--seccion', 'bautismos',
                           '--vue', '10', '--ano', '1650'])
            self.assertEqual(code, 0)
            code, _ = run(['alta', '--lecturas', path, '--libro', 'L', '--seccion', 'matrimonios',
                           '--vue', '20', '--ano', '1651', '--dudosa'])
            text = open(path).read()
            self.assertTrue(text.startswith('libro\tseccion\tvue\tano\n'))
            self.assertIn('L\tbautismos\t10\t1650\n', text)
            self.assertIn('L\tmatrimonios\t20\t1651?\n', text)
        finally:
            os.unlink(path)
    def test_alta_bad_section(self):
        code, _ = run(['alta', '--lecturas', self.tmp.name, '--libro', 'L', '--seccion', 'confirmaciones',
                       '--vue', '10', '--ano', '1650'])
        self.assertEqual(code, 2)
    def test_bad_rows_refused(self):
        with open(self.tmp.name, 'a') as fh:
            fh.write('L\tbautismos\txyz\t1650\n')
        code, _ = run(['mapa', '--lecturas', self.tmp.name])
        self.assertEqual(code, 2)
    def test_missing_file(self):
        code, _ = run(['mapa', '--lecturas', self.tmp.name + '.noexiste'])
        self.assertEqual(code, 2)
    def test_direction_helpers(self):
        self.assertEqual(direction([(1, 1600), (10, 1650)]), 'directo')
        self.assertEqual(direction([(10, 1650), (1, 1600)]), 'inverso')
        self.assertIsNone(direction([(1, 1650), (2, 1650)]))
        self.assertEqual(contradictions([(1, 1600), (10, 1500)], 'directo'), [(10, 1500)])

    def test_header_only_sheet_accepted_and_missing_columns_rejected(self):
        with open(self.tmp.name, 'w', encoding='utf-8') as fh:
            fh.write('libro\tseccion\tvue\tano\n')
        code, out = run(['mapa', '--lecturas', self.tmp.name])
        self.assertEqual((code, out), (0, ''))
        with open(self.tmp.name, 'w', encoding='utf-8') as fh:
            fh.write('libro\tseccion\n')
        code, _ = run(['mapa', '--lecturas', self.tmp.name])
        self.assertEqual(code, 2)

    def test_short_row_with_missing_vue_exits_2(self):
        with open(self.tmp.name, 'w', encoding='utf-8') as fh:
            fh.write('libro\tseccion\tvue\tano\nL\tbautismos\n')
        code, _, err = run_err(['mapa', '--lecturas', self.tmp.name])
        self.assertEqual(code, 2)
        self.assertIn('fila 2', err)

    def test_unresolved_contradictions_after_filtering_do_not_report_out_of_range(self):
        with open(self.tmp.name, 'w', encoding='utf-8') as fh:
            fh.write('libro\tseccion\tvue\tano\n'
                     'L\tbautismos\t10\t1700\nL\tbautismos\t20\t1600\nL\tbautismos\t30\t1650\n'
                     'L\tbautismos\t40\t1660\nL\tbautismos\t50\t1670\nL\tbautismos\t60\t1640\n')
        code, out, err = run_err(['siguiente', '--lecturas', self.tmp.name, '--libro', 'L',
                                  '--seccion', 'bautismos', '--ano', '1655'])
        self.assertEqual((code, out), (1, ''))
        self.assertIn('contradiciendose', err)
        self.assertNotIn('fuera de lo leido', err)

    def test_alta_writes_header_on_empty_file_and_fails_on_unreadable_sheet(self):
        empty = self.tmp.name + '.empty'
        try:
            open(empty, 'w', encoding='utf-8').close()
            code, _ = run(['alta', '--lecturas', empty, '--libro', 'L', '--seccion', 'bautismos',
                           '--vue', '10', '--ano', '1650'])
            self.assertEqual(code, 0)
            code, out = run(['mapa', '--lecturas', empty])
            self.assertEqual(code, 0)
            self.assertIn('v10=1650', out)
            with open(empty, 'w', encoding='utf-8') as fh:
                fh.write('malo\totro\n')
            code, _ = run(['alta', '--lecturas', empty, '--libro', 'L', '--seccion', 'bautismos',
                           '--vue', '20', '--ano', '1660'])
            self.assertEqual(code, 2)
        finally:
            if os.path.exists(empty):
                os.unlink(empty)

    def test_alta_separates_unterminated_final_row(self):
        with open(self.tmp.name, 'w', encoding='utf-8') as fh:
            fh.write('libro\tseccion\tvue\tano\nL\tbautismos\t5\t1790')
        code, _ = run(['alta', '--lecturas', self.tmp.name, '--libro', 'L', '--seccion', 'bautismos',
                       '--vue', '10', '--ano', '1795'])
        self.assertEqual(code, 0)
        with open(self.tmp.name, encoding='utf-8') as fh:
            lines = fh.read().splitlines()
        self.assertEqual(lines[1:], ['L\tbautismos\t5\t1790', 'L\tbautismos\t10\t1795'])

    def test_alta_dudosa_replaces_earlier_sure_reading(self):
        code, _, err = run_err(['alta', '--lecturas', self.tmp.name, '--libro', 'LIBRO-INVENTADO',
                                '--seccion', 'bautismos', '--vue', '300', '--ano', '1640'])
        self.assertEqual(code, 0)
        self.assertIn('contradice la direccion', err)
        code, _ = run(['alta', '--lecturas', self.tmp.name, '--libro', 'LIBRO-INVENTADO',
                       '--seccion', 'bautismos', '--vue', '300', '--ano', '1640', '--dudosa'])
        self.assertEqual(code, 0)
        _, out = run(['mapa', '--lecturas', self.tmp.name])
        self.assertNotIn('v300=1640', out)
        self.assertNotIn('CONTRADICCION', out)




class Lee(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.sheet = os.path.join(self.dir, 'lecturas.tsv')
        self.tr = os.path.join(self.dir, 'tr')
        os.mkdir(self.tr)

    def put(self, name, text):
        with open(os.path.join(self.tr, name), 'w', encoding='utf-8') as fh:
            fh.write(text)

    def args(self, *extra):
        return ['lee', '--lecturas', self.sheet, '--libro', 'LIBRO-INVENTADO', '--seccion', 'bautismos',
                '--transcripts', self.tr, *extra]

    def test_year_in_words_digits_and_doubtful(self):
        self.assertEqual(year_in('en seis de enero de mil setecientos noventa y ocho'), (1798, True))
        self.assertEqual(year_in('mil Setecientos Novta y dos anos'), (1792, False))
        self.assertEqual(year_in('en el ano 1799 se'), (1799, False))
        self.assertEqual(year_in('folio 1655, a tres de mayo de mil setecientos noventa'), (1790, True))
        self.assertEqual(year_in('mil setecientos veintitres'), (1723, True))
        self.assertEqual(year_in('mil setecientos veintiuno'), (1721, True))
        self.assertEqual(year_in('mil setecientos veinte y cuatro'), (1724, True))
        self.assertEqual(year_in('mil setecientos diecisiete'), (1717, True))
        self.assertEqual(year_in('mil setecientos diez y siete'), (1717, True))
        self.assertEqual(year_in('mil setecientos diez y seis'), (1716, True))
        self.assertEqual(year_in('mil setecientos diez'), (1710, True))
        self.assertEqual(year_in('mil setecientos once'), (1711, True))
        self.assertEqual(year_in('mil setecientos y cinco'), (1705, True))
        self.assertIsNone(year_in('sin fecha escrita'))
        self.assertIsNone(year_in('de mil setecientos qwxz'))

    def test_adds_readings_and_mapa_reads_them(self):
        self.put('10.txt', 'a tres de marzo de mil setecientos noventa y cinco anos')
        self.put('20.txt', 'a dos de abril de mil setecientos noventa y siete anos')
        code, out = run(self.args())
        self.assertEqual(code, 0)
        self.assertIn('2 lecturas anadidas', out)
        code, out = run(['mapa', '--lecturas', self.sheet])
        self.assertIn('LIBRO-INVENTADO\tbautismos\tdirecto\t2 anclas\tv10=1795 v20=1797', out)

    def test_doubtful_year_is_marked_and_not_an_anchor(self):
        self.put('10.txt', 'mil setecientos noventa y cinco')
        self.put('30.txt', 'mil Setecientos Novta y dos')
        run(self.args())
        with open(self.sheet, encoding='utf-8') as fh:
            text = fh.read()
        self.assertIn('\t30\t1792?', text)
        code, out = run(['mapa', '--lecturas', self.sheet])
        self.assertIn('1 anclas', out)

    def test_sheet_without_final_newline_keeps_one_row_per_line(self):
        with open(self.sheet, 'w', encoding='utf-8') as fh:
            fh.write('libro\tseccion\tvue\tano\nLIBRO-INVENTADO\tbautismos\t5\t1790')
        self.put('10.txt', 'mil setecientos noventa y cinco')
        run(self.args())
        with open(self.sheet, encoding='utf-8') as fh:
            lines = fh.read().splitlines()
        self.assertEqual(lines[1:], ['LIBRO-INVENTADO\tbautismos\t5\t1790', 'LIBRO-INVENTADO\tbautismos\t10\t1795'])

    def test_view_already_in_the_sheet_is_not_added_twice(self):
        self.put('10.txt', 'mil setecientos noventa y cinco')
        run(self.args())
        code, out = run(self.args())
        self.assertIn('0 lecturas anadidas', out)
        with open(self.sheet, encoding='utf-8') as fh:
            self.assertEqual(fh.read().count('\t10\t'), 1)

    def test_unreadable_transcript_adds_nothing_and_says_so(self):
        self.put('10.txt', 'texto sin fecha')
        code, out, err = run_err(self.args())
        self.assertEqual(code, 1)
        self.assertIn('vue 10: sin ano legible', err)
        self.assertFalse(os.path.exists(self.sheet))

    def test_year_beyond_the_supported_range_adds_nothing(self):
        self.put('10.txt', 'impreso en el ano 1999')
        code, out, err = run_err(self.args())
        self.assertEqual(code, 1)
        self.assertFalse(os.path.exists(self.sheet))

    def test_file_not_named_by_view_number_is_refused(self):
        self.put('hoja.txt', 'mil setecientos noventa y cinco')
        code, out, err = run_err(self.args())
        self.assertIn('el nombre debe ser el numero de la vista', err)
        self.assertFalse(os.path.exists(self.sheet))

    def test_surname_lists_the_views_that_mention_it(self):
        self.put('10.txt', 'hijo de Pol Delmor de esta, ano mil setecientos noventa y dos')
        self.put('11.txt', 'hijo de Ana Quarvan, ano mil setecientos noventa y dos')
        code, out = run(self.args('--apellido', 'delmor'))
        self.assertIn('apellido\tvue 10\t', out)
        self.assertNotIn('vue 11\t', out)

    def test_missing_folder_exits_2(self):
        code, out, err = run_err(['lee', '--lecturas', self.sheet, '--libro', 'L', '--seccion', 'bautismos',
                                  '--transcripts', os.path.join(self.dir, 'nada')])
        self.assertEqual(code, 2)

    def test_lee_imports_into_header_only_sheet(self):
        with open(self.sheet, 'w', encoding='utf-8') as fh:
            fh.write('libro\tseccion\tvue\tano\n')
        self.put('10.txt', 'mil setecientos noventa y cinco')
        code, out, _ = run_err(self.args())
        self.assertEqual(code, 0)
        self.assertIn('1 lecturas anadidas', out)

    def test_lee_handles_directory_and_invalid_utf8_transcripts(self):
        self.put('10.txt', 'mil setecientos noventa y cinco')
        os.mkdir(os.path.join(self.tr, '20.txt'))
        with open(os.path.join(self.tr, '30.txt'), 'wb') as fh:
            fh.write(b'\xff\xfe')
        code, out, err = run_err(self.args())
        self.assertEqual(code, 2)
        self.assertIn('1 lecturas anadidas, 2 sin leer', out)
        self.assertIn('no puedo leer', err)
        with open(self.sheet, encoding='utf-8') as fh:
            self.assertIn('\t10\t1795\n', fh.read())


if __name__ == '__main__':
    unittest.main()
