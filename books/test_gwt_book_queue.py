import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
import gwt_book_queue as Q

HEADER = 'book\tplace\tfirst_year\tlast_year\ttotal\n'
LOG_HEADER = 'book\timage\tdate\tnote\tseen\n'


def person(pid, year, place=None, priority='link-unproven', generation=3, missing=('birth',)):
    return dict(person=pid, generation=generation, missing=list(missing), priority=priority,
                hint=dict(year=year, place=place, rule='child-25'))


def books(*rows):
    return [dict(book=r[0], place=r[1], first_year=r[2], last_year=r[3], total=r[4], kind=r[5] if len(r) > 5 else 'image')
            for r in rows]


class Queue(unittest.TestCase):
    def test_a_book_covering_the_year_with_a_margin_of_five_is_a_candidate(self):
        b = books(('B1', '', 1850, 1900, 100))
        self.assertEqual(len(Q.candidates(b, person('P1', 1905))), 1)
        self.assertEqual(len(Q.candidates(b, person('P1', 1906))), 0)
        self.assertEqual(len(Q.candidates(b, person('P1', 1845))), 1)
        self.assertEqual(len(Q.candidates(b, person('P1', 1844))), 0)

    def test_places_match_without_case_or_accents_and_an_empty_place_matches_all(self):
        b = books(('B1', 'Beniel', 1800, 1900, 50), ('B2', 'Orihuela', 1800, 1900, 50), ('B3', '', 1800, 1900, 50))
        got = [x['book'] for x in Q.candidates(b, person('P1', 1850, 'BENIÉL'))]
        self.assertEqual(got, ['B1', 'B3'])
        self.assertEqual(len(Q.candidates(b, person('P1', 1850, None))), 3)

    def test_a_person_listed_for_two_pedigree_slots_gets_one_row_per_book(self):
        first, again = person('P1', 1850), person('P1', 1850)
        first['slot'], again['slot'] = 3045, 2997
        other = person('P2', 1850)
        other['slot'] = 5
        b = books(('B1', '', 1800, 1900, 100), ('B2', '', 1800, 1900, 100))
        rows, no_year = Q.queue_rows(dict(people=[first, other, again]), b, [])
        self.assertEqual(sorted((r['person'], r['book']) for r in rows),
                         [('P1', 'B1'), ('P1', 'B2'), ('P2', 'B1'), ('P2', 'B2')])
        self.assertEqual(no_year, [])

    def test_with_no_landmarks_the_middle_of_the_book_is_suggested(self):
        rows, no_year = Q.queue_rows(dict(people=[person('P1', 1850)]), books(('B1', '', 1800, 1900, 100)), [])
        self.assertEqual((rows[0]['image'], no_year), (50, []))

    def test_landmarks_steer_the_image_by_interpolation(self):
        log = [dict(book='B1', image='10', date='1800', note='', seen=''),
               dict(book='B1', image='90', date='1900', note='', seen='')]
        rows, _ = Q.queue_rows(dict(people=[person('P1', 1850)]), books(('B1', '', 1800, 1900, 100)), log)
        self.assertEqual(rows[0]['image'], 50)
        self.assertIn('between 10', rows[0]['why'])

    def test_people_without_a_year_are_returned_apart(self):
        rows, no_year = Q.queue_rows(dict(people=[person('P1', None)]), books(('B1', '', 1800, 1900, 100)), [])
        self.assertEqual((rows, no_year), ([], ['P1']))

    def test_the_rows_start_with_the_unproven_links_then_by_generation(self):
        missing = dict(people=[person('P3', 1850, priority='other-act', generation=2),
                               person('P2', 1850, generation=6), person('P1', 1850, generation=3)])
        with tempfile.TemporaryDirectory() as d:
            m, b = Path(d) / 'm.json', Path(d) / 'b.tsv'
            m.write_text(json.dumps(missing))
            b.write_text(HEADER + 'B1\t\t1800\t1900\t100\n')
            out = StringIO()
            with redirect_stdout(out):
                code = Q.main(['--missing', str(m), '--books', str(b), '--log', str(Path(d) / 'none.tsv'), '--json'])
            self.assertEqual(code, 0)
            self.assertEqual([r['person'] for r in json.loads(out.getvalue())['rows']], ['P1', 'P2', 'P3'])

    def test_a_bad_year_in_the_books_sheet_names_its_line(self):
        with tempfile.TemporaryDirectory() as d:
            b = Path(d) / 'b.tsv'
            b.write_text(HEADER + 'B1\t\t1800\t1900\t100\nB2\t\tabc\t1900\t10\n')
            with self.assertRaises(SystemExit) as ctx:
                Q.read_books(str(b))
            self.assertIn('line 3', str(ctx.exception))

    def test_the_text_output_has_a_header_and_dashes_for_no_image(self):
        log = [dict(book='B1', image='1', date='1860', note='', seen='')]
        b = books(('B1', '', 1800, 1900, 1))
        rows, _ = Q.queue_rows(dict(people=[person('P1', 1850)]), b, log)
        self.assertIsNone(rows[0]['image'])


