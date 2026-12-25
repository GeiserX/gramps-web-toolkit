from pathlib import Path
import io, json, os, subprocess, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwt_rank as R

GX = 'http://gedcomx.org/'
CLI = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'gwt-rank')
# Every name, place and id below is invented.


def person(pid, given, surname, principal=False, role='Principal', facts=(), ark=None):
    """A persona as the FamilySearch search JSON carries it. facts: (type, formal date, place)."""
    return {'id': pid, 'principal': principal, 'display': {'name': '%s %s' % (given, surname), 'role': role},
            'identifiers': {GX + 'Persistent': ['https://www.familysearch.org/ark:/61903/1:1:' + (ark or 'ZZ' + pid)]},
            'names': [{'nameForms': [{'fullText': '%s %s' % (given, surname),
                                      'parts': [{'type': GX + 'Given', 'value': given},
                                                {'type': GX + 'Surname', 'value': surname}]}]}],
            'facts': [{'type': GX + t, 'date': {'original': d, 'formal': '+' + d if d else ''},
                       'place': {'original': pl}} for t, d, pl in facts]}


def couple(a, b):
    return {'type': GX + 'Couple', 'person1': {'resource': '#' + a}, 'person2': {'resource': '#' + b}}


def entry(eid, persons, rels=()):
    return {'id': eid, 'score': 1.0, 'content': {'gedcomx': {'persons': persons, 'relationships': list(rels)}}}


def search(*entries):
    return {'results': len(entries), 'index': 0, 'entries': list(entries)}


def rows(doc):
    return R.gedcomx_rows(doc)


def by_id(res):
    return {r['id']: r for r in res}


