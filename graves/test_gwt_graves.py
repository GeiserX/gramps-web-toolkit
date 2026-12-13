import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

import gwt_graves as G


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = G.main(list(argv))
    return code, out.getvalue(), err.getvalue()


FG_PAGE = """<html><head><link rel="canonical" href="https://www.findagrave.com/memorial/445566/ana-zorvalo"></head>
<body><h1 id="bio-name" class="bio-name" itemprop="name">Ana Zorvalo Quirell <b class="icon-vet">V</b></h1>
<span id="birthDateLabel" itemprop="birthDate">18 Jan 1851</span>
<span id="deathDateLabel" itemprop="deathDate">3 Mar 1904 (aged 53)</span>
<a href="/cemetery/998877/villazul-cemetery" itemprop="url"><span id="cemeteryNameLabel" itemprop="name">Villazul Cemetery</span></a>
<span id="cemeteryCityName" itemprop="addressLocality">Villazul</span>,
<span id="cemeteryCountyName">Norte County</span>,
<span id="cemeteryStateName" itemprop="addressRegion">Costa</span>,
<span id="cemeteryCountryName" itemprop="addressLocality">Chile</span>
</body></html>"""

FG_SPARSE = """<html><head><link rel="canonical" href="https://www.findagrave.com/memorial/778899/rosa-quirell"></head>
<body><h1 id="bio-name" class="bio-name">Rosa Quirell</h1>
<span id="birthDateLabel" itemprop="birthDate">ene 1852</span>
<span id="deathDateLabel" itemprop="deathDate">1904</span>
</body></html>"""

BG_PAGE = """<html><head><script type="application/ld+json">{"@context":"https://schema.org","@graph":[
{"@type":"WebPage","url":"https://billiongraves.com/grave/Pedro-Zorvalo-Brin/223344"},
{"@type":"Person","url":"https://billiongraves.com/grave/Pedro-Zorvalo-Brin/223344",
"name":"Pedro Zorvalo Brin","birthDate":"1852-1-18","deathDate":"1904-4-30",
"deathPlace":{"@type":"Cemetery","name":"Montefrio Cemetery"},
"image":{"@type":"ImageObject","caption":"Headstone of Pedro Zorvalo Brin, 18 Jan 1852 - 30 Apr 1904, buried at Montefrio Cemetery in Montefrio, Sur, Chile"}}]}
</script></head><body></body></html>"""

BG_FALLBACK = """<html><head><link rel="canonical" href="https://billiongraves.com/grave/Ines-Brin/556677">
<meta name="generator" content="BillionGraves"></head>
<body><h1 style="font-size:32px">Ines Brin</h1>
<p>Born: 4 Aug 1880 Died: 30 Apr 1960 See High Precision GPS</p>
<a class="Link" href="/cemetery/San-Roque-Cemetery/12345"><h3>San Roque Cemetery</h3></a>
</body></html>"""

OTHER_PAGE = "<html><body><h1>Some page</h1><p>Nothing about graves here.</p></body></html>"

GRAVES_HEAD = ','.join(G.GRAVES_COLUMNS)


def grave(name, nac='', def_='', cemetery='', place='', source='findagrave', ref=''):
    import csv as _csv
    out = io.StringIO()
    _csv.writer(out, lineterminator='').writerow((name, nac, def_, cemetery, place, source, ref))
    return out.getvalue()


class GravesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def page(self, name, text):
        path = os.path.join(self.tmp.name, name)
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write(text)
        return path

    def table(self, *rows):
        path = os.path.join(self.tmp.name, 't.csv')
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write(GRAVES_HEAD + '\n' + ''.join(r + '\n' for r in rows))
        return path

    def rows(self, out):
        import csv as _csv
        return list(_csv.reader(out.splitlines()))


