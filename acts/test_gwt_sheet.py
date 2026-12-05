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


if __name__ == '__main__':
    unittest.main()
