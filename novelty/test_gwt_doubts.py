import io, os, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
import gwt_doubts as d


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = d.main(argv)
    return code, out.getvalue(), err.getvalue()


class Doubts(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.rows = os.path.join(self.dir, 'acts.tsv')
        self.outdir = os.path.join(self.dir, 'review')
        with open(self.rows, 'w', encoding='utf-8') as f:
            f.write('vista\tfecha\tlibro\ttexto\textra\n')
            f.write('0042\t12 mars 1793\tLibro A\tbautice a Maria alh_ja tevar hija de luis y de ana lopez\tx\n')
            f.write('0042\t\tLibro A\tsepultura de Pedro Garci? anciano vecino del lugar\ty\n')
            f.write('0043\t1 avril 1793\tLibro A\tbautice a Juan tevar hijo de luis y de ana lopez\tz\n')

    def test_a_view_with_doubts_gets_a_sheet_with_only_its_marks(self):
        code, out, err = run(['--rows', self.rows, '--outdir', self.outdir])
        self.assertEqual(code, 0)
        self.assertIn('0042\t2\t2\t0042.txt', out)
        self.assertIn('2 doubtful word(s) in 1 image(s)', err)
        sheet = open(os.path.join(self.outdir, '0042.txt'), encoding='utf-8').read()
        self.assertIn('vista: 0042', sheet)
        self.assertIn('libro: Libro A', sheet)
        self.assertIn('acta (12 mars 1793):', sheet)
        self.assertIn('alh_ja\talh_ja\t12 mars 1793\tbautice a Maria alh_ja tevar hija', sheet)
        self.assertIn('Garci?\tGarci\t\tsepultura de Pedro Garci? anciano vecino', sheet)

    def test_a_clean_view_gets_no_sheet(self):
        run(['--rows', self.rows, '--outdir', self.outdir])
        self.assertFalse(os.path.exists(os.path.join(self.outdir, '0043.txt')))

    def test_context_is_cut_at_the_act_edges(self):
        code, _, _ = run(['--rows', self.rows, '--outdir', self.outdir, '--context', '2'])
        self.assertEqual(code, 0)
        sheet = open(os.path.join(self.outdir, '0042.txt'), encoding='utf-8').read()
        self.assertIn('alh_ja\talh_ja\t12 mars 1793\ta Maria alh_ja tevar hija', sheet)

    def test_no_doubts_anywhere_is_exit_1_and_no_files(self):
        with open(self.rows, 'w', encoding='utf-8') as f:
            f.write('vista\ttexto\n0043\tbautice a Juan tevar\n')
        code, out, _ = run(['--rows', self.rows, '--outdir', self.outdir])
        self.assertEqual(code, 1)
        self.assertNotIn('0043.txt', out)
        self.assertFalse(os.path.exists(os.path.join(self.outdir, '0043.txt')))

    def test_a_row_without_image_or_text_is_skipped(self):
        with open(self.rows, 'a', encoding='utf-8') as f:
            f.write('\t\tLibro A\talh_ja suelta sin vista\n')
            f.write('0044\t\tLibro A\t\n')
        code, out, _ = run(['--rows', self.rows, '--outdir', self.outdir])
        self.assertEqual(code, 0)
        self.assertNotIn('0044', out)
        self.assertFalse(os.path.exists(os.path.join(self.outdir, 'sin_vista.txt')))

    def test_an_image_name_becomes_a_safe_file_name(self):
        with open(self.rows, 'w', encoding='utf-8') as f:
            f.write('vista\ttexto\nvue 12/34\talh_ja\n')
        code, out, _ = run(['--rows', self.rows, '--outdir', self.outdir])
        self.assertEqual(code, 0)
        self.assertIn('vue_12_34.txt', out)

    def test_a_bom_on_a_saved_sheet_is_not_part_of_the_first_column(self):
        raw = open(self.rows, 'rb').read()
        open(self.rows, 'wb').write(b'\xef\xbb\xbf' + raw)
        code, out, _ = run(['--rows', self.rows, '--outdir', self.outdir])
        self.assertEqual(code, 0)
        self.assertIn('0042.txt', out)

    def test_two_views_that_clean_to_the_same_file_name_both_keep_their_sheet(self):
        with open(self.rows, 'w', encoding='utf-8') as f:
            f.write('vista\ttexto\n')
            f.write('vue 1/2\talh_ja\n')
            f.write('vue_1_2\tGarci?\n')
            f.write('vue  1/2\tT_var\n')  # two spaces and a slash clean to the same name
        code, out, _ = run(['--rows', self.rows, '--outdir', self.outdir])
        self.assertEqual(code, 0)
        files = sorted(os.listdir(self.outdir))
        self.assertEqual(files, ['vue_1_2-2.txt', 'vue_1_2-3.txt', 'vue_1_2.txt'])
        sheets = {f: open(os.path.join(self.outdir, f), encoding='utf-8').read() for f in files}
        self.assertTrue(any('alh_ja' in s for s in sheets.values()))
        self.assertTrue(any('Garci?' in s for s in sheets.values()))
        self.assertTrue(any('T_var' in s for s in sheets.values()))
        self.assertEqual(len([l for l in out.splitlines() if l.endswith('.txt')]), 3)

    def test_a_file_without_both_columns_is_refused(self):
        bad = os.path.join(self.dir, 'bad.tsv')
        open(bad, 'w').write('foo\tbar\n1\t2\n')
        code, out, err = run(['--rows', bad, '--outdir', self.outdir])
        self.assertEqual(code, 2)
        self.assertEqual(out, '')
        self.assertIn('image column', err)
        code, _, _ = run(['--rows', os.path.join(self.dir, 'missing.tsv'), '--outdir', self.outdir])
        self.assertEqual(code, 2)


if __name__ == '__main__':
    unittest.main()
