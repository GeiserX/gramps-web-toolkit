import io, json, os, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
import gwt_vocab as v


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = v.main(argv)
    return code, out.getvalue(), err.getvalue()


class Vocab(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.rows = os.path.join(self.d, 'acts.tsv')
        with open(self.rows, 'w', encoding='utf-8') as f:
            f.write('libro\ttexto\textra\n')
            # alhaja 5x only in A; comun 6x in both; glue words 4x only in A; 1793 is a number
            f.write('Libro A\t' + 'alhaja ' * 5 + 'comun ' * 6 + 'de de de de nacio en 1793\tx\n')
            f.write('Libro B\t' + 'comun ' * 6 + 'sample ' * 4 + 'baptized once\ty\n')

    def test_a_word_only_one_book_uses_is_listed_as_written(self):
        code, out, err = run(['--rows', self.rows])
        self.assertEqual(code, 0)
        self.assertIn('Libro A\talhaja\t5\t0\talhaja', out)
        self.assertIn('2 book(s)', err)

    def test_glue_numbers_and_shared_words_are_never_vocabulary(self):
        _, out, _ = run(['--rows', self.rows])
        self.assertNotIn('\tde\t', out)      # glue, though only A uses it
        self.assertNotIn('\ten\t', out)      # glue
        self.assertNotIn('1793', out)        # a number
        self.assertNotIn('comun', out)       # 6 against 6 is not 3x
        self.assertNotIn('once', out)        # below --min

    def test_below_the_minimum_counts_nothing(self):
        code, out, _ = run(['--rows', self.rows, '--min', '10'])
        self.assertEqual(code, 1)
        self.assertEqual(out, '')

    def test_the_ratio_keeps_words_common_everywhere_out(self):
        with open(self.rows, 'a', encoding='utf-8') as f:
            f.write('Libro B\t' + 'alhaja ' * 2 + '\tz\n')
        _, out, _ = run(['--rows', self.rows])
        self.assertNotIn('alhaja', out)  # 5 in A against 2 elsewhere is less than 3x

    def test_json_shape_and_limit(self):
        code, out, _ = run(['--rows', self.rows, '--json', '--limit', '1'])
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(len(payload['Libro A']), 1)
        self.assertEqual(payload['Libro A'][0]['word'], 'alhaja')
        self.assertEqual(payload['Libro A'][0]['as_written'], 'alhaja')

    def test_most_frequent_first(self):
        with open(self.rows, 'w', encoding='utf-8') as f:
            f.write('libro\ttexto\n')
            f.write('Libro A\t' + 'raro ' * 5 + 'frecuente ' * 9 + '\n')
        _, out, _ = run(['--rows', self.rows])
        words = [l.split('\t')[1] for l in out.splitlines()]
        self.assertEqual(words, ['frecuente', 'raro'])

    def test_a_bom_on_a_saved_sheet_is_not_part_of_the_first_column(self):
        raw = open(self.rows, 'rb').read()
        open(self.rows, 'wb').write(b'\xef\xbb\xbf' + raw)
        code, out, _ = run(['--rows', self.rows])
        self.assertEqual(code, 0)
        self.assertIn('Libro A\talhaja', out)

    def test_a_file_without_both_columns_is_refused(self):
        bad = os.path.join(self.d, 'bad.tsv')
        open(bad, 'w').write('foo\tbar\n1\t2\n')
        code, out, err = run(['--rows', bad])
        self.assertEqual(code, 2)
        self.assertEqual(out, '')
        self.assertIn('book column', err)
        code, _, _ = run(['--rows', os.path.join(self.d, 'missing.tsv')])
        self.assertEqual(code, 2)


if __name__ == '__main__':
    unittest.main()
