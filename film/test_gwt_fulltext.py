"""gwt-fulltext: query addresses and the transcript check. Every name, number and text is invented."""
import io
import json
import os
import random
import re
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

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

    def test_surname_pairs_a_clerk_wrote_both_ways_are_reached_from_either_side(self):
        for a, b in (('Sefre', 'Siefre'), ('Siefre', 'Sefre'), ('Gomundo', 'Gomundos'), ('Gomundos', 'Gomundo'),
                     ('Tormais', 'Tolmais'), ('Tolmais', 'Tormais'), ('Zefra', 'Sefra'), ('Sefra', 'Zefra'),
                     ('Dorgas', 'Dorgaz'), ('Dorgaz', 'Dorgas'), ('Sefra', 'Sefre'), ('Sefre', 'Sefra'),
                     ('Edarzun', 'Edarzo'), ('Edarzo', 'Edarzun')):
            self.assertIn(b.lower(), F.variants(a), (a, b))

    def test_an_article_fused_or_split_and_a_doubled_r_are_one_name(self):
        for b in ('larosa', 'elrosa', 'larrosa', 'rrosa'):
            self.assertIn(b, F.variants('Rosa'))
        self.assertNotIn('elrrosa', F.variants('Rosa'))  # a rr never stands after the l of the article
        self.assertIn('rosa', F.variants('Larosa'))
        self.assertIn('rosa', F.variants('Larrosa'))
        self.assertIn('larosa', F.variants('Larrosa'))
        self.assertIn('larrosa', F.variants('Larosa'))

    def test_a_short_name_keeps_its_first_letters(self):
        self.assertNotIn('ma', F.variants('Lama'))
        self.assertNotIn('larrrosa', F.variants('Larrosa'))

    def test_a_doubled_r_stands_only_where_spanish_writes_it(self):
        self.assertIn('marria', F.variants('Maria'))  # between vowels
        self.assertIn('rrosa', F.variants('Rosa'))  # at the start of the word
        self.assertNotIn('marrkel', F.variants('Markel'))  # never before a consonant
        self.assertNotIn('velarr', F.variants('Velar'))  # never at the end
        self.assertIn('larosa', F.variants('Larrosa'))  # an rr is always undone

    def test_an_article_is_never_fused_onto_a_name_with_a_space(self):
        self.assertEqual(F.articles('de la rosa'), [])
        self.assertIn('rosa quarvan', F.variants('Larosa Quarvan'))

    def test_an_article_splits_off_only_before_four_or_more_letters(self):
        self.assertIn('rosa', F.variants('Larosa'))
        self.assertNotIn('ena', F.variants('Elena'))
        self.assertNotIn('ias', F.variants('Elias'))

    def test_an_article_never_fuses_onto_a_name_that_starts_with_it(self):
        self.assertNotIn('elelena', F.variants('Elena'))
        self.assertIn('laelena', F.variants('Elena'))  # the other article still fuses
        self.assertNotIn('lalaura', F.variants('Laura'))
        self.assertIn('ellaura', F.variants('Laura'))  # laorden is real: only the same article is noise
        self.assertIn('laorden', F.variants('Orden'))

    def test_a_word_split_from_an_article_never_doubles_its_first_r(self):
        self.assertNotIn('rrosa', F.variants('Larosa'))
        self.assertIn('rosa', F.variants('Larosa'))
        self.assertIn('larrosa', F.variants('Larosa'))  # the rr between vowels of the fused form stays
        self.assertIn('rrosa', F.variants('Rosa'))  # the start of the name itself still doubles

    def test_the_variants_come_most_plausible_first(self):
        got = F.variants('Larrosa')
        self.assertEqual(got[0], 'larrosa')
        self.assertLess(got.index('larosa'), got.index('rrosa'))  # the doubled r before the article forms
        self.assertLess(got.index('rrosa'), got.index('rosa'))  # the article split before its doubled form

    def test_basic_variants_skip_the_article_forms_and_the_default_is_unchanged(self):
        full = F.variants('Rosa')
        basic = F.variants('Rosa', basic=True)
        self.assertEqual(full, F.variants('Rosa'))  # the default never changes
        self.assertEqual([v for v in full if v not in basic], ['larosa', 'elrosa', 'larrosa'])
        self.assertIn('rrosa', basic)  # the doubled r of the name itself stays
        self.assertEqual(F.variants('Rosa', basic=True), F.variants('Rosa', True))

    def test_cli_variants_basic_marks_a_partial_negative(self):
        code, out, err = run('variants', 'Rosa', '--variants-basic')
        self.assertEqual(code, 0)
        self.assertNotIn('larosa', out.splitlines())
        self.assertIn('rrosa', out.splitlines())
        self.assertIn('PARTIAL', err)
        code, out, err = run('url', '--group', GROUP, '--variants', 'Rosa', '--variants-basic')
        self.assertEqual(code, 0)
        self.assertNotIn('larosa', out)
        self.assertIn('PARTIAL', err)
        code, out, err = run('url', '--group', GROUP, '--variants', 'Rosa')
        self.assertIn('larosa', out)
        self.assertEqual(err, '')

    def test_cli_variants_without_the_flag_warns_nothing(self):
        code, out, err = run('variants', 'Rosa')
        self.assertEqual(code, 0)
        self.assertIn('larosa', out.splitlines())
        self.assertEqual(err, '')

    def test_the_name_stays_first_and_is_never_merged_with_a_variant(self):
        got = F.variants('Siefre')
        self.assertEqual(got[0], 'siefre')
        self.assertEqual(got.count('siefre'), 1)
        self.assertNotIn('siiefre', got)  # e becomes ie only where there is no i before it

    def test_e_becomes_ie_at_the_end_and_inside_but_not_after_an_i(self):
        got = F.variants('Sefre')
        self.assertIn('sefrie', got)   # the final e
        self.assertIn('siefre', got)   # the first e
        self.assertNotIn('siiefre', F.variants('Siefre'))  # the e of ie already has an i before it
        self.assertNotIn('siefriie', F.variants('Siefre'))

    def test_final_un_and_o_swap_only_at_the_end_of_the_name(self):
        self.assertNotIn('zopel', F.variants('Zunpel'))  # un inside a name is left alone
        self.assertNotIn('unyarzo', F.variants('Edarzo'))  # o at the start is left alone
        self.assertNotIn('edarzoun', F.variants('Edarzo'))
        self.assertIn('edarzun', F.variants('Edarzo'))

    def test_a_name_written_with_accents_is_tried_as_written_and_without(self):
        got = F.variants('Edarz\u00fan')
        self.assertEqual(got[:2], ['edarz\u00fan', 'edarzun'])
        self.assertIn('edarzo', got)  # the final un/o change, made on the form without the accent
        self.assertIn('cardenes', F.variants('C\u00e1rdenas'))
        self.assertEqual(F.variants('Z\u00e9fra')[:2], ['z\u00e9fra', 'zefra'])

    def test_a_name_without_accents_is_not_listed_twice(self):
        got = F.variants('Edarzun')
        self.assertEqual(got.count('edarzun'), 1)
        self.assertEqual(got[0], 'edarzun')

    def test_the_n_with_a_tilde_is_never_dropped(self):
        self.assertNotIn('zunar', F.variants('Zu\u00f1ar'))
        self.assertEqual(F.variants('Zu\u00f1ar')[0], 'zu\u00f1ar')

    def test_each_accent_on_each_vowel_is_dropped(self):
        got = F.variants('\u00e1\u00e0\u00e9\u00e8\u00ed\u00ec\u00f3\u00f2\u00fa\u00f9\u00fc')
        self.assertEqual(got[1], 'aaeeiioouuu')

    def test_other_accents_and_the_cedilla_are_dropped_too(self):
        self.assertEqual(F.variants('Rapha\u00ebl')[:2], ['rapha\u00ebl', 'raphael'])
        self.assertEqual(F.variants('Hallou\u00efn')[:2], ['hallou\u00efn', 'hallouin'])
        self.assertEqual(F.variants('Gu\u00eaz')[1], 'guez')
        self.assertEqual(F.variants('Fran\u00e7a')[1], 'franca')
        self.assertEqual(F.variants('\u00e2\u00f4\u00fb\u00e4\u00f6')[1], 'aouao')

    def test_a_name_with_a_combining_accent_is_the_same_as_the_composed_one(self):
        decomposed = 'Edarzu' + '\u0301' + 'n'
        self.assertEqual(F.variants(decomposed), F.variants('Edarz\u00fan'))
        self.assertEqual(F.variants('Zun\u0303ar'), F.variants('Zu\u00f1ar'))  # the n with a tilde, taken apart
        self.assertIn('zu\u00f1ar', F.variants('Zun\u0303ar'))

    def test_a_tilde_on_a_letter_other_than_n_is_dropped(self):
        self.assertEqual(F.variants('A' + '\u0303' + 'bc')[1], 'abc')

    def test_chile_pairs_that_need_two_changes_are_still_left_to_the_table(self):
        self.assertNotIn('siefre', F.variants('Zefra'))
        self.assertNotIn('zefra', F.variants('Siefre'))

    def test_two_changes_at_once_are_left_to_the_table(self):
        self.assertNotIn('chavon', F.variants('Chervon'))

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

    def test_append_keeps_an_unterminated_last_record_separate(self):
        with open(self.csv, 'w', encoding='utf-8-sig') as fh:
            fh.write('group,image,name,phrase,note\n' + GROUP + ',11,Dobar,,first')
        self.assertEqual(run('log', self.csv, '--group', GROUP, '--image', '12', '--name', 'Dobar')[0], 0)
        self.assertEqual([(r['image'], r['note']) for r in F.log_rows(self.csv)], [('11', 'first'), ('12', '')])

    def test_malformed_rows_prevent_append(self):
        for row in ('11,short', '11,extra,fields,here,1,2', '11,Dobar,,,"unfinished'):
            original = 'group,image,name,phrase,note\n' + row
            with open(self.csv, 'w', encoding='utf-8') as fh:
                fh.write(original)
            self.assertEqual(run('log', self.csv, '--group', GROUP, '--image', '12', '--name', 'Dobar')[0], 2)
            self.assertEqual(self.text(), original.splitlines())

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