class GedcomX(unittest.TestCase):
    def test_principal_with_two_agreements_is_strong_and_comes_first(self):
        doc = search(entry('A1', [person('p1', 'Ana', 'Perez Lopez', True, facts=[('Birth', '1901-05-12', 'Villazul, Murcia, Spain')], ark='A1')]),
                     entry('B2', [person('p2', 'Ana', 'Perez', True, facts=[('Birth', '1901', '')])]))
        res = R.rank(rows(doc), 'Ana', ['Perez', 'Lopez'], R.parse_facts('by=1901 bp=Villazul,_Murcia'))
        self.assertEqual([(r['id'], r['tier']) for r in res], [('A1', 'strong'), ('B2', 'possible')])
        self.assertIn('surname1+2', res[0]['why'])

    def test_first_surname_alone_matches_a_two_surname_tree_name(self):
        doc = search(entry('A1', [person('p1', 'Juan', 'Zorvalo', True, facts=[('Birth', '1880', 'Villazul'), ('Death', '1950', '')])]))
        r = R.rank(rows(doc), 'Juan', ['Zorvalo', 'Brineda'], R.parse_facts('by=1880 dy=1950'))[0]
        self.assertEqual(r['tier'], 'strong')
        r2 = R.rank(rows(doc), 'Juan', ['Brineda', 'Zorvalo'], R.parse_facts('by=1880 dy=1950'))[0]
        self.assertEqual(r2['tier'], 'possible')      # only the second surname matches: listed, never strong
        self.assertIn('surname2 only', r2['why'])

    def test_compound_given_name_matches_any_part(self):
        doc = search(entry('A1', [person('p1', 'Carmen', 'Perez', True, facts=[('Birth', '1901', 'Villazul'), ('Death', '1970', '')])]))
        r = R.rank(rows(doc), 'Maria del Carmen', ['Perez'], R.parse_facts('by=1901 dy=1970'))[0]
        self.assertEqual((r['tier'], 'given (other part)' in r['why']), ('strong', True))

    def test_an_exact_year_scores_more_than_a_near_year(self):
        base = {"name": "Ana Zorvalo", "surnames": ["Zorvalo"], "principal": True,
                "events": {"birth": {"year": 1892, "year_to": 1892, "place": ""}}}
        near = {"name": "Ana Zorvalo", "surnames": ["Zorvalo"], "principal": True,
                "events": {"birth": {"year": 1893, "year_to": 1894, "place": ""}}}
        e = R.score(base, "Ana", ["Zorvalo"], {"by": "1892"})
        n = R.score(near, "Ana", ["Zorvalo"], {"by": "1892"})
        self.assertEqual(e[1] - n[1], 1)  # exact +3, near +2

    def birth(self, target, year, year_to):
        c = {'name': 'Ana Zorvalo', 'surnames': ['Zorvalo'], 'principal': True,
             'events': {'birth': {'year': year, 'year_to': year_to, 'place': ''}}}
        return R.score(c, 'Ana', ['Zorvalo'], R.parse_facts('by=' + target))

    def test_the_whole_target_interval_is_scored(self):
        self.assertEqual(self.birth('1900-1910', 1910, 1911),   # shared boundary: agreement, not identity
                         ('possible', 6, ['surname1', 'given', 'by 1910-1911~1900-1910']))
        self.assertEqual(self.birth('1900-1910', 1905, 1915)[:2], ('possible', 6))   # overlap
        self.assertEqual(self.birth('1900-1910', 1900, 1910)[:2], ('possible', 6))   # equal ranges
        self.assertEqual(self.birth('1900-1910', 1910, 1910)[:2], ('possible', 6))   # a year inside a range
        self.assertEqual(self.birth('1910', 1910, 1910)[:2], ('possible', 7))

    def test_adjacent_and_disjoint_intervals_keep_the_window(self):
        self.assertEqual(self.birth('1900-1910', 1911, 1912)[:2], ('possible', 6))
        self.assertEqual(self.birth('1900-1910', 1913, 1914)[:2], ('possible', 6))
        self.assertEqual(self.birth('1900-1910', 1896, 1897)[:2], ('possible', 6))
        self.assertEqual(self.birth('1900-1910', 1914, 1915)[0], 'conflict')
        self.assertEqual(self.birth('1900-1910', 1895, 1896)[0], 'conflict')

    def test_an_approximate_year_is_never_exact(self):
        for target in ('abt1910', 'about_1910', 'hacia_1910', '~1910'):
            self.assertEqual(self.birth(target, 1910, 1910)[1], 6, target)
        for date in ({'original': 'abt 12 May 1910'}, {'formal': 'A+1910'}):
            doc = search(entry('A1', [person('p1', 'Ana', 'Zorvalo', True)]))
            doc['entries'][0]['content']['gedcomx']['persons'][0]['facts'] = [{'type': GX + 'Birth', 'date': date}]
            self.assertEqual(R.rank(rows(doc), 'Ana', ['Zorvalo'], {'by': '1910'})[0]['score'], 6, date)
        page = 'Ana Zorvalo\nPrincipal\nQuirell Register\nBirth: circa 1910\nBrineda\n'
        self.assertEqual(R.rank(R.text_rows(page), 'Ana', ['Zorvalo'], {'by': '1910'})[0]['score'], 6)

    def test_same_calendar_year_does_not_make_a_gedcomx_interval_exact(self):
        doc = search(entry('A1', [person('p1', 'Ana', 'Zorvalo', True)]))
        subject = doc['entries'][0]['content']['gedcomx']['persons'][0]
        subject['facts'] = [{'type': GX + 'Birth', 'date': {'formal': '+1910-01-01/+1910-12-31'}}]
        row, = rows(doc)
        self.assertEqual(row['events']['birth']['qual'], 'range')
        result, = R.rank([row], 'Ana', ['Zorvalo'], {'by': '1910'})
        self.assertEqual((result['score'], result['why'][-1]), (6, 'by 1910~1910'))
        self.assertEqual(self.birth('1910-1910', 1910, 1910)[1], 6)

    def test_a_literal_day_interval_with_one_year_is_not_exact(self):
        for date in ('entre 3 y 18 de mayo de 1910', 'del 3 al 18 de mayo de 1910',
                     'between 3 and 18 May 1910', 'from 3 to 18 May 1910', 'du 3 au 18 mai 1910',
                     'entre el 3 y el 18 de mayo de 1910', 'May 3–18, 1910', 'du 3 mai au 18 juin 1910',
                     'entre 3 de mayo y 18 de junio de 1910', 'from 3 May to 18 June 1910'):
            with self.subTest(date=date):
                page = f'Ana Zorvalo\nPrincipal\nQuirell Register\nBirth: {date}\nBrineda\n'
                row, = R.text_rows(page)
                self.assertEqual(row['events']['birth'].get('qual'), 'range')
                result, = R.rank([row], 'Ana', ['Zorvalo'], {'by': '1910'})
                self.assertEqual((result['score'], result['why'][-1]), (6, 'by 1910~1910'))
                self.assertEqual(self.birth(date.replace(' ', '_'), 1910, 1910)[1], 6)
                doc = search(entry('A1', [person('p1', 'Ana', 'Zorvalo', True)]))
                doc['entries'][0]['content']['gedcomx']['persons'][0]['facts'] = [
                    {'type': GX + 'Birth', 'date': {'formal': '+1910', 'original': date}}]
                normalized, = rows(doc)
                self.assertEqual(normalized['events']['birth'].get('qual'), 'range')
                self.assertEqual(R.rank([normalized], 'Ana', ['Zorvalo'], {'by': '1910'})[0]['score'], 6)

        doc = search(entry('A1', [person('p1', 'Ana', 'Zorvalo', True)]))
        fact = {'type': GX + 'Birth', 'date': {'formal': '+1910', 'original': 'del 3 al 18 de mayo de 1910'}}
        doc['entries'][0]['content']['gedcomx']['persons'][0]['facts'] = [fact]
        row, = rows(doc)
        self.assertEqual(row['events']['birth'].get('qual'), 'range')
        self.assertEqual(self.birth('3_de_mayo_de_1910', 1910, 1910)[1], 7)

    def test_inverted_or_impossible_literal_bounds_require_review(self):
        invalid = ('entre 18 y 3 de mayo de 1910', 'del 18 al 3 de mayo de 1910',
                   'between 18 and 3 May 1910', 'from 18 to 3 May 1910', 'du 18 au 3 mai 1910', '18 a 3 de mayo de 1910', '18 to 3 May 1910', '18–3 mai 1910',
                   'entre 3 de junio y 18 de mayo de 1910', 'from 3 June to 18 May 1910',
                   'du 3 juin au 18 mai 1910', 'de junio a mayo de 1910', 'from June to May 1910',
                   'de juin à mai 1910', 'May 18–3, 1910', 'entre 31 y 32 de febrero de 1910',
                   'between 29 and 30 February 1900', 'du 0 au 4 mai 1910',
                   'May 3–32, 1910', 'hacia del 18 al 3 de mayo de 1910')
        for date in invalid:
            with self.subTest(date=date):
                page = f'Ana Zorvalo\nPrincipal\nQuirell Register\nBirth: {date}\nBrineda\n'
                row, = R.text_rows(page)
                self.assertEqual(row['events']['birth'].get('qual'), 'unknown-range')
                expected = '1900' if '1900' in date else '1910'
                result, = R.rank([row], 'Ana', ['Zorvalo'], {'by': expected})
                self.assertEqual(result['score'], 4)
                self.assertEqual(self.birth(date.replace(' ', '_'), int(expected), int(expected))[1], 4)
                doc = search(entry('A1', [person('p1', 'Ana', 'Zorvalo', True)]))
                doc['entries'][0]['content']['gedcomx']['persons'][0]['facts'] = [
                    {'type': GX + 'Birth', 'date': {'formal': '+' + expected, 'original': date}}]
                normalized, = rows(doc)
                self.assertEqual(normalized['events']['birth'].get('qual'), 'unknown-range')
                self.assertEqual(R.rank([normalized], 'Ana', ['Zorvalo'], {'by': expected})[0]['score'], 4)

    def test_valid_leap_days_and_forward_month_intervals_remain_ranges(self):
        for date in ('entre 28 y 29 de febrero de 1904', 'from 29 February to 1 March 1904',
                     'du 28 au 29 févr. 1904', 'de mayo a junio de 1904',
                     'from May to June 1904', 'de mai à juin 1904'):
            with self.subTest(date=date):
                self.assertEqual(R.qualifier(date), 'range')
                self.assertEqual(self.birth(date.replace(' ', '_'), 1904, 1904)[1], 6)

    def test_month_before_dashed_day_interval_must_be_a_month(self):
        for label in ('Birth 12-18 1910', 'Birth: Sunday 12-18 1910'):
            with self.subTest(label=label):
                page = f'Ana Zorvalo\nPrincipal\nQuirell Register\n{label}\nBrineda\n'
                row, = R.text_rows(page)
                self.assertFalse(row['events']['birth'].get('qual'))
                self.assertEqual(R.rank([row], 'Ana', ['Zorvalo'], {'by': '1910'})[0]['score'], 7)
        self.assertEqual(self.birth('Sunday_12-18_1910', 1910, 1910)[1], 7)
        self.assertEqual(self.birth('Sept._3-18,_1910', 1910, 1910)[1], 6)

    def test_formal_approximate_interval_and_literal_interval_are_compatible(self):
        doc = search(entry('A1', [person('p1', 'Ana', 'Zorvalo', True)]))
        date = {'formal': 'A+1910-05-03/+1910-05-18', 'original': 'del 3 al 18 de mayo de 1910'}
        doc['entries'][0]['content']['gedcomx']['persons'][0]['facts'] = [{'type': GX + 'Birth', 'date': date}]
        row, = rows(doc)
        self.assertEqual(row['events']['birth'].get('qual'), 'approx')
        result, = R.rank([row], 'Ana', ['Zorvalo'], {'by': '1910'})
        self.assertEqual((result['score'], result['why'][-1]), (6, 'by 1910~1910'))

    def test_normalized_events_preserve_and_validate_date_qualifiers(self):
        event = dict(year=1910, year_to=1910, place='')
        base = dict(name='Ana Zorvalo', given='Ana', surnames=['Zorvalo'], principal=True)
        for qual, wanted in [('before', 4), ('after', 4), ('range', 6), ('approx', 6), ('', 7)]:
            with self.subTest(qual=qual):
                candidate = dict(base, events={'birth': dict(event, qual=qual)})
                row, = R.normalized_rows({'candidates': [candidate]})
                self.assertEqual(row['events']['birth'].get('qual', ''), qual)
                result, = R.rank([row], 'Ana', ['Zorvalo'], {'by': '1910'})
                self.assertEqual(result['score'], wanted)
        for invalid in ('AFTER', None, True, ['before']):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, r'events\.birth\.qual'):
                candidate = dict(base, events={'birth': dict(event, qual=invalid)})
                R.normalized_rows({'candidates': [candidate]})

    def test_gedcomx_approximate_open_ranges_protect_the_unbounded_side(self):
        for formal, years in [('A/+1887-03', ('1880', '1887')), ('A+1887-03/', ('1887', '1950'))]:
            with self.subTest(formal=formal):
                doc = search(entry('A1', [person('p1', 'Ana', 'Zorvalo', True)]))
                doc['entries'][0]['content']['gedcomx']['persons'][0]['facts'] = [
                    {'type': GX + 'Birth', 'date': {'formal': formal}}]
                for year in years:
                    result, = R.rank(rows(doc), 'Ana', ['Zorvalo'], {'by': year})
                    self.assertEqual((result['tier'], result['score'], result['why'][-1]),
                                     ('weak', 4, 'by open-ended date; review'))

    def test_formal_and_original_dates_do_not_create_a_new_bound(self):
        doc = search(entry('A1', [person('p1', 'Ana', 'Zorvalo', True)]))
        fact = {'type': GX + 'Birth', 'date': {}}
        doc['entries'][0]['content']['gedcomx']['persons'][0]['facts'] = [fact]
        for formal, original, expected in [('+1880', 'before 1890', 'unknown-range'),
                                            ('+1880', 'about 1880', 'approx'),
                                            ('/+1880', 'after 1880', 'unknown-range'),
                                            ('', 'before 1890', 'before')]:
            with self.subTest(formal=formal, original=original):
                fact['date'] = {'formal': formal, 'original': original}
                row, = rows(doc)
                self.assertEqual(row['events']['birth']['qual'], expected)
                if expected == 'unknown-range':
                    result, = R.rank([row], 'Ana', ['Zorvalo'], {'by': '1887'})
                    self.assertEqual((result['tier'], result['score']), ('weak', 4))

    def test_gedcomx_duration_preserves_bound_or_requires_review(self):
        doc = search(entry('A1', [person('p1', 'Ana', 'Zorvalo', True)]))
        fact = {'type': GX + 'Birth', 'date': {'formal': '+1933-02-19/P74Y'}}
        doc['entries'][0]['content']['gedcomx']['persons'][0]['facts'] = [fact]
        actual, = rows(doc)
        self.assertEqual(actual['events']['birth'], {'year': 1933, 'year_to': 2007, 'place': '', 'qual': 'range'})
        for value in ('1933', '1950', '2007'):
            result, = R.rank([actual], 'Ana', ['Zorvalo'], {'by': value})
            self.assertEqual((result['tier'], result['score']), ('possible', 6))
        for formal in ('+1933-02-19/P7M', 'R2/+1933-02-19/P10Y'):
            fact['date']['formal'] = formal
            for value in ('1933', '1950'):
                result, = R.rank(rows(doc), 'Ana', ['Zorvalo'], {'by': value})
                self.assertEqual((result['tier'], result['score'], result['why'][-1]),
                                 ('weak', 4, 'by date interval with unresolved endpoint; review'))
        self.assertEqual(self.birth('+1933-02-19/P74Y', 1950, 1950)[1], 6)
        self.assertEqual(self.birth('+1933-02-19/P7M', 1950, 1950)[1], 4)

    def test_closed_range_with_out_of_domain_endpoint_does_not_score(self):
        for formal, target in (('+0999/+1050', '1030'), ('+1900/+2100', '1950'),
                               ('A+0999-12/+1050-01', '1050'), ('-0500/+1050', '1050'),
                               ('+1950/+1900', '1920'),
                               ('+1910-05-18/+1910-05-03', '1910'),
                               ('A+1910-06/+1910-05', '1910')):
            with self.subTest(formal=formal):
                doc = search(entry('A1', [person('p1', 'Ana', 'Zorvalo', True)]))
                doc['entries'][0]['content']['gedcomx']['persons'][0]['facts'] = [
                    {'type': GX + 'Birth', 'date': {'formal': formal}}]
                actual, = rows(doc)
                self.assertEqual(actual['events']['birth']['qual'], 'unknown-range')
                normalized, = R.normalized_rows({'candidates': [actual]})
                result, = R.rank([normalized], 'Ana', ['Zorvalo'], {'by': target})
                self.assertEqual((result['tier'], result['score'], result['why'][-1]),
                                 ('weak', 4, 'by date interval with unresolved endpoint; review'))
        for wanted, bounds in (('1900-2100', (1950, 1950)), ('0999-1050', (1030, 1030))):
            self.assertEqual(self.birth(wanted, *bounds)[:2], ('weak', 4))
        self.assertEqual(self.birth('+1000/+1020', 1010, 1010)[:2], ('possible', 6))
        self.assertEqual(self.birth('+2080/+2099', 2099, 2099)[:2], ('possible', 6))

    def test_an_open_ended_date_neither_agrees_nor_contradicts_on_its_open_side(self):
        for target, year in (('before_1910', 1890), ('aft_1890', 1910)):
            tier, pts, why = self.birth(target, year, year)
            self.assertEqual((tier, pts, why[-1]), ('weak', 4, 'by open-ended date; review'), target)
        self.assertEqual(self.birth('before_1890', 1910, 1910)[0], 'conflict')
        self.assertEqual(self.birth('after_1910', 1890, 1890)[0], 'conflict')
        for formal, target in (('/+1910', '1890'), ('+1890/', '1910')):
            doc = search(entry('A1', [person('p1', 'Ana', 'Zorvalo', True)]))
            doc['entries'][0]['content']['gedcomx']['persons'][0]['facts'] = [
                {'type': GX + 'Birth', 'date': {'formal': formal}}]
            r = R.rank(rows(doc), 'Ana', ['Zorvalo'], {'by': target})[0]
            self.assertEqual((r['tier'], r['score']), ('weak', 4), formal)

    def test_an_open_bound_never_adds_points_within_the_tolerance(self):
        for target, year in [('before_1910', 1911), ('after_1910', 1909),
                             ('before_1910', 1910), ('before_1910', 1909)]:
            tier, pts, why = self.birth(target, year, year)
            self.assertEqual((tier, pts, why[-1]), ('weak', 4, 'by open-ended date; review'))
        for formal, target in [('/+1910', '1911'), ('+1910/', '1909'), ('/+1910', 'after_1909')]:
            doc = search(entry('A1', [person('p1', 'Ana', 'Zorvalo', True)]))
            doc['entries'][0]['content']['gedcomx']['persons'][0]['facts'] = [
                {'type': GX + 'Birth', 'date': {'formal': formal}}]
            r = R.rank(rows(doc), 'Ana', ['Zorvalo'], {'by': target})[0]
            self.assertEqual((r['tier'], r['score']), ('weak', 4), formal)

    def test_name_plus_one_year_is_not_strong(self):
        doc = search(entry('A1', [person('p1', 'Jose', 'Garcia', True, facts=[('Birth', '1879', 'Spain')])]))
        r = R.rank(rows(doc), 'Jose', ['Garcia'], R.parse_facts('by=1882 bp=Villazul,_Murcia,_Spain'))[0]
        self.assertEqual(r['tier'], 'possible')
        self.assertFalse(any(w.startswith('bp') for w in r['why']))   # a country-only place never agrees

    def test_non_principal_with_an_exact_year_is_not_scored_as_the_principal(self):
        child = person('c1', 'Rosa', 'Ruiz', True, facts=[('Birth', '1901', 'Villazul')])
        father = person('f1', 'Pedro', 'Ruiz', False, 'Father', facts=[('Birth', '1870', 'Villazul')], ark='F1')
        doc = search(entry('F1', [child, father]))
        res = R.rank(rows(doc), 'Pedro', ['Ruiz'], R.parse_facts('by=1870 bp=Villazul'))
        self.assertEqual(len(res), 1)
        self.assertEqual((res[0]['name'], res[0]['role'], res[0]['tier']), ('Pedro Ruiz', 'Father', 'possible'))
        self.assertIn('matched as Father, not the principal', res[0]['why'])
        # the child's facts never count for the father
        res = R.rank(rows(doc), 'Pedro', ['Ruiz'], R.parse_facts('by=1901 bp=Villazul'))
        self.assertEqual((res[0]['by'], res[0]['tier']), (1870, 'conflict'))

    def test_spouse_tokens_match_within_one_spouse(self):
        me = person('p1', 'Ana', 'Perez', True, facts=[('Birth', '1901', '')])
        doc = search(entry('A1', [me, person('s1', 'Juan', 'Gomez', role='Spouse'), person('s2', 'Pedro', 'Ruiz', role='Spouse')],
                           [couple('p1', 's1'), couple('s2', 'p1')]))
        mixed = R.rank(rows(doc), 'Ana', ['Perez'], R.parse_facts('by=1901'), spouse='Juan Ruiz')[0]
        self.assertEqual(mixed['tier'], 'possible')
        self.assertFalse(any(w.startswith('spouse ') for w in mixed['why']))
        one = R.rank(rows(doc), 'Ana', ['Perez'], R.parse_facts('by=1901'), spouse='Pedro Ruiz')[0]
        self.assertEqual(one['tier'], 'strong')
        self.assertIn('spouse Pedro Ruiz', one['why'])
        bare = R.rank(rows(doc), 'Ana', ['Perez'], R.parse_facts('by=1901'), spouse='Juan')[0]
        self.assertEqual(bare['tier'], 'possible')
        self.assertIn('spouse needs a given name and a surname', bare['why'])

    def test_nothing_is_discarded(self):
        doc = search(entry('A1', [person('p1', 'Ana', 'Perez', True, facts=[('Birth', '1800', '')])]),
                     entry('B2', [person('p2', 'Luis', 'Soto', True)]),
                     entry('C3', [person('p3', 'Ana', 'Perez', True, facts=[('Birth', '1901', 'Villazul')])]))
        res = R.rank(rows(doc), 'Ana', ['Perez'], R.parse_facts('by=1901 bp=Villazul'))
        self.assertEqual([(r['id'], r['tier']) for r in res], [('C3', 'strong'), ('B2', 'weak'), ('A1', 'conflict')])

    def test_baptism_and_burial_stand_in_as_named_proxies(self):
        doc = search(entry('A1', [person('p1', 'Ana', 'Perez', True,
                                         facts=[('Christening', '1901-06-01', 'Villazul'), ('Burial', '1970/+1972', '')])]))
        r = R.rank(rows(doc), 'Ana', ['Perez'], R.parse_facts('by=1901 dy=1971'))[0]
        self.assertEqual((r['by'], r['dy'], r['tier']), (None, None, 'strong'))
        self.assertEqual(r['scoring_proxy']['birth'],
                         {'year': 1901, 'year_to': 1901, 'place': 'Villazul', 'kind': 'christening'})
        self.assertEqual(r['scoring_proxy']['death'],
                         {'year': 1970, 'year_to': 1972, 'place': '', 'kind': 'burial'})

    def test_a_normalized_baptism_stands_in_for_a_birth(self):
        doc = {'candidates': [{'source': 'genae', 'id': 'b1', 'name': 'Ana Perez', 'role': 'B', 'principal': True,
                               'events': {'baptism': {'year': 1851, 'year_to': 1851, 'place': 'Villazul'}},
                               'relatives': []}]}
        res = R.rank(R.normalized_rows(doc), 'Ana', ['Perez'], R.parse_facts('by=1851 bp=Villazul'))[0]
        self.assertEqual((res['by'], res['bp'], res['tier']), (None, '', 'strong'))
        self.assertEqual(res['scoring_proxy']['birth'], {'year': 1851, 'year_to': 1851, 'place': 'Villazul', 'kind': 'baptism'})
        self.assertTrue(any('baptism proxy' in reason for reason in res['why']))
        old = doc['candidates'][0]
        old['id'] = 'bautismos-9000001'
        old['events']['birth'] = old['events'].pop('baptism')
        old_result = R.rank(R.normalized_rows(doc), 'Ana', ['Perez'], R.parse_facts('by=1851 bp=Villazul'))[0]
        self.assertEqual(old_result['scoring_proxy'], res['scoring_proxy'])
        self.assertIsNone(old_result['by'])

    def test_baptism_a_decade_later_does_not_contradict_birth(self):
        doc = {'candidates': [{'source': 'genae', 'id': 'bautismos-9000001', 'name': 'Ana Perez',
                               'principal': True, 'events': {'baptism': {'year': 1810, 'place': 'Villazul'}}}]}
        res = R.rank(R.normalized_rows(doc), 'Ana', ['Perez'], R.parse_facts('by=1800'))[0]
        self.assertEqual((res['tier'], res['by']), ('weak', None))
        self.assertIn('by (baptism proxy) 1810 outside search window; review', res['why'])
        self.assertNotIn('contradicts', ' '.join(res['why']))

    def test_an_old_b_row_uses_the_search_block_not_the_letter(self):
        fixture = Path(__file__).with_name('fixtures') / 'genae-legacy-b.json'
        c = json.loads(fixture.read_text(encoding='utf-8'))['candidates'][0]
        url = c.pop('url')
        def get():
            return R.rank(R.normalized_rows({'candidates': [c]}), 'Ana', ['Perez'], R.parse_facts('by=1851'))[0]
        out = get()
        self.assertEqual((out['tier'], out['by']), ('weak', None))
        self.assertTrue(any('unclassified' in reason for reason in out['why']))
        c['url'] = url
        self.assertEqual(get()['scoring_proxy']['birth']['kind'], 'baptism')
        self.assertIsNone(get()['by'])

    def test_a_normalized_cremation_stands_in_for_a_death(self):
        doc = {'candidates': [{'source': 'familysearch', 'id': 'c1', 'name': 'Ana Perez', 'principal': True,
                               'events': {'cremation': {'year': 1970, 'year_to': 1970, 'place': 'Villazul'}},
                               'relatives': []}]}
        res = R.rank(R.normalized_rows(doc), 'Ana', ['Perez'], R.parse_facts('dy=1970 dp=Villazul'))[0]
        self.assertEqual((res['dy'], res['dp'], res['tier']), (None, '', 'strong'))
        self.assertEqual(res['scoring_proxy']['death'],
                         {'year': 1970, 'year_to': 1970, 'place': 'Villazul', 'kind': 'cremation'})

    def test_a_declared_birth_wins_over_the_baptism_stand_in(self):
        doc = {'candidates': [{'source': 'genae', 'id': 'bautismos-9000002', 'name': 'Ana Perez', 'role': 'bautismos', 'principal': True,
                               'events': {'birth': {'year': 1850, 'year_to': 1850, 'place': 'Velio'},
                                          'baptism': {'year': 1851, 'year_to': 1851, 'place': 'Villazul'}},
                               'relatives': []}]}
        c = R.normalized_rows(doc)[0]
        self.assertEqual(c['events']['birth'], {'year': 1850, 'year_to': 1850, 'place': 'Velio'})
        self.assertEqual(c['events']['baptism']['year'], 1851)

    def test_converts_to_the_normalized_record(self):
        kid = person('p1', 'Ana', 'Perez Lopez', True,
                     facts=[('Birth', '1901', 'Villazul'), ('Baptism', '1902', 'Velio'), ('Burial', '1970', ''), ('Cremation', '1971', 'Velio')], ark='A1')
        dad = person('f1', 'Luis', 'Perez', role='Father')
        dad['gender'] = {'type': GX + 'Male'}
        pc = {'type': GX + 'ParentChild', 'person1': {'resource': '#f1'}, 'person2': {'resource': '#p1'}}
        doc = search(entry('A1', [kid, dad, person('s1', 'Juan', 'Ruiz', role='Spouse')], [pc, couple('p1', 's1')]))
        self.assertEqual(rows(doc), [{
            'source': 'familysearch', 'id': 'A1', 'name': 'Ana Perez Lopez', 'role': 'Principal', 'principal': True,
            'given': 'Ana', 'surnames': ['Perez Lopez'],
            'events': {'birth': {'year': 1901, 'year_to': 1901, 'place': 'Villazul'},
                       'baptism': {'year': 1902, 'year_to': 1902, 'place': 'Velio'},
                       'burial': {'year': 1970, 'year_to': 1970, 'place': ''},
                       'cremation': {'year': 1971, 'year_to': 1971, 'place': 'Velio'}},
            'relatives': [{'role': 'father', 'name': 'Luis Perez'}, {'role': 'spouse', 'name': 'Juan Ruiz'}]}])

    def test_a_generic_word_in_the_tree_place_is_not_required(self):
        doc = search(entry('A1', [person('p1', 'Ana', 'Perez', True, facts=[('Birth', '1901', 'Velio, Murcia')])]))
        r = R.rank(rows(doc), 'Ana', ['Perez'], R.parse_facts('by=1901 bp=San_Velio'))[0]
        self.assertIn('bp San Velio', r['why'])
        r = R.rank(rows(doc), 'Ana', ['Perez'], R.parse_facts('by=1901 bp=San_Ortuno'))[0]
        self.assertFalse(any(w.startswith('bp') for w in r['why']))

    def test_a_fact_without_a_plain_year_does_not_crash(self):
        doc = search(entry('A1', [person('p1', 'Ana', 'Perez', True, facts=[('Birth', '1880', '')])]))
        self.assertIn('by 1880~1880', R.rank(rows(doc), 'Ana', ['Perez'], R.parse_facts('by=abt1880 dy=?'))[0]['why'])


