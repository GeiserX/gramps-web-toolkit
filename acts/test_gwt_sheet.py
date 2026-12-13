import io, os, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
import gwt_sheet as s

HEAD = 'imagen\tacta\tfecha\tnovio\tnovia\tconfianza\n'


def run(text, *extra):
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, 'sheet.tsv')
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write(text)
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = s.main(['check', path, *extra])
    return code, out.getvalue(), err.getvalue()


class SheetTests(unittest.TestCase):
    def test_clean_sheet(self):
        code, out, _ = run(HEAD + '5\t1\t3 mayo 1790\tAna X\tLuis Y\talta\n6\t2\t1791\tJon Z\tEva W\t\n')
        self.assertEqual((code, out), (0, ''))

    def test_missing_and_year(self):
        code, out, _ = run(HEAD + '5\t1\tsin fecha\t\tLuis Y\t\n')
        self.assertEqual(code, 1)
        self.assertIn('row 2\tmissing\tnovio', out)
        self.assertIn('row 2\tyear\tsin fecha', out)

    def test_bad_confianza(self):
        _, out, _ = run(HEAD + '5\t1\t1790\tA\tB\tseguro\n')
        self.assertIn('confianza', out)

    def test_repeat_act_and_pair(self):
        _, out, _ = run(HEAD + '5\t1\t1790\tAna X\tLuis Y\t\n5\t1\t1791\tOtro\tOtra\t\n6\t2\t1790\tana  x\tLUIS Y\t\n')
        self.assertIn('row 3\trepeat-act\tsame as row 2', out)
        self.assertIn('row 4\trepeat-pair\tsame as row 2', out)

    def test_pair_other_year_is_not_repeat(self):
        _, out, _ = run(HEAD + '5\t1\t1790\tA\tB\t\n6\t2\t1795\tA\tB\t\n')
        self.assertNotIn('repeat-pair', out)

    def test_act_order(self):
        _, out, _ = run(HEAD + '5\t9\t1790\tA\tB\t\n6\t2\t1790\tC\tD\t\n')
        self.assertIn('row 3\tact-order', out)

    def test_act_order_new_year_restarts(self):
        _, out, _ = run(HEAD + '5\t90\t1790\tA\tB\t\n6\t1\t1791\tC\tD\t\n')
        self.assertNotIn('act-order', out)

    def test_act_order_no_year_not_compared(self):
        _, out, _ = run(HEAD + '5\t90\t1790\tA\tB\t\n6\t1\t\tC\tD\t\n')
        self.assertNotIn('act-order', out)

    def test_semicolon_and_comma(self):
        code, out, _ = run('imagen;acta;fecha;novio;novia\n5;1;1790;A, el mozo;B\n')
        self.assertEqual((code, out), (0, ''))
        self.assertEqual(run('imagen,acta,fecha,novio,novia\n5,1,,A,B\n')[0], 1)

    def test_act_order_same_image_ok(self):
        _, out, _ = run(HEAD + '5\t9\t1790\tA\tB\t\n5\t2\t1790\tC\tD\t\n')
        self.assertNotIn('act-order', out)

    def test_bad_header_and_json(self):
        self.assertEqual(run('foo\tbar\n1\t2\n')[0], 2)
        _, out, _ = run(HEAD + '5\t1\t\tA\tB\t\n', '--json')
        self.assertIn('"kind": "missing"', out)

    def test_missing_file(self):
        with redirect_stderr(io.StringIO()):
            self.assertEqual(s.main(['check', '/nonexistent/x.tsv']), 2)


HEAD2 = 'imagen\tacta\tfecha\tnovio\tpadres_novio\tnovia\tpadres_novia\ttipo\torigen\tconfianza\n'


class VelacionTests(unittest.TestCase):
    def test_velacion_keeps_both_citations(self):
        _, out, _ = run(HEAD2 +
                        '31\t12\t20/04/1699\tAlonso Zorvalo\t\tRosa Quirell\t\tboda\toriginal\talta\n'
                        '40\t25\t26/07/1699\tAlonso Zorvalo\t\tRosa Quirell\t\tvelacion\toriginal\talta\n')
        self.assertIn('velacion', out)
        self.assertIn('act 12, image 31', out)
        self.assertIn('act 25, image 40', out)
        self.assertIn('possible link', out)
        self.assertIn('names and year alone do not prove identity or link', out)
        self.assertIn('keep both citations', out)
        self.assertNotIn('not a second marriage', out)
        self.assertNotIn('repeat-pair', out)

    def test_no_type_no_velacion_assumed(self):
        _, out, _ = run(HEAD + '5\t1\t1790\tAna X\tLuis Y\t\n6\t2\t1790\tana x\tLUIS Y\t\n')
        self.assertIn('repeat-pair', out)
        self.assertNotIn('velacion', out)

    def test_velacion_other_year_is_not_repeat(self):
        _, out, _ = run(HEAD2 +
                        '5\t1\t3 mayo 1790\tAna X\t\tLuis Y\t\tboda\t\talta\n'
                        '9\t4\t1795\tAna X\t\tLuis Y\t\tvelacion\t\talta\n')
        self.assertNotIn('velacion', out)
        self.assertNotIn('repeat-pair', out)