class IngestTest(unittest.TestCase):
    RESULTS = {'results': [
        {'query': 'dobar', 'id': '3:1:AAAA-1', 'recordDate': '1830-1848', 'recordType': 'Baptism',
         'recordPlace': 'Villarreal Inventada, Provincia Inventada', 'fragment': 'Ana hija de Dobar, 12 de mayo de 1861'},
        {'query': 'dovar', 'id': '3:1:BBBB-2', 'recordDate': '1830-1848', 'recordType': 'Baptism',
         'recordPlace': 'Otro Lugar', 'fragment': 'sin fecha'},
        {'query': 'dobar', 'id': '3:1:CCCC-3', 'recordType': 'Burial', 'recordPlace': 'Villarreal Inventada'},
    ]}

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        self.res = os.path.join(self.dir, 'res.json')
        self.csv = os.path.join(self.dir, 'hits.csv')
        with open(self.res, 'w', encoding='utf-8') as fh:
            json.dump(self.RESULTS, fh)

    def rows(self):
        return F.log_rows(self.csv)

    def test_a_malformed_result_leaves_the_whole_batch_unwritten(self):
        for change in ({'id': ' '}, {'query': ['Dobar']}, {'fragment': 14}, {'recordPlace': {}}, {'recordType': []}):
            with open(self.res, 'w', encoding='utf-8') as fh:
                json.dump({'results': [self.RESULTS['results'][0], {'query': 'x', 'id': 'y', **change}]}, fh)
            self.assertEqual(run('ingest', self.res, self.csv, '--group', GROUP)[0], 2)
            self.assertFalse(os.path.exists(self.csv))

    def test_every_result_becomes_a_row_keyed_by_its_ark(self):
        code, out, _ = run('ingest', self.res, self.csv, '--group', GROUP)
        self.assertEqual(code, 0)
        self.assertIn('added 3, already logged 0', out)
        self.assertEqual([r['image'] for r in self.rows()], ['3:1:AAAA-1', '3:1:BBBB-2', '3:1:CCCC-3'])
        self.assertEqual(self.rows()[0]['name'], 'dobar')

    def test_the_year_comes_from_the_text_never_from_the_volume_range(self):
        run('ingest', self.res, self.csv, '--group', GROUP)
        note = self.rows()[0]['note']
        self.assertIn('year in text 1861', note)
        self.assertNotIn('1830', note)
        self.assertNotIn('year in text', self.rows()[1]['note'])

    def test_place_filter_ignores_case_and_accents(self):
        run('ingest', self.res, self.csv, '--group', GROUP, '--lugar', 'VILLARRÉAL')
        self.assertEqual(len(self.rows()), 2)

    def test_second_run_adds_nothing_and_exits_1(self):
        run('ingest', self.res, self.csv, '--group', GROUP)
        code, out, _ = run('ingest', self.res, self.csv, '--group', GROUP)
        self.assertEqual(code, 1)
        self.assertIn('added 0, already logged 3', out)

    def test_not_a_sweep_result_exits_2(self):
        with open(self.res, 'w', encoding='utf-8') as fh:
            fh.write('[1]')
        code, _, err = run('ingest', self.res, self.csv, '--group', GROUP)
        self.assertEqual(code, 2)
        self.assertIn('sweep result', err)

    def test_a_result_without_an_id_exits_2_and_writes_nothing(self):
        with open(self.res, 'w', encoding='utf-8') as fh:
            json.dump({'results': [{'query': 'x'}]}, fh)
        code, _, _ = run('ingest', self.res, self.csv, '--group', GROUP)
        self.assertEqual(code, 2)
        self.assertFalse(os.path.exists(self.csv))

    def test_bad_group_exits_2(self):
        self.assertEqual(run('ingest', self.res, self.csv, '--group', '7')[0], 2)

    def test_an_empty_existing_csv_gets_its_header(self):
        open(self.csv, 'w').close()
        run('ingest', self.res, self.csv, '--group', GROUP)
        with open(self.csv, encoding='utf-8') as fh:
            self.assertEqual(fh.readline().strip(), 'group,image,name,phrase,note')
        self.assertEqual(len(self.rows()), 3)



HEAD = ('familia_id,padre_id,padre_nombre,padre_apellidos,madre_id,madre_nombre,madre_apellidos,clave_fonetica_padre,'
        'clave_fonetica_madre,boda_fecha,boda_anio,boda_lugar,boda_evento_id,n_hijos,lado,indicio,estimada')


def index_file(*rows, head=HEAD, bom=False):
    fh = tempfile.NamedTemporaryFile('w', suffix='.csv', delete=False, encoding='utf-8-sig' if bom else 'utf-8')
    fh.write(head + '\n' + '\n'.join(rows) + '\n')
    fh.close()
    return fh.name


def fam(fid, pid, pap, mid, map_, event='', year=''):
    return ','.join((fid, pid, 'Ana', pap, mid, 'Eva', map_, '', '', '', year, '', event, '1', '', '', ''))


class CruzarTest(unittest.TestCase):
    def rows(self, *lines):
        import csv as _csv
        return list(_csv.DictReader([HEAD] + list(lines)))

    def test_a_family_with_both_parent_ids_is_con_ids_with_or_without_an_event(self):
        for event in ('E1', ''):
            got = F.cruzar(self.rows(fam('F1', 'I1', 'Sefra', 'I2', 'Lando', event, '1800')), 'Sefra')
            self.assertEqual([(g[0], g[1]) for g in got], [('consta con IDs', 'exacto')])

    def test_a_family_without_the_mother_id_is_sin_ids_even_with_an_event(self):
        got = F.cruzar(self.rows(fam('F1', 'I1', 'Sefra', '', 'Lando', 'E1')), 'Sefra')
        self.assertEqual(got[0][0], 'consta sin IDs')

    def test_a_family_without_the_father_id_is_sin_ids(self):
        got = F.cruzar(self.rows(fam('F1', '', 'Sefra', 'I2', 'Lando', 'E1')), 'Sefra')
        self.assertEqual(got[0][0], 'consta sin IDs')

    def test_the_event_of_a_group_is_con_evento_when_any_family_has_one(self):
        rows = self.rows(fam('F1', 'I1', 'Sefra', 'I2', 'Lando'), fam('F2', 'I1', 'Sefra', 'I2', 'Lando', 'E1'))
        self.assertEqual(F.has_event(F.cruzar(rows, 'Sefra')[0][2]), 'con evento')
        self.assertEqual(F.has_event(self.rows(fam('F1', 'I1', 'Sefra', 'I2', 'Lando'))), 'sin evento')

    def test_a_spelling_variant_is_found_and_says_which(self):
        got = F.cruzar(self.rows(fam('F1', 'I1', 'Zefra', 'I2', 'Lando', 'E1')), 'Sefra')
        self.assertEqual(got[0][1], 'variante zefra')

    def test_the_exact_name_wins_over_a_variant_in_the_same_group(self):
        got = F.cruzar(self.rows(fam('F1', 'I1', 'Zefra', 'I2', 'Lando'), fam('F2', 'I1', 'Sefra', 'I2', 'Lando')), 'Sefra')
        self.assertEqual([(g[1], len(g[2])) for g in got], [('exacto', 2)])

    def test_the_mother_surname_counts(self):
        got = F.cruzar(self.rows(fam('F1', 'I1', 'Lando', 'I2', 'Sefra', 'E1')), 'Sefra')
        self.assertEqual(len(got), 1)

    def test_a_part_of_a_word_does_not_match(self):
        self.assertEqual(F.cruzar(self.rows(fam('F1', 'I1', 'Sefral', 'I2', 'Lando')), 'Sefra'), [])
        self.assertEqual(F.cruzar(self.rows(fam('F1', 'I1', 'Assefra', 'I2', 'Lando')), 'Sefra'), [])

    def test_a_second_word_of_the_surname_field_matches_and_accents_are_ignored(self):
        got = F.cruzar(self.rows(fam('F1', 'I1', 'Lando Sefra', 'I2', 'Lando'), fam('F2', 'I3', 'Edarz\u00fan', 'I4', 'Lando')),
                       'Edarzun')
        self.assertEqual([g[2][0]['familia_id'] for g in got], ['F2'])
        self.assertEqual(len(F.cruzar(self.rows(fam('F1', 'I1', 'Lando Sefra', 'I2', 'Lando')), 'Sefra')), 1)

    def test_a_name_of_two_words_matches_the_two_words_in_a_row(self):
        got = F.cruzar(self.rows(fam('F1', 'I1', 'Sefra Quella', 'I2', 'Lando'), fam('F2', 'I3', 'Sefra', 'I4', 'Quella'),
                                 fam('F3', 'I5', 'Quella Sefra', 'I6', 'Lando'), fam('F4', 'I7', 'Sefra Lando Quella', 'I8', 'X')),
                       'Sefra Quella')
        self.assertEqual([(g[1], g[2][0]['familia_id']) for g in got], [('exacto', 'F1')])

    def test_a_name_of_two_words_allows_one_spelling_but_not_two(self):
        rows = self.rows(fam('F1', 'I1', 'Zefra Quella', 'I2', 'Lando'), fam('F2', 'I3', 'Sefra Queya', 'I4', 'Lando'),
                         fam('F3', 'I5', 'Zefra Queya', 'I6', 'Lando'))
        got = F.cruzar(rows, 'Sefra Quella')
        self.assertEqual([(g[1], g[2][0]['familia_id']) for g in got],
                         [('variante zefra quella', 'F1'), ('variante sefra queya', 'F2')])

    def test_a_name_of_two_words_in_the_mother_field_and_with_accents(self):
        got = F.cruzar(self.rows(fam('F1', 'I1', 'Lando', 'I2', 'Sefr\u00e1 Quella')), 'sefra quella')
        self.assertEqual(len(got), 1)

    def test_a_name_without_letters_is_refused(self):
        with self.assertRaises(ValueError):
            F.cruzar(self.rows(fam('F1', 'I1', 'Sefra', 'I2', 'Lando')), '  123 ')

    def test_two_families_of_the_same_couple_are_one_group(self):
        got = F.cruzar(self.rows(fam('F1', 'I1', 'Sefra', 'I2', 'Lando'), fam('F2', 'I1', 'Sefra', 'I2', 'Lando', 'E1')),
                       'Sefra')
        self.assertEqual([(g[0], len(g[2])) for g in got], [('consta con IDs', 2)])

    def test_families_without_ids_are_not_merged(self):
        got = F.cruzar(self.rows(fam('F1', '', 'Sefra', '', 'Lando'), fam('F2', '', 'Sefra', '', 'Lando')), 'Sefra')
        self.assertEqual(len(got), 2)

    def test_con_ids_come_first(self):
        got = F.cruzar(self.rows(fam('F1', '', 'Sefra', 'I2', 'Lando', 'E1'), fam('F2', 'I3', 'Sefra', 'I4', 'Lando')), 'Sefra')
        self.assertEqual([g[0] for g in got], ['consta con IDs', 'consta sin IDs'])

    def test_cli_prints_a_csv_and_exits_0(self):
        path = index_file(fam('F1', 'I1', 'Sefra', 'I2', 'Lando', 'E1', '1800'))
        code, out, _ = run('cruzar', path, 'Sefra')
        self.assertEqual(code, 0)
        lines = out.splitlines()
        self.assertEqual(lines[0].split(',')[:4], ['estado', 'via', 'boda', 'familia_id'])
        self.assertTrue(lines[1].startswith('consta con IDs,exacto,con evento,F1,I1,Ana,Sefra,I2,Eva,Lando,1800'))

    def test_cli_no_consta_exits_1(self):
        path = index_file(fam('F1', 'I1', 'Lando', 'I2', 'Lando'))
        code, out, _ = run('cruzar', path, 'Sefra')
        self.assertEqual((code, out), (1, 'no consta\tSefra\n'))

    def test_cli_reads_a_file_saved_with_a_byte_order_mark(self):
        path = index_file(fam('F1', 'I1', 'Sefra', 'I2', 'Lando'), bom=True)
        self.assertEqual(run('cruzar', path, 'Sefra')[0], 0)

    def test_cli_a_file_without_the_columns_exits_2(self):
        path = index_file('a,b', head='a,b')
        code, _, err = run('cruzar', path, 'Sefra')
        self.assertEqual(code, 2)
        self.assertIn('missing columns', err)

    def test_cli_a_missing_file_exits_2(self):
        self.assertEqual(run('cruzar', '/nonexistent/index.csv', 'Sefra')[0], 2)

    def test_cli_uses_the_table(self):
        path = index_file(fam('F1', 'I1', 'Siefre', 'I2', 'Lando', 'E1'))
        table = table_file('{"Sefra": ["siefre"]}')
        self.assertEqual(run('cruzar', path, 'Sefra')[0], 1)
        self.assertEqual(run('cruzar', path, 'Sefra', '--table', table)[0], 0)