class IndexFirst(unittest.TestCase):
    @staticmethod
    def sheet(*lines):
        path = Path(tempfile.mkdtemp()) / 'books.tsv'
        path.write_text('book\tplace\tfirst_year\tlast_year\ttotal\tkind\n' + '\n'.join(lines) + '\n', encoding='utf-8')
        return str(path)

    def test_the_kind_column_is_read_and_defaults_to_image(self):
        rows = Q.read_books(self.sheet('A\t\t1800\t1900\t10\tindice', 'B\t\t1800\t1900\t10\t', 'C\t\t1800\t1900\t10\tTranscripción'))
        self.assertEqual([r['kind'] for r in rows], ['index', 'image', 'transcription'])

    def test_a_sixth_column_the_header_does_not_call_kind_is_ignored(self):
        path = Path(tempfile.mkdtemp()) / 'b.tsv'
        path.write_text('book\tplace\tfirst_year\tlast_year\ttotal\tnotas\n'
                        'A\t\t1800\t1900\t10\tlagunas 1810\n', encoding='utf-8')
        self.assertEqual(Q.read_books(str(path))[0]['kind'], 'image')

    def test_a_sheet_without_the_kind_column_still_reads(self):
        path = Path(tempfile.mkdtemp()) / 'b.tsv'
        path.write_text(HEADER + 'A\t\t1800\t1900\t10\n', encoding='utf-8')
        self.assertEqual(Q.read_books(str(path))[0]['kind'], 'image')

    def test_invalid_totals_do_not_produce_an_image(self):
        with self.assertRaisesRegex(SystemExit, 'negative'):
            Q.read_books(self.sheet('A\t\t1800\t1900\t-1\timagen'))
        with self.assertRaisesRegex(SystemExit, 'below image'):
            Q.next_image([dict(book='A', image='5', date='1850', note='')],
                         dict(book='A', total=4), 1850)

    def test_a_bad_kind_names_its_line(self):
        with self.assertRaises(SystemExit) as ctx:
            Q.read_books(self.sheet('A\t\t1800\t1900\t10\tvideo'))
        self.assertIn('line 2', str(ctx.exception))

    def test_an_index_has_no_image_and_comes_before_the_images_of_the_same_person(self):
        b = books(('IMG', '', 1800, 1900, 100), ('TRX', '', 1800, 1900, 0, 'transcription'), ('IDX', '', 1800, 1900, 0, 'index'))
        rows, _ = Q.queue_rows(dict(people=[person('P1', 1850)]), b, [])
        self.assertEqual([r['kind'] for r in rows], ['image', 'transcription', 'index'])  # sorted in run()
        self.assertIsNone(rows[2]['image'])
        self.assertEqual(rows[2]['why'], 'search the name here first')

    def test_run_prints_the_index_first_in_the_text_and_json(self):
        miss = Path(tempfile.mkdtemp()) / 'm.json'
        miss.write_text(json.dumps(dict(people=[person('P1', 1850)])), encoding='utf-8')
        sheet = self.sheet('IMG\t\t1800\t1900\t100\t', 'IDX\t\t1800\t1900\t0\tindex')
        log = Path(sheet).parent / 'l.tsv'
        log.write_text(LOG_HEADER, encoding='utf-8')
        out = StringIO()
        with redirect_stdout(out):
            Q.main(['--missing', str(miss), '--books', sheet, '--log', str(log)])
        lines = out.getvalue().splitlines()
        self.assertIn('\tkind\t', lines[0])
        self.assertTrue(lines[1].split('\t')[4:6] == ['IDX', 'index'])
        out = StringIO()
        with redirect_stdout(out):
            Q.main(['--missing', str(miss), '--books', sheet, '--log', str(log), '--json'])
        self.assertEqual([r['kind'] for r in json.loads(out.getvalue())['rows']], ['index', 'image'])


    def test_a_backwards_span_in_the_books_sheet_names_its_line(self):
        with tempfile.TemporaryDirectory() as d:
            b = Path(d) / 'b.tsv'
            b.write_text(HEADER + 'B1\t\t1900\t1800\t100\n')
            with self.assertRaises(SystemExit) as ctx:
                Q.read_books(str(b))
            self.assertIn('line 2', str(ctx.exception))
            self.assertIn('must not be after last_year', str(ctx.exception))