TEXT_ES = """Resultados de la búsqueda de registros históricos (3)
Ana Perez Lopez

Persona principal
España, Registro Civil, 1870-1950
Nacimiento  12 mayo 1901
Villazul, Murcia, España
Cónyuge
Juan Ruiz
Ana Perez

Principal
Bautismos 1850-1900
Bautismo  1903
Residencia 1930
Ana Maria Perez

Cónyuge
España, Matrimonios
Matrimonio  1925
"""


class RecordPersons(unittest.TestCase):
    """gedcomx_persons: every person of a single record's GEDCOM X, with its role and years."""

    def record(self, persons, rels):
        return {'persons': persons, 'relationships': rels}

    def test_roles_come_from_the_relationship_to_the_principal(self):
        doc = self.record([person('p1', 'Ana', 'Perez Lopez', True, role='',
                                  facts=[('Christening', '1851', 'Villazul')]),
                           person('p2', 'Luis', 'Perez', role=''),
                           person('p3', 'Rosa', 'Lopez', role='')],
                          [{'type': GX + 'ParentChild', 'person1': {'resource': '#p2'},
                            'person2': {'resource': '#p1'}},
                           {'type': GX + 'ParentChild', 'person1': {'resource': '#p3'},
                            'person2': {'resource': '#p1'}}])
        got = R.gedcomx_persons(doc)
        self.assertEqual([(r['role'], r['name']) for r in got],
                         [('Principal', 'Ana Perez Lopez'), ('parent', 'Luis Perez'), ('parent', 'Rosa Lopez')])

    def test_a_parent_with_a_gender_is_father_or_mother(self):
        pa, ma = person('p2', 'Luis', 'Perez', role=''), person('p3', 'Rosa', 'Lopez', role='')
        pa['gender'], ma['gender'] = {'type': GX + 'Male'}, {'type': GX + 'Female'}
        doc = self.record([person('p1', 'Ana', 'Perez Lopez', True, role=''), pa, ma],
                          [{'type': GX + 'ParentChild', 'person1': {'resource': '#p2'},
                            'person2': {'resource': '#p1'}},
                           {'type': GX + 'ParentChild', 'person1': {'resource': '#p3'},
                            'person2': {'resource': '#p1'}}])
        got = R.gedcomx_persons(doc)
        self.assertEqual([r['role'] for r in got], ['Principal', 'father', 'mother'])

    def test_the_records_own_role_wins_and_years_come_from_the_facts(self):
        doc = self.record([person('p1', 'Ana', 'Perez Lopez', True, role='Principal',
                                  facts=[('Christening', '1851', ''), ('Death', '1901', '')]),
                           person('p2', 'Rosa', 'Lopez', role='Mother')], [])
        got = R.gedcomx_persons(doc)
        self.assertEqual([(r['role'], r['birth'], r['death'], r['principal']) for r in got],
                         [('Principal', 1851, 1901, True), ('Mother', None, None, False)])

    def test_a_person_unrelated_to_the_principal_is_other(self):
        doc = self.record([person('p1', 'Ana', 'Perez', True, role=''), person('p9', 'Ema', 'Soler', role='')], [])
        got = R.gedcomx_persons(doc)
        self.assertEqual([r['role'] for r in got], ['Principal', 'other'])