YA_HEAD = 'persona_id,persona,evento,anio,fecha,lugar,fuente_cota,evento_id,hijo_de_familia'
CAND_HEAD = 'persona,evento,anio,fecha,lugar,evento_id'


def ya(pid, person, event, year, date='', place='', eid=''):
    return ','.join((pid, person, event, year, date, place, '', eid, ''))


def cand(person, event, year, date='', place='', eid=''):
    return dict(persona=person, evento=event, anio=year, fecha=date, lugar=place, evento_id=eid)


def known_rows(*lines):
    import csv as _csv
    return list(_csv.DictReader([YA_HEAD] + list(lines)))


class NuevoTest(unittest.TestCase):
    def state(self, candidate, *lines):
        got = F.nuevo_state(candidate, known_rows(*lines))
        return got[0]

    def test_the_same_person_act_and_complete_date_already_consta(self):
        got = F.nuevo_state(cand('Juan Sefra', 'Birth', '1850', '1850-03-14'),
                            known_rows(ya('I1', 'Juan Sefra', 'Birth', '1850', '1850-03-14')))
        self.assertEqual(got[:2], ('ya consta', 'mismo nombre, acto y fecha completa'))
        self.assertEqual(got[2]['persona_id'], 'I1')

    def test_the_same_name_act_and_year_with_no_complete_date_is_revisar_not_hidden(self):
        reason = ('revisar', 'mismo nombre, acto y anio, sin fecha completa')
        full = ya('I1', 'Juan Sefra', 'Birth', '1850', '1850-03-14')
        for candidate, row in ((cand('Juan Sefra', 'Birth', '1850'), ya('I1', 'Juan Sefra', 'Birth', '1850')),
                               (cand('Juan Sefra', 'Birth', '1850'), full),
                               (cand('Juan Sefra', 'Birth', '1850', '1850-03-14'), ya('I1', 'Juan Sefra', 'Birth', '1850')),
                               (cand('Juan Sefra', 'Birth', '1850', '1850'), full),
                               (cand('Juan Sefra', 'Birth', '1850', '1850-03'), full)):
            got = F.nuevo_state(candidate, known_rows(row))
            self.assertEqual(got[:2], reason, candidate)
            self.assertEqual(got[2]['persona_id'], 'I1')

    def test_a_date_that_is_not_a_real_day_or_not_in_the_year_never_consta(self):
        for date, year in (('1850-02-30', '1850'), ('1851-03-14', '1850'), ('1850-3-14', '1850')):
            row = ya('I1', 'Juan Sefra', 'Birth', year, date)
            self.assertEqual(self.state(cand('Juan Sefra', 'Birth', year, date), row), 'revisar', date)

    def test_a_one_word_name_never_consta_even_with_the_same_complete_date(self):
        got = F.nuevo_state(cand('Juan', 'Birth', '1850', '1850-03-14'),
                            known_rows(ya('I1', 'JUAN', 'Birth', '1850', '1850-03-14')))
        self.assertEqual(got[:2], ('revisar', 'nombre de una palabra, mismo acto y anio'))

    def test_the_words_of_the_name_may_come_in_another_order_and_without_accents(self):
        row = ya('I1', 'Jos\u00e9 Sefra', 'Birth', '1850', '1850-03-14')
        self.assertEqual(self.state(cand('SEFRA jose', 'birth', '1850', '1850-03-14'), row), 'ya consta')

    def test_another_year_is_revisar_not_nuevo(self):
        for year in ('1849', '1851'):
            got = F.nuevo_state(cand('Juan Sefra', 'Birth', year), known_rows(ya('I1', 'Juan Sefra', 'Birth', '1850')))
            self.assertEqual(got[:2], ('revisar', 'mismo nombre y acto, otro anio'))

    def test_an_empty_year_in_ya_constan_is_revisar(self):
        self.assertEqual(self.state(cand('Juan Sefra', 'Birth', '1850'), ya('I1', 'Juan Sefra', 'Birth', '')), 'revisar')

    def test_another_kind_of_act_is_nuevo(self):
        self.assertEqual(self.state(cand('Juan Sefra', 'Marriage', '1850'), ya('I1', 'Juan Sefra', 'Birth', '1850')), 'nuevo')

    def test_another_person_is_nuevo(self):
        self.assertEqual(self.state(cand('Juan Sefra', 'Birth', '1850'), ya('I1', 'Juan Lando', 'Birth', '1850')), 'nuevo')

    def test_a_name_with_no_letters_matches_nothing(self):
        self.assertEqual(self.state(cand('?', 'Birth', '1850'), ya('I1', '', 'Birth', '1850')), 'nuevo')

    def test_a_different_place_in_the_same_year_is_revisar(self):
        row = ya('I1', 'Juan Sefra', 'Death', '1853', '', 'Conan')
        got = F.nuevo_state(cand('Juan Sefra', 'Death', '1853', '', 'Villa Uno'), known_rows(row))
        self.assertEqual(got[:2], ('revisar', 'mismo nombre, acto y anio, otro lugar'))

    def test_the_same_place_with_other_case_or_accents_consta_and_an_empty_place_does_not_contradict(self):
        row = ya('I1', 'Juan Sefra', 'Death', '1853', '1853-02-19', 'Con\u00e1n')
        self.assertEqual(self.state(cand('Juan Sefra', 'Death', '1853', '1853-02-19', 'CONAN'), row), 'ya consta')
        self.assertEqual(self.state(cand('Juan Sefra', 'Death', '1853', '1853-02-19', ''), row), 'ya consta')
        self.assertEqual(self.state(cand('Juan Sefra', 'Death', '1853', '1853-02-19', 'Villa'),
                                    ya('I1', 'Juan Sefra', 'Death', '1853', '1853-02-19')), 'ya consta')

    def test_two_full_dates_that_differ_are_revisar(self):
        row = ya('I1', 'Juan Sefra', 'Death', '1853', '1853-02-19')
        got = F.nuevo_state(cand('Juan Sefra', 'Death', '1853', '1853-02-20'), known_rows(row))
        self.assertEqual(got[:2], ('revisar', 'mismo nombre, acto y anio, otra fecha'))
        self.assertEqual(self.state(cand('Juan Sefra', 'Death', '1853', '1853-02-19'), row), 'ya consta')

    def test_a_year_only_date_does_not_contradict_a_full_date_in_either_direction(self):
        reason = ('revisar', 'mismo nombre, acto y anio, sin fecha completa')
        got = F.nuevo_state(cand('Juan Sefra', 'Death', '1853', '1853'), known_rows(ya('I1', 'Juan Sefra', 'Death', '1853', '1853-02-19')))
        self.assertEqual(got[:2], reason)
        got = F.nuevo_state(cand('Juan Sefra', 'Death', '1853', '1853-02-19'), known_rows(ya('I1', 'Juan Sefra', 'Death', '1853', '1853')))
        self.assertEqual(got[:2], reason)

    def test_the_same_name_with_more_words_in_the_same_year_is_revisar(self):
        got = F.nuevo_state(cand('Juan Sefra', 'Birth', '1850'), known_rows(ya('I1', 'Juan Sefra Quella', 'Birth', '1850')))
        self.assertEqual(got[:2], ('revisar', 'nombre parcial, mismo acto y anio'))
        got = F.nuevo_state(cand('Juan Sefra Quella', 'Birth', '1850'), known_rows(ya('I1', 'Juan Sefra', 'Birth', '1850')))
        self.assertEqual(got[0], 'revisar')

    def test_a_partial_name_in_another_year_is_nuevo(self):
        self.assertEqual(self.state(cand('Juan Sefra', 'Birth', '1851'), ya('I1', 'Juan Sefra Quella', 'Birth', '1850')), 'nuevo')

    def test_a_single_word_is_not_a_partial_match(self):
        self.assertEqual(self.state(cand('Juan', 'Birth', '1850'), ya('I1', 'Juan Sefra', 'Birth', '1850')), 'nuevo')

    def test_the_event_id_decides_even_when_the_names_differ(self):
        got = F.nuevo_state(cand('Otro Nombre', 'Birth', '1900', eid='E7'), known_rows(ya('I1', 'Juan Sefra', 'Birth', '1850', '', '', 'E7')))
        self.assertEqual(got[:2], ('ya consta', 'mismo evento_id'))
        self.assertEqual(self.state(cand('Otro Nombre', 'Birth', '1900', eid='E8'), ya('I1', 'Juan Sefra', 'Birth', '1850', '', '', 'E7')), 'nuevo')

    def test_an_exact_match_later_in_the_file_beats_a_revisar_before_it(self):
        rows = (ya('I1', 'Juan Sefra', 'Birth', '1849'), ya('I2', 'Juan Sefra', 'Birth', '1850', '1850-03-14'))
        got = F.nuevo_state(cand('Juan Sefra', 'Birth', '1850', '1850-03-14'), known_rows(*rows))
        self.assertEqual((got[0], got[2]['persona_id']), ('ya consta', 'I2'))

    def test_a_year_that_is_not_four_digits_is_refused(self):
        for year in ('', '185', '18500', '1850a', 'c.1850'):
            with self.assertRaises(ValueError):
                F.nuevo_state(cand('Juan Sefra', 'Birth', year), known_rows(ya('I1', 'Juan Sefra', 'Birth', '1850')))

    def test_a_baptism_of_a_person_known_by_birth_is_revisar_and_the_other_way(self):
        got = F.nuevo_state(cand('Juan Sefra', 'Baptism', '1850'), known_rows(ya('I1', 'Juan Sefra', 'Birth', '1850')))
        self.assertEqual(got[:2], ('revisar', 'mismo nombre, nacimiento y bautismo'))
        self.assertEqual(self.state(cand('Juan Sefra', 'Birth', '1850'), ya('I1', 'Juan Sefra', 'Christening', '1850')), 'revisar')

    def test_birth_and_baptism_may_fall_in_neighbouring_years_but_not_two_apart(self):
        row = ya('I1', 'Juan Sefra', 'Birth', '1850')
        for year in ('1849', '1851'):
            self.assertEqual(self.state(cand('Juan Sefra', 'Baptism', year), row), 'revisar')
        for year in ('1848', '1852'):
            self.assertEqual(self.state(cand('Juan Sefra', 'Baptism', year), row), 'nuevo')

    def test_birth_and_baptism_of_another_person_or_with_no_year_are_nuevo(self):
        self.assertEqual(self.state(cand('Juan Sefra', 'Baptism', '1850'), ya('I1', 'Juan Lando', 'Birth', '1850')), 'nuevo')
        self.assertEqual(self.state(cand('Juan Sefra', 'Baptism', '1850'), ya('I1', 'Juan Sefra', 'Birth', '')), 'nuevo')
        self.assertEqual(self.state(cand('?', 'Baptism', '1850'), ya('I1', '', 'Birth', '1850')), 'nuevo')
        self.assertEqual(self.state(cand('Juan Sefra', 'Baptism', '1850'), ya('I1', 'Juan', 'Birth', '1850')), 'nuevo')
        self.assertEqual(self.state(cand('Juan', 'Baptism', '1850'), ya('I1', 'Juan Sefra', 'Birth', '1850')), 'nuevo')

    def test_a_death_is_not_a_birth_or_a_baptism(self):
        self.assertEqual(self.state(cand('Juan Sefra', 'Death', '1850'), ya('I1', 'Juan Sefra', 'Birth', '1850')), 'nuevo')

    def test_cli_a_bad_year_prints_no_rows(self):
        known = index_file(ya('I1', 'Juan Sefra', 'Birth', '1850'), head=YA_HEAD)
        cands = index_file('Juan Sefra,Birth,1850,,,', 'Ana Lando,Birth,18x0,,,', head=CAND_HEAD)
        code, out, _ = run('nuevo', cands, known)
        self.assertEqual((code, out), (2, ''))

    def test_cli_prints_a_csv_with_the_matching_ids_and_a_summary(self):
        known = index_file(ya('I1', 'Juan Sefra', 'Birth', '1850', '1850-03-14', '', 'E1'), head=YA_HEAD)
        cands = index_file('Juan Sefra,Birth,1850,1850-03-14,,', 'Ana Lando,Birth,1850,,,', 'Juan Sefra,Birth,1851,,,', head=CAND_HEAD)
        code, out, err = run('nuevo', cands, known)
        self.assertEqual(code, 0)
        lines = out.splitlines()
        self.assertEqual(lines[0], ','.join(F.NUEVO_OUT))
        self.assertEqual(lines[1], 'ya consta,"mismo nombre, acto y fecha completa",Juan Sefra,Birth,1850,1850-03-14,,,I1,E1')
        self.assertEqual(lines[2], 'nuevo,sin acto parecido en ya-constan,Ana Lando,Birth,1850,,,,,')
        self.assertTrue(lines[3].startswith('revisar,'))
        self.assertIn('3 candidates: 1 ya consta, 1 revisar, 1 nuevo', err)
        self.assertNotIn('a candidate match is a reading lead', err)

    def test_cli_a_file_without_the_columns_exits_2(self):
        known = index_file(ya('I1', 'Juan Sefra', 'Birth', '1850'), head=YA_HEAD)
        bad = index_file('a,b', head='a,b')
        code, _, err = run('nuevo', bad, known)
        self.assertEqual(code, 2)
        self.assertIn('candidates file, missing columns: persona, evento, anio', err)
        cands = index_file('Juan Sefra,Birth,1850,,,', head=CAND_HEAD)
        code, _, err = run('nuevo', cands, bad)
        self.assertEqual(code, 2)
        self.assertIn('ya-constan file, missing columns', err)

    def test_cli_reads_files_saved_with_a_byte_order_mark_and_a_missing_file_exits_2(self):
        known = index_file(ya('I1', 'Juan Sefra', 'Birth', '1850'), head=YA_HEAD, bom=True)
        cands = index_file('Juan Sefra,Birth,1850,,,', head=CAND_HEAD, bom=True)
        self.assertEqual(run('nuevo', cands, known)[0], 0)
        self.assertEqual(run('nuevo', cands, '/nonexistent/ya.csv')[0], 2)

    def test_cli_a_bad_year_exits_2(self):
        known = index_file(ya('I1', 'Juan Sefra', 'Birth', '1850'), head=YA_HEAD)
        cands = index_file('Juan Sefra,Birth,18x0,,,', head=CAND_HEAD)
        self.assertEqual(run('nuevo', cands, known)[0], 2)


