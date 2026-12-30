"""Tests for gwt_genae_page. Invented pages only; no network. Run: cd read && python3 -m unittest -v test_genae_page"""
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

import gwt_genae_page as P

HERE = os.path.dirname(os.path.abspath(__file__))
FIXTURES = os.path.join(HERE, 'fixtures')
BAUTISMOS = os.path.join(FIXTURES, 'genae-bautismos.html')
CASADOS = os.path.join(FIXTURES, 'genae-casados.html')
CASADAS = os.path.join(FIXTURES, 'genae-casadas.html')
DEFUNCIONES = os.path.join(FIXTURES, 'genae-defunciones.html')
FORM = os.path.join(FIXTURES, 'genae-buscar.html')


def run(argv, stdin=''):
    """(code, stdout, stderr) for one call, with stdin faked when the page comes from there."""
    out, err = io.StringIO(), io.StringIO()
    old = os.sys.stdin
    os.sys.stdin = io.StringIO(stdin)
    try:
        with redirect_stdout(out), redirect_stderr(err):
            code = P.main(argv)
    finally:
        os.sys.stdin = old
    return code, out.getvalue(), err.getvalue()


class Reads(unittest.TestCase):
    def test_a_saved_baptism_page(self):
        code, out, err = run([BAUTISMOS])
        self.assertEqual(code, 0, err)
        lines = out.strip().splitlines()
        self.assertEqual(lines[0].split('\t')[0], 'block')
        self.assertEqual(len(lines), 3)                      # header plus two rows
        self.assertIn('Ana Zorvalo Quirell', out)
        self.assertIn('\tTrue\t', out)                       # the phonetic suggestion is marked
        self.assertTrue(all(l.endswith('\tindexed-lead') for l in lines[1:]))
        self.assertIn('2 candidate(s) from block bautismos', err)

    def test_a_saved_marriage_page_gives_one_candidate_per_spouse(self):
        code, out, err = run([CASADOS])
        self.assertEqual(code, 0, err)
        self.assertIn('Pedro Zorvalo Brin', out)
        self.assertIn('Maria Antonia Lucero Vega', out)
        self.assertEqual(len(out.strip().splitlines()), 3)   # header plus the husband and the wife
        self.assertIn('esposo', out)
        self.assertIn('esposa', out)

    def test_every_block_the_site_answers(self):
        for path, block in ((BAUTISMOS, 'bautismos'), (CASADOS, 'casados'), (DEFUNCIONES, 'defunciones')):
            code, out, err = run([path])
            self.assertEqual(code, 0, err)
            self.assertIn(f'block {block}', err, path)

    def test_a_block_with_no_rows_is_not_read_as_a_page(self):
        code, out, err = run([CASADAS])
        self.assertEqual(code, 1)
        self.assertEqual(out, '')
        self.assertIn('block casadas holds no rows', err)

    def test_the_site_notice_for_a_block_with_no_indexed_books_is_the_answer(self):
        page = ('<section id="bloque-casadas" data-aviso-cobertura="No hay libros indexados para esos a\u00f1os">'
                '</section>')
        code, out, err = run(['-'], stdin=page)
        self.assertEqual(code, 1)
        self.assertIn('the site answered: No hay libros indexados', err)

    def test_the_page_can_come_from_stdin(self):
        with open(BAUTISMOS, encoding='utf-8') as fh:
            page = fh.read()
        code, out, err = run(['-'], stdin=page)
        self.assertEqual(code, 0, err)
        self.assertIn('Ana Zorvalo Quirell', out)

    def test_a_block_that_fills_its_first_page_says_the_search_may_hold_more(self):
        row = ('<tr class="fila" data-registro-tipo="bautismos" data-registro-id="{i}" data-registro-ano="1851">'
               '<td data-col="Nombre">Ana</td><td data-col="1º Apellido">Zorvalo</td>'
               '<td data-col="Fecha">07-03-1851</td><td data-col="Localidad">Villazul</td></tr>')
        page = ('<section id="bloque-bautismos"><table>'
                + ''.join(row.format(i=i) for i in range(15)) + '</table></section>')
        code, out, err = run(['-'], stdin=page)
        self.assertEqual(code, 0, err)
        self.assertEqual(len(out.strip().splitlines()), 16)   # header plus fifteen rows
        self.assertIn('narrow it', err)

    def test_json_is_the_same_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = os.path.join(tmp, 'rows.json')
            code, _, err = run([BAUTISMOS, '--json', dest])
            self.assertEqual(code, 0, err)
            with open(dest, encoding='utf-8') as fh:
                rows = json.load(fh)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]['source'], 'genae')
        self.assertEqual(rows[0]['provenance'], 'indexed-lead')
        self.assertEqual(rows[0]['url'], '')
        self.assertEqual(rows[1]['phonetic'], True)
        # the shape gwt-genae-act-link reads: an id, a role, events and relatives, not a dictionary of our own
        self.assertTrue(rows[0]['id'].startswith('bautismos-'))
        self.assertEqual(rows[0]['role'], 'bautismos')
        self.assertIn('baptism', rows[0]['events'])
        self.assertEqual([r['role'] for r in rows[0]['relatives']], ['father', 'mother'])

    def test_the_chain_reads_the_json(self):
        import gwt_genae_act_link as L
        with tempfile.TemporaryDirectory() as tmp:
            dest = os.path.join(tmp, 'rows.json')
            self.assertEqual(run([BAUTISMOS, '--json', dest])[0], 0)
            with open(dest, encoding='utf-8') as fh:
                links = [L.link(c) for c in json.load(fh)]
        self.assertEqual(len(links), 2)
        self.assertTrue(all(l['state'] == 'por-confirmar-acta' for l in links))
        self.assertTrue(all(l['link_id'] for l in links))

    def test_only_the_block_asked_for_is_read(self):
        baptism = ('<section id="bloque-bautismos"><table>'
                   '<tr class="fila" data-registro-tipo="bautismos" data-registro-id="1" data-registro-ano="1851">'
                   '<td data-col="Nombre">Ana</td><td data-col="1º Apellido">Zorvalo</td></tr></table></section>')
        burial = ('<section id="bloque-defunciones"><table>'
                  '<tr class="fila" data-registro-tipo="defunciones" data-registro-id="2" data-registro-ano="1860">'
                  '<td data-col="Nombre">Luis</td><td data-col="1º Apellido">Zorvalo</td></tr></table></section>')
        code, out, err = run(['-', '--block', 'defunciones'], stdin=baptism + burial)
        self.assertEqual(code, 0, err)
        self.assertIn('Luis', out)
        self.assertNotIn('Ana', out)                          # the baptism is not read as a burial
        self.assertEqual(len(out.strip().splitlines()), 2)


