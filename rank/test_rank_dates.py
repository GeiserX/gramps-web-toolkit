"""Uncertain dates, letters Unicode does not decompose, and the record shapes other readers write. All data invented."""
import json, os, subprocess, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwt_rank as R

CLI = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'gwt-rank')
GX = 'http://gedcomx.org/'


def candidate(**kw):
    return {'source': 'site', 'id': 'r1', 'name': 'Ana Zorvalo', 'principal': True, 'given': 'Ana', 'surnames': ['Zorvalo'], **kw}


def rank(facts, **kw):
    return R.rank(R.normalized_rows({'candidates': [candidate(**kw)]}), 'Ana', ['Zorvalo'], R.parse_facts(facts))[0]


class Spans(unittest.TestCase):
    def test_written_and_formal_dates(self):
        for text, want in (
                ('1880', (1880, 1880, None)), ('1900-1910', (1900, 1910, None)), ('avant 1880', (1880, 1880, 'before')),
                ('estimated 1880', (1880, 1880, 'about')), ('abt1880', (1880, 1880, 'about')), ('1880 (?)', (1880, 1880, 'about')),
                ('antes del 3 de mayo de 1880', (1880, 1880, 'before')), ('después de 1880', (1880, 1880, 'after')),
                ("jusqu'en 1880", (1880, 1880, 'before')), ("jusqu'au 5 mai 1880", (1880, 1880, 'before')),
                ("jusqu'à 1880", (1880, 1880, 'before')), ('nach dem 1. Mai 1880', (1880, 1880, 'after')), ('des de 1880', (1880, 1880, 'after')),
                ('12 apr 1880', (1880, 1880, None)),
                ('3 de mayo de 1880', (1880, 1880, None)), ('Est, Hungary 1880', (1880, 1880, None)),
                ('desde 1880 hasta 1890', (1880, 1890, None)), ('A+1880', (1880, 1880, 'about')), ('/+1910', (1910, 1910, 'before')),
                ('+1890/', (1890, 1890, 'after')), ('+1880/+1885', (1880, 1885, None)), ('/P74Y', None), ('unknown', None)):
            self.assertEqual(R.span(text), want, text)

    def test_every_language_table_has_the_three_lists(self):
        words, between = R._date_words()
        self.assertEqual(set(words.values()), {'about', 'before', 'after'})
        self.assertFalse(set(words) & {(w,) for w in between}, 'a month or «de» read as a qualifier changes plain dates')


