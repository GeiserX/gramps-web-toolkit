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
            f.write('0042\t12 mars 1793\tLibro A\tbautice a Maria alh_ja zorvalo hija de luis y de ana lopez\tx\n')
            f.write('0042\t\tLibro A\tsepultura de Pedro Garci? anciano vecino del lugar\ty\n')
            f.write('0043\t1 avril 1793\tLibro A\tbautice a Juan zorvalo hijo de luis y de ana lopez\tz\n')

    def test_a_view_with_doubts_gets_a_sheet_with_only_its_marks(self):
        code, out, err = run(['--rows', self.rows, '--outdir', self.outdir])
        self.assertEqual(code, 0)
        self.assertIn('0042\t2\t2\t0042.txt', out)
        self.assertIn('2 doubtful word(s) in 1 image(s)', err)
        sheet = open(os.path.join(self.outdir, '0042.txt'), encoding='utf-8').read()
        self.assertIn('vista: 0042', sheet)
        self.assertIn('libro: Libro A', sheet)
        self.assertIn('acta (12 mars 1793):', sheet)
        self.assertIn('alh_ja\talh_ja\t12 mars 1793\tbautice a Maria alh_ja zorvalo hija', sheet)
        self.assertIn('Garci?\tGarci\t\tsepultura de Pedro Garci? anciano vecino', sheet)

    def test_review_sheet_does_not_overwrite_source(self):
        os.mkdir(self.outdir)
        target = os.path.join(self.outdir, '0042.txt')
        os.link(self.rows, target)
        before = open(self.rows, 'rb').read()
        self.assertEqual(run(['--rows', self.rows, '--outdir', self.outdir])[0], 2)
        self.assertEqual(open(self.rows, 'rb').read(), before)

    def test_a_clean_view_gets_no_sheet(self):
        run(['--rows', self.rows, '--outdir', self.outdir])
        self.assertFalse(os.path.exists(os.path.join(self.outdir, '0043.txt')))

    def test_context_is_cut_at_the_act_edges(self):
        code, _, _ = run(['--rows', self.rows, '--outdir', self.outdir, '--context', '2'])
        self.assertEqual(code, 0)
        sheet = open(os.path.join(self.outdir, '0042.txt'), encoding='utf-8').read()
        self.assertIn('alh_ja\talh_ja\t12 mars 1793\ta Maria alh_ja zorvalo hija', sheet)

    def test_no_doubts_anywhere_is_exit_1_and_no_files(self):
        with open(self.rows, 'w', encoding='utf-8') as f:
            f.write('vista\ttexto\n0043\tbautice a Juan zorvalo\n')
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
        code, _, err = run(['--rows', bad, '--outdir', self.outdir])
        self.assertEqual(code, 2)
        self.assertIn('image column and a text column', err)
        code, _, _ = run(['--rows', os.path.join(self.dir, 'missing.tsv'), '--outdir', self.outdir])
        self.assertEqual(code, 2)


