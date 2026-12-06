"""gwt-fulltext: query addresses and the transcript check. Every name, number and text is invented."""
import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwt_fulltext as F

GROUP = '000000042'


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = F.main(list(argv))
    return code, out.getvalue(), err.getvalue()


def table_file(content):
    fh = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8')
    fh.write(content)
    fh.close()
    return fh.name


class TableTest(unittest.TestCase):
    def setUp(self):
        self.path = table_file('{"Dobar": ["Dobar", "Dovart", "Dobare"], "Other": ["Zzz"]}')
        self.addCleanup(os.unlink, self.path)

    def test_table_spellings_follow_the_letter_changes(self):
        got = F.all_variants('Dobar', self.path)
        self.assertEqual(got[0], 'dobar')
        self.assertIn('dovart', got)
        self.assertIn('dobare', got)
        self.assertLess(got.index('dovar'), got.index('dovart'))

    def test_key_ignores_case(self):
        self.assertIn('dovart', F.all_variants('DOBAR', self.path))

    def test_other_names_are_not_added(self):
        self.assertNotIn('zzz', F.all_variants('Dobar', self.path))

    def test_each_spelling_once(self):
        got = F.all_variants('Dobar', self.path)
        self.assertEqual(len(got), len(set(got)))

    def test_name_missing_from_the_table_gets_only_letter_changes(self):
        self.assertEqual(F.all_variants('Ballestero', self.path), F.variants('Ballestero'))

    def test_no_table_is_the_old_behaviour(self):
        self.assertEqual(F.all_variants('Dobar'), F.variants('Dobar'))

    def test_cli_variants_with_table(self):
        code, out, _ = run('variants', 'Dobar', '--table', self.path)
        self.assertEqual(code, 0)
        self.assertIn('dovart', out.splitlines())

    def test_cli_url_with_table_adds_one_address_per_spelling(self):
        _, out, _ = run('url', '--group', GROUP, '--variants', 'Dobar', '--table', self.path)
        self.assertIn('dovart', out)
        self.assertEqual(len(out.splitlines()), len(F.all_variants('Dobar', self.path)))

    def test_bad_table_exits_2(self):
        bad = table_file('[1, 2]')
        self.addCleanup(os.unlink, bad)
        code, _, err = run('variants', 'Dobar', '--table', bad)
        self.assertEqual(code, 2)
        self.assertIn('JSON object', err)

    def test_bad_spellings_exit_2(self):
        bad = table_file('{"Dobar": "Dovart"}')
        self.addCleanup(os.unlink, bad)
        code, _, err = run('variants', 'Dobar', '--table', bad)
        self.assertEqual(code, 2)
        self.assertIn('list of strings', err)

    def test_a_number_among_the_spellings_exits_2(self):
        bad = table_file('{"Dobar": ["Dovart", 7]}')
        self.addCleanup(os.unlink, bad)
        code, _, err = run('variants', 'Dobar', '--table', bad)
        self.assertEqual(code, 2)
        self.assertIn('list of strings', err)

    def test_missing_file_exits_2(self):
        code, _, _ = run('variants', 'Dobar', '--table', '/nonexistent/table.json')
        self.assertEqual(code, 2)


class LogTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.csv = os.path.join(self.dir, 'hits.csv')

    def tearDown(self):
        import shutil
        shutil.rmtree(self.dir)

    def text(self):
        with open(self.csv, encoding='utf-8') as fh:
            return fh.read().splitlines()

    def test_first_hit_writes_header_and_row(self):
        code, out, _ = run('log', self.csv, '--group', GROUP, '--image', '12', '--name', 'Dobar', '--phrase', 'por nombre Ana')
        self.assertEqual(code, 0)
        self.assertIn('added\t12\tDobar', out)
        self.assertEqual(self.text(), ['group,image,name,phrase,note', GROUP + ',12,Dobar,por nombre Ana,'])

    def test_same_film_image_and_name_is_not_added_twice(self):
        run('log', self.csv, '--group', GROUP, '--image', '12', '--name', 'Dobar')
        code, out, _ = run('log', self.csv, '--group', GROUP, '--image', '12', '--name', 'Dobar')
        self.assertEqual(code, 1)
        self.assertIn('already logged\t12\tDobar', out)
        self.assertEqual(len(self.text()), 2)

    def test_name_case_does_not_make_a_new_hit(self):
        run('log', self.csv, '--group', GROUP, '--image', '12', '--name', 'Dobar')
        code, _, _ = run('log', self.csv, '--group', GROUP, '--image', '12', '--name', 'DOBAR')
        self.assertEqual(code, 1)

    def test_another_image_is_a_new_hit(self):
        run('log', self.csv, '--group', GROUP, '--image', '12', '--name', 'Dobar')
        code, _, _ = run('log', self.csv, '--group', GROUP, '--image', '13', '--name', 'Dobar')
        self.assertEqual(code, 0)
        self.assertEqual(len(self.text()), 3)

    def test_another_film_is_a_new_hit(self):
        run('log', self.csv, '--group', GROUP, '--image', '12', '--name', 'Dobar')
        code, _, _ = run('log', self.csv, '--group', '000000043', '--image', '12', '--name', 'Dobar')
        self.assertEqual(code, 0)

    def test_header_written_once(self):
        run('log', self.csv, '--group', GROUP, '--image', '1', '--name', 'A')
        run('log', self.csv, '--group', GROUP, '--image', '2', '--name', 'A')
        self.assertEqual(sum(1 for l in self.text() if l.startswith('group,')), 1)

    def test_batch_file_adds_new_and_skips_repeats_inside_itself(self):
        src = os.path.join(self.dir, 'seen.tsv')
        with open(src, 'w', encoding='utf-8') as fh:
            fh.write('5\tDobar\tpor nombre Ana\tclear\n\n6\tDobar\n5\tdobar\n')
        code, out, _ = run('log', self.csv, '--group', GROUP, '--from', src)
        self.assertEqual(code, 0)
        self.assertEqual(out.count('added'), 2)
        self.assertEqual(out.count('already logged'), 1)
        self.assertIn(GROUP + ',5,Dobar,por nombre Ana,clear', self.text())

    def test_batch_line_without_a_number_exits_2(self):
        src = os.path.join(self.dir, 'seen.tsv')
        with open(src, 'w', encoding='utf-8') as fh:
            fh.write('x\tDobar\n')
        code, _, err = run('log', self.csv, '--group', GROUP, '--from', src)
        self.assertEqual(code, 2)
        self.assertIn('line 1', err)
        self.assertFalse(os.path.exists(self.csv))

    def test_bad_group_exits_2(self):
        code, _, err = run('log', self.csv, '--group', '7', '--image', '1', '--name', 'A')
        self.assertEqual(code, 2)
        self.assertIn('nine digits', err)

    def test_image_must_be_a_number(self):
        code, _, err = run('log', self.csv, '--group', GROUP, '--image', 'x', '--name', 'A')
        self.assertEqual(code, 2)
        self.assertIn('number', err)

    def test_missing_image_or_name_exits_2(self):
        code, _, _ = run('log', self.csv, '--group', GROUP, '--name', 'A')
        self.assertEqual(code, 2)

    def test_a_file_that_is_not_a_hits_file_is_refused_and_untouched(self):
        with open(self.csv, 'w', encoding='utf-8') as fh:
            fh.write('a,b\n1,2\n')
        code, _, err = run('log', self.csv, '--group', GROUP, '--image', '1', '--name', 'A')
        self.assertEqual(code, 2)
        self.assertIn('not a hits file', err)
        self.assertEqual(self.text(), ['a,b', '1,2'])

    def test_commas_and_quotes_survive(self):
        run('log', self.csv, '--group', GROUP, '--image', '1', '--name', 'A', '--note', 'a, "b"')
        self.assertEqual(log_notes(self.csv), ['a, "b"'])