class Scoring(unittest.TestCase):
    def why(self, facts, **birth):
        r = rank(facts, events={'birth': birth})
        return r['tier'], r['score'], r['why'][-1]

    def test_a_year_inside_a_tree_range_agrees_and_is_not_exact(self):
        self.assertEqual(self.why('by=1900-1910', year=1909)[2], 'by 1909~1900-1910')
        self.assertEqual(self.why('by=1900-1910', year=1914), ('conflict', self.why('by=1900-1910', year=1914)[1], 'by 1914 contradicts 1900-1910'))

    def test_the_window_counts_from_both_ends_of_both_ranges(self):
        self.assertEqual(self.why('by=1900-1910', year=1913)[2], 'by 1913~1900-1910')
        self.assertEqual(self.why('by=1900-1910', year=1897)[2], 'by 1897~1900-1910')
        self.assertEqual(self.why('by=1900-1910', year=1896)[0], 'conflict')

    def test_only_two_plain_years_are_exact(self):
        exact, near = self.why('by=1880', year=1880), self.why('by=abt1880', year=1880)
        self.assertEqual((exact[2], near[2]), ('by 1880=1880', 'by 1880~about 1880'))
        self.assertEqual(exact[1] - near[1], 1)
        self.assertEqual(self.why('by=1880', year=1880, qualifier='about')[2], 'by about 1880~1880')

    def test_an_open_date_neither_agrees_nor_contradicts_on_its_open_side(self):
        plain = rank('', events={'birth': {'year': 1820}})['score']
        for facts, year in (('by=avant_1880', 1820), ('by=after_1800', 1820)):
            tier, pts, why = self.why(facts, year=year)
            self.assertEqual((tier, pts), ('weak', plain), facts)
            self.assertIn('open-ended date; review', why)
        self.assertEqual(self.why('by=avant_1880', year=1884)[0], 'conflict')
        self.assertEqual(self.why('by=after_1800', year=1796)[0], 'conflict')

    def test_an_open_date_in_the_row_counts_the_same(self):
        self.assertIn('by before 1910, tree 1850: open-ended date; review', self.why('by=1850', date='avant 1910')[2])
        self.assertEqual(self.why('by=1950', date='avant 1910')[0], 'conflict')

    def test_a_familysearch_date_keeps_its_qualifier(self):
        def birth(date):
            p = {'id': 'p1', 'principal': True, 'display': {'name': 'Ana Zorvalo', 'role': 'Principal'},
                 'names': [{'nameForms': [{'fullText': 'Ana Zorvalo', 'parts': []}]}], 'facts': [{'type': GX + 'Birth', 'date': date}]}
            return R.gedcomx_rows({'entries': [{'id': 'A1', 'content': {'gedcomx': {'persons': [p]}}}]})[0]['events']['birth']
        self.assertEqual(birth({'formal': 'A+1880'})['qualifier'], 'about')
        self.assertEqual(birth({'original': 'before 1880', 'formal': '+1880'})['qualifier'], 'before')
        self.assertNotIn('qualifier', birth({'original': '1880', 'formal': '+1880'}))
        self.assertEqual(birth({'original': 'before 1890', 'formal': '+1880'}), {'year': 1880, 'year_to': 1880, 'place': ''})

    def test_a_qualified_substitute_shows_it_in_the_proxy(self):
        r = rank('by=1880', events={'baptism': {'date': 'before 1881'}})
        self.assertEqual(r['scoring_proxy']['birth']['qualifier'], 'before')


class Letters(unittest.TestCase):
    def test_letters_unicode_does_not_take_apart(self):
        for given, surname, tree_given, tree_surname in (
                ('Søren', 'Ærøe', 'Soren', 'Aeroe'), ('Paweł', 'Łozmin', 'Pawel', 'Lozmin'), ('Đuro', 'Đorvic', 'Duro', 'Dorvic'),
                ('Anna', 'Weißholt', 'Anna', 'Weissholt'), ('Anna', 'Lecœurmin', 'Anna', 'Lecoeurmin')):
            recs = R.normalized_rows({'candidates': [candidate(name=f'{given} {surname}', given=given, surnames=[surname])]})
            for g, s in ((tree_given, tree_surname), (given, surname)):
                r = R.rank(recs, g, [s], {})[0]
                self.assertIn('surname1', r['why'], surname)
                self.assertIn('given', r['why'], given)