def map_file(*lines, header='image\tref'):
    fh = tempfile.NamedTemporaryFile('w', suffix='.tsv', delete=False, encoding='utf-8')
    fh.write('\n'.join(([header] if header else []) + list(lines)) + '\n')
    fh.close()
    return fh.name


def check(*lines, total=None, header='image\tref'):
    return F.arkmap_problems(F.arkmap_entries(map_file(*lines, header=header)), total)


class ArkmapCheckTest(unittest.TestCase):
    def test_a_whole_map_has_no_problems(self):
        self.assertEqual(check('1\tTH-1', '2\tTH-2', '3\tTH-3'), [])

    def test_the_order_of_the_rows_does_not_matter(self):
        self.assertEqual(check('3\tTH-3', '1\tTH-1', '2\tTH-2'), [])

    def test_a_gap_is_a_range_and_a_single_number_is_not(self):
        got = check('1\tA', '2\tB', '5\tC', '7\tD', '10\tE')
        self.assertEqual(got, ['images missing: 3-4, 6, 8-9'])

    def test_two_missing_numbers_in_a_row_are_a_range_of_two(self):
        self.assertEqual(check('1\tA', '4\tB'), ['images missing: 2-3'])

    def test_a_map_that_does_not_start_at_1_misses_the_first_images(self):
        self.assertEqual(check('3\tA', '4\tB'), ['images missing: 1-2'])
        self.assertEqual(check('2\tA', '3\tB'), ['images missing: 1'])

    def test_total_catches_a_missing_tail(self):
        self.assertEqual(check('1\tA', '2\tB', total=4), ['images missing: 3-4'])
        self.assertEqual(check('1\tA', '2\tB', total=2), [])

    def test_total_catches_an_image_above_it_and_it_is_not_also_a_gap(self):
        got = check('1\tA', '2\tB', '3\tC', total=2)
        self.assertEqual(got, ['line 4: image 3 is above the total 2'])

    def test_image_zero_is_below_1(self):
        got = check('0\tA', '1\tB')
        self.assertEqual(got, ['line 2: image number 0 is below 1'])

    def test_a_repeated_image_number_names_the_first_line(self):
        got = check('1\tA', '2\tB', '2\tC')
        self.assertEqual(got, ['line 4: image 2 is repeated (first at line 3)'])

    def test_the_same_image_and_reference_twice_is_a_repeat_but_not_a_shared_reference(self):
        got = check('1\tA', '1\tA')
        self.assertEqual(got, ['line 3: image 1 is repeated (first at line 2)'])

    def test_a_reference_on_two_images_is_reported(self):
        got = check('1\tA', '2\tA')
        self.assertEqual(got, ['line 3: the reference of image 2 is also the one of image 1'])

    def test_an_image_without_a_reference_is_reported(self):
        self.assertEqual(check('1\tA', '2\t'), ['line 3: image 2 has no reference'])
        self.assertEqual(check('1\tA', '2'), ['line 3: image 2 has no reference'])

    def test_two_images_without_a_reference_do_not_share_one(self):
        got = check('1\t', '2\t')
        self.assertEqual(got, ['line 2: image 1 has no reference', 'line 3: image 2 has no reference'])

    def test_an_image_number_that_is_not_a_whole_number_is_reported_and_skipped(self):
        got = check('1\tA', 'x\tB', '1.5\tC', '2\tD')
        self.assertEqual(got, ["line 3: the image number is not a whole number: 'x'",
                               "line 4: the image number is not a whole number: '1.5'"])

    def test_a_map_with_only_bad_rows_is_not_also_empty(self):
        self.assertEqual(check('x\tA'), ["line 2: the image number is not a whole number: 'x'"])

    def test_a_number_with_spaces_or_a_superscript_digit_is_refused_as_the_scanner_would_skip_it(self):
        got = check('1\tA', ' 2\tB', '3\tC')
        self.assertEqual(got, ["line 3: the image number is not a whole number: ' 2'", 'images missing: 2'])
        self.assertEqual(check('1\tA', '2 \tB')[0], "line 3: the image number is not a whole number: '2 '")
        self.assertEqual(check('1\tA', '\u00b2\tB')[0], "line 3: the image number is not a whole number: '\u00b2'")

    def test_a_first_line_that_is_not_a_column_name_is_a_row_not_a_header(self):
        got = check('abc\tref', '1\tA', '2\tB', header=None)
        self.assertEqual(got, ["line 1: the image number is not a whole number: 'abc'"])
        self.assertEqual(check('2\tB', header=' 1\tA'), ["line 1: the image number is not a whole number: ' 1'", 'images missing: 1'])

    def test_the_known_column_names_are_headers_in_any_case_or_spacing(self):
        for name in ('image', 'Image', ' IMAGEN ', 'n', 'num', 'number', 'numero', 'im'):
            self.assertEqual(check('1\tA', header=name + '\tref'), [])

    def test_a_reference_with_spaces_around_it_is_reported(self):
        self.assertEqual(check('1\t A'), ['line 2: the reference of image 1 has spaces around it'])
        self.assertEqual(check('1\tA '), ['line 2: the reference of image 1 has spaces around it'])

    def test_a_reference_of_only_spaces_is_no_reference_and_two_of_them_do_not_share_one(self):
        got = check('1\t ', '2\t ')
        self.assertEqual(got, ['line 2: image 1 has no reference', 'line 3: image 2 has no reference'])

    def test_a_json_list_is_refused(self):
        with self.assertRaises(ValueError):
            F.arkmap_entries(table_file('[1, 2]'))

    def test_a_negative_number_is_not_a_whole_number(self):
        self.assertEqual(check('-1\tA', '1\tB'), ["line 2: the image number is not a whole number: '-1'"])

    def test_the_header_is_skipped_and_a_map_without_one_is_read(self):
        self.assertEqual(check('1\tA', header=None), [])
        self.assertEqual(check('1\tA', header='numero\treferencia'), [])

    def test_a_non_number_after_the_first_line_is_a_problem_not_a_header(self):
        got = check('1\tA', 'image\tref')
        self.assertEqual(got, ["line 3: the image number is not a whole number: 'image'"])

    def test_blank_lines_are_ignored_and_line_numbers_stay_true(self):
        got = check('1\tA', '', '1\tB')
        self.assertEqual(got, ['line 4: image 1 is repeated (first at line 2)'])

    def test_an_empty_map_is_a_problem(self):
        self.assertEqual(check(header=None), ['the map has no rows'])
        self.assertEqual(check(), ['the map has no rows'])

    def test_json_keeps_repeated_keys_and_rejects_nontext_references(self):
        code, out, _ = run('arkmap-check', table_file('{"1":"A","1":"B"}'))
        self.assertEqual(code, 1)
        self.assertIn('image 1 is repeated', out)
        for value in ('{}', '["A"]', 'false'):
            self.assertEqual(run('arkmap-check', table_file('{"1":' + value + '}'))[0], 2)

    def test_a_json_object_is_read_like_a_tsv(self):
        path = table_file('{"1": "A", "3": "B", "2": null}')
        got = F.arkmap_problems(F.arkmap_entries(path))
        self.assertEqual(got, ['key 2: image 2 has no reference'])
        path = table_file('{"1": "A", "3": "B"}')
        self.assertEqual(F.arkmap_problems(F.arkmap_entries(path)), ['images missing: 2'])

    def test_a_json_that_is_not_an_object_or_broken_is_refused(self):
        with self.assertRaises(ValueError):
            F.arkmap_entries(table_file('{"1": '))

    def test_the_real_shape_of_a_thousand_images_is_whole(self):
        lines = ['%d\tTH-266-11542-%d-%d' % (i, 100000 + i, i % 97) for i in range(1, 1001)]
        self.assertEqual(check(*lines, total=1000), [])

    def test_cli_ok_exits_0(self):
        code, out, _ = run('arkmap-check', map_file('1\tA', '2\tB'))
        self.assertEqual((code, out), (0, 'ok 2 images\n'))

    def test_cli_problems_exit_1_one_line_each(self):
        code, out, _ = run('arkmap-check', map_file('1\tA', '3\tB'), '--total', '4')
        self.assertEqual((code, out), (1, 'images missing: 2, 4\n'))

    def test_cli_a_file_with_a_byte_order_mark_is_read(self):
        fh = tempfile.NamedTemporaryFile('w', suffix='.tsv', delete=False, encoding='utf-8-sig')
        fh.write('image\tref\n1\tA\n2\tB\n')
        fh.close()
        self.assertEqual(run('arkmap-check', fh.name)[:2], (0, 'ok 2 images\n'))

    def test_cli_a_missing_file_a_broken_json_and_a_bad_total_exit_2(self):
        self.assertEqual(run('arkmap-check', '/nonexistent/map.tsv')[0], 2)
        self.assertEqual(run('arkmap-check', table_file('{"1": '))[0], 2)
        self.assertEqual(run('arkmap-check', map_file('1\tA'), '--total', '0')[0], 2)


