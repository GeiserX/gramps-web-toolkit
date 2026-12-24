import contextlib, io, json, os, subprocess, sys, tempfile, unittest
from gwt_padron import main


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stderr(err), contextlib.redirect_stdout(out):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()


class Base(unittest.TestCase):
    def write(self, name, data):
        if not hasattr(self, 'dir'):
            tmp = tempfile.TemporaryDirectory()
            self.addCleanup(tmp.cleanup)
            self.dir = tmp.name
        path = os.path.join(self.dir, name)
        with open(path, 'wb') as fh:
            fh.write(data if isinstance(data, bytes) else data.encode('utf-8'))
        return path

    def census(self, body, header='hogar\tnombre\trol\tedad\n'):
        return self.write('padron.tsv', header + body)


ROW = '1\tAlda Ficticia\tcabeza\t40\n'


class Malformado(Base):
    def refused(self, body):
        code, out, err = run([self.census(body), '--anio', '1750'])
        self.assertEqual((code, out), (2, ''))
        self.assertNotIn('Ficticia', err)

    def test_unclosed_quote(self):
        self.refused(ROW + '1\t"Bruno Ficticio\thijo\t10\n1\tDina Inventada\thija\t8\n')

    def test_unclosed_quote_on_the_last_line(self):
        self.refused(ROW + '1\t"Bruno Ficticio\thijo\t10')

    def test_two_stray_quotes_swallow_a_line(self):
        self.refused('1\t"Bruno Ficticio\thijo\t10\n1\tDina Inventada"\thija\t8\n')

    def test_stray_tab_shifts_columns(self):
        self.refused('1\tAlda\tFicticia\tcabeza\t40\n')

    def test_not_utf8(self):
        code, out, _ = run([self.write('p.tsv', b'hogar\tnombre\trol\tedad\n1\tAlda \xf1\tcabeza\t40\n'), '--anio', '1750'])
        self.assertEqual((code, out), (2, ''))

    def test_trailing_empty_cells_are_accepted(self):
        code, _, err = run([self.census('1\tAlda Ficticia\tcabeza\t40\t\t\n'), '--anio', '1750'])
        self.assertEqual(code, 0, err)

    def test_optional_header_cannot_span_physical_lines(self):
        for newline in ('\n', '\r', '\r\n'):
            with self.subTest(newline=repr(newline)):
                header = f'hogar\tnombre\trol\tedad\t"optional{newline}column"\n'
                path = self.census('1\tAlda Zorvalo\tcabeza\t40\tmark\n', header)
                code, out, err = run([path, '--anio', '1750', '--json'])
                self.assertEqual((code, out), (2, ''))
                self.assertNotIn('Alda', err)

    def test_multiline_surplus_field_in_cards_is_not_silently_ignored(self):
        cards = self.write('cards.tsv', 'card\ttype\tgiven\tdate_iso\n'
                           'test001\tbaptism\tAlda\t1710\t"joined\nrow"\n')
        code, out, err = run([self.census(ROW), '--anio', '1750', '--cards', cards, '--json'])
        self.assertEqual((code, out), (2, ''))
        self.assertNotIn('test001', err)

    def test_real_bom_crlf_comments_quoted_cells_and_empty_surplus_still_work(self):
        path = self.write('bom.tsv', b'\xef\xbb\xbf# example\r\n'
                          b'hogar\tnombre\trol\tedad\r\n1\t"Alda Zorvalo"\tcabeza\t40\t\t\r\n')
        code, out, err = run([path, '--anio', '1750', '--json'])
        self.assertEqual((code, err), (0, ''))
        self.assertIn('Alda Zorvalo', out)
