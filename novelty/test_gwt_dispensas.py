import io, os, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
import gwt_dispensas as d

HEADER = 'novio\tnovia\tfecha\tlibro\timagen\tnotas\n'
ROWS = [
    ('Luis Roda', 'Ana Gil', '1801', 'M1', '10', 'Con dispensa de consanguinidad en tercer grado'),
    ('Hugo Mir', 'Eva Soler', '1802', 'M1', '11', 'sin novedad'),
    ('Dani Pons', 'Ines Bas', '1803', 'M1', '12', 'dispensa de segundo con tercero'),
    ('Teo Gil', 'Lola Ruiz', '1804', 'M1', '13', 'parentesco espiritual'),
    ('Pau Mas', 'Eli Gar', '1805', 'M1', '14', 'casaron en 1795 con dispensa, 2 hijos'),
    ('Mar Sol', 'Noe Pin', '1806', 'M1', '15', 'afinidad de 2o con 3.o grado'),
    ('Oto Val', 'Isa Cid', '1807', 'M1', '16', 'impedimento de afinidad en 4\u00ba grado'),
    ('Ivo Sen', 'Mia Ros', '1808', 'M1', '17', 'el segundo dia de mayo con dispensa de las tres amonestaciones'),
    ('Leo Fox', 'Zoe Lin', '1809', 'M1', '18', 'primo segundo de la novia'),
    ('Jean Pierre', 'Marie Roy', '1810', 'M2', '3', 'dispense de parent\u00e9 au 3e degr\u00e9'),
]


def write(rows, header=HEADER):
    p = os.path.join(tempfile.mkdtemp(), 'a.tsv')
    with open(p, 'w', encoding='utf-8') as f:
        f.write(header + ''.join('\t'.join(r) + '\n' for r in rows))
    return p


def scan(rows, header=HEADER):
    fields, data = d.read_rows(write(rows, header))
    return d.scan(fields, data)


def by_line(items):
    return {i['line']: i for i in items}


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = d.main(list(argv))
    return code, out.getvalue()


class Dispensas(unittest.TestCase):
    def test_rows_without_a_kinship_word_are_left_out(self):
        self.assertNotIn(3, by_line(scan(ROWS)))

    def test_consanguinity_with_a_dispensation_in_third_degree(self):
        item = by_line(scan(ROWS))[2]
        self.assertEqual((item['kinds'], item['degrees']), (['consanguinity', 'dispensation'], [(3, None)]))

    def test_a_pair_of_degrees_is_read_as_a_pair(self):
        self.assertEqual(by_line(scan(ROWS))[4]['degrees'], [(2, 3)])

    def test_spiritual_kinship_is_affinity_not_consanguinity(self):
        self.assertEqual(by_line(scan(ROWS))[5]['kinds'], ['affinity'])

    def test_years_and_counts_are_not_degrees(self):
        item = by_line(scan(ROWS))[6]
        self.assertEqual((item['kinds'], item['degrees']), (['dispensation'], []))

    def test_digit_degrees_with_o_and_ordinal_sign(self):
        got = by_line(scan(ROWS))
        self.assertEqual(got[7]['degrees'], [(2, 3)])
        self.assertEqual(got[8]['degrees'], [(4, None)])
        self.assertEqual(got[8]['kinds'], ['affinity', 'impediment'])

    def test_an_empty_cell_does_not_identify_the_act(self):
        item = scan([('', 'Ana', '1801', 'M1', '1', 'dispensa en tercer grado')])[0]
        self.assertNotIn('groom', item)
        self.assertEqual(item['bride'], 'Ana')

    def test_the_act_is_identified_by_the_known_columns(self):
        item = by_line(scan(ROWS))[2]
        self.assertEqual((item['groom'], item['bride'], item['date'], item['book'], item['image']),
                         ('Luis Roda', 'Ana Gil', '1801', 'M1', '10'))

    def test_any_column_can_hold_the_text(self):
        header = 'groom\tother words\n'
        got = scan([('A', 'dispensa en cuarto grado')], header)
        self.assertEqual(got[0]['degrees'], [(4, None)])

    def test_accents_and_case_are_ignored(self):
        got = scan([('A', 'B', '1', 'M', '1', 'DISPENSA DE CONSANGUINIDAD EN TERCER GRADO')])
        self.assertEqual(got[0]['kinds'], ['consanguinity', 'dispensation'])

    def test_snippet_is_trimmed_around_the_word(self):
        long = 'x ' * 60 + 'dispensa en tercer grado ' + 'y ' * 60
        snip = scan([('A', 'B', '1', 'M', '1', long)])[0]['snippet']
        self.assertIn('dispensa', snip)
        self.assertLessEqual(len(snip), 80)

    def test_output_and_exit_codes(self):
        code, out = run('--rows', write(ROWS))
        self.assertEqual(code, 1)
        self.assertIn('2\tLuis Roda x Ana Gil\t1801\tM1 10\tconsanguinity,dispensation\t3\t', out)
        self.assertIn('\t2-3\t', out)
        self.assertEqual(run('--rows', write([ROWS[1]]))[0], 0)
        self.assertEqual(run('--rows', '/nonexistent/x.tsv')[0], 2)
        self.assertIn('"degrees": [', run('--rows', write(ROWS), '--json')[1])