class PageText(unittest.TestCase):
    def test_spanish_page(self):
        rs = R.text_rows(TEXT_ES)
        self.assertEqual([r['name'] for r in rs], ['Ana Perez Lopez', 'Ana Perez', 'Ana Maria Perez'])
        self.assertEqual(rs[0]['events'], {'birth': {'year': 1901, 'year_to': 1901, 'place': 'Villazul, Murcia, España'}})
        self.assertEqual(rs[0]['relatives'], [{'role': 'spouse', 'name': 'Juan Ruiz'}])
        self.assertEqual(rs[1]['events'], {'baptism': {'year': 1903, 'year_to': 1903, 'place': ''}})   # the title's 1850 is not an event; Residencia is no place
        self.assertEqual([r['principal'] for r in rs], [True, True, False])
        res = R.rank(rs, 'Ana', ['Perez', 'Lopez'], R.parse_facts('by=1901 bp=Villazul'), spouse='Juan Ruiz')
        self.assertEqual([r['tier'] for r in res], ['strong', 'possible', 'weak'])

    def test_page_text_keeps_the_named_event_kinds(self):
        page = "Ana Perez\n\nPrincipal\nSpain, Christenings\nChristening 1861\nVillebleu\nBurial 1930\n"
        rs = R.text_rows(page)
        self.assertEqual(rs[0]['events'], {'christening': {'year': 1861, 'year_to': 1861, 'place': 'Villebleu'},
                                           'burial': {'year': 1930, 'year_to': 1930, 'place': ''}})
        r = R.rank(rs, 'Ana', ['Perez'], R.parse_facts('by=1861 dy=1930'))[0]
        self.assertEqual((r['by'], r['dy'], r['tier']), (None, None, 'strong'))
        self.assertEqual((r['scoring_proxy']['birth']['kind'], r['scoring_proxy']['death']['kind']),
                         ('christening', 'burial'))

    def test_english_page_and_surname_split(self):
        page = "Antoine Le Noir\n\nPrincipal\nFrance, Births\nBirth  1861\nVillebleu\nSpouses Rose Bellanger, Marie Roux\n"
        r = R.rank(R.text_rows(page), 'Antonin', ['Lenoir'], R.parse_facts('by=1860 bp=Villebleu'), spouse='Rose Roux')[0]
        self.assertEqual(r['tier'], 'possible')       # a given-name variant is never strong
        self.assertIn('given variant', r['why'])
        self.assertFalse(any(w.startswith('spouse ') for w in r['why']))


