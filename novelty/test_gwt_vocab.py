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

    def test_english_and_french_stop_words_are_loaded_from_locales(self):
        self.assertEqual(v.tokens('and in of the to pour dans les alhaja'), [('alhaja', 'alhaja')])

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

class Scribes(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.rows = os.path.join(self.d, 'acts.tsv')

    def write(self, books):
        # books: {book: [(image, [words]), ...]}; every word written twice so it is a habit
        with open(self.rows, 'w', encoding='utf-8') as f:
            f.write('libro\tvista\ttexto\n')
            for book, acts in books.items():
                for image, words in acts:
                    f.write(f'{book}\t{image}\t' + ' '.join(w + ' ' + w for w in words) + '\n')

    def write_texts(self, books):
        # books: {book: [(image, text), ...]}; the text of each act, verbatim
        with open(self.rows, 'w', encoding='utf-8') as f:
            f.write('libro\tvista\ttexto\n')
            for book, acts in books.items():
                for image, text in acts:
                    f.write(f'{book}\t{image}\t{text}\n')

    def test_a_change_of_hand_is_flagged_at_the_first_new_image(self):
        old_hand = [('bautice', 'hija', 'legitima', 'padrinos')] * 6
        new_hand = [('sepulte', 'cuerpo', 'difunta', 'velacion')] * 6
        acts = [(str(i + 1), w) for i, w in enumerate(old_hand + new_hand)]
        self.write({'Libro A': acts})
        code, out, err = run(['scribes', '--rows', self.rows, '--window', '3'])
        self.assertEqual(code, 0)
        line = out.strip().splitlines()[0]
        self.assertTrue(line.startswith('Libro A\t7\t1.00\t'), line)
        self.assertIn('bautice', line)
        self.assertIn('sepulte', line)
        self.assertIn('1 boundary', err)

    def test_one_change_flags_one_boundary_not_a_run(self):
        old_hand = [('bautice', 'hija')] * 5
        new_hand = [('sepulte', 'cuerpo')] * 5
        acts = [(str(i + 1), w) for i, w in enumerate(old_hand + new_hand)]
        self.write({'Libro A': acts})
        _, out, _ = run(['scribes', '--rows', self.rows, '--window', '3'])
        self.assertEqual(len(out.strip().splitlines()), 1)

    def test_a_steady_hand_flags_nothing(self):
        acts = [(str(i + 1), ['bautice', 'hija']) for i in range(10)]
        self.write({'Libro A': acts})
        code, out, _ = run(['scribes', '--rows', self.rows, '--window', '3'])
        self.assertEqual(code, 1)
        self.assertEqual(out.strip(), '')

    def test_a_book_with_too_few_acts_is_skipped(self):
        acts = [(str(i + 1), ['bautice']) for i in range(4)]
        self.write({'Libro A': acts})
        code, _, err = run(['scribes', '--rows', self.rows, '--window', '8'])
        self.assertEqual(code, 1)
        self.assertIn('skipped', err)

    def test_images_sort_by_number_not_by_name(self):
        acts = [(str(i), ['bautice', 'hija']) for i in (1, 2, 3, 10, 20, 30)]
        self.write({'Libro A': acts})
        code, _, _ = run(['scribes', '--rows', self.rows, '--window', '3'])
        self.assertEqual(code, 1)   # '10' must not sort before '2'

    def test_a_word_used_once_in_the_whole_window_is_not_a_habit(self):
        base = 'bautice bautice hija hija'
        acts = [(str(i + 1), base) for i in range(9)]
        acts[4] = ('5', base + ' apellidoraro')
        self.write_texts({'Libro A': acts})
        code, out, _ = run(['scribes', '--rows', self.rows, '--window', '3'])
        self.assertEqual(code, 1)   # apellidoraro appears once in every window: not a habit
        self.assertEqual(out.strip(), '')

    def test_a_word_used_twice_in_the_window_is_a_habit(self):
        before = 'bautice bautice hija hija padrinos'
        plain = 'bautice bautice hija hija'
        acts = [('1', before), ('2', before), ('3', plain), ('4', plain), ('5', plain), ('6', plain)]
        self.write_texts({'Libro A': acts})
        code, out, _ = run(['scribes', '--rows', self.rows, '--window', '3', '--min-dist', '0.3'])
        self.assertEqual(code, 0)
        self.assertIn('padrinos', out)   # two occurrences in the window make a habit

    def test_a_window_without_habits_flags_nothing(self):
        acts = [(str(i + 1), f'palabra{i}a palabra{i}b') for i in range(20)]
        self.write_texts({'Libro A': acts})
        code, out, _ = run(['scribes', '--rows', self.rows, '--window', '3'])
        self.assertEqual(code, 1)   # every word unique: no habits, no evidence of a change
        self.assertEqual(out.strip(), '')

    def test_a_sheet_without_an_image_column_is_refused(self):
        with open(self.rows, 'w', encoding='utf-8') as f:
            f.write('libro\ttexto\nA\tbautice bautice\n')
        code, _, err = run(['scribes', '--rows', self.rows])
        self.assertEqual(code, 2)
        self.assertIn('image column', err)
        code, _, _ = run(['scribes', '--rows', os.path.join(self.d, 'none.tsv')])
        self.assertEqual(code, 2)



class NegativeOptions(unittest.TestCase):
    def test_negative_min_ratio_and_limit_are_refused(self):
        for argv, opt in ((['--rows', 'x.tsv', '--min', '-1'], '--min'),
                          (['--rows', 'x.tsv', '--ratio', '-0.5'], '--ratio'),
                          (['--rows', 'x.tsv', '--limit', '-2'], '--limit')):
            with self.assertRaises(SystemExit) as ctx:
                v.main(argv)
            self.assertEqual(ctx.exception.code, 2, argv)

    def test_scribes_window_show_and_min_dist_bounds(self):
        for argv in (['scribes', '--rows', 'x.tsv', '--window', '0'],
                     ['scribes', '--rows', 'x.tsv', '--show', '-1'],
                     ['scribes', '--rows', 'x.tsv', '--min-dist', '1.5']):
            with self.assertRaises(SystemExit) as ctx:
                v.main(argv)
            self.assertEqual(ctx.exception.code, 2, argv)


class Input(unittest.TestCase):
    def test_a_decomposed_accent_does_not_split_a_word(self):
        import unicodedata
        composed = 'z\u00f3rvexa'
        self.assertEqual(v.tokens(unicodedata.normalize('NFD', composed)), [('zorvexa', composed)])

    def test_a_short_row_is_refused_with_its_number_and_a_blank_line_is_skipped(self):
        d = tempfile.mkdtemp()
        p = os.path.join(d, 'acts.tsv')
        with open(p, 'w', encoding='utf-8') as f:
            f.write('libro\tvista\ttexto\nA\t1\tbautice bautice\n\nB\t2\n')
        for argv in (['--rows', p], ['scribes', '--rows', p]):
            code, out, err = run(argv)
            self.assertEqual((code, out), (2, ''), argv)
            self.assertIn('row 4', err)
        with open(p, 'w', encoding='utf-8') as f:
            f.write('libro\tvista\ttexto\nA\t1\tbautice bautice\n\n   \n')
        self.assertEqual(v.read_rows(p), [('A', 'bautice bautice')])
        self.assertEqual(v.read_acts(p), [('A', '1', 'bautice bautice')])


if __name__ == '__main__':
    unittest.main()