def cj(*cands):
    return table_file(json.dumps({'candidates': list(cands)}))


def gcand(name, events, date='', **extra):
    return dict(dict(name=name, events=events, date=date, source='synthetic'), **extra)


class NuevoPersonsTest(unittest.TestCase):
    """gwt-fulltext nuevo --persons: one answer per person of a persons.tsv of gwt-read."""
    HEAD = 'name\tyears\tfather\tmother\trecords\tplaces\troles\tarks\tparents'

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def files(self, people, *known):
        pp = os.path.join(self.tmp.name, 'p.tsv')
        with open(pp, 'w', encoding='utf-8') as fh:
            fh.write(self.HEAD + '\n' + ''.join('\t'.join(p) + '\n' for p in people))
        kp = os.path.join(self.tmp.name, 'k.csv')
        with open(kp, 'w', encoding='utf-8') as fh:
            fh.write(YA_HEAD + '\n' + ''.join(k + '\n' for k in known))
        return pp, kp

    def person(self, name, years, places='', arks='QZZ1-AAA'):
        return (name, years, '', '', '1', places, 'Principal', arks, '')

    def rows(self, people, *known, evento='Birth'):
        pp, kp = self.files(people, *known)
        code, out, err = run('nuevo', '--persons', pp, '--evento', evento, kp)
        import csv as _csv
        return code, list(_csv.reader(out.splitlines())), err

    def test_a_person_known_in_the_same_year_is_revisar_with_its_id_and_arks_never_ya_consta(self):
        code, rows, _ = self.rows([self.person('Ana Zorvalo', '1851', arks='QZZ1-AAA,QZZ1-AAB')],
                                  ya('I1', 'Ana Zorvalo', 'Birth', '1851', '1851-05-02'))
        self.assertEqual(code, 0)
        self.assertEqual(rows[0][-1], 'arks')
        self.assertEqual((rows[1][0], rows[1][1], rows[1][8], rows[1][-1]),
                         ('revisar', 'mismo nombre, acto y anio, sin fecha completa', 'I1', 'QZZ1-AAA,QZZ1-AAB'))

    def test_a_years_range_is_tried_at_both_ends_and_the_better_state_kept(self):
        code, rows, _ = self.rows([self.person('Ana Zorvalo', '1851-1852')], ya('I1', 'Ana Zorvalo Quella', 'Birth', '1852'))
        self.assertEqual((rows[1][0], rows[1][4]), ('revisar', '1852'))
        code, rows, _ = self.rows([self.person('Ana Zorvalo', '1851-1852')], ya('I1', 'Ana Zorvalo Quella', 'Birth', '1850'))
        self.assertEqual(rows[1][0], 'nuevo')

    def test_nobody_in_the_tree_is_nuevo(self):
        code, rows, err = self.rows([self.person('Ana Zorvalo', '1851')], ya('I1', 'Rosa Quirell', 'Birth', '1851'))
        self.assertEqual(rows[1][0], 'nuevo')
        self.assertIn('1 people as Birth: 0 ya consta, 0 revisar, 1 nuevo', err)

    def test_a_person_with_no_year_or_an_unreadable_one_is_revisar_never_nuevo(self):
        code, rows, _ = self.rows([self.person('Ana Zorvalo', ''), self.person('Rosa Quirell', '18x5')],
                                  ya('I1', 'Luis Brin', 'Birth', '1851'))
        self.assertEqual([(r[0], r[1]) for r in rows[1:]], [('revisar', 'sin anio: nada que cruzar'),
                                                           ('revisar', 'anio ilegible')])

    def person_full(self, name, years, father='', mother='', parents='', arks='QZZ1-AAA'):
        return (name, years, father, mother, '1', '', 'Principal', arks, parents)

    def test_a_parent_already_in_the_tree_turns_nuevo_into_revisar(self):
        code, rows, _ = self.rows([self.person_full('Ana Zorvalo Quirell', '1851', father='Luis Zorvalo')],
                                  ya('I9', 'Luis Zorvalo', 'Birth', '1820'))
        self.assertEqual(code, 0)
        self.assertEqual((rows[1][0], rows[1][1], rows[1][8]),
                         ('revisar', 'un progenitor ya consta: Luis Zorvalo (I9)', ''),
                         'the id columns are the person match only, never the parent')

    def test_the_mother_and_the_sexless_parents_also_hint(self):
        code, rows, _ = self.rows([self.person_full('Ana Zorvalo', '1851', mother='Rosa Quirell Brin')],
                                  ya('I9', 'Rosa Quirell Brin', 'Death', '1890'))
        self.assertEqual(rows[1][0], 'revisar')
        code, rows, _ = self.rows([self.person_full('Ana Zorvalo', '1851', parents='Luis Zorvalo / Rosa Quirell')],
                                  ya('I9', 'Rosa Quirell', 'Birth', '1825'))
        self.assertEqual((rows[1][0], rows[1][1]), ('revisar', 'un progenitor ya consta: Rosa Quirell (I9)'))

    def test_a_parent_who_is_not_in_the_tree_keeps_nuevo(self):
        code, rows, _ = self.rows([self.person_full('Ana Zorvalo', '1851', father='Luis Zorvalo')],
                                  ya('I1', 'Otro Apellido Distinto', 'Birth', '1820'))
        self.assertEqual(rows[1][0], 'nuevo')

    def test_a_one_word_parent_never_hints(self):
        code, rows, _ = self.rows([self.person_full('Ana Zorvalo', '1851', father='Luis')],
                                  ya('I9', 'Luis', 'Birth', '1820'))
        self.assertEqual(rows[1][0], 'nuevo')

    def test_ya_consta_and_revisar_verdicts_do_not_change(self):
        code, rows, _ = self.rows([self.person_full('Ana Zorvalo', '1851', father='Luis Zorvalo')],
                                  ya('I1', 'Ana Zorvalo', 'Birth', '1851'), ya('I9', 'Luis Zorvalo', 'Birth', '1820'))
        self.assertEqual((rows[1][0], rows[1][1], rows[1][8]), ('revisar', 'mismo nombre, acto y anio, sin fecha completa', 'I1'))
        code, rows, _ = self.rows([self.person_full('Ana Zorvalo', '1851', father='Luis Zorvalo')],
                                  ya('I1', 'Ana Zorvalo', 'Birth', '1853'), ya('I9', 'Luis Zorvalo', 'Birth', '1820'))
        self.assertEqual((rows[1][0], rows[1][1]), ('revisar', 'mismo nombre y acto, otro anio'))

    def test_the_parent_match_ignores_case_accents_and_word_order(self):
        code, rows, _ = self.rows([self.person_full('Ana Zorvalo', '1851', father='Zorvalo LUIS')],
                                  ya('I9', 'Luis Zorvalo', 'Birth', '1820'))
        self.assertEqual(rows[1][0], 'revisar')
        code, rows, _ = self.rows([self.person_full('Ana Zorvalo', '1851', father='Rosa Quir\xe9ll')],
                                  ya('I9', 'Rosa Quirell', 'Birth', '1825'))
        self.assertEqual(rows[1][0], 'revisar')

    def test_a_person_with_no_name_is_skipped_and_counted(self):
        code, rows, err = self.rows([self.person('', '1851'), self.person('Ana Zorvalo', '1851')])
        self.assertEqual(len(rows), 2)
        self.assertIn('1 people skipped: no name', err)

    def test_the_event_is_chosen_and_must_be_a_known_word(self):
        pp, kp = self.files([self.person('Ana Zorvalo', '1851')])
        self.assertEqual(run('nuevo', '--persons', pp, '--evento', 'Nacimiento', kp)[0], 2)
        self.assertEqual(run('nuevo', '--persons', pp, kp)[0], 2)
        self.assertEqual(run('nuevo', '--persons', pp, '--evento', 'bAPTISM', kp)[0], 0)
        for evento in ('Marriage', 'Death'):  # the years of a persons.tsv are birth years
            code, out, err = run('nuevo', '--persons', pp, '--evento', evento, kp)
            self.assertEqual((code, out), (2, ''), evento)
            self.assertIn('birth years', err)

    def test_the_arguments_must_fit_the_mode(self):
        pp, kp = self.files([self.person('Ana Zorvalo', '1851')])
        self.assertEqual(run('nuevo', '--persons', pp, '--evento', 'Birth', kp, kp)[0], 2)
        self.assertEqual(run('nuevo', kp, kp, '--evento', 'Birth')[0], 2)

    def test_a_file_that_is_not_a_persons_tsv_is_refused(self):
        pp, kp = self.files([])
        with open(pp, 'w', encoding='utf-8') as fh:
            fh.write('persona,evento,anio\nAna,Birth,1851\n')
        code, out, err = run('nuevo', '--persons', pp, '--evento', 'Birth', kp)
        self.assertEqual((code, out), (2, ''))
        self.assertIn('not a persons.tsv', err)

    def test_a_baptism_against_a_birth_of_the_tree_is_revisar(self):
        code, rows, _ = self.rows([self.person('Ana Zorvalo', '1851')], ya('I1', 'Ana Zorvalo', 'Birth', '1851'), evento='Baptism')
        self.assertEqual((rows[1][0], rows[1][1]), ('revisar', 'mismo nombre, nacimiento y bautismo'))

    def test_the_places_of_a_person_are_not_compared(self):
        code, rows, _ = self.rows([self.person('Ana Zorvalo', '1851', places='Villazul / Montefrio')],
                                  ya('I1', 'Ana Zorvalo', 'Birth', '1851', place='Otro Lugar'))
        self.assertEqual((rows[1][0], rows[1][1]), ('revisar', 'mismo nombre, acto y anio, sin fecha completa'))