class FullNameOnly(unittest.TestCase):
    def test_a_surname_token_is_never_the_given_name(self):
        page = "Juan Garcia Martin\n\nPrincipal\nSpain\nBirth  1901\nVillazul\nDeath  1970\n"
        r = R.rank(R.text_rows(page), 'Martin', ['Garcia'], R.parse_facts('by=1901 bp=Villazul dy=1970'))[0]
        self.assertEqual(r['tier'], 'weak')
        self.assertIn('given differs', r['why'])
        r = R.rank(R.text_rows(page), 'Juan', ['Garcia'], R.parse_facts('by=1901 bp=Villazul dy=1970'))[0]
        self.assertEqual(r['tier'], 'strong')
        rec = {'candidates': [{'name': 'Juan Garcia Martin', 'principal': True, 'given': None, 'surnames': None,
                               'events': {'birth': {'year': 1901, 'place': 'Villazul'}, 'death': {'year': 1970}}}]}
        r = R.rank(R.normalized_rows(rec), 'Martin', ['Garcia'], R.parse_facts('by=1901 bp=Villazul dy=1970'))[0]
        self.assertEqual(r['tier'], 'weak')


    def test_a_given_name_equal_to_the_first_surname_still_matches(self):
        page = "Martin Martin Lopez\n\nPrincipal\nSpain\nBirth  1901\nVillazul\nDeath  1970\n"
        r = R.rank(R.text_rows(page), 'Martin', ['Martin', 'Lopez'], R.parse_facts('by=1901 bp=Villazul dy=1970'))[0]
        self.assertEqual(r['tier'], 'strong')
        page = "Juan Garcia Martin\n\nPrincipal\nSpain\nBirth  1901\nVillazul\nDeath  1970\n"
        r = R.rank(R.text_rows(page), 'Martin', ['Garcia'], R.parse_facts('by=1901 bp=Villazul dy=1970'))[0]
        self.assertEqual(r['tier'], 'weak')

    def test_surname_first_with_a_comma(self):
        page = "Garcia Martin, Juan\n\nPrincipal\nSpain\nBirth  1901\nVillazul\nDeath  1970\n"
        facts = R.parse_facts('by=1901 bp=Villazul dy=1970')
        self.assertEqual(R.rank(R.text_rows(page), 'Juan', ['Garcia', 'Martin'], facts)[0]['tier'], 'strong')
        r = R.rank(R.text_rows(page), 'Martin', ['Garcia'], facts)[0]
        self.assertEqual(r['tier'], 'weak')
        self.assertIn('given differs', r['why'])


    def page(self, name):
        return "%s\n\nPrincipal\nSpain\nBirth  1901\nVillazul\nDeath  1970\n" % name

    FACTS = R.parse_facts('by=1901 bp=Villazul dy=1970')

    def test_the_last_comma_splits_off_the_given_name(self):
        r = R.rank(R.text_rows(self.page('Garcia, Martin, Juan')), 'Juan', ['Garcia'], self.FACTS)[0]
        self.assertEqual(r['tier'], 'strong')
        r = R.rank(R.text_rows(self.page('Garcia, Martin, Juan')), 'Martin', ['Garcia'], self.FACTS)[0]
        self.assertEqual(r['tier'], 'weak')        # Martin sits among the surnames, not in the given name

    def test_a_suffix_after_the_comma_is_not_the_given_name(self):
        for name in ('Garcia Martin, Juan, Jr', 'Garcia Martin, Juan, III', 'Garcia Martin, Juan, Sr.'):
            r = R.rank(R.text_rows(self.page(name)), 'Juan', ['Garcia'], self.FACTS)[0]
            self.assertEqual(r['tier'], 'strong', name)

    def test_a_trailing_comma_keeps_the_given_name(self):
        r = R.rank(R.text_rows(self.page('Juan Garcia,')), 'Juan', ['Garcia'], self.FACTS)[0]
        self.assertEqual(r['tier'], 'strong')

    def test_surnames_are_read_only_before_the_comma(self):
        r = R.rank(R.text_rows(self.page('Garcia, Martin')), 'Martin', ['Martin'], self.FACTS)[0]
        self.assertEqual(r['tier'], 'weak')
        self.assertIn('surname differs', r['why'])