class ParseTest(GravesTest):
    def test_a_findagrave_page_gives_its_dates_cemetery_place_and_ref(self):
        code, out, _ = run('parse', self.page('a.html', FG_PAGE))
        self.assertEqual(code, 0)
        self.assertEqual(self.rows(out)[1], ['Ana Zorvalo Quirell', '1851-01-18', '1904-03-03', 'Villazul Cemetery',
                                             'Villazul, Norte County, Costa, Chile', 'findagrave', '445566'])

    def test_a_month_year_date_keeps_only_the_year_and_a_bare_year_stays(self):
        code, out, _ = run('parse', self.page('b.html', FG_SPARSE))
        self.assertEqual(self.rows(out)[1][1:3], ['1852', '1904'])

    def test_spanish_month_names_parse(self):
        self.assertEqual(G.parse_date('18 ene 1815'), '1815-01-18')
        self.assertEqual(G.parse_date('3 dic 1904'), '1904-12-03')

    def test_a_day_that_is_not_real_keeps_the_year(self):
        self.assertEqual(G.parse_date('31 Feb 1815'), '1815')
        self.assertEqual(G.parse_date('45/13/1773'), '')

    def test_a_billiongraves_page_reads_its_json_ld(self):
        code, out, _ = run('parse', self.page('c.html', BG_PAGE))
        self.assertEqual(self.rows(out)[1], ['Pedro Zorvalo Brin', '1852-01-18', '1904-04-30', 'Montefrio Cemetery',
                                             'Montefrio, Sur, Chile', 'billiongraves', '223344'])

    def test_a_billiongraves_page_without_json_ld_falls_back_to_the_text(self):
        code, out, _ = run('parse', self.page('d.html', BG_FALLBACK))
        self.assertEqual(self.rows(out)[1], ['Ines Brin', '1880-08-04', '1960-04-30', 'San Roque Cemetery', '',
                                             'billiongraves', '556677'])

    def test_a_billiongraves_fallback_death_date_at_end_of_text_is_parsed(self):
        page = """<html><head><link rel="canonical" href="https://billiongraves.com/grave/Ines-Brin/556677">
        <meta name="generator" content="BillionGraves"></head>
        <body><h1>Ines Brin</h1><p>Born: 4 Aug 1880 Died: 30 Apr 1960</p></body></html>"""
        code, out, _ = run('parse', self.page('end.html', page))
        self.assertEqual(code, 0)
        self.assertEqual(self.rows(out)[1][1:3], ['1880-08-04', '1960-04-30'])

    def test_a_billiongraves_fallback_reads_birth_and_death_independently(self):
        death_only = BG_FALLBACK.replace('Born: 4 Aug 1880 ', '')
        code, out, _ = run('parse', self.page('d_only.html', death_only))
        self.assertEqual(code, 0)
        self.assertEqual(self.rows(out)[1][1:3], ['', '1960-04-30'])
        birth_only = """<html><head><link rel="canonical" href="https://billiongraves.com/grave/Ines-Brin/556677">
        <meta name="generator" content="BillionGraves"></head>
        <body><h1>Ines Brin</h1><p>Born: 4 Aug 1880</p></body></html>"""
        code, out, _ = run('parse', self.page('b_only.html', birth_only))
        self.assertEqual(code, 0)
        self.assertEqual(self.rows(out)[1][1:3], ['1880-08-04', ''])

    def test_an_unrelated_findagrave_link_does_not_misclassify_a_billiongraves_page(self):
        linked = BG_PAGE.replace('<body></body>',
                                 '<body><a href="https://www.findagrave.com/memorial/999">Find a Grave</a></body>')
        code, out, _ = run('parse', self.page('bg_link.html', linked))
        self.assertEqual(code, 0)
        self.assertEqual(self.rows(out)[1], ['Pedro Zorvalo Brin', '1852-01-18', '1904-04-30', 'Montefrio Cemetery',
                                             'Montefrio, Sur, Chile', 'billiongraves', '223344'])

    def test_an_unknown_page_is_skipped_and_counted(self):
        code, out, err = run('parse', self.page('a.html', FG_PAGE), self.page('x.html', OTHER_PAGE))
        self.assertEqual(code, 0)
        self.assertEqual(len(self.rows(out)), 2)
        self.assertIn('1 skipped', err)

    def test_a_page_with_no_ref_is_kept_warned_and_counted(self):
        bare = FG_PAGE.replace('<link rel="canonical" href="https://www.findagrave.com/memorial/445566/ana-zorvalo">',
                               '<meta name="generator" content="findagrave.com">')
        code, out, err = run('parse', self.page('r.html', bare), self.page('a.html', FG_SPARSE))
        self.assertEqual(code, 0)
        rows = self.rows(out)
        self.assertEqual([r[6] for r in rows[1:]], ['', '778899'], 'the row is kept with an empty ref')
        self.assertIn('r.html: no memorial or grave number on the page', err)
        self.assertNotIn('a.html: no memorial', err)
        self.assertIn('2 graves, 1 without a ref', err)

    def test_pages_that_all_have_a_ref_say_nothing_about_refs(self):
        code, out, err = run('parse', self.page('a.html', FG_PAGE), self.page('c.html', BG_PAGE))
        self.assertEqual(code, 0)
        self.assertNotIn('ref', err)

    def test_nothing_parsed_exits_2(self):
        code, out, err = run('parse', self.page('x.html', OTHER_PAGE))
        self.assertEqual((code, out), (2, ''))
        self.assertIn('no graves parsed', err)

    def test_a_page_with_no_name_is_skipped(self):
        page = FG_PAGE.replace('>Ana Zorvalo Quirell <', '><')
        code, out, err = run('parse', self.page('n.html', page), self.page('a.html', FG_PAGE))
        self.assertEqual(code, 0)
        self.assertEqual(len(self.rows(out)), 2)
        self.assertIn('no name on the page', err)