if __name__ == '__main__':
    unittest.main()


def kinds_of(text):
    return d.kinds_in(d.fold(text))


def degrees_of(text):
    return d.degrees_in(d.fold(text))


def test_a_dispensation_from_the_banns_is_not_kinship():
    assert kinds_of('el segundo dia de mayo con dispensa de las tres amonestaciones') == ['banns']
    assert kinds_of('dispense de bans') == ['banns']
    assert kinds_of('dispensa de proclamas') == ['banns']
    assert kinds_of('dispensa de consanguinidad y de amonestaciones') == ['consanguinity', 'banns']


def test_an_ordinal_that_is_a_day_or_a_cousin_is_not_a_degree():
    assert degrees_of('el segundo dia de mayo con dispensa') == []
    assert degrees_of('primo segundo, dispensa') == []
    assert degrees_of('dispensa del segundo dia') == []
    assert degrees_of('dispensa de 1795') == []


def test_degrees_next_to_grado_or_a_kinship_word():
    assert degrees_of('dispensa en cuarto grado') == [(4, None)]
    assert degrees_of('parentesco en segundo con cuarto grado') == [(2, 4)]
    assert degrees_of('dispensa de segundo con tercero') == [(2, 3)]
    assert degrees_of('primo segundo, dispensa en cuarto grado') == [(4, None)]


def test_a_degree_written_before_the_kinship_word_is_read():
    assert degrees_of('casaron en tercer grado de consanguinidad') == [(3, None)]
    assert degrees_of('nota del cura: en 4o grado, sin mas') == [(4, None)]


def test_french_acts_are_read():
    assert kinds_of('dispense de parent\u00e9 au 3e degr\u00e9') == ['consanguinity', 'dispensation']
    assert degrees_of('dispense de parent\u00e9 au 3e degr\u00e9') == [(3, None)]
    assert degrees_of('affinit\u00e9 au deuxi\u00e8me et troisi\u00e8me degr\u00e9') == [(2, 3)]
    assert kinds_of('empêchement') == ['impediment']


def test_the_sheet_rows_with_banns_and_cousins_are_classified():
    got = {i['line']: i for i in scan(ROWS)}
    assert got[9]['kinds'] == ['banns'] and got[9]['degrees'] == []
    assert 10 not in got
    assert got[11]['degrees'] == [(3, None)]


def test_an_ordinal_is_read_only_as_a_whole_word():
    assert degrees_of('dispensa del tercero dia') == []
    assert degrees_of('dispense de premiere avec deuxieme degre') == [(1, 2)]