class ReaderShapes(unittest.TestCase):
    """The event shapes the Geneteka, FreeCEN, FreeREG, HisKi, Dokuklik and Digitalarkivet readers write."""
    def events(self, **kw):
        return R.normalized_rows({'candidates': [candidate(**kw)]})[0]['events']

    def test_a_year_as_text_and_a_null_place(self):
        self.assertEqual(self.events(events={'birth': {'year': '1880', 'place': None, 'parish': 'Velio'}}),
                         {'birth': {'year': 1880, 'year_to': 1880, 'place': ''}})
        got = self.events(events={'census': {'year': '1851', 'county': 'X'}, 'birth': {'year': '1822', 'place': 'Velio', 'county': 'X'}})
        self.assertEqual(got, {'birth': {'year': 1822, 'year_to': 1822, 'place': 'Velio'}})
        self.assertEqual(self.events(events={'birth': {'year': '1880', 'year_to': '1885'}})['birth']['year_to'], 1885)

    def test_a_last_year_as_text_closes_the_range(self):
        for year, year_to, want in ((1880, '1885', 1885), ('1880', 1885, 1885), (1880, 1885, 1885), (1880, 'x', 1880), (1880, '', 1880)):
            got = self.events(events={'birth': {'year': year, 'year_to': year_to}})['birth']
            self.assertEqual((got['year'], got['year_to']), (1880, want), (year, year_to))

    def test_the_qualifier_of_the_record_is_kept_whatever_holds_the_year(self):
        for e in ({'year': 1880}, {'year': '1880'}, {'date': '1880'}, {'date': 'about 1880'}):
            self.assertEqual(self.events(events={'birth': {**e, 'qualifier': 'before'}})['birth']['qualifier'], 'before', e)
        self.assertIn('open-ended date', rank('by=1820', events={'birth': {'year': '1880', 'qualifier': 'before'}})['why'][-1])

    def test_a_genae_birth_beside_a_baptism_stays_a_birth(self):
        for birth, baptism in (('Birth', 'Baptism'), ('birth', 'baptism')):
            got = self.events(source='genae', id='bautismos-1', events={birth: {'year': 1850}, baptism: {'year': 1851}})
            self.assertEqual({k: v['year'] for k, v in got.items()}, {'birth': 1850, 'baptism': 1851})
        self.assertEqual(list(self.events(source='genae', id='bautismos-1', events={'birth': {'year': 1851}})), ['baptism'])

    def test_a_place_or_date_that_is_not_text_is_refused(self):
        for bad in ({'place': 0}, {'place': False}, {'place': []}, {'date': 0}, {'date': False}):
            with self.assertRaises(ValueError, msg=bad):
                self.events(events={'birth': {'year': 1880, **bad}})
        self.assertEqual(self.events(events={'birth': {'year': 1880, 'place': None, 'date': None}})['birth']['year'], 1880)

    def test_text_with_no_year_is_no_year(self):
        self.assertIsNone(self.events(events={'birth': {'year': '-', 'place': 'Velio'}})['birth']['year'])

    def test_dates_and_the_event_names_of_each_site(self):
        for name, date, kind, year in (('Baptism', '12 Mar 1801', 'baptism', 1801), ('kastetut', '12.2.1790', 'baptism', 1790),
                                       ('haudatut', '3.4.1795', 'burial', 1795), ('baptism', '1810-03-04', 'baptism', 1810)):
            self.assertEqual(self.events(events={name: {'date': date, 'place': 'Velio'}}),
                             {kind: {'year': year, 'year_to': year, 'place': 'Velio'}}, name)

    def test_the_plain_event_name_wins(self):
        two = {'Birth': {'year': 1700}, 'birth': {'year': 1801}}
        self.assertEqual(self.events(events=two)['birth']['year'], 1801)
        self.assertEqual(self.events(events=dict(reversed(two.items())))['birth']['year'], 1801)

    def test_a_parent_in_a_baptism_does_not_take_the_date_of_the_child(self):
        for role in ('Father', 'mother'):
            self.assertEqual(self.events(role=role, events={'kastetut': {'date': '12.2.1790'}}), {})
        self.assertIn('baptism', self.events(role='Child', events={'kastetut': {'date': '12.2.1790'}}))

    def test_born_beside_the_name(self):
        self.assertEqual(self.events(born='1871-04-02, Nordvelio', events={'event': {'label': 'H', 'date': '1900'}}),
                         {'birth': {'year': 1871, 'year_to': 1871, 'place': 'Nordvelio'}})
        self.assertEqual(self.events(born='1874', events={'birth': {'year': 1875}})['birth']['year'], 1875)

    def test_a_null_id_is_empty_and_the_run_is_not_an_error(self):
        with tempfile.TemporaryDirectory() as d:
            page = os.path.join(d, 'page.json')
            with open(page, 'w', encoding='utf-8') as f:
                json.dump({'candidates': [candidate(id=None, events={'birth': {'year': '1880', 'place': None}})]}, f)
            r = subprocess.run([sys.executable, CLI, page, '--given', 'Ana', '--surname', 'Zorvalo', '--facts', 'by=1880'],
                               capture_output=True, text=True)
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertEqual(r.stdout.split('\t')[:3], ['possible', r.stdout.split('\t')[1], ''])


if __name__ == '__main__':
    unittest.main()