class CemeteryTest(GravesTest):
    def test_graves_are_counted_per_cemetery_with_the_missing_dates(self):
        t = self.table(grave('Ana Zorvalo', '1851', '1904', 'Villazul Cemetery', 'Villazul'),
                       grave('Rosa Quirell', '', '1904', 'Villazul Cemetery', 'Villazul'),
                       grave('Pedro Zorvalo', '1852', '', 'Montefrio Cemetery', 'Montefrio'))
        code, out, _ = run('cemetery', t)
        rows = self.rows(out)
        self.assertEqual(rows[0], ['cementerio', 'lugar', 'tumbas', 'sin_nacimiento', 'sin_fallecimiento'])
        self.assertEqual(rows[1], ['Villazul Cemetery', 'Villazul', '2', '1', '0'])
        self.assertEqual(rows[2], ['Montefrio Cemetery', 'Montefrio', '1', '0', '1'])

    def test_a_grave_without_cemetery_groups_on_its_own(self):
        t = self.table(grave('Ana Zorvalo', '1851', '1904'))
        _, out, _ = run('cemetery', t)
        self.assertEqual(self.rows(out)[1][0], '(sin cementerio)')

    def test_a_file_without_the_columns_is_refused(self):
        path = self.page('bad.csv', 'a,b,c\n1,2,3\n')
        code, out, err = run('cemetery', path)
        self.assertEqual((code, out), (2, ''))
        self.assertIn('not a graves table', err)


class MatchTest(GravesTest):
    def test_variant_keys_ignore_case_and_accents_and_values_must_be_lists(self):
        path = self.table(grave('Ana Zorvalo'))
        for values, expected in [(['Ana Zorvalo'], 0), ('Ana Zorvalo', 2)]:
            variants = self.page('names.json', json.dumps({'ÁNA SORVALO': values}))
            code, out, _ = run('match', path, '--name', 'Ana Sorvalo', '--table', variants)
            self.assertEqual(code, expected)
            if not code:
                self.assertIn('mismo,Ana Zorvalo', out)

    def test_the_same_words_in_any_order_are_mismo_accents_aside(self):
        t = self.table(grave('Ana Zorvalo Quirell', '1851', '1904'), grave('Rosa Quirell', '1852', '1904'))
        _, out, _ = run('match', t, '--name', 'zorvalo quir\u00e9ll ana')
        rows = self.rows(out)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1][0], 'mismo')

    def test_a_part_of_the_name_is_parcial(self):
        t = self.table(grave('Ana Zorvalo Quirell', '1851', '1904'))
        _, out, _ = run('match', t, '--name', 'Ana Zorvalo')
        self.assertEqual(self.rows(out)[1][0], 'parcial')

    def test_a_row_shorter_than_the_query_is_parcial_not_mismo(self):
        t = self.table(grave('Ana Zorvalo', '1851', '1904'))
        _, out, _ = run('match', t, '--name', 'Ana Zorvalo Quirell')
        self.assertEqual(self.rows(out)[1][0], 'parcial')

    def test_one_shared_word_matches_nothing(self):
        t = self.table(grave('Ana Zorvalo Quirell', '1851', '1904'))
        _, out, err = run('match', t, '--name', 'Ana Lopez')
        self.assertEqual(len(self.rows(out)), 1)
        self.assertIn('0 graves match', err)

    def test_one_word_of_the_name_alone_matches_nothing(self):
        t = self.table(grave('Ana Zorvalo Quirell', '1851', '1904'))
        _, out, _ = run('match', t, '--name', 'Zorvalo')
        self.assertEqual(len(self.rows(out)), 1)

    def test_a_spelling_of_the_table_matches_too(self):
        t = self.table(grave('Ana Sorvalo Quirell', '1851', '1904'))
        table = self.page('v.json', json.dumps({'Ana Zorvalo': ['Ana Sorvalo']}))
        _, out, _ = run('match', t, '--name', 'Ana Zorvalo', '--table', table)
        self.assertEqual(len(self.rows(out)), 2)


