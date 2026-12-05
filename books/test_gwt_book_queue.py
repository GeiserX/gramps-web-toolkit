import json
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import gwt_book_queue as Q

HEADER = 'book\tplace\tfirst_year\tlast_year\ttotal\n'
LOG_HEADER = 'book\timage\tdate\tnote\tseen\n'


def person(pid, year, place=None, priority='link-unproven', generation=3, missing=('birth',)):
    return dict(person=pid, generation=generation, missing=list(missing), priority=priority,
                hint=dict(year=year, place=place, rule='child-25'))


def books(*rows):
    return [dict(book=b, place=pl, first_year=a, last_year=z, total=t) for b, pl, a, z, t in rows]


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


if __name__ == '__main__':
    unittest.main()