class Resolve(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.rows = os.path.join(self.dir, 'acts.tsv')
        self.out = os.path.join(self.dir, 'resolved.tsv')
        self.fixes = os.path.join(self.dir, 'fixes.tsv')
        with open(self.rows, 'w', encoding='utf-8') as f:
            f.write('vista\tfecha\ttexto\tnota\n')
            f.write('0042\t12 mars 1793\tbautice a Maria alh_ja zorvalo hija de alh_ja luis\tuna nota\n')
            f.write('0042\t\tsepultura de Pedro Garci? anciano\t\n')
            f.write('0043\t1 avril 1793\tbautice a Juan zorvalo hijo de luis\t\n')
        with open(self.fixes, 'w', encoding='utf-8') as f:
            f.write('vista\tpalabra\tcorreccion\n')
            f.write('0042\talh_ja\talhaja\n')

    def test_a_correction_replaces_every_occurrence_and_keeps_the_original(self):
        code, out, _ = run(['resolve', '--rows', self.rows, '--fixes', self.fixes, '--out', self.out])
        self.assertEqual(code, 0)
        self.assertIn('0042\talh_ja\talhaja\t2', out)
        resolved = open(self.out, encoding='utf-8').read()
        self.assertIn('bautice a Maria alhaja (antes: alh_ja) zorvalo hija de alhaja (antes: alh_ja) luis', resolved)
        self.assertIn('sepultura de Pedro Garci? anciano', resolved)   # no correction: still marked
        self.assertIn('una nota', resolved)                            # the other columns survive
        original = open(self.rows, encoding='utf-8').read()
        self.assertIn('alh_ja zorvalo hija de alh_ja luis', original)    # the original sheet is untouched

    def test_a_corrected_word_is_no_longer_a_doubt_but_the_rest_stay(self):
        run(['resolve', '--rows', self.rows, '--fixes', self.fixes, '--out', self.out])
        code, _, _ = run(['--rows', self.out, '--outdir', os.path.join(self.dir, 'review')])
        self.assertEqual(code, 0)
        sheet = open(os.path.join(self.dir, 'review', '0042.txt'), encoding='utf-8').read()
        self.assertNotIn('alh_ja\t', sheet)
        self.assertIn('Garci?\tGarci\t', sheet)

    def test_a_correction_matching_no_marked_word_is_an_error_and_writes_nothing(self):
        with open(self.fixes, 'a', encoding='utf-8') as f:
            f.write('0042\tInexistente?\talgo\n')
        code, _, err = run(['resolve', '--rows', self.rows, '--fixes', self.fixes, '--out', self.out])
        self.assertEqual(code, 2)
        self.assertIn('Inexistente?', err)
        self.assertFalse(os.path.exists(self.out))

    def test_a_correction_matching_a_word_nobody_doubted_is_an_error(self):
        with open(self.fixes, 'w', encoding='utf-8') as f:
            f.write('vista\tpalabra\tcorreccion\n0042\tzorvalo\tZorvalo\n')
        code, _, err = run(['resolve', '--rows', self.rows, '--fixes', self.fixes, '--out', self.out])
        self.assertEqual(code, 2)
        self.assertIn('zorvalo', err)
        self.assertFalse(os.path.exists(self.out))

    def test_a_correction_for_an_unknown_image_is_an_error(self):
        with open(self.fixes, 'w', encoding='utf-8') as f:
            f.write('vista\tpalabra\tcorreccion\n9999\talh_ja\talhaja\n')
        code, _, _ = run(['resolve', '--rows', self.rows, '--fixes', self.fixes, '--out', self.out])
        self.assertEqual(code, 2)

    def test_out_may_not_be_the_sheet_itself(self):
        code, _, err = run(['resolve', '--rows', self.rows, '--fixes', self.fixes, '--out', self.rows])
        self.assertEqual(code, 2)
        self.assertIn('must not be the sheet itself', err)
        self.assertIn('alh_ja', open(self.rows, encoding='utf-8').read())

    def test_resolve_refuses_aliases_of_both_inputs(self):
        for source in (self.rows, self.fixes):
            original = open(source, 'rb').read()
            for link in (os.link, os.symlink):
                link(source, self.out)
                code, _, _ = run(['resolve', '--rows', self.rows, '--fixes', self.fixes, '--out', self.out])
                self.assertEqual(code, 2)
                self.assertEqual(open(source, 'rb').read(), original)
                os.unlink(self.out)

    def test_question_mark_can_be_corrected_using_the_word_from_the_review(self):
        token = d.doubts_in('de (Garci?), vecino', 2)[0][0]
        self.assertEqual(token, 'Garci?')
        self.assertEqual(d.fix_text('de (Garci?), vecino', token, 'Garcia'),
                         ('de (Garcia), (antes: Garci?) vecino', 1))
        with open(self.fixes, 'a') as f:
            f.write('0042\tGarci?\tGarcia\n')
        self.assertEqual(run(['resolve', '--rows', self.rows, '--fixes', self.fixes, '--out', self.out])[0], 0)
        self.assertIn('Pedro Garcia (antes: Garci?) anciano', open(self.out).read())

    def test_incomplete_correction_is_not_silently_lost(self):
        with open(self.fixes, 'a') as f:
            f.write('0042\tGarci?\t\n')
        self.assertEqual(run(['resolve', '--rows', self.rows, '--fixes', self.fixes, '--out', self.out])[0], 2)
        self.assertFalse(os.path.exists(self.out))

    def test_edge_punctuation_stays_with_the_word(self):
        with open(self.rows, 'w', encoding='utf-8') as f:
            f.write('vista\ttexto\n0042\thija de T_var, vecina\n')
        with open(self.fixes, 'w', encoding='utf-8') as f:
            f.write('vista\tpalabra\tcorreccion\n0042\tT_var\tZorvalo\n')
        code, _, _ = run(['resolve', '--rows', self.rows, '--fixes', self.fixes, '--out', self.out])
        self.assertEqual(code, 0)
        self.assertIn('hija de Zorvalo, (antes: T_var) vecina', open(self.out, encoding='utf-8').read())

    def test_a_second_resolve_over_the_resolved_sheet_changes_nothing(self):
        run(['resolve', '--rows', self.rows, '--fixes', self.fixes, '--out', self.out])
        second = os.path.join(self.dir, 'second.tsv')
        code, _, err = run(['resolve', '--rows', self.out, '--fixes', self.fixes, '--out', second])
        self.assertEqual(code, 2)                     # the correction is already applied: no doubt matches
        self.assertIn('alh_ja', err)
        self.assertFalse(os.path.exists(second))
        resolved = open(self.out, encoding='utf-8').read()
        self.assertEqual(resolved.count('(antes: alh_ja)'), 2)   # the notes are intact, not nested

    def test_the_spacing_of_the_act_is_kept(self):
        with open(self.rows, 'w', encoding='utf-8') as f:
            f.write('vista\ttexto\n0042\thija de  T_var,   vecina\n')
        with open(self.fixes, 'w', encoding='utf-8') as f:
            f.write('vista\tpalabra\tcorreccion\n0042\tT_var\tZorvalo\n')
        code, _, _ = run(['resolve', '--rows', self.rows, '--fixes', self.fixes, '--out', self.out])
        self.assertEqual(code, 0)
        self.assertIn('hija de  Zorvalo, (antes: T_var)   vecina', open(self.out, encoding='utf-8').read())

    def test_a_parenthesis_inside_the_original_stays_inside_its_note(self):
        text, n = d.fix_text('hija de al(h)_ja vecina', 'al(h)_ja', 'alhaja')
        self.assertEqual((text, n), ('hija de alhaja (antes: al(h)_ja) vecina', 1))
        self.assertEqual(d.doubts_in(text, 2), [])
        self.assertEqual(d.fix_text(text, '_ja', 'x'), (text, 0))

    def test_corrections_match_the_act_as_read_never_another_correction(self):
        with open(self.fixes, 'w', encoding='utf-8') as f:
            f.write('vista\tpalabra\tcorreccion\n0042\talh_ja\tGarci?\n0042\tGarci?\tGarcia\n')
        code, out, _ = run(['resolve', '--rows', self.rows, '--fixes', self.fixes, '--out', self.out])
        self.assertEqual(code, 0)
        self.assertIn('0042\talh_ja\tGarci?\t2', out)
        self.assertIn('0042\tGarci?\tGarcia\t1', out)
        resolved = open(self.out, encoding='utf-8').read()
        self.assertEqual(resolved.count('Garci? (antes: alh_ja)'), 2)
        self.assertIn('Pedro Garcia (antes: Garci?) anciano', resolved)

    def test_a_second_correction_of_the_same_word_is_an_error(self):
        with open(self.fixes, 'a', encoding='utf-8') as f:
            f.write('0042\talh_ja\talhaja\n')
        code, _, err = run(['resolve', '--rows', self.rows, '--fixes', self.fixes, '--out', self.out])
        self.assertEqual(code, 2)
        self.assertIn('0042: alh_ja', err)
        self.assertFalse(os.path.exists(self.out))

    def test_an_empty_fixes_file_is_exit_1(self):
        with open(self.fixes, 'w', encoding='utf-8') as f:
            f.write('vista\tpalabra\tcorreccion\n')
        code, _, err = run(['resolve', '--rows', self.rows, '--fixes', self.fixes, '--out', self.out])
        self.assertEqual(code, 1)
        self.assertIn('no correction', err)
        self.assertFalse(os.path.exists(self.out))

    def test_fixes_without_its_columns_are_refused(self):
        with open(self.fixes, 'w', encoding='utf-8') as f:
            f.write('a\tb\n1\t2\n')
        code, _, err = run(['resolve', '--rows', self.rows, '--fixes', self.fixes, '--out', self.out])
        self.assertEqual(code, 2)
        self.assertIn('image column', err)
        code, _, _ = run(['resolve', '--rows', self.rows, '--fixes', os.path.join(self.dir, 'none.tsv'), '--out', self.out])
        self.assertEqual(code, 2)


if __name__ == '__main__':
    unittest.main()
