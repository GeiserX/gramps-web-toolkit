import io, json, os, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
from gwt_fsindex import main, read_index

INDEX = """given\tsurname\tfather\tmother\tdate_iso\ttype\tplace\tref
Pere\tArnal Miral\tTibo Arnal\tRosa Miral\t1730-03-02\tbautismo\tVillarreal Inventada\tr1
Marta\tArnal Miral\tTibo Arnal\tRosa Miral\t1732-01-15\tbautismo\tVillarreal Inventada\tr2
Joana\tArnal Miral\tTibo Arnal\tRosa Miral\t1732-06-20\tbautismo\tVillarreal Inventada\tr3
Tibo\tArnal Miral\tTibo Arnal Vinol\tRosa Miral Saorin\t1737-11-05\tbautismo\tVillarreal Inventada\tr4
Ana\tFerrer Vinol\tGuillem Fornel\tJoana Vinol\t1731-05-10\tbautismo\tVillarreal Inventada\tr5
Sin Fecha\tArnal Miral\tTibo Arnal\tRosa Miral\t\tbautismo\tVillarreal Inventada\tr6
"""

VARIANT_INDEX = """given\tsurname\tfather\tmother\tdate_iso\ttype\tplace\tref
Ana\tVinol Miral\tTibo Vinol\tRosa Miral\t1730-03-02\tbautismo\tVillarreal Inventada\tv1
Luis\tVodal Miral\tTibo Vonol\tRosa Miral\t1733-05-02\tbautismo\tVillarreal Inventada\tv2
Eva\tBinol Miral\tTibo Binol\tRosa Miral\t1736-05-02\tbautismo\tVillarreal Inventada\tv3
Ines\tVinol Miral\tPedro Vinol\tRosa Miral\t1731-05-02\tbautismo\tVillarreal Inventada\tv4
Rut\tOtro Miral\tTibo Otro\tRosa Miral\t1732-05-02\tbautismo\tVillarreal Inventada\tv5
Noa\tVinol Sola\tTibo Vinol\tRosa Sola\t1734-05-02\tbautismo\tVillarreal Inventada\tv6
"""
TABLE = '{"Binol": ["Binol", "Vinol", "Bonol", "Vonol"], "Otro": ["Otra"]}'

def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()

