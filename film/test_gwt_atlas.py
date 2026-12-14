import io, json, os, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
from gwt_atlas import main

ATLAS = """film\titem\timagen_desde\timagen_hasta\tanio_desde\tanio_hasta\tnota
4E999/1\tguardas\t1\t2\t1696\t1696\tguardas del volumen
4E999/1\tlivret 1696\t3\t18\t1696\t1696\tportada 0003
4E999/1\tlivret 1697\t19\t26\t1697\t1697\tportada 0019
4E999/2\tBMS anuales\t1\t87\t1747\t1757\tregistros anuales; tope por confirmar
"""

def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()

class Atlas(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, 'atlas.tsv')
        with open(self.path, 'w', encoding='utf-8') as fh:
            fh.write(ATLAS)

    def test_film_lists_its_stretches_in_image_order(self):
        code, out, _ = run([self.path, '--film', '4E999/1'])
        self.assertEqual(code, 0)
        self.assertLess(out.index('livret 1696'), out.index('livret 1697'))
        self.assertNotIn('4E999/2', out.split('4E999/2')[0] or '')
        self.assertNotIn('BMS anuales', out)

    def test_year_locates_the_stretch(self):
        code, out, _ = run([self.path, '--film', '4E999/1', '--anio', '1697'])
        self.assertEqual((code, out.strip()), (0, '19-26\tlivret 1697\t1697-1697\tportada 0019'))

    def test_year_at_the_range_edge_counts(self):
        code, out, _ = run([self.path, '--film', '4E999/2', '--anio', '1757'])
        self.assertEqual(code, 0)
        self.assertIn('por confirmar', out)  # an unverified bound stays visible

    def test_year_outside_every_stretch(self):
        code, out, _ = run([self.path, '--film', '4E999/1', '--anio', '1800'])
        self.assertEqual((code, out), (1, ''))

    def test_unknown_film(self):
        code, out, _ = run([self.path, '--film', 'ZZZZ'])
        self.assertEqual((code, out), (1, ''))

    def test_json(self):
        code, out, _ = run([self.path, '--film', '4E999/1', '--anio', '1696', '--json'])
        rows = json.loads(out)
        self.assertEqual(len(rows), 2)  # guardas and livret 1696 both cover 1696
        self.assertEqual(rows[0]['item'], 'guardas')

    def test_missing_file_and_column(self):
        code, _, err = run([os.path.join(self.dir, 'no.tsv'), '--film', 'x'])
        self.assertEqual((code, 'no such file' in err), (2, True))
        bad = os.path.join(self.dir, 'bad.tsv')
        with open(bad, 'w', encoding='utf-8') as fh:
            fh.write('film\titem\na\tb\n')
        code, _, err = run([bad, '--film', 'x'])
        self.assertEqual(code, 2)
        self.assertIn('imagen_desde', err)

REGISTROS = """parroquia\ttipo\tanios_desde\tanios_hasta\tcote\tark\tvistas
Saint-Étienne-Test\tBMS\t1650\t1700\tXX/1/01\tarkaaaaaaaaa\t300
Saint-Étienne-Test\tBMS\t1701\t1750\tXX/1/02\tarkbbbbbbbbb\t250
Saint-Étienne-Test\tétat civil\t1793\t1802\tXX/2/01\tarkccccccccc\t120
Notre-Dame-Test\tBMS\t1650\t1750\tXX/3/01\tarkddddddddd\t90
"""


class Parroquia(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, 'registros.tsv')
        with open(self.path, 'w', encoding='utf-8') as fh:
            fh.write(REGISTROS)

    def test_lists_the_registers_of_one_parish_in_year_order(self):
        code, out, _ = run([self.path, '--parroquia', 'saint etienne test'])  # accents and hyphens ignored
        self.assertEqual(code, 0)
        lines = out.splitlines()
        self.assertEqual(len(lines), 3)
        self.assertLess(out.index('XX/1/01'), out.index('XX/1/02'))
        self.assertNotIn('XX/3/01', out)
        self.assertEqual(lines[0], 'BMS\t1650-1700\tXX/1/01\tarkaaaaaaaaa\t300')

    def test_tipo_narrows_it(self):
        code, out, _ = run([self.path, '--parroquia', 'Saint-Étienne-Test', '--tipo', 'etat civil'])
        self.assertEqual(code, 0)
        self.assertEqual(out.count('\n'), 1)
        self.assertIn('XX/2/01', out)

    def test_anio_keeps_the_registers_that_hold_the_year_edges_included(self):
        for year, cotes in ((1700, ['XX/1/01']), (1701, ['XX/1/02']), (1750, ['XX/1/02']), (1751, [])):
            code, out, _ = run([self.path, '--parroquia', 'Saint-Étienne-Test', '--anio', str(year)])
            self.assertEqual([c for c in ('XX/1/01', 'XX/1/02') if c in out], cotes, year)
            self.assertEqual(code, 0 if cotes else 1)

    def test_unknown_parish_exits_1(self):
        self.assertEqual(run([self.path, '--parroquia', 'Nowhere'])[:2], (1, ''))

    def test_a_missing_column_exits_2_and_names_it(self):
        bad = os.path.join(self.dir, 'bad.tsv')
        with open(bad, 'w', encoding='utf-8') as fh:
            fh.write('parroquia\ttipo\na\tb\n')
        code, _, err = run([bad, '--parroquia', 'a'])
        self.assertEqual(code, 2)
        self.assertIn('cote', err)

    def test_json(self):
        code, out, _ = run([self.path, '--parroquia', 'Notre-Dame-Test', '--json'])
        self.assertEqual(json.loads(out)[0]['cote'], 'XX/3/01')

    def test_film_and_parroquia_are_exclusive_and_one_is_needed(self):
        with self.assertRaises(SystemExit):
            run([self.path])
        with self.assertRaises(SystemExit):
            run([self.path, '--film', 'x', '--parroquia', 'y'])
        with self.assertRaises(SystemExit):
            run([self.path, '--film', 'x', '--tipo', 'BMS'])


