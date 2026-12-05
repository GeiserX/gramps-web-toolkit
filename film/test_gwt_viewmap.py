import io, os, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
from gwt_viewmap import main, direction, contradictions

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

if __name__ == '__main__':
    unittest.main()