class GapsTest(GravesTest):
    def test_missing_dates_and_duplicates_are_listed(self):
        t = self.table(grave('Ana Zorvalo', '', '1904', 'Villazul Cemetery', '', 'findagrave', '1'),
                       grave('Ana Zorvalo', '1851', '1904', 'Villazul Cemetery', '', 'billiongraves', '2'),
                       grave('Rosa Quirell', '1852', '', 'Villazul Cemetery'))
        _, out, _ = run('gaps', t)
        rows = self.rows(out)
        tipos = [r[0] for r in rows[1:]]
        self.assertEqual(tipos.count('sin_nacimiento'), 1)
        self.assertEqual(tipos.count('sin_fallecimiento'), 1)
        self.assertEqual(tipos.count('duplicada'), 2)

    def test_the_cemetery_filter_narrows_the_rows(self):
        t = self.table(grave('Ana Zorvalo', '', '1904', 'Villazul Cemetery'),
                       grave('Pedro Zorvalo', '', '1904', 'Montefrio Cemetery'))
        _, out, _ = run('gaps', t, '--cemetery', 'villazul cemetery')
        self.assertEqual(len(self.rows(out)), 2)

    def test_a_duplicate_needs_a_name_and_a_death_year(self):
        t = self.table(grave('Ana Zorvalo', '1851', '', 'Villazul Cemetery', '', 'findagrave', '1'),
                       grave('Ana Zorvalo', '1852', '', 'Villazul Cemetery', '', 'billiongraves', '2'))
        _, out, _ = run('gaps', t)
        self.assertEqual([r[0] for r in self.rows(out)[1:]], ['sin_fallecimiento', 'sin_fallecimiento'])


class ExportTest(GravesTest):
    def test_invalid_iso_days_keep_the_year_in_parse_and_export(self):
        self.assertEqual(G.parse_date('1900-2-29'), '1900')
        self.assertEqual(G.parse_date('1904-2-29'), '1904-02-29')
        code, out, _ = run('export', self.table(grave('Ana Zorvalo', def_='1900-02-29')), '--evento', 'Death')
        self.assertEqual(code, 0)
        self.assertEqual(self.rows(out)[1][2:4], ['1900', ''])

    def test_duplicate_columns_and_unfinished_quoted_fields_are_refused(self):
        for text in (GRAVES_HEAD + ',ref\n', GRAVES_HEAD + '\nAna,,,,,,"unfinished'):
            self.assertEqual(run('cemetery', self.page('invalid.csv', text))[0], 2)

    def test_short_row_has_a_controlled_error(self):
        self.assertEqual(run('cemetery', self.table('Ana,1900'))[0], 2)

    def test_death_candidates_for_nuevo(self):
        t = self.table(grave('Ana Zorvalo', '1851-01-18', '1904-03-03', 'Villazul Cemetery', 'Villazul, Chile'),
                       grave('Rosa Quirell', '1852', '', 'Villazul Cemetery', 'Villazul, Chile'))
        code, out, err = run('export', t, '--evento', 'Death')
        self.assertEqual(code, 0)
        rows = self.rows(out)
        self.assertEqual(rows[0], list(G.CANDIDATES_OUT))
        self.assertEqual(rows[1], ['Ana Zorvalo', 'Death', '1904', '1904-03-03', '', ''])
        self.assertIn('1 skipped', err)

    def test_birth_candidates_keep_a_year_only_date_as_the_year(self):
        t = self.table(grave('Ana Zorvalo', '1851', '1904-03-03', 'Villazul Cemetery', 'Montefrio'))
        _, out, _ = run('export', t, '--evento', 'birth')
        self.assertEqual(self.rows(out)[1], ['Ana Zorvalo', 'Birth', '1851', '', '', ''])

    def test_the_event_must_be_birth_or_death(self):
        t = self.table(grave('Ana Zorvalo', '1851', '1904'))
        code, out, err = run('export', t, '--evento', 'Marriage')
        self.assertEqual((code, out), (2, ''))
        self.assertIn('must be Birth or Death', err)

    def test_no_usable_year_exits_2(self):
        t = self.table(grave('Ana Zorvalo', '', ''))
        code, _, err = run('export', t, '--evento', 'Death')
        self.assertEqual(code, 2)
        self.assertIn('no grave has a usable Death year', err)


if __name__ == '__main__':
    unittest.main()