class Fsindex(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, 'index.tsv')
        with open(self.path, 'w', encoding='utf-8') as fh:
            fh.write(INDEX)

    def test_bare_cr_keeps_the_row_and_later_columns_together(self):
        with open(self.path, 'wb') as fh:
            fh.write(b'given\tfather\tmother\tdate_iso\tref\n'
                     b'A\tB\rC\tD\t1800\tx\nE\tF\tG\t1801\ty\n')
        self.assertEqual(read_index(self.path), [
            dict(given='A', father='B C', mother='D', date_iso='1800', ref='x'),
            dict(given='E', father='F', mother='G', date_iso='1801', ref='y'),
        ])

    def test_crlf_ends_rows_and_survives_in_quoted_fields(self):
        with open(self.path, 'wb') as fh:
            fh.write(b'given\tfather\tmother\tdate_iso\r\n'
                     b'A\t"B\r\nC"\tD\t1800\r\nE\tF\tG\t1801\r\n')
        self.assertEqual(read_index(self.path), [
            dict(given='A', father='B\r\nC', mother='D', date_iso='1800'),
            dict(given='E', father='F', mother='G', date_iso='1801'),
        ])

    def test_bom_is_not_part_of_the_first_column_name(self):
        with open(self.path, 'wb') as fh:
            fh.write(b'\xef\xbb\xbfgiven\tfather\tmother\tdate_iso\nA\tB\tC\t1800\n')
        self.assertEqual(read_index(self.path), [dict(given='A', father='B', mother='C', date_iso='1800')])

    def test_unclosed_quote_is_still_an_error(self):
        with open(self.path, 'wb') as fh:
            fh.write(b'given\tfather\tmother\tdate_iso\nA\t"B\tC\t1800\n')
        with redirect_stderr(io.StringIO()):
            self.assertIsNone(read_index(self.path))

    def test_children_of_the_couple_in_date_order(self):
        code, out, _ = run([self.path, '--padre', 'Tibo Arnal', '--madre', 'Rosa Miral'])
        self.assertEqual(code, 0)
        self.assertLess(out.index('Pere Arnal Miral'), out.index('Marta Arnal Miral'))
        self.assertIn('1737-11-05\tTibo Arnal Miral', out)
        self.assertNotIn('Fornel', out)

    def test_names_match_without_accents_and_extra_surnames(self):
        code, out, _ = run([self.path, '--padre', 'tibo arnal', '--madre', 'ROSA miral'])
        self.assertEqual(code, 0)
        self.assertIn('Tibo Arnal Miral', out)  # father recorded with a second surname still matches

    def test_a_wide_gap_between_siblings_is_a_lead(self):
        code, out, _ = run([self.path, '--padre', 'Tibo Arnal', '--madre', 'Rosa Miral'])
        self.assertIn('hueco 1732-06-20..1737-11-05 (65 meses): posible hijo no indexado', out)

    def test_under_nine_months_flags_the_dates(self):
        code, out, _ = run([self.path, '--padre', 'Tibo Arnal', '--madre', 'Rosa Miral'])
        self.assertIn('revisar fechas: 5 meses entre 1732-01-15 y 1732-06-20', out)

    def test_dates_in_one_month_are_ordered_by_day_and_a_missing_value_prints_blank(self):
        with open(self.path, 'w', encoding='utf-8') as fh:
            fh.write('given\tfather\tmother\tdate_iso\n'
                     'Ana\tTibo Arnal\tRosa Miral\t1730-09-15\n'
                     'Rosa\tTibo Arnal\tRosa Miral\t1730-09-01\n'
                     'Eva\tTibo Arnal\tRosa Miral\n')
        code, out, _ = run([self.path, '--padre', 'Tibo Arnal', '--madre', 'Rosa Miral'])
        self.assertEqual(code, 0)
        self.assertIn('\tEva', out.splitlines())
        self.assertLess(out.index('1730-09-01\tRosa'), out.index('1730-09-15\tAna'))

    def test_a_year_only_date_sorts_mid_year(self):
        with open(self.path, 'w', encoding='utf-8-sig') as fh:
            fh.write('given\tfather\tmother\tdate_iso\n'
                     'A\tTibo Arnal\tRosa Miral\t1730-09-01\n'
                     'B\tTibo Arnal\tRosa Miral\t1730\n'
                     'C\tTibo Arnal\tRosa Miral\t1730-01-01\n')
        code, out, _ = run([self.path, '--padre', 'Tibo Arnal', '--madre', 'Rosa Miral', '--json'])
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual([row['given'] for row in data['hijos']], ['C', 'B', 'A'])
        self.assertEqual([warning['meses'] for warning in data['avisos']], [5, 3])

    def test_missing_or_invalid_dates_do_not_create_gap_warnings(self):
        with open(self.path, 'w', encoding='utf-8') as fh:
            fh.write('given\tfather\tmother\tdate_iso\n'
                     'A\tTibo Arnal\tRosa Miral\t1730-09-01\n'
                     'B\tTibo Arnal\tRosa Miral\t1750-02-30\n'
                     'C\tTibo Arnal\tRosa Miral\n')
        code, out, _ = run([self.path, '--padre', 'Tibo Arnal', '--madre', 'Rosa Miral', '--json'])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)['avisos'], [])

    def test_directory_and_blank_parent_are_refused(self):
        for filename, parent in ((self.dir, 'Tibo Arnal'), (self.path, '   ')):
            self.assertEqual(run([filename, '--padre', parent, '--madre', 'Rosa Miral'])[0], 2)

    def test_a_gap_of_exactly_the_limit_is_no_lead(self):
        with open(self.path, 'w', encoding='utf-8') as fh:
            fh.write(INDEX + 'Borras\tArnal Miral\tTibo Arnal\tRosa Miral\t1735-06-20\tbautismo\tVillarreal Inventada\tr7\n')
        code, out, _ = run([self.path, '--padre', 'Tibo Arnal', '--madre', 'Rosa Miral'])
        self.assertNotIn('hueco 1732-06-20..1735-06-20', out)  # exactly 36 months: not wider than the limit

    def test_exactly_nine_months_apart_is_fine(self):
        with open(self.path, 'w', encoding='utf-8') as fh:
            fh.write('given\tsurname\tfather\tmother\tdate_iso\ttype\tplace\tref\n'
                     'Un\tArnal Miral\tTibo Arnal\tRosa Miral\t1732-01-15\tbautismo\tVillarreal Inventada\tr8\n'
                     'Dous\tArnal Miral\tTibo Arnal\tRosa Miral\t1732-10-15\tbautismo\tVillarreal Inventada\tr9\n')
        code, out, _ = run([self.path, '--padre', 'Tibo Arnal', '--madre', 'Rosa Miral'])
        self.assertNotIn('revisar', out)

    def test_exit_1_when_the_couple_has_no_children(self):
        code, out, _ = run([self.path, '--padre', 'Nadie Perez', '--madre', 'Rosa Miral'])
        self.assertEqual((code, out), (1, ''))

    def test_json(self):
        code, out, _ = run([self.path, '--padre', 'Tibo Arnal', '--madre', 'Rosa Miral', '--json'])
        data = json.loads(out)
        self.assertEqual(len(data['hijos']), 5)
        self.assertEqual([a['tipo'] for a in data['avisos']], ['revisar', 'hueco'])

    def test_gap_limit_is_configurable_but_never_under_nine_months(self):
        code, _, err = run([self.path, '--padre', 'Tibo Arnal', '--madre', 'Rosa Miral', '--hueco-meses', '5'])
        self.assertEqual(code, 2)
        self.assertIn('hueco-meses', err)

    def test_missing_file_and_missing_column(self):
        code, _, err = run([os.path.join(self.dir, 'no.tsv'), '--padre', 'a b', '--madre', 'c d'])
        self.assertEqual((code, 'no such file' in err), (2, True))
        bad = os.path.join(self.dir, 'bad.tsv')
        with open(bad, 'w', encoding='utf-8') as fh:
            fh.write('given\tfather\tdate_iso\na\tb\t1730\n')
        code, _, err = run([bad, '--padre', 'a b', '--madre', 'c d'])
        self.assertEqual(code, 2)
        self.assertIn('mother', err)

