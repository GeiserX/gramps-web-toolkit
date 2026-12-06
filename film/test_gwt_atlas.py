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

if __name__ == '__main__':
    unittest.main()