ACCESO_TSV = """parroquia\ttipo\tanios_desde\tanios_hasta\tcote\tark\tvistas\tacceso\tdgs\tfecha
Saint-Test\tBMS\t1650\t1700\tXX/1\tarka\t300\tlegible\t000000042\t2026-01-05
Saint-Test\tBMS\t1701\t1750\tXX/2\tarkb\t250\trestringida\t000000043\t2026-01-06
Saint-Test\tBMS\t1751\t1790\tXX/3\tarkc\t200\tbloqueada\t\t
Other-Test\tBMS\t1650\t1750\tXX/4\tarkd\t90\tlegible\t000000044\t2026-01-07
"""


class Acceso(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, 'registros.tsv')
        with open(self.path, 'w', encoding='utf-8') as fh:
            fh.write(ACCESO_TSV)

    def test_columns_present_are_printed_after_the_usual_ones(self):
        _, out, _ = run([self.path, '--parroquia', 'Saint-Test'])
        first = out.splitlines()[0].split('\t')
        self.assertEqual(first[5:], ['legible', '000000042', '2026-01-05'])

    def test_an_empty_cell_prints_empty(self):
        _, out, _ = run([self.path, '--parroquia', 'Saint-Test'])
        self.assertEqual(out.splitlines()[2].split('\t')[5:], ['bloqueada', '', ''])

    def test_acceso_keeps_only_that_access(self):
        code, out, _ = run([self.path, '--parroquia', 'Saint-Test', '--acceso', 'restringida'])
        self.assertEqual(code, 0)
        self.assertEqual(len(out.splitlines()), 1)
        self.assertIn('XX/2', out)

    def test_acceso_with_no_match_exits_1(self):
        self.assertEqual(run([self.path, '--parroquia', 'Other-Test', '--acceso', 'bloqueada'])[:2], (1, ''))

    def test_acceso_goes_with_the_other_filters(self):
        _, out, _ = run([self.path, '--parroquia', 'Saint-Test', '--acceso', 'legible', '--anio', '1720'])
        self.assertEqual(out, '')

    def test_acceso_filter_without_the_column_exits_2(self):
        old = os.path.join(self.dir, 'old.tsv')
        with open(old, 'w', encoding='utf-8') as fh:
            fh.write(REGISTROS)
        code, _, err = run([old, '--parroquia', 'Saint-Étienne-Test', '--acceso', 'legible'])
        self.assertEqual(code, 2)
        self.assertIn('acceso', err)

    def test_a_file_without_the_new_columns_prints_as_before(self):
        old = os.path.join(self.dir, 'old.tsv')
        with open(old, 'w', encoding='utf-8') as fh:
            fh.write(REGISTROS)
        _, out, _ = run([old, '--parroquia', 'Notre-Dame-Test'])
        self.assertEqual(len(out.strip().split('\t')), 5)

    def test_an_unknown_access_word_is_refused(self):
        with self.assertRaises(SystemExit):
            run([self.path, '--parroquia', 'Saint-Test', '--acceso', 'abierta'])

    def test_acceso_goes_with_parroquia(self):
        with self.assertRaises(SystemExit):
            run([self.path, '--film', 'x', '--acceso', 'legible'])

    def test_json_carries_the_extra_columns(self):
        _, out, _ = run([self.path, '--parroquia', 'Saint-Test', '--acceso', 'legible', '--json'])
        self.assertEqual(json.loads(out)[0]['dgs'], '000000042')