class NuevoJsonTest(unittest.TestCase):
    def rows(self, *cands):
        return F.normalized_rows({'candidates': list(cands)})

    def test_each_event_is_one_row_with_a_capitalised_kind(self):
        rows, skipped = self.rows(gcand('Juan Sefra', {'birth': {'year': 1850, 'place': 'Villa Uno'}}))
        self.assertEqual(skipped, 0)
        self.assertEqual(rows, [{'persona': 'Juan Sefra', 'evento': 'Birth', 'anio': '1850', 'fecha': '',
                                 'lugar': 'Villa Uno', 'evento_id': ''}])

    def test_new_and_legacy_genae_baptisms_are_never_crossed_as_birth(self):
        known = index_file(ya('I1', 'Juan Sefra', 'Birth', '1850'), head=YA_HEAD)
        for kind in ('baptism', 'birth'):
            path = cj(gcand('Juan Sefra', {kind: {'year': 1850}}, source='genae', id='bautismos-9000001'))
            code, out, _ = run('nuevo', path, known)
            self.assertEqual(code, 0)
            self.assertTrue(out.splitlines()[1].startswith('revisar,'))
            self.assertIn(',Baptism,1850,', out)

    def test_unknown_old_b_row_is_review_and_block_identifies_baptism(self):
        fixture = os.path.join(os.path.dirname(__file__), '..', 'rank', 'fixtures', 'genae-legacy-b.json')
        with open(fixture, encoding='utf-8') as f:
            c = json.load(f)['candidates'][0]
        url = c.pop('url')
        known = index_file(ya('I1', c['name'], 'Birth', '1851'), head=YA_HEAD)
        code, out, _ = run('nuevo', cj(c), known)
        self.assertEqual(code, 0)
        self.assertTrue(out.splitlines()[1].startswith('revisar,'))
        self.assertIn(',Unclassified,1851,', out)
        c['url'] = url
        rows, skipped = self.rows(c)
        self.assertEqual(([row['evento'] for row in rows], skipped), (['Baptism'], 0))

    def test_explicit_birth_and_baptism_remain_two_distinct_events(self):
        rows, skipped = self.rows(gcand('Juan Sefra', {'birth': {'year': 1850}, 'baptism': {'year': 1851}},
                                         source='genae', id='bautismos-9000002', role='bautismos'))
        self.assertEqual(([row['evento'] for row in rows], skipped), (['Birth', 'Baptism'], 0))

    def test_a_candidate_with_two_events_gives_two_rows_and_no_date(self):
        rows, _ = self.rows(gcand('Juan Sefra', {'birth': {'year': 1850}, 'death': {'year': 1900}}, '01/02/1850'))
        self.assertEqual([(r['evento'], r['anio'], r['fecha']) for r in rows], [('Birth', '1850', ''), ('Death', '1900', '')])

    def test_the_date_of_a_single_event_becomes_year_month_day_when_its_year_matches(self):
        rows, _ = self.rows(gcand('Ana Lando', {'marriage': {'year': 1904}}, '29/4/1904'))
        self.assertEqual((rows[0]['evento'], rows[0]['fecha']), ('Marriage', '1904-04-29'))
        rows, _ = self.rows(gcand('Ana Lando', {'marriage': {'year': 1904}}, '29/04/1905'))
        self.assertEqual(rows[0]['fecha'], '')
        rows, _ = self.rows(gcand('Ana Lando', {'marriage': {'year': 1904}}, '1904'))
        self.assertEqual(rows[0]['fecha'], '')

    def test_a_date_that_is_not_a_real_day_gives_no_date(self):
        for date in ('45/13/1773', '31/04/1773', '29/02/1773', '00/01/1773', '01/00/1773'):
            rows, _ = self.rows(gcand('Ana Lando', {'marriage': {'year': 1773}}, date))
            self.assertEqual(rows[0]['fecha'], '', date)
        rows, _ = self.rows(gcand('Ana Lando', {'marriage': {'year': 1772}}, '29/02/1772'))
        self.assertEqual(rows[0]['fecha'], '1772-02-29')

    def test_an_event_with_no_year_a_text_year_or_a_range_is_skipped_and_counted(self):
        rows, skipped = self.rows(gcand('A B', {'birth': {'place': 'x'}}), gcand('C D', {'birth': {'year': 'c.1850'}}),
                                  gcand('E F', {'birth': {'year': 1850, 'year_to': 1855}}),
                                  gcand('G H', {'birth': {'year': 1850, 'year_to': 1850}}))
        self.assertEqual((len(rows), skipped), (1, 3))

    def test_a_candidate_with_no_name_or_no_events_is_skipped_and_counted(self):
        self.assertEqual(self.rows(gcand('', {'birth': {'year': 1850}})), ([], 1))
        self.assertEqual(self.rows(gcand('A B', {})), ([], 1))
        self.assertEqual(self.rows({'name': 'C D'}), ([], 1))
        self.assertEqual(self.rows({'name': 'E F', 'events': [1]}), ([], 1))
        self.assertEqual(self.rows('not a candidate'), ([], 1))
        self.assertEqual(self.rows(gcand('A B', {'birth': {'year': 1850}}), {'name': 'C D'})[1], 1)

    def test_a_file_that_is_not_a_candidates_object_is_refused(self):
        for data in ([], {}, {'candidates': 5}, {'candidates': {}}):
            with self.assertRaises(ValueError):
                F.normalized_rows(data)

    def test_cli_reads_a_candidates_json_and_crosses_it_like_a_csv(self):
        known = index_file(ya('I1', 'Juan Sefra', 'Birth', '1850', '1850-03-14', 'Villa Uno', 'E1'), head=YA_HEAD)
        path = cj(gcand('Juan Sefra', {'birth': {'year': 1850, 'place': 'Villa Uno'}}, '14/03/1850'),
                  gcand('Ana Lando', {'marriage': {'year': 1904, 'place': 'Villa Dos'}}, '29/04/1904'))
        code, out, err = run('nuevo', path, known)
        self.assertEqual(code, 0)
        lines = out.splitlines()
        self.assertTrue(lines[1].startswith('ya consta,'))
        self.assertTrue(lines[2].startswith('nuevo,'))
        self.assertIn('2 candidates: 1 ya consta, 0 revisar, 1 nuevo', err)
        self.assertIn('a candidate match is a reading lead', err)

    def test_cli_says_how_many_events_were_skipped(self):
        known = index_file(ya('I1', 'Juan Sefra', 'Birth', '1850'), head=YA_HEAD)
        path = cj(gcand('Juan Sefra', {'birth': {'year': 1850}}), gcand('Ana Lando', {'birth': {}}))
        code, _, err = run('nuevo', path, known)
        self.assertEqual(code, 0)
        self.assertIn('1 events skipped: no name, no events or no four-digit year', err)

    def test_cli_a_json_list_a_broken_json_and_a_json_with_a_byte_order_mark(self):
        known = index_file(ya('I1', 'Juan Sefra', 'Birth', '1850'), head=YA_HEAD)
        self.assertEqual(run('nuevo', table_file('[1, 2]'), known)[0], 2)
        self.assertEqual(run('nuevo', table_file('{"candidates": '), known)[0], 2)
        fh = tempfile.NamedTemporaryFile('w', suffix='.json', delete=False, encoding='utf-8-sig')
        fh.write(json.dumps({'candidates': [gcand('Juan Sefra', {'birth': {'year': 1850}})]}))
        fh.close()
        self.assertEqual(run('nuevo', fh.name, known)[0], 0)

    def test_cli_a_csv_is_still_read_as_a_csv_and_has_no_genae_note(self):
        known = index_file(ya('I1', 'Juan Sefra', 'Birth', '1850'), head=YA_HEAD)
        cands = index_file('Juan Sefra,Birth,1850,,,', head=CAND_HEAD)
        code, _, err = run('nuevo', cands, known)
        self.assertEqual(code, 0)
        self.assertNotIn('a candidate match is a reading lead', err)

    def test_cli_a_json_with_no_ya_consta_has_no_genae_note(self):
        known = index_file(ya('I1', 'Juan Sefra', 'Birth', '1850'), head=YA_HEAD)
        code, _, err = run('nuevo', cj(gcand('Ana Lando', {'birth': {'year': 1850}})), known)
        self.assertEqual(code, 0)
        self.assertNotIn('a candidate match is a reading lead', err)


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
        self.assertEqual(len(out.splitlines()), 9)  # the text, then dobar, dovar, dobas, dobal, dober, dobars, ladobar, eldobar; a rr never ends a word

    def test_cli_repeated_text_listed_once(self):
        _, out, _ = run('url', '--group', GROUP, '--text', 'dobar', '--variants', 'Dobar')
        self.assertEqual(len(out.splitlines()), 8)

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

    def test_the_line_of_every_hit_is_the_one_a_count_from_the_start_gives(self):
        rnd = random.Random(7)
        for _ in range(200):
            text = ''.join(rnd.choice(['Erbau Sola', 'Erbau\nSola', 'Erbau \n\n Sola', '\n', ' ', ' vecino ', '\r\n'])
                           for _ in range(30))
            starts = [m.start() for m in re.finditer(r'\bErbau\s+Sola\b', text)]
            self.assertEqual([h[0] for h in F.phrase_hits(text, 'Erbau Sola')],
                             [text.count('\n', 0, at) + 1 for at in starts])

    def test_the_text_before_a_hit_is_not_counted_again_for_the_next_one(self):
        class Text(str):
            counted = 0

            def count(self, sub, start=0, end=None):
                Text.counted += end - start
                return super().count(sub, start, end)

        text = Text('dijo Erbau Sola\n' * 50)
        self.assertEqual([h[0] for h in F.phrase_hits(text, 'Erbau Sola')], list(range(1, 51)))
        self.assertLessEqual(Text.counted, len(text))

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