class NotQueued(unittest.TestCase):
    def test_a_death_act_is_never_queued_on_the_birth_estimate(self):
        b = books(('B1', '', 1790, 1810, 100), ('B2', '', 1860, 1880, 100))
        rows, no_year = Q.queue_rows(dict(people=[person('P1', 1800, missing=('death',)),
                                                  person('P2', 1800, missing=('birth', 'death'))]), b, [])
        self.assertEqual([(r['person'], r['book'], r['missing']) for r in rows], [('P2', 'B1', 'birth')])
        self.assertEqual(no_year, [])

    def test_deaths_and_marriages_not_queued_are_named(self):
        missing = dict(people=[person('P1', 1800, missing=('death',)), person('P2', 1800)],
                       couples=[dict(child_slot=1, couple=['I1', 'I2'], missing=['marriage'])])
        with tempfile.TemporaryDirectory() as d:
            m, b = Path(d) / 'm.json', Path(d) / 'b.tsv'
            m.write_text(json.dumps(missing))
            b.write_text(HEADER + 'B1\t\t1790\t1810\t100\n')
            argv = ['--missing', str(m), '--books', str(b), '--log', str(Path(d) / 'none.tsv')]
            out = StringIO()
            with redirect_stdout(out):
                Q.main(argv + ['--json'])
            got = json.loads(out.getvalue())
            self.assertEqual((got['deaths_not_queued'], got['marriages_not_queued']), (['P1'], ['I1+I2']))
            err = StringIO()
            with redirect_stdout(StringIO()), redirect_stderr(err):
                self.assertEqual(Q.main(argv), 0)
            self.assertIn('1 death acts not queued (no death year hint): P1', err.getvalue())
            self.assertIn('1 marriage acts not queued (no year hint): I1+I2', err.getvalue())