def log_notes(path):
    return [r['note'] for r in F.log_rows(path)]


class VariantsTest(unittest.TestCase):
    def test_the_name_as_written_comes_first(self):
        self.assertEqual(F.variants('Dobar')[0], 'dobar')

    def test_b_and_v_swap(self):
        self.assertIn('dovar', F.variants('Dobar'))

    def test_final_r_and_s_swap(self):
        self.assertIn('dobas', F.variants('Dobar'))

    def test_ll_becomes_y(self):
        self.assertIn('bayestero', F.variants('Ballestero'))



class UrlTest(unittest.TestCase):
    def test_group_and_text_are_encoded(self):
        url = F.query_url(GROUP, 'por nombre Ana')
        self.assertEqual(url, F.BASE + '?q.groupName=000000042&q.text=por+nombre+Ana')

    def test_leading_zeros_kept(self):
        self.assertIn('q.groupName=000000042', F.query_url(GROUP, 'x'))

    def test_a_short_group_is_refused(self):
        with self.assertRaises(ValueError):
            F.query_url('42', 'x')

    def test_a_group_with_letters_is_refused(self):
        with self.assertRaises(ValueError):
            F.query_url('00000004a', 'x')

    def test_ten_digits_refused(self):
        with self.assertRaises(ValueError):
            F.query_url('0000000421', 'x')

    def test_cli_one_line_per_text_and_variant(self):
        code, out, _ = run('url', '--group', GROUP, '--text', 'hijo de Ana', '--variants', 'Dobar')
        self.assertEqual(code, 0)
        self.assertEqual(len(out.splitlines()), 4)

    def test_cli_repeated_text_listed_once(self):
        _, out, _ = run('url', '--group', GROUP, '--text', 'dobar', '--variants', 'Dobar')
        self.assertEqual(len(out.splitlines()), 3)

    def test_cli_bad_group_exits_2(self):
        code, _, err = run('url', '--group', '7', '--text', 'x')
        self.assertEqual(code, 2)
        self.assertIn('nine digits', err)


class ScanTest(unittest.TestCase):
    def write(self, text):
        fd, path = tempfile.mkstemp(suffix='.txt')
        os.close(fd)
        self.addCleanup(os.remove, path)
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write(text)
        return path

    def test_exact_name_is_a_hit(self):
        hits = F.scan(['hijo de Pedro Dobar y de Ana'], ['Dobar'], 0.75)
        self.assertEqual(hits, [(1, 'exact', 'Dobar', 'Dobar')])

    def test_one_letter_off_is_a_doubtful_reading(self):
        hits = F.scan(['hijo de Pedro Dobas'], ['Dobar'], 0.75)
        self.assertEqual(hits, [(1, 'check on the image', 'Dobas', 'Dobar')])

    def test_unrelated_word_is_not_a_hit(self):
        self.assertEqual(F.scan(['en la iglesia parroquial'], ['Dobar'], 0.75), [])

    def test_a_word_exactly_at_the_cutoff_is_doubtful(self):
        self.assertEqual(len(F.scan(['Dobas'], ['Dobar'], 0.8)), 1)

    def test_cutoff_is_respected(self):
        self.assertEqual(F.scan(['Dobas'], ['Dobar'], 0.95), [])

    def test_line_numbers_count_from_one(self):
        hits = F.scan(['nada', 'nada', 'Dobar'], ['Dobar'], 0.75)
        self.assertEqual(hits[0][0], 3)

    def test_case_does_not_matter_for_exact(self):
        self.assertEqual(F.scan(['DOBAR'], ['dobar'], 0.75)[0][1], 'exact')

    def test_accented_names_are_words(self):
        self.assertEqual(F.scan(['Josefa Marlén'], ['Marlén'], 0.75)[0][1], 'exact')

    def test_two_names_each_reported(self):
        hits = F.scan(['Ana Dobar'], ['Dobar', 'Ana'], 0.75)
        self.assertEqual(len(hits), 2)

    def test_cli_prints_line_kind_word_name_and_text(self):
        path = self.write('uno\nhijo de Dobas\n')
        code, out, _ = run('scan', path, '--name', 'Dobar')
        self.assertEqual(code, 0)
        self.assertEqual(out.strip().split('\t'), ['2', 'check on the image', 'Dobas', 'Dobar', 'hijo de Dobas'])

    def test_cli_exit_1_without_hits(self):
        path = self.write('nada que ver\n')
        self.assertEqual(run('scan', path, '--name', 'Dobar')[0], 1)

    def test_cli_missing_file_exits_2(self):
        self.assertEqual(run('scan', '/nonexistent/gwt-fulltext-test.txt', '--name', 'Dobar')[0], 2)