if __name__ == '__main__':
    unittest.main()


def test_unreadable_tsv_is_an_input_error_without_a_partial_report(tmp_path):
    malformed = tmp_path / 'fixture.tsv'
    malformed.write_bytes(ATLAS.encode() + bytes([255]))
    for path, diagnostic in ((malformed, 'input is not UTF-8'), (tmp_path, 'could not read input')):
        for mode, query in (('--film', 'DEMO'), ('--parroquia', 'Exemple')):
            code, out, err = run([str(path), mode, query, '--json'])
            assert (code, out) == (2, '')
            assert diagnostic in err
            assert str(path) not in err


def test_incomplete_tsv_is_rejected_before_filtering(tmp_path):
    path = tmp_path / 'local-fixture.tsv'
    for valid, mode, matched in ((ATLAS, '--film', '4E999/1'), (REGISTROS, '--parroquia', 'Saint-Étienne-Test')):
        header = valid.splitlines()[0]
        for content in (None, header + '\n', 'other\nvalue\n', valid + 'DEMO\n', valid + '\t'.join([''] * len(header.split('\t'))) + '\n'):
            if content is None:
                path.unlink(missing_ok=True)
            else:
                path.write_text(content, encoding='utf-8')
            for query in (matched, 'NO-MATCH'):
                code, out, err = run([str(path), mode, query, '--json'])
                assert (code, out) == (2, '')
                assert err and str(path) not in err


def test_blank_or_trailing_omitted_optional_cells_remain_usable(tmp_path):
    path = tmp_path / 'fixture.tsv'
    path.write_text(ATLAS + 'DEMO\tTramo\t1\t2\t1800\t1800\n', encoding='utf-8')
    code, out, err = run([str(path), '--film', 'DEMO'])
    assert (code, out.strip(), err) == (0, '1-2\tTramo\t1800-1800', '')
    header, first = REGISTROS.splitlines()[:2]
    path.write_text(header + '\tacceso\tdgs\tfecha\n' + first + '\t\n', encoding='utf-8')
    code, out, err = run([str(path), '--parroquia', 'Saint-Étienne-Test'])
    assert code == 0 and not err and out.rstrip('\n').endswith('\t\t\t')


def test_incomplete_atlas_row_names_its_physical_start_after_blank_and_multiline_note(tmp_path):
    path = tmp_path / 'private-fixture.tsv'
    header = ATLAS.splitlines()[0]
    path.write_text(header + '\n\nDEMO\tBlock\t1\t2\t1800\t1800\t"first\nsecond"\n'
                    '\nOTHER\t\t3\t4\t1801\t1801\t"third\nfourth"\n')
    assert run([str(path), '--film', 'DEMO', '--json']) == (
        2, '', 'gwt-atlas: line 6: missing required value(s): item\n')


def test_short_register_row_names_only_the_required_columns_not_values(tmp_path):
    path = tmp_path / 'private-fixture.tsv'
    header, first = REGISTROS.splitlines()[:2]
    path.write_text(header + '\r\n' + first + '\r\n\r\nDEMO\tBMS\r\n')
    assert run([str(path), '--parroquia', 'NO-MATCH']) == (
        2, '', 'gwt-atlas: line 4: missing required value(s): anios_desde, anios_hasta, cote, ark, vistas\n')


def test_film_invalid_intervals_refuse_whole_file_before_filtering(tmp_path):
    path = tmp_path / 'private-fixture.tsv'
    for fields, column in ((('60', '50', '1800', '1810'), 'image interval'),
                           (('70', '80', '1810', '1800'), 'year interval'),
                           (('uno', '80', '1800', '1810'), 'image interval'),
                           (('0', '80', '1800', '1810'), 'image interval'),
                           (('70', '80', 'circa 1800', '1810'), 'year interval')):
        path.write_text(ATLAS + '\t'.join(('OTHER', 'Block', *fields, 'secret-note')) + '\n')
        for options in ([], ['--anio', '1696', '--json']):
            assert run([str(path), '--film', '4E999/1', *options]) == (
                2, '', f'gwt-atlas: line 6: invalid {column}\n')


def test_film_single_view_shared_year_and_original_output_survive(tmp_path):
    path = tmp_path / 'fixture.tsv'
    header = ATLAS.splitlines()[0]
    path.write_text(header + '\nFICT\tBlock B\t2\t2\t1800\t1805\tpor confirmar\n'
                    'FICT\tBlock A\t1\t1\t1799\t1800\t\n')
    assert run([str(path), '--film', 'FICT', '--anio', '1800']) == (
        0, '1-1\tBlock A\t1799-1800\n2-2\tBlock B\t1800-1805\tpor confirmar\n', '')
    assert run([str(path), '--film', 'FICT', '--anio', '1806']) == (1, '', '')