class Variantes(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.path = os.path.join(self.dir, 'index.tsv')
        with open(self.path, 'w', encoding='utf-8') as fh:
            fh.write(VARIANT_INDEX)
        self.table = os.path.join(self.dir, 'v.json')
        with open(self.table, 'w', encoding='utf-8') as fh:
            fh.write(TABLE)

    def refs(self, *extra):
        code, out, _ = run([self.path, '--padre', 'Tibo Binol', '--madre', 'Rosa Miral', *extra])
        return code, [w for w in out.split() if w.startswith('v') and w[1:].isdigit()]

    def test_without_a_table_only_the_exact_surname_matches(self):
        self.assertEqual(self.refs(), (0, ['v3']))

    def test_with_a_table_the_variants_match(self):
        code, refs = self.refs('--variantes', self.table)
        self.assertEqual(code, 0)
        self.assertEqual(sorted(refs), ['v1', 'v2', 'v3'])

    def test_the_given_name_must_still_match(self):
        _, refs = self.refs('--variantes', self.table)
        self.assertNotIn('v4', refs)

    def test_the_other_parent_must_still_match(self):
        _, refs = self.refs('--variantes', self.table)
        self.assertNotIn('v6', refs)

    def test_a_surname_not_in_the_table_is_not_widened(self):
        code, out, _ = run([self.path, '--padre', 'Tibo Otro', '--madre', 'Rosa Miral', '--variantes', self.table])
        self.assertEqual(out.count('v5'), 1)
        self.assertNotIn('v1', out)

    def test_table_key_ignores_case_and_accents(self):
        with open(self.table, 'w', encoding='utf-8') as fh:
            fh.write('{"BIN\\u00d3L": ["Vinol"]}')
        _, refs = self.refs('--variantes', self.table)
        self.assertIn('v1', refs)

    def test_bad_table_exits_2(self):
        for text in ('[1]', '{"Binol": "Vinol"}', '{"Binol": [1]}', 'no json'):
            with open(self.table, 'w', encoding='utf-8') as fh:
                fh.write(text)
            code, out, err = run([self.path, '--padre', 'Tibo Binol', '--madre', 'Rosa Miral', '--variantes', self.table])
            self.assertEqual((code, out), (2, ''), text)
            self.assertIn('gwt-fsindex', err)

    def test_missing_table_exits_2(self):
        code, _, _ = run([self.path, '--padre', 'Tibo Binol', '--madre', 'Rosa Miral', '--variantes', '/nonexistent/v.json'])
        self.assertEqual(code, 2)

    def test_json_output_uses_the_table(self):
        _, out, _ = run([self.path, '--padre', 'Tibo Binol', '--madre', 'Rosa Miral', '--variantes', self.table, '--json'])
        self.assertEqual(len(json.loads(out)['hijos']), 3)



CLEAN_ACT = ('En la Iglesia Parroquial de Nuestra Señora de la Villa Inventada, Provincia de Nada, a trece de Enero de mil '
             'ochocientos ochenta y cinco: Yo D. N.N., Coadjutor de ella, bauticé solemnemente a una niña que nació el día '
             'anterior, hija leg\u00edtima de Juan P\u00e9rez Cano y Ana Ruiz Cudo; abuelos paternos Pedro y Rosa; maternos Luis y '
             'Eva, todos de esta; púsele por nombre María, Rosa, y fue su madrina Eva Sanz.')

class Names(unittest.TestCase):
    def setUp(self):
        self.path = os.path.join(tempfile.mkdtemp(), 'index.tsv')

    def found(self, father, padre, mother='Ana Ruiz', madre='Ana Ruiz'):
        with open(self.path, 'w', encoding='utf-8') as fh:
            fh.write(f'given\tfather\tmother\tdate_iso\nRosa\t{father}\t{mother}\t1730-01-01\n')
        return run([self.path, '--padre', padre, '--madre', madre])[0] == 0

    def test_a_compound_given_name_still_finds_the_first_surname(self):
        self.assertTrue(self.found('Juan Pedro P\u00e9rez Cano', 'Juan P\u00e9rez'))
        self.assertFalse(self.found('Juan Pedro Garc\u00eda', 'Juan P\u00e9rez'))

    def test_a_marked_name_matches_on_its_first_surname_only(self):
        self.assertTrue(self.found('P\u00e9rez Cano, Juan Pedro', 'Juan P\u00e9rez'))
        self.assertFalse(self.found('P\u00e9rez Cano, Juan Pedro', 'Juan Cano'))
        self.assertTrue(self.found('Juan Pedro /P\u00e9rez Cano/', 'Juan P\u00e9rez'))
        self.assertFalse(self.found('Juan Pedro /P\u00e9rez Cano/', 'Juan Pedro'))
        self.assertTrue(self.found('Juan Pedro P\u00e9rez', 'P\u00e9rez, Juan Pedro'))

    def test_a_parent_without_a_surname_matches_only_a_query_without_one(self):
        self.assertFalse(self.found('Juan', 'Juan P\u00e9rez'))
        self.assertFalse(self.found('Juan P\u00e9rez', 'Juan', madre='Ana Ruiz'))


class SiblingGaps(unittest.TestCase):
    def avisos(self, body, header='given\tfather\tmother\tdate_iso\ttype\n'):
        path = os.path.join(tempfile.mkdtemp(), 'index.tsv')
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write(header + body)
        code, out, _ = run([path, '--padre', 'Tibo Arnal', '--madre', 'Rosa Miral', '--json'])
        data = json.loads(out)
        return len(data['hijos']), [(a['tipo'], a['meses']) for a in data['avisos']]

    def test_a_death_between_two_baptisms_does_not_hide_the_gap(self):
        body = ('A\tTibo Arnal\tRosa Miral\t1730-01-01\tbautismo\n'
                'B\tTibo Arnal\tRosa Miral\t1732-01-01\tdefuncion\n'
                'C\tTibo Arnal\tRosa Miral\t1734-01-01\tBaptism\n')
        self.assertEqual(self.avisos(body), (3, [('hueco', 48)]))

    def test_an_empty_type_and_an_index_without_types_count_as_baptisms(self):
        body = ('A\tTibo Arnal\tRosa Miral\t1730-01-01\t\n'
                'B\tTibo Arnal\tRosa Miral\t1734-01-01\t\n')
        self.assertEqual(self.avisos(body), (2, [('hueco', 48)]))
        body = ('A\tTibo Arnal\tRosa Miral\t1730-01-01\n'
                'B\tTibo Arnal\tRosa Miral\t1734-01-01\n')
        self.assertEqual(self.avisos(body, 'given\tfather\tmother\tdate_iso\n'), (2, [('hueco', 48)]))



def transcribe_text(text, extra=()):
    path = os.path.join(tempfile.mkdtemp(), 'ocr.txt')
    with open(path, 'w', encoding='utf-8') as fh:
        fh.write(text)
    code, out, err = run(['--transcribir', path, *extra])
    rows = [dict(zip(out.splitlines()[0].split('\t'), r.split('\t'))) for r in out.splitlines()[1:]] if out else []
    return code, rows, err


class Transcribir(unittest.TestCase):
    def test_invalid_calendar_day_is_partial_even_with_both_parents(self):
        text = CLEAN_ACT.replace('trece de Enero', 'veintinueve de Febrero')
        row = transcribe_text(text)[1][0]
        self.assertEqual((row['date_iso'], row['confidence']), ('1885', 'parcial'))
        leap = transcribe_text(text.replace('ochenta y cinco', 'ochenta y cuatro'))[1][0]
        self.assertEqual((leap['date_iso'], leap['confidence']), ('1884-02-29', 'completa'))

    def test_a_clean_baptism_gives_one_complete_row(self):
        code, rows, _ = transcribe_text(CLEAN_ACT, ['--lugar', 'Villa Inventada'])
        self.assertEqual((code, len(rows)), (0, 1))
        r = rows[0]
        self.assertEqual((r['given'], r['father'], r['mother'], r['date_iso'], r['type']),
                         ('Mar\u00eda', 'Juan P\u00e9rez Cano', 'Ana Ruiz Cudo', '1885-01-13', 'bautismo'))
        self.assertEqual((r['pat_grandparents'], r['mat_grandparents'], r['place']), ('Pedro y Rosa', 'Luis y Eva', 'Villa Inventada'))
        self.assertEqual(r['confidence'], 'completa')
        self.assertLessEqual(len(r['ocr_snippet']), 80)

    def test_the_date_in_words_and_the_ten_and_eight_forms(self):
        text = 'En la Iglesia Parroquial de X, en veinte y seis Enero de mil ochocientos ochenta y cuatro: bauticé a un niño, hijo legítimo de A B y C D.'
        self.assertEqual(transcribe_text(text)[1][0]['date_iso'], '1884-01-26')
        text = 'En la Iglesia parroquial de X a diez y ocho de febrero del año mil novecientos ocho; bauticé a un niño.'
        self.assertEqual(transcribe_text(text)[1][0]['date_iso'], '1908-02-18')

    def test_a_year_the_ocr_broke_is_left_empty_never_guessed(self):
        text = 'En la Iglesia parroquial de X a tres de Abril del año mil novecientos vein tinueve ; bauticé a un niño.'
        r = transcribe_text(text)[1][0]
        self.assertEqual((r['date_iso'], r['confidence']), ('', 'parcial'))

    def test_an_unknown_month_keeps_only_the_year_and_is_partial(self):
        text = 'En la Iglesia parroquial de X a tres de Xyzzy de mil ochocientos ochenta; bauticé a un niño.'
        r = transcribe_text(text)[1][0]
        self.assertEqual((r['date_iso'], r['confidence']), ('1880', 'parcial'))

    def test_an_erased_mother_makes_the_row_partial_and_gives_no_surname(self):
        text = CLEAN_ACT.replace('hija leg\u00edtima de Juan P\u00e9rez Cano y Ana Ruiz Cudo;', 'hija leg\u00edtima de Juan P\u00e9rez Cano;')
        r = transcribe_text(text)[1][0]
        self.assertEqual((r['mother'], r['surname'], r['confidence']), ('', '', 'parcial'))

    def test_two_acts_two_rows_and_the_ref_is_the_ark_with_the_image_minus_one(self):
        text = '--- trozo 205 ---\n' + CLEAN_ACT + '\n' + CLEAN_ACT.replace('Enero', 'Marzo') + '\n--- trozo 206 ---\n' + CLEAN_ACT
        code, rows, _ = transcribe_text(text, ['--ark', 'ark:/9999/inventado'])
        self.assertEqual([r['ref'] for r in rows], ['ark:/9999/inventado?i=204'] * 2 + ['ark:/9999/inventado?i=205'])
        self.assertEqual(rows[1]['date_iso'], '1885-03-13')

    def test_a_marriage_is_typed_and_never_complete(self):
        text = 'En la Iglesia parroquial de X a tres de Abril de mil novecientos veinte; habiendo precedido la lectura de las tres canónicas amonestaciones, casé a N y a M.'
        r = transcribe_text(text)[1][0]
        self.assertEqual((r['type'], r['date_iso'], r['confidence']), ('matrimonio', '1920-04-03', 'parcial'))

    def test_text_without_an_act_exits_1_and_index_with_transcribir_exits_2(self):
        self.assertEqual(transcribe_text('nada que ver')[0], 1)
        path = os.path.join(tempfile.mkdtemp(), 'ocr.txt')
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write(CLEAN_ACT)
        self.assertEqual(run(['index.tsv', '--transcribir', path])[0], 2)
        self.assertEqual(run([])[0], 2)

    def test_the_text_before_the_first_header_and_a_mid_sentence_church_are_not_acts(self):
        text = 'ruidoEn la Iglesia 12\n' + CLEAN_ACT.replace('de ella, bauticé', 'de ella, en la Iglesia parroquial bauticé')
        self.assertEqual(len(transcribe_text(text)[1]), 1)

    def test_a_mother_whose_name_starts_with_d_keeps_her_first_letter(self):
        for tail, want in (('Juan Muñoz y Dolores López', 'Dolores López'), ('Juan Muñoz y de María López', 'María López'),
                           ('Juan Muñoz y Da Ana López', 'Ana López'), ('Juan Muñoz y Doña Ana López', 'Ana López'),
                           ('Juan Muñoz y D.ª Ana López', 'Ana López')):
            text = 'En la Iglesia parroquial de X a tres de Abril de mil ochocientos ochenta; bauticé a un niño, hijo legítimo de %s; púsele por nombre Luis.' % tail
            self.assertEqual(transcribe_text(text)[1][0]['mother'], want, tail)

    def test_a_window_without_the_header_is_one_act(self):
        text = '--- trozo 7 ---\nbauticé a una niña, hija de Juan Pérez y Ana Ruiz; púsele por nombre Rosa.'
        code, rows, _ = transcribe_text(text, ['--ark', 'ark:/9999/inventado'])
        self.assertEqual((code, len(rows), rows[0]['ref']), (0, 1, 'ark:/9999/inventado?i=6'))

    def test_a_headerless_marriage_window_is_one_act(self):
        code, rows, _ = transcribe_text('--- trozo 3 ---\nJuan y Ana contrajeron matrimonio el dicho día.')
        self.assertEqual((code, len(rows), rows[0]['type']), (0, 1, 'matrimonio'))
        self.assertEqual(transcribe_text('--- trozo 3 ---\nnada que ver aquí')[0], 1)

    def test_the_child_takes_each_parent_first_surname_only_when_it_is_sure(self):
        self.assertEqual(transcribe_text(CLEAN_ACT)[1][0]['surname'], '')  # "Juan Pérez Cano": boundary unknown
        two = CLEAN_ACT.replace('Juan P\u00e9rez Cano y Ana Ruiz Cudo', 'Juan P\u00e9rez y Ana Ruiz')
        self.assertEqual(transcribe_text(two)[1][0]['surname'], 'P\u00e9rez Ruiz')
        one = CLEAN_ACT.replace('Juan P\u00e9rez Cano y Ana Ruiz Cudo', 'Juan P\u00e9rez y Ana Ruiz Cudo')
        self.assertEqual(transcribe_text(one)[1][0]['surname'], '')


if __name__ == '__main__':
    unittest.main()