class Refusals(unittest.TestCase):
    def test_the_search_form_is_not_a_result_page(self):
        code, out, err = run([FORM])
        self.assertEqual(code, 1)
        self.assertEqual(out, '')
        self.assertIn('not a Genae results page', err)

    def test_a_block_the_page_does_not_carry(self):
        code, _, err = run([BAUTISMOS, '--block', 'defunciones'])
        self.assertEqual(code, 1)
        self.assertIn('defunciones', err)

    def test_a_missing_file(self):
        code, _, err = run(['/nonexistent/page.html'])
        self.assertEqual(code, 2)
        self.assertIn('No such file', err)

    def test_an_empty_page(self):
        code, _, err = run(['-'], stdin='   ')
        self.assertEqual(code, 2)
        self.assertIn('empty', err)


class Addresses(unittest.TestCase):
    def test_a_genae_address_is_copied_verbatim(self):
        url = 'https://genae.org/buscar?a1=Zorvalo&a2=Quirell&r=mu&d=1850&h=1855'
        with tempfile.TemporaryDirectory() as tmp:
            dest = os.path.join(tmp, 'rows.json')
            code, _, err = run([BAUTISMOS, '--url', url, '--json', dest])
            self.assertEqual(code, 0, err)
            with open(dest, encoding='utf-8') as fh:
                rows = json.load(fh)
        self.assertEqual({r['url'] for r in rows}, {url})

    def test_an_address_off_the_site_is_named_and_left_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = os.path.join(tmp, 'rows.json')
            code, _, err = run([BAUTISMOS, '--url', 'https://evil.example/buscar', '--json', dest])
            self.assertEqual(code, 0)
            self.assertIn('is not one of genae.org', err)
            with open(dest, encoding='utf-8') as fh:
                rows = json.load(fh)
        self.assertEqual({r['url'] for r in rows}, {''})

    def test_url_problem(self):
        self.assertIsNone(P.url_problem('https://genae.org/buscar?a1=X'))
        for bad in ('http://genae.org/x', 'https://u:p@genae.org/x', 'https://genae.org/a b', 'https://evil.example/x',
                    'ftp://genae.org/x', '', None):
            self.assertTrue(P.url_problem(bad), bad)


class Cells(unittest.TestCase):
    def test_a_cell_keeps_one_line_and_quotes_a_formula(self):
        self.assertEqual(P.cell('  a\tb\nc '), 'a b c')
        self.assertEqual(P.cell('=SUM(A1)'), "'=SUM(A1)")


if __name__ == '__main__':
    unittest.main()