class ContradictedSpan(unittest.TestCase):
    def queue(self, years, sheet, marks, *flags, head=LOG_HEADER):
        """`years`: a year, or a (year, place) pair, for each person who misses a birth act."""
        people = [person(f'P{y}', y, place) for y, place in (y if isinstance(y, tuple) else (y, None) for y in years)]
        with tempfile.TemporaryDirectory() as d:
            m, b, log = (Path(d) / name for name in ('m.json', 'b.tsv', 'log.tsv'))
            m.write_text(json.dumps(dict(people=people)))
            b.write_text(HEADER + ''.join(f'{row}\n' for row in sheet))
            log.write_text(head + ''.join(f'{book}\t{image}\t{date}\t\t\n' for book, image, date in marks))
            out, err = StringIO(), StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                code = Q.main(['--missing', str(m), '--books', str(b), '--log', str(log), *flags])
        return code, out.getvalue(), err.getvalue()

    def test_a_book_covers_the_years_its_sheet_and_its_log_show(self):
        years = [1795, 1796, 1805, 1816, 1827, 1828]
        code, out, err = self.queue(years, ['B1\t\t1801\t1810\t300'], [('B1', 95, '1822')], '--json')
        got = json.loads(out)
        self.assertEqual((code, [r['year'] for r in got['rows']]), (0, [1796, 1805, 1816, 1827]))
        self.assertEqual(got['unreliable_coverage'], [dict(book='B1', sheet_years=[1801, 1810], log_years=[1822, 1822])])
        self.assertIn('# B1: unreliable coverage, the sheet says 1801-1810 and the log shows 1822.', err)

    def test_a_log_year_before_the_sheet_widens_the_start(self):
        _, out, err = self.queue([1783, 1782], ['B1\t\t1801\t1810\t300'], [('B1', 2, '1788'), ('B1', 60, '1805')])
        self.assertEqual([line.split('\t')[0] for line in out.splitlines()[1:]], ['P1783'])
        self.assertIn('the log shows 1788-1805', err)

    def test_a_log_inside_the_sheet_years_changes_nothing(self):
        marks = [('B1', 1, '1801'), ('B1', 95, '1810-12-31'), ('B2', 5, '1822')]
        _, out, err = self.queue([1822], ['B1\t\t1801\t1810\t300'], marks, '--json')
        got = json.loads(out)
        self.assertEqual((got['rows'], got['unreliable_coverage'], err), ([], [], ''))

    def test_a_book_split_over_two_sheet_rows_is_not_contradicted_by_the_years_of_the_other_row(self):
        sheet = ['B1\tVillazul\t1700\t1720\t300', 'B1\tVillarroja\t1721\t1740\t300']
        _, out, err = self.queue([1735], sheet, [('B1', 5, '1702'), ('B1', 95, '1739')])
        self.assertEqual((len(out.splitlines()), err), (2, ''))

    def test_a_logged_year_widens_only_the_row_of_a_split_book_that_it_is_next_to(self):
        sheet = ['B1\tVillazul\t1700\t1720\t300', 'B1\tVillarroja\t1721\t1740\t300']
        people = [(1735, 'Villazul'), (1720, 'Villazul'), (1750, 'Villarroja'), (1700, 'Villarroja')]
        _, out, err = self.queue(people, sheet, [('B1', 5, '1702'), ('B1', 95, '1750')], '--json')
        got = json.loads(out)
        self.assertEqual([r['person'] for r in got['rows']], ['P1720', 'P1750'])
        self.assertEqual(got['unreliable_coverage'], [dict(book='B1', sheet_years=[1721, 1740], log_years=[1750, 1750])])
        self.assertEqual(err.count('unreliable coverage'), 1)
        people = [(1690, 'Villazul'), (1690, 'Villarroja'), (1710, 'Villarroja'), (1740, 'Villarroja')]
        _, out, _ = self.queue(people, sheet, [('B1', 5, '1688'), ('B1', 95, '1739')], '--json')
        got = json.loads(out)
        self.assertEqual([(r['person'], r['year']) for r in got['rows']], [('P1690', 1690), ('P1740', 1740)])
        self.assertEqual(got['unreliable_coverage'], [dict(book='B1', sheet_years=[1700, 1720], log_years=[1688, 1688])])

    def test_the_order_of_the_sheet_rows_does_not_matter(self):
        sheet = ['B1\tVillarroja\t1721\t1740\t300', 'B1\tVillazul\t1700\t1720\t300']
        _, out, _ = self.queue([(1735, 'Villazul'), (1750, 'Villarroja')], sheet, [('B1', 5, '1702'), ('B1', 95, '1750')])
        self.assertEqual([line.split('\t')[0] for line in out.splitlines()[1:]], ['P1750'])

    def test_a_logged_year_between_two_rows_reaches_from_both_but_no_further(self):
        rows = books(('B1', 'Villazul', 1700, 1720, 9), ('B1', 'Villarroja', 1741, 1760, 9), ('B1', 'Villaverde', 1761, 1780, 9))
        log = [dict(book='B1', image='5', date='1730', note='')]
        got, contradicted = Q.widen(rows, log)
        self.assertEqual([(b['first_year'], b['last_year']) for b in got], [(1700, 1730), (1730, 1760), (1761, 1780)])
        self.assertEqual([c['sheet_years'] for c in contradicted], [[1700, 1720], [1741, 1760]])

    def test_two_places_with_the_same_years_are_both_next_to_a_later_year(self):
        rows = books(('B1', 'Villazul', 1700, 1720, 9), ('B1', 'Villarroja', 1700, 1720, 9))
        got, _ = Q.widen(rows, [dict(book='B1', image='5', date='1730', note='')])
        self.assertEqual([b['last_year'] for b in got], [1730, 1730])

    def test_a_file_that_is_not_a_log_is_refused(self):
        code, out, err = self.queue([1805], ['B1\t\t1801\t1810\t300'], [('B1', 5, '1805')], head='a\tb\tc\td\te\n')
        self.assertEqual((code, out), (2, ''))
        self.assertIn('gwt-book-queue: ', err)
        self.assertIn('is not a gwt-books log', err)


if __name__ == '__main__':
    unittest.main()