class PhraseTest(unittest.TestCase):
    def write(self, text):
        fd, path = tempfile.mkstemp(suffix='.txt')
        os.close(fd)
        self.addCleanup(os.remove, path)
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write(text)
        return path

    def test_words_on_one_line_with_single_spaces_are_exact(self):
        hits = F.phrase_hits('dijo Ana Erbau Sola ante el cura', 'Erbau Sola')
        self.assertEqual(hits, [(1, 'exact', 'Erbau Sola', '')])

    def test_a_line_break_between_the_words_is_doubtful(self):
        hits = F.phrase_hits('hija de Erbau\nSola, vecino del lugar', 'Erbau Sola')
        self.assertEqual(hits, [(1, 'doubtful', 'Erbau Sola', 'line break')])

    def test_a_wide_gap_between_the_words_is_doubtful(self):
        hits = F.phrase_hits('hija de Erbau   Sola', 'Erbau Sola')
        self.assertEqual(hits, [(1, 'doubtful', 'Erbau Sola', 'wide gap')])

    def test_the_line_of_a_late_hit_counts_from_one(self):
        hits = F.phrase_hits('uno\ndos\ntres Ana Erbau Sola', 'Erbau Sola')
        self.assertEqual(hits[0][0], 3)

    def test_words_not_adjacent_are_no_hit(self):
        self.assertEqual(F.phrase_hits('Erbau y luego, páginas más allá, Sola.', 'Erbau Sola'), [])

    def test_case_does_not_matter(self):
        self.assertEqual(F.phrase_hits('ERBAU SOLA', 'Erbau Sola')[0][1], 'exact')

    def test_an_empty_phrase_is_refused(self):
        with self.assertRaises(ValueError):
            F.phrase_hits('texto', '  ')

    def test_cli_prints_line_kind_phrase_and_why(self):
        path = self.write('hija de Erbau\nSola, vecino del lugar\n')
        code, out, _ = run('phrase', path, '--phrase', 'Erbau Sola')
        self.assertEqual(code, 0)
        self.assertEqual(out.strip().split('\t'), ['1', 'doubtful', 'Erbau Sola', 'line break'])

    def test_cli_exit_1_without_hits(self):
        path = self.write('nada que ver\n')
        self.assertEqual(run('phrase', path, '--phrase', 'Erbau Sola')[0], 1)


RESULTS_JSON = '{"results": 3, "entries": ['     '{"id": "3:1:AAAA-BBBB-CC", "content": {"recordDate": "1963-1974", "recordType": "Church Burial", "recordPlace": "San Ficticio, Archena, Region de Murcia, Spain", "textDocument": "  APELLIDOS   Dobar Plaza "}}, '     '{"id": "3:1:AAAA-BBBB-DD", "content": {"recordDate": "1901-1913", "recordType": "Church Baptism", "recordPlace": "Santa Inventada, Blanca, Region de Murcia, Spain", "textDocument": "bautizo de Ana Dobar"}}, '     '{"id": "3:1:EEEE-FFFF-GG", "content": {"recordDate": "1890", "recordType": "Church Burial", "recordPlace": "San Ficticio, Archena, Region de Murcia, Spain", "textDocument": "entierro"}}]}'