class Normalized(unittest.TestCase):
    RECS = {'candidates': [
        {'source': 'othersite', 'id': 'r1', 'name': 'Ana Perez', 'role': 'Principal', 'principal': True,
         'given': 'Ana', 'surnames': ['Perez', 'Lopez'], 'events': {'birth': {'year': 1901, 'place': 'Villazul, Spain'}},
         'relatives': [{'role': 'spouse', 'name': 'Juan Ruiz'}, {'role': 'father', 'name': 'Juan Ruiz'}]},
        {'source': 'othersite', 'id': 'r2', 'name': 'Ana Perez', 'events': {}}]}

    def test_another_source_feeds_the_same_scorer(self):
        res = R.rank(R.normalized_rows(self.RECS), 'Ana', ['Perez'], R.parse_facts('by=1901'), spouse='Juan Ruiz')
        self.assertEqual([(r['id'], r['tier'], r['source']) for r in res], [('r1', 'strong', 'othersite'), ('r2', 'weak', 'othersite')])

    def test_only_a_spouse_relative_counts_as_spouse(self):
        recs = json.loads(json.dumps(self.RECS))
        recs['candidates'][0]['relatives'] = [{'role': 'father', 'name': 'Juan Ruiz'}]
        r = R.rank(R.normalized_rows(recs), 'Ana', ['Perez'], R.parse_facts('by=1901'), spouse='Juan Ruiz')[0]
        self.assertEqual(r['tier'], 'possible')

    def test_a_bad_record_is_an_error_not_a_row(self):
        for bad in ({'events': {}}, {'name': 'Ana Perez', 'surnames': 'Perez'}, {'name': 'Ana', 'given': 5},
                    {'name': 'Ana', 'relatives': ['Juan']}, {'name': 'Ana', 'events': {'birth': {'year': '1901'}}},
                    {'name': 'Ana', 'events': {'birth': {'place': 3}}}):
            with self.assertRaises(ValueError, msg=bad):
                R.normalized_rows({'candidates': [bad]})