def tok(text, kind=None, sub=None, orig=None, **extra):
    out = {'id': 'x', 'text': text, 'rect': '0,0,1,1'}
    if kind:
        out['type'] = kind
    if sub:
        out['subType'] = sub
    if orig:
        out['orig'] = orig
    out.update(extra)
    return out


def sls_answer(regions, props=None):
    stuff = {'metadata': {'properties': [{'name': k, 'value': v} for k, v in (props or {}).items()]},
             'pages': [{'filename': 'img-1.jpg', 'pageWidth': 100, 'pageHeight': 100, 'id': 'P1'}],
             'regions': regions}
    return {'stuff': stuff}


def region(*lines):
    return {'id': 'R', 'lines': [{'id': 'l', 'rect': '0,0,1,1', 'tokens': list(t)} for t in lines]}


def answer_file(data):
    return table_file(json.dumps(data))


class TranscriptTest(unittest.TestCase):
    def saved(self, data):
        path = answer_file(data)
        self.addCleanup(os.unlink, path)
        return path

    def test_lines_come_out_in_the_answers_reading_order_with_punctuation_tight(self):
        data = sls_answer([region([tok('Ana', 'PERSON_FEMALE', 'GIVEN'), tok('Zorvalo', 'PERSON_FEMALE', 'SURNAME'), tok(',')],
                                  [tok('hija'), tok('de'), tok('Luis')]),
                           region([tok('Villazul', 'LOCALE'), tok('.')])])
        code, out, _ = run('transcript', self.saved(data))
        self.assertEqual(code, 0)
        self.assertEqual(out, 'Ana Zorvalo,\nhija de Luis\nVillazul.\n')

    def test_an_opening_mark_is_joined_to_the_word_after_it(self):
        data = sls_answer([region([tok('dijo'), tok('\u00bf'), tok('quien'), tok('?')], [tok('('), tok('hija'), tok(')')], [tok('\u00a1'), tok('Ana'), tok('!')])])
        code, out, _ = run('transcript', self.saved(data))
        self.assertEqual((code, out), (0, 'dijo \u00bfquien?\n(hija)\n\u00a1Ana!\n'))

    def test_a_token_without_text_or_with_blank_text_is_skipped_and_an_empty_line_dropped(self):
        data = sls_answer([region([tok('uno'), {'id': 'n'}, tok('   '), {'text': 5}, tok('dos')], [tok(' ')], [tok('tres')])])
        code, out, _ = run('transcript', self.saved(data))
        self.assertEqual((code, out), (0, 'uno dos\ntres\n'))

    def test_a_saved_envelope_is_read_like_the_bare_answer(self):
        data = {'url': 'https://archive.invalid/x', 'json': sls_answer([region([tok('hola')])])}
        self.assertEqual(run('transcript', self.saved(data))[1], 'hola\n')

    def test_entities_lists_only_the_tagged_tokens_with_their_line_and_original(self):
        data = sls_answer([region([tok('Ana', 'PERSON_FEMALE', 'GIVEN', orig='Aaa'), tok('de')],
                                  [tok('Villazul', 'LOCALE'), tok('Zorvalo', 'PERSON_MALE', 'SURNAME')])])
        code, out, _ = run('transcript', self.saved(data), '--entities')
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines(), ['1\tPERSON_FEMALE\tGIVEN\tAna\tAaa',
                                            '2\tLOCALE\t-\tVillazul\t-',
                                            '2\tPERSON_MALE\tSURNAME\tZorvalo\t-'])

    def test_header_prints_the_images_own_properties_first(self):
        data = sls_answer([region([tok('hola')])], {'FS_IMAGE_ID': 'IMG_00007', 'FS_IMAGE_APID': 'TH-0-1', 'OTHER': 'no'})
        out = run('transcript', self.saved(data), '--header')[1]
        self.assertEqual(out, '# FS_IMAGE_ID: IMG_00007\n# FS_IMAGE_APID: TH-0-1\nhola\n')
        self.assertNotIn('#', run('transcript', self.saved(data))[1])

    def test_an_image_with_no_transcription_exits_1_and_says_so(self):
        for regions in ([], [region()], [region([tok(' ')])]):
            code, out, err = run('transcript', self.saved(sls_answer(regions)))
            self.assertEqual((code, out), (1, ''))
            self.assertIn('no transcription', err)

    def test_what_is_not_an_image_records_answer_exits_2(self):
        for data in ([], 'x', {}, {'stuff': {}}, {'stuff': {'regions': 'no'}}, {'json': {'regions': []}}):
            code, out, _ = run('transcript', self.saved(data))
            self.assertEqual((code, out), (2, ''), data)

    def test_a_capture_cut_short_exits_2_and_says_it_was_cut(self):
        path = table_file('{"stuff": {"regions": [{"lines": [{"tokens": [{"text": "Ana')
        self.addCleanup(os.unlink, path)
        code, out, err = run('transcript', path)
        self.assertEqual((code, out), (2, ''))
        self.assertIn('cut short', err)

    def test_the_text_feeds_scan_with_the_same_line_numbers(self):
        data = sls_answer([region([tok('Ana'), tok('Zorvalo', 'PERSON_FEMALE', 'SURNAME')], [tok('Dobar')])])
        text = run('transcript', self.saved(data))[1]
        txt = table_file(text)
        self.addCleanup(os.unlink, txt)
        code, out, _ = run('scan', txt, '--name', 'Dobar')
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith('2\t'))