class ParentsSidesTests(unittest.TestCase):
    def test_swap_without_original_not_declared(self):
        _, out, _ = run(HEAD2 +
                        '31\t12\t20/04/1699\tAlonso Zorvalo\t\tRosa Quirell\tJuan Quirell y Rafaela Brineda\tboda\t\talta\n'
                        '31\t12\t20/04/1699\tAlonso Zorvalo\tJuan Quirell y Rafaela Brineda\tRosa Quirell\t\t\t\tbaja\n')
        self.assertIn('parents-sides', out)
        self.assertIn('gives to the groom the parents row 2 gives to the bride', out)
        self.assertIn('no row is marked as read from the original: the side is not declared', out)

    def test_original_marks_the_side(self):
        _, out, _ = run(HEAD2 +
                        '31\t12\t20/04/1699\tAlonso Zorvalo\t\tRosa Quirell\tJuan Quirell y Rafaela Brineda\tboda\toriginal\talta\n'
                        '31\t12\t20/04/1699\tAlonso Zorvalo\tJuan Quirell y Rafaela Brineda\tRosa Quirell\t\t\tindice\tbaja\n')
        self.assertIn('parents-sides', out)
        self.assertIn('row 2 is marked as read from the original', out)
        self.assertNotIn('not declared', out)

    def test_same_side_no_finding(self):
        code, out, _ = run(HEAD2 +
                           '31\t12\t20/04/1699\tAlonso Zorvalo\t\tRosa Quirell\tJuan Quirell\tboda\t\talta\n'
                           '31\t13\t21/04/1699\tOtro Z\t\tOtra Q\t\tboda\t\talta\n')
        self.assertNotIn('parents-sides', out)

    def test_new_columns_optional(self):
        code, out, _ = run(HEAD2 + '5\t1\t3 mayo 1790\tAna X\t\tLuis Y\t\tboda\t\talta\n')
        self.assertEqual((code, out), (0, ''))


class ParentsSidesSeatTests(unittest.TestCase):
    def test_swap_between_later_rows_found(self):
        # La primera fila del asiento no tiene padres; la contradicción está
        # entre la fila 3 (original: padres de la novia) y la 4 (índice: los
        # mismos padres al novio).
        _, out, _ = run(HEAD2 +
                        '31\t12\t20/04/1699\tAlonso Zorvalo\t\tRosa Quirell\t\tboda\t\talta\n'
                        '31\t12\t20/04/1699\tAlonso Zorvalo\t\tRosa Quirell\tJuan Quirell y Rafaela Brineda\tboda\toriginal\talta\n'
                        '31\t12\t20/04/1699\tAlonso Zorvalo\tJuan Quirell y Rafaela Brineda\tRosa Quirell\t\t\tindice\tbaja\n')
        self.assertIn('parents-sides', out)
        self.assertIn('gives to the groom the parents row 3 gives to the bride', out)
        self.assertIn('row 3 is marked as read from the original', out)

    def test_disagreeing_originals_no_side_declared(self):
        # Dos filas marcadas como lectura del original se contradicen:
        # ningún lado se declara correcto.
        _, out, _ = run(HEAD2 +
                        '31\t12\t20/04/1699\tAlonso Zorvalo\t\tRosa Quirell\tJuan Quirell y Rafaela Brineda\tboda\toriginal\talta\n'
                        '31\t12\t20/04/1699\tAlonso Zorvalo\tJuan Quirell y Rafaela Brineda\tRosa Quirell\t\tboda\toriginal\talta\n')
        self.assertIn('parents-sides', out)
        self.assertIn('the side is not declared', out)

    def test_three_rows_one_contradiction_reported_once_per_pair(self):
        # Tres filas con padres: la 2 y la 3 coinciden (novia), la 4 discrepa.
        # Solo los pares con cruce real disparan el hallazgo.
        _, out, _ = run(HEAD2 +
                        '31\t12\t20/04/1699\tAlonso Zorvalo\t\tRosa Quirell\tJuan Quirell\tboda\toriginal\talta\n'
                        '31\t12\t20/04/1699\tAlonso Zorvalo\t\tRosa Quirell\tJuan Quirell\tboda\t\tmedia\n'
                        '31\t12\t20/04/1699\tAlonso Zorvalo\tJuan Quirell\tRosa Quirell\t\t\tindice\tbaja\n')
        self.assertEqual(out.count('parents-sides'), 2)
        self.assertIn('row 2 is marked as read from the original', out)


class Review304Tests(unittest.TestCase):
    def test_blank_rows_keep_the_sheet_row_numbers(self):
        _, out, _ = run(HEAD + '\t\t\t\t\t\n5\t1\t1790\t\tLuis Y\t\n5\t1\t1790\tA\tB\t\n')
        self.assertIn('row 3\tmissing\tnovio', out)
        self.assertIn('row 4\trepeat-act\tsame as row 3', out)

    def test_an_oversized_field_exits_2(self):
        code, _, err = run(HEAD + '5\t1\t1790\t"' + 'x' * 200000 + '"\tB\t\n')
        self.assertEqual(code, 2)
        self.assertIn('gwt-sheet:', err)


if __name__ == '__main__':
    unittest.main()