class Cli(unittest.TestCase):
    def run_cli(self, body, *args, stdin=False):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'page')
            with open(path, 'w') as f:
                f.write(body)
            target = '-' if stdin else path
            return subprocess.run([sys.executable, CLI, target, *args], capture_output=True, text=True,
                                  input=body if stdin else None)

    def test_exit_codes(self):
        doc = json.dumps(search(entry('A1', [person('p1', 'Ana', 'Perez', True, facts=[('Birth', '1901', 'Villazul')])])))
        ok = self.run_cli(doc, '--given', 'Ana', '--surname', 'Perez', '--facts', 'by=1901 bp=Villazul')
        self.assertEqual(ok.returncode, 0)
        self.assertTrue(ok.stdout.startswith('strong\t'))
        partial = self.run_cli(doc, '--given', 'Ana', '--surname', 'Perez', '--facts', 'by=1700', stdin=True)
        self.assertEqual(partial.returncode, 1)
        self.assertTrue(partial.stdout.startswith('conflict\t'))   # printed, not hidden
        self.assertEqual(self.run_cli(json.dumps(search()), '--given', 'Ana').returncode, 2)
        self.assertEqual(self.run_cli('{"persons": []}', '--given', 'Ana').returncode, 2)
        self.assertEqual(self.run_cli('nothing here', '--given', 'Ana').returncode, 2)
        recs = json.dumps(Normalized.RECS)
        self.assertEqual(self.run_cli(recs, '--given', 'Ana', '--surname', 'Perez', '--facts', 'by=1901 bp=Villazul').returncode, 0)
        self.assertEqual(self.run_cli('{"candidates": [{"events": {}}]}', '--given', 'Ana').returncode, 2)

    def test_malformed_input_exits_2_never_1(self):
        bad_fact = search(entry('A1', [person('p1', 'Ana', 'Perez', True)]))
        bad_fact['entries'][0]['content']['gedcomx']['persons'][0]['facts'] = [{'type': GX + 'Birth', 'place': 'Villazul'}]
        num_name = search(entry('A1', [person('p1', 'Ana', 'Perez', True)]))
        num_name['entries'][0]['content']['gedcomx']['persons'][0]['names'][0]['nameForms'][0]['fullText'] = 5
        for body in ('{"entries": ["x"]}', json.dumps(bad_fact), json.dumps(num_name),
                     '{"candidates": [{"name": "Ana", "given": 5}]}', '{"candidates": [{"name": "Ana", "relatives": ["Juan"]}]}',
                     '{"candidates": [{"name": "Ana", "surnames": "Perez"}]}'):
            res = self.run_cli(body, '--given', 'Ana', '--surname', 'Perez')
            self.assertEqual(res.returncode, 2, (body, res.stderr))
            self.assertNotIn('Traceback', res.stderr)

    def test_tsv_fields_stay_on_one_line(self):
        recs = {'candidates': [{'id': 'r1\tx', 'name': 'Ana\nPerez', 'role': 'Principal\r', 'principal': True,
                                'events': {'birth': {'year': 1901, 'place': 'Villa\tazul'}}}]}
        out = self.run_cli(json.dumps(recs), '--given', 'Ana', '--surname', 'Perez').stdout
        self.assertEqual(out.count('\n'), 1)
        self.assertEqual(len(out.rstrip('\n').split('\t')), 10)


if __name__ == '__main__':
    unittest.main()