class Review302Test(unittest.TestCase):
    """Regression tests for the review of PR 302 on gwt-fulltext."""

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        self.csv = os.path.join(self.dir, 'hits.csv')

    def write(self, name, text, encoding='utf-8'):
        path = os.path.join(self.dir, name)
        with open(path, 'w', encoding=encoding) as fh:
            fh.write(text)
        return path

    # scan: an accent stored as a separate mark
    def test_scan_matches_a_decomposed_accent_and_shows_the_line_as_written(self):
        decomposed, composed = 'Závola', 'Z\xe1vola'
        line = 'hijo de ' + decomposed + ' y Ana'
        path = self.write('t.txt', line + '\n')
        code, out, _ = run('scan', path, '--name', composed, '--cutoff', '1')
        self.assertEqual(code, 0)
        self.assertEqual(out.split('\t')[:4], ['1', 'exact', composed, composed])
        self.assertEqual(out.rstrip('\n').split('\t')[4], line, 'the line is shown as written')
        self.assertEqual(F.scan([composed], [decomposed], 1), [(1, 'exact', composed, composed)])

    # log and ingest: the whole read, check and write is serialized
    def test_log_holds_the_csv_lock_from_the_read_through_the_write(self):
        import fcntl
        seen = []
        real_rows, real_write = F.log_rows, F.log_write

        def probe():
            with open(self.csv + '.lock', 'a', encoding='utf-8') as other:
                try:
                    fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    return True
                fcntl.flock(other, fcntl.LOCK_UN)
                return False

        def rows(path):
            seen.append(('read', probe()))
            return real_rows(path)

        def write(path, fresh):
            seen.append(('write', probe()))
            return real_write(path, fresh)

        F.log_rows, F.log_write = rows, write
        try:
            self.assertEqual(run('log', self.csv, '--group', GROUP, '--image', '12', '--name', 'Dobar')[0], 0)
        finally:
            F.log_rows, F.log_write = real_rows, real_write
        self.assertEqual(seen, [('read', True), ('write', True)])
        self.assertFalse(probe(), 'the lock is released when the command ends')

    def test_a_write_that_fails_halfway_leaves_the_old_csv_intact_and_the_hit_can_be_retried(self):
        original = 'group,image,name,phrase,note\r\n' + GROUP + ',11,Dobar,,first\r\n'
        self.write('hits.csv', original)
        real = F.csv.DictWriter

        class Broken(real):
            def writerows(self, rowdicts):
                self.writerow(rowdicts[0])
                raise OSError('disk full')

        F.csv.DictWriter = Broken
        try:
            code, _, err = run('log', self.csv, '--group', GROUP, '--image', '12', '--name', 'Dobar')
        finally:
            F.csv.DictWriter = real
        self.assertEqual(code, 2)
        self.assertIn('disk full', err)
        with open(self.csv, encoding='utf-8', newline='') as fh:
            self.assertEqual(fh.read(), original)
        self.assertEqual(sorted(os.listdir(self.dir)), ['hits.csv', 'hits.csv.lock'], 'no temporary file is left')
        self.assertEqual(run('log', self.csv, '--group', GROUP, '--image', '12', '--name', 'Dobar')[0], 0)
        self.assertEqual([r['image'] for r in F.log_rows(self.csv)], ['11', '12'])

    def test_the_replaced_csv_keeps_its_bytes_and_its_mode(self):
        original = '﻿group,image,name,phrase,note\n' + GROUP + ',11,Dobar,,first'
        self.write('hits.csv', original)
        os.chmod(self.csv, 0o640)
        self.assertEqual(run('log', self.csv, '--group', GROUP, '--image', '12', '--name', 'Dobar')[0], 0)
        with open(self.csv, encoding='utf-8', newline='') as fh:
            self.assertEqual(fh.read(), original + '\r\n' + GROUP + ',12,Dobar,,\r\n')
        self.assertEqual(os.stat(self.csv).st_mode & 0o777, 0o640)
        self.assertEqual(sorted(os.listdir(self.dir)), ['hits.csv', 'hits.csv.lock'], 'the temporary file is moved, not copied')

    def test_a_field_the_reader_could_not_read_back_is_refused_before_any_write(self):
        import csv as _csv
        limit = _csv.field_size_limit()
        src = self.write('seen.tsv', '12\tDobar\t\t' + 'x' * limit + '\n13\tDobar\t\t' + 'y' * (limit + 1) + '\n')
        code, out, err = run('log', self.csv, '--group', GROUP, '--from', src)
        self.assertEqual((code, out), (2, ''))
        self.assertIn('note of image 13', err)
        self.assertFalse(os.path.exists(self.csv), 'nothing is written, not even the row at the limit')
        src = self.write('seen.tsv', '12\tDobar\t\t' + 'x' * limit + '\n')
        self.assertEqual(run('log', self.csv, '--group', GROUP, '--from', src)[0], 0)
        self.assertEqual(len(F.log_rows(self.csv)[0]['note']), limit)
        for col in ('name', 'phrase'):
            row = {'group': GROUP, 'image': '20', 'name': 'Dobar', 'phrase': '', 'note': ''}
            row[col] = 'z' * (limit + 1)
            with self.assertRaises(ValueError):
                F.log_add(self.csv, [row])

    def test_ingest_refuses_a_query_the_reader_could_not_read_back(self):
        import csv as _csv
        res = self.write('res.json', json.dumps({'results': [{'id': '3:1:A', 'query': 'q' * (_csv.field_size_limit() + 1)}]}))
        code, _, err = run('ingest', res, self.csv, '--group', GROUP)
        self.assertEqual(code, 2)
        self.assertIn('name of image 3:1:A', err)
        self.assertFalse(os.path.exists(self.csv))

    # arkmap-check agrees with gwt-film, which reads the first line as the header
    def test_arkmap_check_flags_a_tsv_without_a_header(self):
        path = self.write('m.tsv', '1\tA\n2\tB\n')
        code, out, _ = run('arkmap-check', path)
        self.assertEqual(code, 1)
        self.assertEqual(out.splitlines(), ['line 1: no header line (image, reference): gwt-film skips the first line, so add a header'])
        for text in ('image\tref\n1\tA\n2\tB\n', '\n1\tA\n2\tB\n', '{"1": "A", "2": "B"}'):
            path = self.write('m.tsv', text)
            self.assertEqual(run('arkmap-check', path)[:2], (0, 'ok 2 images\n'), repr(text))
        path = self.write('m.tsv', '')
        self.assertEqual(run('arkmap-check', path)[:2], (1, 'the map has no rows\n'))

    # url: something to search
    def test_url_without_a_search_text_is_refused(self):
        for argv in ((), ('--text', '  '), ('--variants', '')):
            code, out, err = run('url', '--group', '7', *argv)
            self.assertEqual((code, out), (2, ''), argv)
            self.assertIn('nothing to search', err)
        code, out, _ = run('url', '--group', GROUP, '--text', ' ', '--text', 'Ana')
        self.assertEqual((code, len(out.splitlines())), (0, 2))

    # transcript: null and wrong nested lists
    def test_transcript_takes_null_lines_and_tokens_as_empty_and_refuses_other_types(self):
        for regions in ([{'lines': None}], [{'lines': [{'tokens': None}]}], [{'lines': []}]):
            path = self.write('a.json', json.dumps({'stuff': {'regions': regions}}))
            code, _, err = run('transcript', path)
            self.assertEqual(code, 1, regions)
            self.assertIn('no transcription', err)
        path = self.write('a.json', json.dumps({'stuff': {'regions': [{'lines': [{'tokens': None}, {'tokens': [tok('Ana')]}]}]}}))
        self.assertEqual(run('transcript', path)[:2], (0, 'Ana\n'))
        for regions in ([{'lines': 'Ana'}], [{'lines': [{'tokens': {'text': 'Ana'}}]}]):
            path = self.write('a.json', json.dumps({'stuff': {'regions': regions}}))
            code, _, err = run('transcript', path)
            self.assertEqual(code, 2, regions)
            self.assertIn('must be a list', err)

    # filtra: the content of an entry
    def test_filtra_refuses_a_content_that_is_not_an_object_and_names_the_entry(self):
        for content in ([1], [], 'x', 0):
            path = self.write('r.json', json.dumps({'entries': [{'id': '3:1:A', 'content': content}]}))
            code, out, err = run('filtra', path)
            self.assertEqual((code, out), (2, ''), content)
            self.assertIn("entry '3:1:A'", err)
        for entry in ({'id': '3:1:A'}, {'id': '3:1:A', 'content': None}):
            path = self.write('r.json', json.dumps({'entries': [entry]}))
            self.assertEqual(run('filtra', path)[:2], (0, '3:1:A\t\t\t\n'))

    # cruzar: an exact word beats a spelling within one family
    def test_cruzar_prefers_the_exact_surname_within_the_same_row(self):
        rows = CruzarTest.rows(None, fam('F1', 'I1', 'Zefra', 'I2', 'Sefra'))
        self.assertEqual([g[1] for g in F.cruzar(rows, 'Sefra')], ['exacto'])
        rows = CruzarTest.rows(None, fam('F1', 'I1', 'Zefra', 'I2', 'Cefra'))
        self.assertEqual([g[1] for g in F.cruzar(rows, 'Sefra')], ['variante zefra'])
        rows = CruzarTest.rows(None, fam('F1', 'I1', 'Sefra', 'I2', 'Zefra'))
        self.assertEqual([g[1] for g in F.cruzar(rows, 'Sefra')], ['exacto'])

    # nuevo: the year is checked before the event ID decides
    def test_nuevo_checks_the_year_even_when_the_event_id_is_known(self):
        known = known_rows(ya('I1', 'Juan Sefra', 'Birth', '1850', '', '', 'E1'))
        with self.assertRaises(ValueError):
            F.nuevo_state(cand('Juan Sefra', 'Birth', '18x0', eid='E1'), known)
        got = F.nuevo_state(cand('Otro Nombre', 'Death', '1901', eid='E1'), known)
        self.assertEqual(got[:2], ('ya consta', 'mismo evento_id'))

    # nuevo: two blank kinds are no corroboration
    def test_nuevo_never_says_ya_consta_by_name_for_a_blank_event_kind(self):
        known = known_rows(ya('I1', 'Juan Sefra', '', '1850', '1850-03-14'))
        got = F.nuevo_state(cand('Juan Sefra', '', '1850', '1850-03-14'), known)
        self.assertEqual(got, ('revisar', 'tipo de acto vacio; revisar el indice', None))
        got = F.nuevo_state(cand('Juan Sefra', ' ', '1850', '1850-03-14', eid='E1'),
                            known_rows(ya('I1', 'Juan Sefra', '', '1850', '', '', 'E1')))
        self.assertEqual(got[:2], ('ya consta', 'mismo evento_id'))

    # nuevo with a JSON candidate: a date that is not text
    def test_a_numeric_candidate_date_keeps_the_year_only_lead(self):
        rows, skipped = F.normalized_rows({'candidates': [gcand('Juan Sefra', {'birth': {'year': 1850}}, date=18500314)]})
        self.assertEqual((skipped, rows[0]['anio'], rows[0]['fecha']), (0, '1850', ''))
        self.assertEqual(F.iso_date(14031850, 1850), '')
        self.assertEqual(F.iso_date('14/03/1850', 1850), '1850-03-14')

    # nuevo --persons: a year inside the range
    def test_a_persons_range_is_also_checked_at_the_years_inside_it(self):
        t = NuevoPersonsTest('test_nobody_in_the_tree_is_nuevo')
        t.setUp()
        self.addCleanup(t.tmp.cleanup)
        code, rows, _ = t.rows([t.person('Ana Zorvalo', '1850-1852')], ya('I1', 'Ana Zorvalo Quella', 'Birth', '1851'))
        self.assertEqual((code, rows[1][0], rows[1][1], rows[1][4]), (0, 'revisar', 'nombre parcial, mismo acto y anio', '1851'))
        code, rows, _ = t.rows([t.person('Ana Zorvalo', '1850-1853')], ya('I1', 'Ana Zorvalo Quella', 'Birth', '1851'),
                               ya('I2', 'Ana Zorvalo Brin', 'Birth', '1853'))
        self.assertEqual((rows[1][0], rows[1][4], rows[1][8]), ('revisar', '1853', 'I2'), 'an end wins a tie')
        code, rows, _ = t.rows([t.person('Ana Zorvalo', '1850-1852')], ya('I1', 'Ana Zorvalo Quella', 'Birth', '1849'))
        self.assertEqual(rows[1][0], 'nuevo')


class ScanWordCacheTest(unittest.TestCase):
    def test_a_repeated_word_is_scored_once_and_every_hit_keeps_its_line_and_spelling(self):
        lines = ['DZORVALO Zorvalo', 'dzorvalo ZORVALO', 'otro otro']
        names = ['Zorvalo', 'Zorvalo', 'Quirell']
        expected = [hit for number, line in enumerate(lines, 1) for word in F.WORD.findall(line)
                    for hit in F.match_word(number, word, names, 0.75)]
        self.assertEqual([h[:3] for h in expected[::2]], [(1, 'check on the image', 'DZORVALO'), (1, 'exact', 'Zorvalo'),
                                                          (2, 'check on the image', 'dzorvalo'), (2, 'exact', 'ZORVALO')])
        with mock.patch.object(F, 'match_word', wraps=F.match_word) as scored:
            self.assertEqual(F.scan(lines, names, 0.75), expected)
        self.assertEqual([c.args[1] for c in scored.call_args_list], ['dzorvalo', 'zorvalo', 'otro'])


if __name__ == '__main__':
    unittest.main()