def results_file(content):
    fh = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8')
    fh.write(content)
    fh.close()
    return fh.name


class FiltraTest(unittest.TestCase):
    def setUp(self):
        self.path = results_file(RESULTS_JSON)
        self.addCleanup(os.unlink, self.path)

    def test_no_filter_keeps_everything(self):
        code, out, err = run('filtra', self.path)
        self.assertEqual(code, 0)
        self.assertEqual(len(out.strip().splitlines()), 3)
        self.assertIn('3 of 3', err)

    def test_lugar_ignores_case(self):
        code, out, _ = run('filtra', self.path, '--lugar', 'archena')
        self.assertEqual(code, 0)
        self.assertEqual(len(out.strip().splitlines()), 2)

    def test_tipo(self):
        code, out, _ = run('filtra', self.path, '--tipo', 'baptism')
        self.assertEqual(code, 0)
        self.assertIn('3:1:AAAA-BBBB-DD', out)
        self.assertNotIn('3:1:AAAA-BBBB-CC\t', out)

    def test_year_window_intersects_ranges(self):
        code, out, _ = run('filtra', self.path, '--desde', '1970', '--hasta', '1980')
        self.assertEqual(code, 0)
        self.assertIn('3:1:AAAA-BBBB-CC', out)
        self.assertNotIn('EEEE-FFFF-GG', out)

    def test_year_window_drops_earlier_ranges(self):
        code, out, _ = run('filtra', self.path, '--desde', '1900')
        self.assertEqual(code, 0)
        self.assertNotIn('EEEE-FFFF-GG', out)

    def test_year_window_drops_later_ranges(self):
        code, out, _ = run('filtra', self.path, '--hasta', '1950')
        self.assertEqual(code, 0)
        self.assertNotIn('AAAA-BBBB-CC', out)
        self.assertIn('AAAA-BBBB-DD', out)

    def test_entry_without_a_year_is_dropped_by_a_year_window(self):
        path = results_file('{"entries": [{"id": "3:1:NNNN-NNNN-NN", "content": {"recordDate": "", "recordType": "Church Burial", "recordPlace": "San Ficticio"}}]}')
        self.addCleanup(os.unlink, path)
        code, out, _ = run('filtra', path, '--desde', '1800')
        self.assertEqual(code, 1)
        self.assertEqual(out.strip(), '')
        code, out, _ = run('filtra', path)
        self.assertEqual(code, 0)

    def test_ark_prefix(self):
        code, out, _ = run('filtra', self.path, '--ark-prefix', '3:1:EEEE')
        self.assertEqual(code, 0)
        self.assertEqual(len(out.strip().splitlines()), 1)

    def test_detalle_adds_collapsed_transcript(self):
        code, out, _ = run('filtra', self.path, '--ark-prefix', '3:1:AAAA-BBBB-CC', '--detalle')
        self.assertEqual(code, 0)
        self.assertIn('APELLIDOS Dobar Plaza', out)

    def test_no_match_exits_1(self):
        code, out, _ = run('filtra', self.path, '--lugar', 'Nopueblo')
        self.assertEqual(code, 1)
        self.assertEqual(out.strip(), '')

    def test_bad_file_exits_2(self):
        bad = results_file('{"foo": 1}')
        self.addCleanup(os.unlink, bad)
        code, _, err = run('filtra', bad)
        self.assertEqual(code, 2)
        self.assertIn('entries', err)


class ParseYearsTest(unittest.TestCase):
    def test_range(self):
        self.assertEqual(F.parse_years('1963-1974'), (1963, 1974))

    def test_single_year(self):
        self.assertEqual(F.parse_years('1890'), (1890, 1890))

    def test_no_year(self):
        self.assertEqual(F.parse_years('undated'), (None, None))

    def test_nine_digit_group_is_not_a_year(self):
        self.assertEqual(F.parse_years('film 000000042 burials'), (None, None))


if __name__ == '__main__':
    unittest.main()