def test_the_snippet_shows_every_kind_of_kinship_word():
    for word in ('impedimento', 'empechement', 'affinite', 'amonestaciones'):
        snip = d.snippet('notas ' * 30 + word + ' en tercer grado')
        assert word in snip, (word, snip)


def test_the_snippet_follows_the_word_through_decomposed_accents():
    import unicodedata
    text = unicodedata.normalize('NFD', 'sí ' * 60 + 'dispensa en tercer grado')
    assert 'dispensa' in d.snippet(text)


def test_a_day_after_a_pair_drops_the_whole_pair():
    assert degrees_of('dispensa del segundo y tercer dia') == []
    assert degrees_of('dispense du second et troisieme jour') == []
    assert degrees_of('dispensa de segundo con tercero') == [(2, 3)]
    assert degrees_of('dispensa de segundo con tercero, el quinto dia') == [(2, 3)]


def test_named_month_dates_do_not_supply_degrees_or_change_the_excerpt():
    cases = (
        ('Dispense au premier mai', []),
        ('Dispensa de tercero de mayo', []),
        ('Dispense au 1er avril 1790', []),
        ('Dispensa de 3.º de septiembre de 1790', []),
        ('Dispense au troisième jour d’août', []),
        ('Dispense au premier et 2 mai', []),
        ('Dispensa de segundo y tercero de octubre', []),
        ('Dispensa de tercero grado, en mayo', [(3, None)]),
        ('Dispense au premier degré, le 3 mai', [(1, None)]),
    )
    for text, expected in cases:
        got = scan([('Zorvalo', 'Quirell', '1790', 'DEMO', '1', text)])
        assert len(got) == 1, text
        assert got[0]['degrees'] == expected, text
        assert got[0]['snippet'] == text


def test_abbreviated_and_accented_months_from_the_locale_tables_are_no_degree():
    cases = (
        ('dispensa de primero de ene. de 1805', []),
        ('Dispensa de segundo de 7bre de 1790', []),
        ('Dispense au premier févr. 1790', []),
        ('Dispense au premier déc. 1790', []),
        ('dispensa de primero grado, ene. de 1805', [(1, None)]),
    )
    for text, expected in cases:
        assert degrees_of(text) == expected, text


def test_excerpt_keeps_original_spelling_after_unicode_folding():
    cases = (
        ('\ufb03' * 100, 'impedimento por afinidad de tercero grado.', ['affinity', 'impediment']),
        ('a\u0301' * 100, 'empe\u0302chement en troisie\u0300me degre\u0301.', ['impediment']),
    )
    for prefix, mention, kinds in cases:
        text = f'{prefix} {mention}'
        item, = scan([('Zorvalo', 'Quirell', '1790', 'DEMO', '1', text)])
        assert item['snippet'] == (prefix[-18:] if kinds == ['impediment'] else prefix[-19:]) + ' ' + mention
        assert item['snippet'] in text
        assert item['degrees'] == [(3, None)]
        assert item['kinds'] == kinds


def test_excerpt_does_not_split_a_letter_from_its_combining_mark():
    text = 'empe\u0302chement ' + 'X' * 74
    assert d.snippet(text, width=4) == 'emp'


def test_english_and_french_banns_words_from_locales():
    assert kinds_of('dispense of banns') == ['banns']
    assert kinds_of('dispense de publications') == ['banns']


def test_archaic_quarto_is_fourth_degree_without_rewriting_the_excerpt():
    cases = (
        ('Dispensa de consanguinidad en quarto grado.', [(4, None)]),
        ('Impedimento de tercero con quarto grado.', [(3, 4)]),
        ('Consta dispensa de quarto con tercero.', [(4, 3)]),
        ('Despacharon la dispensa de quarto de mayo.', []),
        ('Registraron la dispensa de tercero y quarto de mayo.', []),
    )
    for text, expected in cases:
        item, = scan([('Zorvalo', 'Quirell', '1770', 'DEMO', '1', text)])
        assert item['degrees'] == expected, text
        assert item['snippet'] == text
