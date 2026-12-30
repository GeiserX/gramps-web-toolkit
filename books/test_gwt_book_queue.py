import json
import tempfile
import unittest

import pytest
from unittest import mock
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
import gwt_book_queue as Q

HEADER = 'book\tplace\tfirst_year\tlast_year\ttotal\n'
LOG_HEADER = 'book\timage\tdate\tnote\tseen\n'


def person(pid, year, place=None, priority='link-unproven', generation=3, missing=('birth',), rule='child-25'):
    return dict(person=pid, generation=generation, missing=list(missing), priority=priority,
                hint=dict(year=year, place=place, rule=rule))


def books(*rows):
    return [dict(book=r[0], place=r[1], first_year=r[2], last_year=r[3], total=r[4], kind=r[5] if len(r) > 5 else 'image')
            for r in rows]


class RelayGate(unittest.TestCase):
    def row(self, book='B1', vista=7):
        return dict(libro=book, vista=vista)

    def test_a_route_with_no_views_read_is_fresh_and_keeps_going(self):
        siguen, sin = Q.relay_gate([self.row()], {}, {})
        self.assertEqual(len(siguen), 1)
        self.assertEqual(sin, [])

    def test_a_route_with_a_view_read_and_a_note_keeps_going(self):
        siguen, sin = Q.relay_gate([self.row()], {'B1': 6}, {'B1': 'seguir por la vista 7'})
        self.assertEqual(len(siguen), 1)
        self.assertEqual(sin, [])

    def test_a_route_with_a_view_read_and_no_note_is_held_with_its_reason(self):
        siguen, sin = Q.relay_gate([self.row()], {'B1': 6}, {})
        self.assertEqual(siguen, [])
        self.assertEqual([(r['libro'], r['motivo']) for r in sin], [('B1', Q.NO_RELAY)])

    def test_a_dash_note_is_no_relay(self):
        siguen, sin = Q.relay_gate([self.row()], {'B1': 6}, {'B1': '-'})
        self.assertEqual(len(sin), 1)

    def test_another_book_is_not_affected_by_a_held_route(self):
        siguen, sin = Q.relay_gate([self.row('B1'), self.row('B2')], {'B1': 6}, {})
        self.assertEqual([r['libro'] for r in siguen], ['B2'])
        self.assertEqual([r['libro'] for r in sin], ['B1'])
class ReadMarks(unittest.TestCase):
    def reviewed(self, status, unit='B1', view='7'):
        return {'readings': [{'key': 'r1', 'manifestation': {'unit': unit, 'view': view}}],
                'reviews': [{'reading': 'r1', 'status': status}]}

    def test_an_admitted_leaf_is_marked_read(self):
        self.assertEqual(Q.read_marks(self.reviewed('same-leaf-reviewed')), {('B1', '7'): 'leida'})

    def test_another_exemplar_of_the_same_act_is_read_too(self):
        self.assertEqual(Q.read_marks(self.reviewed('other-exemplar-reviewed')), {('B1', '7'): 'leida'})

    def test_a_possible_duplicate_is_marked_as_such(self):
        self.assertEqual(Q.read_marks(self.reviewed('possible-duplicate')), {('B1', '7'): 'posible-duplicado'})

    def test_a_distinct_review_marks_nothing(self):
        self.assertEqual(Q.read_marks(self.reviewed('distinct-reviewed')), {})

    def test_an_admitted_leaf_wins_over_a_later_doubt(self):
        round_ = self.reviewed('possible-duplicate')
        round_['reviews'].append({'reading': 'r1', 'status': 'same-leaf-reviewed'})
        self.assertEqual(Q.read_marks(round_), {('B1', '7'): 'leida'})

    def test_a_reading_without_physical_coordinates_marks_nothing(self):
        round_ = self.reviewed('same-leaf-reviewed', unit=None)
        self.assertEqual(Q.read_marks(round_), {})

    def test_apply_marks_splits_kept_read_and_doubtful(self):
        ready = [dict(libro='B1', vista=7), dict(libro='B1', vista=8), dict(libro='B1', vista=9)]
        marks = {('B1', '7'): 'leida', ('B1', '8'): 'posible-duplicado'}
        siguen, leidas, dudosas = Q.apply_marks(ready, marks)
        self.assertEqual([r['vista'] for r in siguen], [9])
        self.assertEqual([r['vista'] for r in leidas], [7])
        self.assertEqual([(r['vista'], r['revisado']) for r in dudosas], [(8, 'posible-duplicado')])
class PlaceGuard(unittest.TestCase):
    def test_a_book_of_the_persons_own_parish_is_accepted(self):
        self.assertEqual(Q.place_verdict('Villa Inventada A', 'villa inventada a'), ('accept', 'ok'))

    def test_a_book_that_names_no_place_is_quarantined_not_dropped(self):
        self.assertEqual(Q.place_verdict('', 'Villa Inventada A'), ('quarantine', 'book-place-unresolved'))

    def test_a_book_of_another_commune_is_rejected(self):
        self.assertEqual(Q.place_verdict('Villa Inventada B', 'Villa Inventada A'), ('reject', 'place-mismatch'))

    def test_a_book_of_another_country_is_rejected_when_both_sides_name_one(self):
        self.assertEqual(Q.place_verdict('Villa Inventada A', 'Villa Inventada A', 'FR', 'ES'),
                         ('reject', 'country-mismatch'))

    def test_with_no_parish_on_the_person_side_there_is_nothing_to_compare(self):
        self.assertEqual(Q.place_verdict('Villa Inventada A', ''), ('accept', 'parish-unknown'))

    def test_guarded_candidates_leave_out_the_book_with_no_place(self):
        b = books(('B1', '', 1850, 1900, 100), ('B2', 'Villa Inventada A', 1850, 1900, 100))
        got = Q.guarded_candidates(b, person('P1', 1860, place='Villa Inventada A'))
        self.assertEqual([x['book'] for x in got], ['B2'])

    def test_guarded_candidates_keep_the_unknown_book_when_the_person_brings_no_parish(self):
        b = books(('B1', '', 1850, 1900, 100))
        got = Q.guarded_candidates(b, person('P1', 1860))
        self.assertEqual([x['book'] for x in got], ['B1'])


class ReadMarksWiring(unittest.TestCase):
    def test_the_doubtful_folio_is_kept_and_flagged_not_dropped(self):
        siguen, leidas, dudosas = Q.apply_marks(
            [dict(libro='B1', vista=7), dict(libro='B1', vista=8)],
            {('B1', '7'): 'leida', ('B1', '8'): 'posible-duplicado'})
        self.assertEqual([r['vista'] for r in siguen], [])
        self.assertEqual([r['vista'] for r in leidas], [7])
        self.assertEqual([(r['vista'], r['revisado']) for r in dudosas], [(8, 'posible-duplicado')])


class ReadMarksThroughRun(unittest.TestCase):
    """The doubtful folio has to reach the reader flagged, coming out of run() and not only out of apply_marks: a
    ready list built without it leaves the reader without the folio the review left open."""

    def test_the_doubtful_folio_comes_out_of_the_ready_list_flagged(self):
        tmp = Path(tempfile.mkdtemp())
        miss = tmp / 'm.json'
        miss.write_text(json.dumps(dict(people=[person('P1', 1770)])), encoding='utf-8')
        sheet = tmp / 'books.tsv'
        sheet.write_text(HEADER.rstrip('\n') + '\tkind\nDEMO-1\tZorvalo\t1700\t1800\t640\t\n', encoding='utf-8')
        log = tmp / 'l.tsv'
        log.write_text(LOG_HEADER + 'DEMO-1\t100\t1750\t-\t\n', encoding='utf-8')
        reviewed = tmp / 'reviewed.json'
        reviewed.write_text(json.dumps(dict(
            readings=[dict(key='r1', manifestation=dict(unit='DEMO-1', view='370'))],
            reviews=[dict(reading='r1', status='possible-duplicate')])), encoding='utf-8')
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = Q.main(['--missing', str(miss), '--books', str(sheet), '--log', str(log),
                           '--ready', '--revisado', str(reviewed)])
        self.assertEqual(code, 0)
        lines = out.getvalue().splitlines()
        self.assertEqual(lines[0].split('\t')[-1], 'revisado', 'the ready view gains the column of the mark')
        rows = [dict(zip(lines[0].split('\t'), line.split('\t'))) for line in lines[1:]]
        self.assertEqual([(r['persona'], r['vista'], r['revisado']) for r in rows],
                         [('P1', '370', 'posible-duplicado')],
                         'the folio the review left open is handed out, marked, not dropped')
        self.assertIn('1 folio(s) go out flagged as a possible duplicate', err.getvalue())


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


class Folios(unittest.TestCase):
    """The queue seen as folios: one line per book and image, so an image three people need is opened once."""

    def files(self, people, sheet_lines, log_lines=()):
        miss = Path(tempfile.mkdtemp()) / 'm.json'
        miss.write_text(json.dumps(dict(people=people)), encoding='utf-8')
        sheet = Path(tempfile.mkdtemp()) / 'books.tsv'
        sheet.write_text(HEADER.rstrip('\n') + '\tkind\n' + '\n'.join(sheet_lines) + '\n', encoding='utf-8')
        log = Path(tempfile.mkdtemp()) / 'l.tsv'
        log.write_text(LOG_HEADER + ''.join(log_lines), encoding='utf-8')
        return str(miss), str(sheet), str(log)

    def run_folios(self, *argv):
        out = StringIO()
        with redirect_stdout(out):
            Q.main(list(argv))
        return out.getvalue()

    def portadas(self, books):
        """A gwt-sweep state with one title page per (book, place, from, to)."""
        path = Path(tempfile.mkdtemp()) / 'barrido.json'
        path.write_text(json.dumps(dict(books={b[0]: dict(first=1, total=600, done=[], portada=dict(
            place=b[1], **{'from': b[2]}, to=b[3], read_by='lane-a', at='2026-12-29')) for b in books})),
            encoding='utf-8')
        return str(path)

    def run_err(self, *argv):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = Q.main(list(argv))
        return code, out.getvalue(), err.getvalue()

    def test_the_title_page_years_win_over_the_sheet(self):
        miss, sheet, log = self.files([person('P1', 1770)], ['B1\tVillazul\t1700\t1800\t640\t'])
        page = self.portadas([('B1', 'Villazul', 1750, 1760)])
        sin = self.run_folios('--missing', miss, '--books', sheet, '--log', log, '--folios').splitlines()
        self.assertEqual(len(sin), 2, 'the sheet alone serves the folio')
        con = self.run_folios('--missing', miss, '--books', sheet, '--log', log, '--folios',
                              '--portadas', page).splitlines()
        self.assertEqual(len(con), 1, 'the title page says 1750-1760: 1770 is not in this book')

    def test_a_book_with_no_title_page_is_left_out_with_the_command_that_records_it(self):
        miss, sheet, log = self.files([person('P1', 1770)], ['B1\tVillazul\t1700\t1800\t640\t'])
        page = self.portadas([('OTRO', 'Villazul', 1700, 1800)])
        code, out, err = self.run_err('--missing', miss, '--books', sheet, '--log', log, '--folios',
                                      '--portadas', page, '--exigir-portada')
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines()[1:], [], 'no folio from a book with no title page')
        self.assertIn('gwt-sweep portada --book BOOK', err)

    def test_a_contradiction_between_the_sheet_and_the_page_is_reported(self):
        miss, sheet, log = self.files([person('P1', 1755)], ['B1\tVillazul\t1700\t1800\t640\t'])
        page = self.portadas([('B1', 'Villazul', 1750, 1760)])
        code, _out, err = self.run_err('--missing', miss, '--books', sheet, '--log', log, '--folios',
                                       '--portadas', page)
        self.assertEqual(code, 0)
        self.assertIn('the page wins', err)
        self.assertIn('1700-1800', err)
        self.assertIn('1750-1760', err)

    def test_the_title_page_parish_fills_a_sheet_with_no_place(self):
        miss, sheet, log = self.files([person('P1', 1755, place='Villazul')],
                                      ['B1\t\t1700\t1800\t640\t'])
        page = self.portadas([('B1', 'Villazul', 1700, 1800)])
        code, out, err = self.run_err('--missing', miss, '--books', sheet, '--log', log, '--folios',
                                      '--portadas', page, '--exigir-parroquia')
        self.assertEqual(code, 0)
        self.assertEqual(len(out.splitlines()), 2, 'the parish comes from the page now')
        self.assertNotIn('no parish', err)

    def test_exigir_portada_without_portadas_is_a_usage_error(self):
        miss, sheet, log = self.files([person('P1', 1770)], ['B1\tVillazul\t1700\t1800\t640\t'])
        code, _out, err = self.run_err('--missing', miss, '--books', sheet, '--log', log, '--ready',
                                       '--exigir-portada')
        self.assertEqual(code, 2)
        self.assertIn('--portadas STATE', err)

    def test_a_portadas_file_that_does_not_exist_is_a_clean_exit_2(self):
        miss, sheet, log = self.files([person('P1', 1770)], ['B1\tVillazul\t1700\t1800\t640\t'])
        code, _out, err = self.run_err('--missing', miss, '--books', sheet, '--log', log, '--folios',
                                       '--portadas', str(Path(self.files([person('P1', 1770)],
                                                                        ['B1\tV\t1700\t1800\t1\t'])[1]
                                                            ).parent / 'no-existe.json'))
        self.assertEqual(code, 2)
        self.assertIn('no-existe.json', err)
        self.assertNotIn('Traceback', err)

    def test_a_broken_state_json_is_a_clean_exit_2_naming_the_file(self):
        miss, sheet, log = self.files([person('P1', 1770)], ['B1\tVillazul\t1700\t1800\t640\t'])
        broken = Path(tempfile.mkdtemp()) / 'roto.json'
        broken.write_text('{no es json', encoding='utf-8')
        code, _out, err = self.run_err('--missing', miss, '--books', sheet, '--log', log, '--folios',
                                       '--portadas', str(broken))
        self.assertEqual(code, 2)
        self.assertIn('roto.json', err)
        self.assertNotIn('Traceback', err)

    def test_a_title_page_recorded_but_incomplete_is_not_a_book_without_one(self):
        miss, sheet, log = self.files([person('P1', 1755)], ['B1\tVillazul\t1700\t1800\t640\t'])
        half = Path(tempfile.mkdtemp()) / 'barrido.json'
        half.write_text(json.dumps(dict(books={'B1': dict(portada=dict(place='Villazul'))})), encoding='utf-8')
        code, _out, err = self.run_err('--missing', miss, '--books', sheet, '--log', log, '--folios',
                                       '--portadas', str(half))
        self.assertEqual(code, 0)
        self.assertIn('recorded but incomplete', err)
        self.assertIn('no from/to', err)
        self.assertNotIn('with no title page recorded', err)

    def test_three_people_of_one_year_open_one_image(self):
        miss, sheet, log = self.files([person('P1', 1770), person('P2', 1770), person('P3', 1770)],
                                      ['B1\t\t1700\t1800\t640\t'])
        lines = self.run_folios('--missing', miss, '--books', sheet, '--log', log, '--folios').splitlines()
        self.assertEqual(lines[0], 'book\timage\tkind\tpeople\tmissing\tyears\twhy')
        self.assertEqual(len(lines), 2, 'the three people share one folio')
        cells = lines[1].split('\t')
        self.assertEqual((cells[0], cells[2], cells[3], cells[4], cells[5]),
                         ('B1', 'image', 'P1,P2,P3', 'birth', '1770'))

    def test_people_whose_year_lands_on_another_image_keep_their_own_folio(self):
        miss, sheet, log = self.files([person('P1', 1770), person('P2', 1772)], ['B1\t\t1700\t1800\t640\t'],
                                      ['B1\t100\t1750\t-\t\n', 'B1\t500\t1775\t-\t\n'])
        lines = self.run_folios('--missing', miss, '--books', sheet, '--log', log, '--folios').splitlines()
        self.assertEqual(len(lines), 3, 'two years, two images, two folios')
        self.assertNotEqual(lines[1].split('\t')[1], lines[2].split('\t')[1])

    def test_an_index_folds_into_one_row_per_book_without_an_image(self):
        miss, sheet, log = self.files([person('P1', 1770), person('P2', 1780)],
                                      ['IDX\t\t1700\t1800\t0\tindex'])
        lines = self.run_folios('--missing', miss, '--books', sheet, '--log', log, '--folios').splitlines()
        self.assertEqual(len(lines), 2, 'one name index to search, whatever the number of people')
        cells = lines[1].split('\t')
        self.assertEqual((cells[0], cells[1], cells[2], cells[3], cells[5]), ('IDX', '-', 'index', 'P1,P2', '1770,1780'))

    def test_ready_gives_a_reader_the_six_things_with_the_next_view_first(self):
        miss = Path(tempfile.mkdtemp()) / 'm.json'
        miss.write_text(json.dumps(dict(people=[person('P1', 1770), person('P2', 1772)])), encoding='utf-8')
        sheet = Path(tempfile.mkdtemp()) / 'books.tsv'
        sheet.write_text('book\tplace\tfirst_year\tlast_year\ttotal\tkind\turl\n'
                         'DEMO-1\tZorvalo\t1700\t1800\t640\t\thttps://example.invalid/ficha/1\n',
                         encoding='utf-8')
        log = Path(tempfile.mkdtemp()) / 'l.tsv'
        log.write_text(LOG_HEADER + 'DEMO-1\t100\t1750\t-\t\n', encoding='utf-8')
        out = self.run_folios('--missing', str(miss), '--books', str(sheet), '--log', str(log), '--ready')
        lines = out.splitlines()
        self.assertEqual(lines[0], 'persona\tacta\tparroquia\taños\tfecha\tporque\tcoleccion\tvista\tvisor\tultima_vista\tfiable\tgeneracion\tretomar')
        cells = [line.split('\t') for line in lines[1:]]
        self.assertTrue(cells, 'the ready view lists the folios to open')
        self.assertEqual(cells[0][2], 'Zorvalo')                                   # the parish, from the sheet
        self.assertEqual(cells[0][6], 'DEMO-1 (https://example.invalid/ficha/1)')   # the collection and its ficha
        self.assertEqual(cells[0][0], 'P1,P2')                                      # one view serves both people
        self.assertEqual(cells[0][8], '-')                                          # sin columna ark no hay direccion
        self.assertEqual([int(c[7]) for c in cells], sorted(int(c[7]) for c in cells),
                         'the next view to open comes first')

    def test_ready_says_the_generation_of_each_person_the_folio_serves(self):
        # quien abre el folio ve de qué generación es cada persona a la que sirve, en el mismo orden que la lista
        miss, sheet, log = self.files([person('P1', 1770, generation=4), person('P2', 1770, generation=9)],
                                      ['B1\t\t1700\t1800\t640\t'], [])
        lines = self.run_folios('--missing', miss, '--books', sheet, '--log', log, '--ready').splitlines()
        cells = dict(zip(lines[0].split('\t'), lines[1].split('\t')))
        self.assertEqual((cells['persona'], cells['generacion']), ('P1,P2', '4,9'))

    def test_ready_says_a_dash_when_a_person_comes_without_a_generation(self):
        miss, sheet, log = self.files([person('P1', 1770, generation=None)], ['B1\t\t1700\t1800\t640\t'], [])
        lines = self.run_folios('--missing', miss, '--books', sheet, '--log', log, '--ready').splitlines()
        cells = dict(zip(lines[0].split('\t'), lines[1].split('\t')))
        self.assertEqual(cells['generacion'], '-')

    def test_ready_carries_the_last_view_read_in_each_book(self):
        # the handoff: whoever opens the folio sees where the reader before stopped in that same book
        miss, sheet, log = self.files([person('P1', 1770), person('P2', 1790)],
                                      ['B1\t\t1700\t1800\t640\t', 'B2\t\t1700\t1800\t640\t'],
                                      ['B1\t100\t1750\t-\t\n', 'B1\t420\t1765\t-\t\n'])
        lines = self.run_folios('--missing', miss, '--books', sheet, '--log', log, '--ready').splitlines()
        rows = [dict(zip(lines[0].split('\t'), line.split('\t'))) for line in lines[1:]]
        self.assertTrue(rows)
        for row in rows:
            if row['coleccion'] == 'B1':
                self.assertEqual(row['ultima_vista'], '420', 'the last image read in B1')
            else:
                self.assertEqual(row['ultima_vista'], '-', 'a book with no readings has no handoff')

    def test_last_views_takes_the_highest_image_of_each_book(self):
        got = Q.last_views([dict(book='B1', image='10'), dict(book='B1', image='7'), dict(book='B2', image='3')])
        self.assertEqual(got, {'B1': 10, 'B2': 3})

    def test_ready_leaves_out_the_folios_the_log_says_are_already_read(self):
        # la lista es lo que queda por abrir: lo que ya abrió el lector anterior no vuelve a la cola
        miss, sheet, log = self.files([person('P1', 1705), person('P2', 1795)],
                                      ['B1\t\t1700\t1800\t640\t'],
                                      ['B1\t50\t1750\t-\t\n', 'B1\t420\t1765\t-\t\n'])
        err = StringIO()
        out = StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            Q.main(['--missing', miss, '--books', sheet, '--log', log, '--ready'])
        vistas = [int(line.split('\t')[7]) for line in out.getvalue().splitlines()[1:] if line.split('\t')[7] != '-']
        self.assertTrue(all(v > 420 for v in vistas), 'ningún folio que no pase de la última vista leída')
        self.assertIn('1 folio(s) already read stay out of the list', err.getvalue())
        otra = StringIO()
        with redirect_stdout(otra), redirect_stderr(err):
            Q.main(['--missing', miss, '--books', sheet, '--log', log, '--ready', '--desde-ultima'])
        todas = [int(line.split('\t')[7]) for line in otra.getvalue().splitlines()[1:] if line.split('\t')[7] != '-']
        self.assertTrue(any(v <= 420 for v in todas), '--desde-ultima las enseña todas')

    def test_ready_can_be_limited_to_the_next_folios(self):
        # tres libros sin lecturas previas: cada uno da su folio, porque sin puntos de referencia la vista es la misma
        miss, sheet, log = self.files([person('P1', 1770)],
                                      ['B1\t\t1700\t1800\t640\t', 'B2\t\t1700\t1800\t300\t', 'B3\t\t1700\t1800\t120\t'])
        lines = self.run_folios('--missing', miss, '--books', sheet, '--log', log, '--ready', '--limite', '1').splitlines()
        self.assertEqual(len(lines), 2, 'la cabecera y un folio')
        todas = self.run_folios('--missing', miss, '--books', sheet, '--log', log, '--ready').splitlines()
        self.assertEqual(len(todas), 4, 'sin tope, los tres libros')
        err = StringIO()
        with redirect_stdout(StringIO()), redirect_stderr(err):
            self.assertEqual(Q.main(['--missing', miss, '--books', sheet, '--log', log, '--ready', '--limite', '0']), 2)
        self.assertIn('--limite', err.getvalue())

    def test_pending_folios_counts_what_it_leaves_out(self):
        views = [dict(book='B1', image=10), dict(book='B1', image=50), dict(book='B1', image=90),
                 dict(book='B2', image=5), dict(book='B3', image=None)]
        kept, skipped = Q.pending_folios(views, {'B1': 50, 'B2': 0})
        self.assertEqual([(f['book'], f['image']) for f in kept], [('B1', 90), ('B2', 5), ('B3', None)])
        self.assertEqual(skipped, 2)

    def test_ready_orders_books_by_the_queue_and_views_inside_a_book(self):
        rows = [dict(book='B1', image=300, kind='image', person='P2', missing='birth', year=1790, why='w'),
                dict(book='B2', image=10, kind='image', person='P1', missing='death', year=1760, why='w'),
                dict(book='B1', image=100, kind='image', person='P3', missing='birth', year=1770, why='w')]
        books = [dict(book='B1', place='Zorvalo', url=''), dict(book='B2', place='', url='https://example.invalid/2')]
        got = [(r['coleccion'], r['vista']) for r in Q.ready_rows(rows, books)]
        self.assertEqual(got, [('B1', 100), ('B1', 300), ('B2 (https://example.invalid/2)', 10)])

    def test_ready_says_dash_when_the_sheet_has_no_parish_and_no_ficha(self):
        miss, sheet, log = self.files([person('P1', 1770)], ['B1\t\t1700\t1800\t640\t'])
        cells = self.run_folios('--missing', miss, '--books', sheet, '--log', log, '--ready').splitlines()[1].split('\t')
        self.assertEqual((cells[2], cells[6]), ('-', 'B1'))

    def test_a_year_from_the_person_own_act_is_a_date(self):
        miss, sheet, log = self.files([person('P1', 1770, rule='baptism')], ['B1\tZorvalo\t1700\t1800\t640\t'])
        cells = self.run_folios('--missing', miss, '--books', sheet, '--log', log, '--ready').splitlines()[1].split('\t')
        self.assertEqual(cells[4], 'acta')

    def test_a_year_derived_from_a_relative_is_marked_as_a_guess(self):
        miss, sheet, log = self.files([person('P1', 1770, rule='child-25')], ['B1\tZorvalo\t1700\t1800\t640\t'])
        cells = self.run_folios('--missing', miss, '--books', sheet, '--log', log, '--ready').splitlines()[1].split('\t')
        self.assertEqual(cells[4], 'estimada', 'the window of an estimated year is a conjecture')

    def test_a_row_without_a_rule_says_dash(self):
        miss, sheet, log = self.files([person('P1', 1770, rule=None)], ['B1\tZorvalo\t1700\t1800\t640\t'])
        cells = self.run_folios('--missing', miss, '--books', sheet, '--log', log, '--ready').splitlines()[1].split('\t')
        self.assertEqual(cells[4], '-')

    def test_the_row_says_which_act_would_fix_an_estimated_year(self):
        miss, sheet, log = self.files([person('P1', 1770, rule='child-25')], ['B1\tZorvalo\t1700\t1800\t640\t'])
        cells = self.run_folios('--missing', miss, '--books', sheet, '--log', log, '--ready').splitlines()[1].split('\t')
        self.assertEqual(cells[5], 'earliest child baptism')

    def test_a_person_without_a_parish_can_be_left_out_on_purpose(self):
        miss, sheet, log = self.files([person('P1', 1770), person('P2', 1770, place='Zorvalo')],
                                      ['B1\tZorvalo\t1700\t1800\t640\t'])
        err = StringIO()
        with redirect_stdout(StringIO()), redirect_stderr(err):
            Q.main(['--missing', miss, '--books', sheet, '--log', log, '--ready', '--exigir-parroquia'])
        self.assertIn('1 person(s) without a parish left out of the queue', err.getvalue())
        cells = self.run_folios('--missing', miss, '--books', sheet, '--log', log, '--ready',
                                '--exigir-parroquia').splitlines()[1].split('\t')
        self.assertEqual(cells[0], 'P2', 'the person with no parish is not in the queue')

    def test_the_json_keeps_the_rows_and_adds_the_folios(self):
        miss, sheet, log = self.files([person('P1', 1770), person('P2', 1770), person('P3', 1770)],
                                      ['B1\t\t1700\t1800\t640\t'])
        got = json.loads(self.run_folios('--missing', miss, '--books', sheet, '--log', log, '--json'))
        self.assertEqual(sorted(got), ['folios', 'people_without_year', 'rows', 'unreliable_coverage'])
        self.assertEqual(got['unreliable_coverage'], [], 'nothing contradicts this sheet')
        self.assertEqual(len(got['rows']), 3, 'the per-person rows are untouched')
        self.assertEqual(len(got['folios']), 1)
        self.assertEqual(got['folios'][0]['people'], 'P1,P2,P3')

    def test_a_reading_outside_the_declared_span_marks_the_book_and_stops_using_that_span(self):
        # 004444232 item 11 says 1743-1746 and image 290 shows 12/1750: the sheet years are not a limit
        miss, sheet, log = self.files([person('P1', 1750)], ['B1\t\t1743\t1746\t294\t'])
        with open(log, 'a', encoding='utf-8') as fh:
            fh.write('B1\t290\t1750-12-01\tzorvalo\t2026-12-20\n')
        said = StringIO()
        with redirect_stderr(said):
            lines = self.run_folios('--missing', miss, '--books', sheet, '--log', log).splitlines()
        self.assertEqual(len(lines), 2, 'the year its own image shows is not left out')
        self.assertIn('B1', said.getvalue())
        self.assertIn('not a limit', said.getvalue())
        got = json.loads(self.run_folios('--missing', miss, '--books', sheet, '--log', log, '--json'))
        self.assertEqual(got['unreliable_coverage'], [dict(book='B1', log_years=[1750, 1750], sheet_years=[1743, 1746])])

    def test_a_year_the_sheet_span_and_its_margin_would_leave_out_is_still_listed(self):
        # the span is 1743-1746, so its margin reaches 1751; the log shows 1770, so 1770 is listed
        miss, sheet, log = self.files([person('P1', 1770)], ['B1\t\t1743\t1746\t294\t'])
        with open(log, 'a', encoding='utf-8') as fh:
            fh.write('B1\t290\t1770-12-01\tzorvalo\t2026-12-20\n')
        with redirect_stderr(StringIO()):
            lines = self.run_folios('--missing', miss, '--books', sheet, '--log', log).splitlines()
        self.assertEqual(len(lines), 2, 'the years its own image shows are not cut by the sheet span')

    def test_a_contradicted_span_keeps_the_years_it_declares_and_adds_the_ones_it_shows(self):
        # 1743-1746 with a reading of 12/1750: the hints of 1743 and 1744 keep their rows, and 1755 still comes in
        miss, sheet, log = self.files([person('P1', 1743), person('P2', 1744), person('P3', 1755)],
                                      ['B1\t\t1743\t1746\t294\t'])
        with open(log, 'a', encoding='utf-8') as fh:
            fh.write('B1\t290\t1750-12-01\tzorvalo\t2026-12-20\n')
        with redirect_stderr(StringIO()):
            lines = self.run_folios('--missing', miss, '--books', sheet, '--log', log).splitlines()
        self.assertEqual(sorted(line.split('\t')[0] for line in lines[1:]), ['P1', 'P2', 'P3'])

    def test_a_reading_inside_the_declared_span_leaves_the_sheet_years_in_charge(self):
        miss, sheet, log = self.files([person('P1', 1760)], ['B1\t\t1743\t1746\t294\t'])
        with open(log, 'a', encoding='utf-8') as fh:
            fh.write('B1\t290\t1744-12-01\tzorvalo\t2026-12-20\n')
        lines = self.run_folios('--missing', miss, '--books', sheet, '--log', log).splitlines()
        self.assertEqual(len(lines), 1, 'the sheet still decides, and 1760 is outside its span and margin')

    def test_a_contradicted_book_leaves_the_catalogue_notice_without_any_name(self):
        import os
        state = tempfile.mkdtemp(prefix='gwt-state-')
        miss, sheet, log = self.files([person('P1', 1750)], ['B1\t\t1743\t1746\t294\t'])
        with open(log, 'a', encoding='utf-8') as fh:
            fh.write('B1\t290\t1750-12-01\tzorvalo\t2026-12-20\n')
        said = StringIO()
        with mock.patch.dict(os.environ, {'GWT_STATE_DIR': state}), redirect_stderr(said):
            self.run_folios('--missing', miss, '--books', sheet, '--log', log)
        rows = open(os.path.join(state, 'catalogue.tsv'), encoding='utf-8').read().splitlines()
        self.assertEqual(len(rows), 1)
        cells = rows[0].split('\t')
        self.assertEqual(cells[1:6], ['span', 'B1', '1743-1746', '1750-1750', '290'])
        self.assertNotIn('P1', rows[0], 'the notice carries no family data')

    def test_the_default_table_is_still_one_row_per_person(self):
        miss, sheet, log = self.files([person('P1', 1770), person('P2', 1770)], ['B1\t\t1700\t1800\t640\t'])
        lines = self.run_folios('--missing', miss, '--books', sheet, '--log', log).splitlines()
        self.assertEqual(lines[0], 'person\tgeneration\tmissing\tyear\tbook\tkind\timage\twhy')
        self.assertEqual(len(lines), 3, 'without --folios nothing changes')


class StaleCopyWarning(unittest.TestCase):
    """A copy nobody pulled says so before it hands out a queue."""

    def run_queue(self, line):
        missing = Path(tempfile.mkdtemp()) / 'missing.json'
        missing.write_text('{"people": []}', encoding='utf-8')
        books = Path(tempfile.mkdtemp()) / 'books.tsv'
        books.write_text('book\tplace\tfirst_year\tlast_year\ttotal\n', encoding='utf-8')
        args = mock.Mock(missing=str(missing), books=str(books), log=str(Path(tempfile.mkdtemp()) / 'log.tsv'),
                         json=False, ready=True, folios=False, usage=None)
        err = StringIO()
        with mock.patch.object(Q, '_stale_line', return_value=line), \
                redirect_stdout(StringIO()), redirect_stderr(err):
            Q.run(args)
        return err.getvalue()

    def test_a_stale_copy_warns_on_stderr(self):
        err = self.run_queue('gwt: this copy is 2 commit(s) behind origin/main')
        self.assertIn('2 commit(s) behind origin/main', err)

    def test_a_current_copy_says_nothing(self):
        self.assertEqual(self.run_queue('').strip(), '')


class RegisterType(unittest.TestCase):
    def rows(self, tmp, lines, missing):
        sheet = Path(tmp) / 'books.tsv'
        sheet.write_text('book\tplace\tfirst_year\tlast_year\ttotal\tkind\ttipo\n'
                         + '\n'.join(lines) + '\n', encoding='utf-8')
        return Q.queue_rows(dict(people=[person('I-Demo1', 1850, 'Villazul', missing=missing)]),
                            Q.read_books(str(sheet)), [])[0]

    def test_only_known_compatible_kinds_narrow_the_candidates(self):
        rows = ['B1\tVillazul\t1800\t1900\t100\tindice\tEntierros',
                'B2\tVillazul\t1800\t1900\t100\timagen\tBautísmos',
                'B3\tVillazul\t1800\t1900\t100\timagen\t',
                'B4\tVillazul\t1800\t1900\t100\ttranscripcion\tColección mixta']
        with tempfile.TemporaryDirectory() as tmp:
            found = self.rows(tmp, rows, ('birth',))
        self.assertEqual([r['book'] for r in found], ['B2', 'B3', 'B4'])
        self.assertEqual([r['kind'] for r in found], ['image', 'image', 'transcription'])
        self.assertIsNone(found[-1]['image'])

    def test_a_typed_book_lists_only_its_matching_missing_act(self):
        rows = ['B1\tVillazul\t1800\t1900\t100\tindice\tburials',
                'B2\tVillazul\t1800\t1900\t100\timagen\tnacimientos',
                'B3\tVillazul\t1800\t1900\t100\timagen\t',
                'B4\tVillazul\t1800\t1900\t100\timagen\tmarriages']
        with tempfile.TemporaryDirectory() as tmp:
            found = self.rows(tmp, rows, ('birth', 'death'))
        self.assertEqual([(r['book'], r['missing'], r['image']) for r in found],
                         [('B1', 'death', None), ('B2', 'birth', 50), ('B3', 'birth+death', 50)])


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


if __name__ == '__main__':
    unittest.main()


def test_book_queue_keeps_candidate_without_image_when_dates_decrease():
    rows, _ = Q.queue_rows(dict(people=[person('I-Demo1', 1850)]), books(('B1', '', 1800, 1900, 100)),
                           [dict(book='B1', image='10', date='1860', note='', seen=''),
                            dict(book='B1', image='90', date='1840', note='', seen='')])
    row, = rows
    assert row['book'] == 'B1' and row['image'] is None
    assert 'dates go backwards from image 10 (1860-01-01) to image 90 (1840-01-01)' in row['why']


class ReadyTrust(unittest.TestCase):
    """A book whose own readings contradict its declared span is marked in the row, not only on stderr."""

    def files(self, sheet_lines, log_lines=()):
        miss = Path(tempfile.mkdtemp()) / 'm.json'
        miss.write_text(json.dumps(dict(people=[person('P1', 1770)])), encoding='utf-8')
        sheet = Path(tempfile.mkdtemp()) / 'books.tsv'
        sheet.write_text(HEADER.rstrip('\n') + '\tkind\n' + '\n'.join(sheet_lines) + '\n', encoding='utf-8')
        log = Path(tempfile.mkdtemp()) / 'l.tsv'
        log.write_text(LOG_HEADER + ''.join(log_lines), encoding='utf-8')
        return str(miss), str(sheet), str(log)

    def ready(self, *argv):
        out = StringIO()
        with redirect_stdout(out), redirect_stderr(StringIO()):
            Q.main(list(argv))
        lines = out.getvalue().splitlines()
        return lines[0].split('\t'), [dict(zip(lines[0].split('\t'), l.split('\t'))) for l in lines[1:]]

    def test_a_book_with_its_own_readings_outside_its_span_says_so_in_the_row(self):
        miss, sheet, log = self.files(['B1\t\t1700\t1800\t640\t'], ['B1\t10\t1810\t-\t\n'])
        head, rows = self.ready('--missing', miss, '--books', sheet, '--log', log, '--ready', '--desde-ultima')
        self.assertIn('fiable', head)
        self.assertEqual(rows[0]['fiable'], 'no')

    def test_a_book_whose_readings_fit_its_span_is_trusted(self):
        miss, sheet, log = self.files(['B1\t\t1700\t1800\t640\t'], ['B1\t10\t1750\t-\t\n'])
        _, rows = self.ready('--missing', miss, '--books', sheet, '--log', log, '--ready', '--desde-ultima')
        self.assertEqual(rows[0]['fiable'], 'si')


def _ready_with_log(people, books_rows, log_lines):
    tmp = Path(tempfile.mkdtemp())
    miss = tmp / 'm.json'
    miss.write_text(json.dumps(dict(people=people)), encoding='utf-8')
    sheet = tmp / 'books.tsv'
    sheet.write_text('book\tplace\tfirst_year\tlast_year\ttotal\tkind\n' +
                     ''.join('\t'.join(r) + '\n' for r in books_rows), encoding='utf-8')
    log = tmp / 'l.tsv'
    log.write_text(LOG_HEADER + ''.join(log_lines), encoding='utf-8')
    out = StringIO()
    with redirect_stdout(out):
        Q.main(['--missing', str(miss), '--books', str(sheet), '--log', str(log), '--ready'])
    lines = out.getvalue().splitlines()
    return dict(zip(lines[0].split('\t'), lines[1].split('\t')))


def test_ready_carries_what_the_reader_before_left_to_do_in_that_book():
    # el relevo exacto: la nota de la ultima vista leida viaja con el folio, sin abrir la pagina del relevo
    for log_lines in (['B1\t420\t1765\tsigue en 1766\t\n', 'B1\t100\t1750\tfalta el folio 3\t\n'],
                      ['B1\t100\t1750\tfalta el folio 3\t\n', 'B1\t420\t1765\tsigue en 1766\t\n']):
        cells = _ready_with_log([person('P1', 1770)], [('B1', '', '1700', '1800', '640', '')], log_lines)
        assert cells['ultima_vista'] == '420'
        assert cells['retomar'] == 'sigue en 1766', 'la nota es la de la vista mas avanzada, en cualquier orden del registro'


def test_ready_says_dash_when_the_last_view_left_no_note():
    # una nota vieja de una vista anterior no es el relevo: lo que queda por hacer es lo de la ultima vista leida
    cells = _ready_with_log([person('P1', 1770)], [('B1', '', '1700', '1800', '640', '')],
                            ['B1\t100\t1750\tfalta el folio 3\t\n', 'B1\t420\t1765\t\t\n'])
    assert cells['ultima_vista'] == '420'
    assert cells['retomar'] == '-'

    suelta = _ready_with_log([person('P1', 1770)], [('B1', '', '1700', '1800', '640', '')],
                             ['B1\t100\t1750\t-\t\n'])
    assert suelta['retomar'] == '-'


def test_a_copy_of_a_book_that_also_serves_the_person_is_not_offered():
    # la hoja declara que DEMO-2 es copia de DEMO-1: abrir las dos seria abrir dos veces el mismo original
    miss = dict(people=[person('P1', 1770)])
    rows, _ = Q.queue_rows(miss, books(('DEMO-1', 'Zorvalo', 1700, 1800, 640), ('DEMO-2', 'Zorvalo', 1700, 1800, 500)),
                           [], {'DEMO-2': 'DEMO-1'})
    assert [r['book'] for r in rows] == ['DEMO-1']


def test_the_copy_is_offered_when_the_original_does_not_serve_that_person():
    miss = dict(people=[person('P1', 1790, 'Villazul')])
    rows, _ = Q.queue_rows(miss, books(('DEMO-1', 'Zorvalo', 1700, 1800, 640), ('DEMO-2', 'Villazul', 1700, 1800, 500)),
                           [], {'DEMO-2': 'DEMO-1'})
    assert [r['book'] for r in rows] == ['DEMO-2']


def test_without_the_copia_de_column_both_books_are_offered_as_before():
    miss = dict(people=[person('P1', 1770)])
    rows, _ = Q.queue_rows(miss, books(('DEMO-1', 'Zorvalo', 1700, 1800, 640), ('DEMO-2', 'Zorvalo', 1700, 1800, 500)), [])
    assert sorted(r['book'] for r in rows) == ['DEMO-1', 'DEMO-2']


def test_a_book_that_names_itself_as_its_own_copy_is_not_a_copy(tmp_path):
    sheet = tmp_path / 'books.tsv'
    sheet.write_text('book\tplace\tcopia_de\nDEMO-1\tZorvalo\tDEMO-1\n', encoding='utf-8')
    assert Q.book_copies(str(sheet)) == {}
    rows, _ = Q.queue_rows(dict(people=[person('P1', 1770)]),
                           books(('DEMO-1', 'Zorvalo', 1700, 1800, 640)), [], Q.book_copies(str(sheet)))
    assert [r['book'] for r in rows] == ['DEMO-1']


def test_a_stopped_read_comes_back_as_the_same_view_and_not_the_next_one():
    # la nota 'parada:' dice que alli se dejo de leer: el siguiente lector retoma esa vista, no salta a ciegas
    cells = _ready_with_log([person('P1', 1770)], [('B1', '', '1700', '1800', '640', '')],
                            ['B1\t420\t1765\tparada: falta la cara derecha\t\n'])
    assert cells['vista'] == '420'
    assert cells['retomar'].startswith('parada:')


def test_a_read_with_no_act_is_not_a_stopped_read():
    cells = _ready_with_log([person('P1', 1770)], [('B1', '', '1700', '1800', '640', '')],
                            ['B1\t420\t1765\tsin acta: no habia bautizo\t\n'])
    assert cells['vista'] != '420', 'una vista leida sin acta no se vuelve a ofrecer'


def test_only_the_last_view_decides_whether_the_read_is_stopped():
    cells = _ready_with_log([person('P1', 1770)], [('B1', '', '1700', '1800', '640', '')],
                            ['B1\t420\t1765\tparada: falta la cara derecha\t\n',
                             'B1\t430\t1766\tleida entera\t\n'])
    assert cells['vista'] != '420', 'una parada vieja no manda sobre la ultima vista leida'

def _filas_file(tmp_path, lines, header='id_gramps\tsosa\tgen\tnombre\tparroquia\tacta\tanios\tcote\tark_vista1\n'):
    path = tmp_path / 'filas.tsv'
    path.write_text(header + ''.join(l + '\n' for l in lines), encoding='utf-8')
    return path


def test_a_ready_list_keeps_its_own_order_and_its_ark(tmp_path):
    # una lista ya preparada se imprime tal cual: persona, sosa, generacion, acta, parroquia, anios, coleccion y ark
    path = _filas_file(tmp_path, ['I1\t344\t8\tLucía Demo\tZorvalo\tbautismo\tc. 1778-1780\tDEMO-1 (1773-1796)\thttps://example.invalid/ark/1'])
    rows, sin_ark = Q.read_filas(str(path))
    assert sin_ark == 0
    assert rows[0]['persona'] == 'Lucía Demo' and rows[0]['sosa'] == '344'
    assert rows[0]['coleccion'] == 'DEMO-1 (1773-1796)'
    assert rows[0]['visor'] == 'https://example.invalid/ark/1'


def test_a_row_without_ark_is_counted(tmp_path, capsys):
    path = _filas_file(tmp_path, ['I1\t344\t8\tLucía Demo\tZorvalo\tbautismo\t1779\tDEMO-1\t'])
    code = Q.main(['--filas', str(path)])
    out, err = capsys.readouterr()
    assert code == 0
    assert out.splitlines()[0] == 'persona\tsosa\tgeneracion\tacta\tparroquia\taños\tcoleccion\tvisor'
    assert 'Lucía Demo' in out.splitlines()[1]
    assert out.splitlines()[1].endswith('-'), 'la fila dice un guion en el visor cuando no hay ark'
    assert '1 row(s) without an ark' in err


def test_a_ready_list_without_a_name_column_is_refused(tmp_path):
    path = tmp_path / 'filas.tsv'
    path.write_text('sosa\tacta\n344\tbautismo\n', encoding='utf-8')
    with pytest.raises(SystemExit):
        Q.read_filas(str(path))


def test_the_old_call_still_asks_for_its_two_files():
    with pytest.raises(SystemExit):
        Q.main(['--ready'])

def test_a_sheet_with_ark_puts_the_viewer_address_in_the_row(tmp_path):
    # con el ark en la hoja, la fila del folio lleva la direccion del visor montada: el lector abre desde ahi
    miss = tmp_path / 'm.json'
    miss.write_text(json.dumps(dict(people=[person('P1', 1770)])), encoding='utf-8')
    sheet = tmp_path / 'books.tsv'
    sheet.write_text('book\tplace\tfirst_year\tlast_year\ttotal\tark\n'
                     'DEMO-1\tZorvalo\t1700\t1800\t640\t3:1:DEMO-AAAA\n', encoding='utf-8')
    log = tmp_path / 'l.tsv'
    log.write_text(LOG_HEADER, encoding='utf-8')
    out = StringIO()
    with redirect_stdout(out):
        Q.main(['--missing', str(miss), '--books', str(sheet), '--log', str(log), '--ready'])
    cells = dict(zip(out.getvalue().splitlines()[0].split('\t'), out.getvalue().splitlines()[1].split('\t')))
    assert cells['visor'] == f'https://www.familysearch.org/ark:/61903/3:1:DEMO-AAAA?i={int(cells["vista"]) - 1}'


def test_without_the_ark_column_the_row_says_dash_in_the_viewer(tmp_path):
    miss = tmp_path / 'm.json'
    miss.write_text(json.dumps(dict(people=[person('P1', 1770)])), encoding='utf-8')
    sheet = tmp_path / 'books.tsv'
    sheet.write_text('book\tplace\tfirst_year\tlast_year\ttotal\nDEMO-1\tZorvalo\t1700\t1800\t640\n',
                     encoding='utf-8')
    log = tmp_path / 'l.tsv'
    log.write_text(LOG_HEADER, encoding='utf-8')
    out = StringIO()
    with redirect_stdout(out):
        Q.main(['--missing', str(miss), '--books', str(sheet), '--log', str(log), '--ready'])
    cells = dict(zip(out.getvalue().splitlines()[0].split('\t'), out.getvalue().splitlines()[1].split('\t')))
    assert cells['visor'] == '-'


def test_an_index_with_ark_but_no_image_has_no_viewer_address(tmp_path):
    # un indice se busca por nombre: no hay imagen que abrir, asi que el ark no da direccion
    miss = tmp_path / 'm.json'
    miss.write_text(json.dumps(dict(people=[person('P1', 1770)])), encoding='utf-8')
    sheet = tmp_path / 'books.tsv'
    sheet.write_text('book\tplace\tfirst_year\tlast_year\ttotal\tkind\tark\n'
                     'IDX\tZorvalo\t1700\t1800\t0\tindex\t3:1:DEMO-AAAA\n', encoding='utf-8')
    log = tmp_path / 'l.tsv'
    log.write_text(LOG_HEADER, encoding='utf-8')
    out = StringIO()
    with redirect_stdout(out):
        Q.main(['--missing', str(miss), '--books', str(sheet), '--log', str(log), '--ready'])
    cells = dict(zip(out.getvalue().splitlines()[0].split('\t'), out.getvalue().splitlines()[1].split('\t')))
    assert cells['vista'] == '-'
    assert cells['visor'] == '-'


def test_a_repeated_id_in_the_list_is_counted_and_kept_once(tmp_path):
    # la lista puede venir con la misma persona dos veces: se queda su primera fila y se dice cuantas se repiten
    miss = tmp_path / 'm.json'
    miss.write_text(json.dumps(dict(people=[person('P1', 1770), person('P1', 1770)])), encoding='utf-8')
    sheet = tmp_path / 'b.tsv'
    sheet.write_text('book\tplace\tfirst_year\tlast_year\ttotal\tkind\nDEMO-1\tZorvalo\t1700\t1800\t640\t\n', encoding='utf-8')
    log = tmp_path / 'l.tsv'
    log.write_text(LOG_HEADER, encoding='utf-8')
    err = StringIO()
    with redirect_stdout(StringIO()), redirect_stderr(err):
        Q.main(['--missing', str(miss), '--books', str(sheet), '--log', str(log), '--ready'])
    assert '1 id(s) repeated in the list' in err.getvalue()


class PortalViewOffset(unittest.TestCase):
    """A portal may count views from zero: the round says 369 where the sheet says image 370. The offset the sheet
    declares is applied, and a round naming a book the sheet does not have stops the run instead of marking nothing."""

    def files(self, offset_column=False, unit='DEMO-1'):
        tmp = Path(tempfile.mkdtemp())
        miss = tmp / 'm.json'
        miss.write_text(json.dumps(dict(people=[person('P1', 1770)])), encoding='utf-8')
        sheet = tmp / 'books.tsv'
        head = HEADER.rstrip('\n') + '\tkind' + ('\tview_offset\n' if offset_column else '\n')
        sheet.write_text(head + 'DEMO-1\tZorvalo\t1700\t1800\t640\t\t' + ('1\n' if offset_column else '\n'),
                         encoding='utf-8')
        log = tmp / 'l.tsv'
        log.write_text(LOG_HEADER + 'DEMO-1\t100\t1750\t-\t\n', encoding='utf-8')
        reviewed = tmp / 'r.json'
        reviewed.write_text(json.dumps(dict(
            readings=[dict(key='r1', manifestation=dict(unit=unit, view='369'))],
            reviews=[dict(reading='r1', status='possible-duplicate')])), encoding='utf-8')
        return str(miss), str(sheet), str(log), str(reviewed)

    def run_it(self, offset_column=False, unit='DEMO-1'):
        miss, sheet, log, reviewed = self.files(offset_column, unit)
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = Q.main(['--missing', miss, '--books', sheet, '--log', log, '--ready', '--revisado', reviewed])
        return code, out.getvalue(), err.getvalue()

    def rows(self, out):
        lines = out.splitlines()
        return [dict(zip(lines[0].split('\t'), line.split('\t'))) for line in lines[1:]]

    def test_a_portal_that_counts_from_zero_is_converted_to_the_sheet_image(self):
        code, out, _ = self.run_it(offset_column=True)
        self.assertEqual(code, 0)
        self.assertEqual([(r['vista'], r['revisado']) for r in self.rows(out)], [('370', 'posible-duplicado')],
                         'the round view 369 is the sheet image 370 once the declared offset is applied')

    def test_without_the_offset_the_same_round_marks_nothing(self):
        code, out, _ = self.run_it(offset_column=False)
        self.assertEqual(code, 0)
        self.assertNotIn('posible-duplicado', out, 'without the offset declared, nothing is matched, as before')

    def test_a_round_naming_a_book_the_sheet_does_not_have_stops_the_run(self):
        code, out, err = self.run_it(offset_column=True, unit='OTRO-LIBRO')
        self.assertEqual(code, 2, 'a round and a sheet that do not share their labels must not pass in silence')
        self.assertIn('not a book of the books sheet', err)
class FoliosAsQueueTasks(unittest.TestCase):
    """A folio handed to a lane is a task of its own, keyed by book and view, so a folio a lane is reading is not
    handed to a second one: the queue's claim and lease then protect it, and its state changes instead."""

    def files(self):
        tmp = Path(tempfile.mkdtemp())
        miss = tmp / 'm.json'
        miss.write_text(json.dumps(dict(people=[person('P1', 1770), person('P2', 1772)])), encoding='utf-8')
        sheet = tmp / 'books.tsv'
        sheet.write_text(HEADER.rstrip('\n') + '\tkind\tark\n'
                         'DEMO-1\tZorvalo\t1700\t1800\t640\t\tARK1\n', encoding='utf-8')
        log = tmp / 'l.tsv'
        log.write_text(LOG_HEADER + 'DEMO-1\t100\t1750\t-\t\n', encoding='utf-8')
        return str(miss), str(sheet), str(log)

    def tasks(self, *extra):
        out = StringIO()
        with redirect_stdout(out), redirect_stderr(StringIO()):
            Q.main(['--missing', self.files()[0], '--books', self.files()[1], '--log', self.files()[2],
                    '--ready', '--queue-jsonl', *extra])
        return [json.loads(line) for line in out.getvalue().splitlines()]

    def test_the_emitted_lines_are_one_task_per_folio_after_two_deduped_adds(self):
        import os, subprocess, sys
        tasks = self.tasks('--fuente', 'familysearch')
        self.assertTrue(tasks, 'the ready folios come out as tasks')
        self.assertTrue(all(task['kind'] == 'sweep' and task['source'] == 'familysearch' for task in tasks))
        tmp = tempfile.mkdtemp()
        lines, cola = os.path.join(tmp, 'folios.jsonl'), os.path.join(tmp, 'cola.tsv')
        with open(lines, 'w', encoding='utf-8') as fh:
            fh.write(''.join(json.dumps(task, ensure_ascii=False) + '\n' for task in tasks))
        queue = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'queue', 'gwt-queue')
        for _ in range(2):  # sembrar dos veces no duplica el folio
            subprocess.run([sys.executable, queue, '--queue', cola, 'add', '--jsonl', lines, '--dedupe'],
                           check=True, capture_output=True)
        rows = [line.split('\t') for line in Path(cola).read_text(encoding='utf-8').splitlines()[1:]]
        self.assertEqual(len(rows), len(tasks), 'a folio is one task, however many times the list is seeded')
        self.assertEqual(sorted(row[18] for row in rows), sorted(task['dedupe_key'] for task in tasks))
        self.assertEqual([row[18] for row in rows], ['DEMO-1:370'], 'the key is book and view, spelled as the folio')

    def test_the_task_says_which_book_and_view_in_words(self):
        task = self.tasks()[0]
        self.assertRegex(task['note'], r'libro \S+, vista \d+')

    def test_the_review_mark_travels_in_the_task(self):
        reviewed = Path(tempfile.mkdtemp()) / 'reviewed.json'
        reviewed.write_text(json.dumps(dict(
            readings=[dict(key='r1', manifestation=dict(unit='DEMO-1', view='370'))],
            reviews=[dict(reading='r1', status='possible-duplicate')])), encoding='utf-8')
        task = self.tasks('--fuente', 'familysearch', '--revisado', str(reviewed))[0]
        self.assertIn('revisado=posible-duplicado', task['note'],
                      'the mark the review left has to reach the lane, or the folio comes back unflagged')

    def test_the_task_carries_where_the_reading_stopped(self):
        task = self.tasks()[0]
        self.assertIn('vista ', task['note'])
        self.assertIn('ultima leida', task['note'])
        self.assertIn('retomar', task['note'])

    def test_the_task_does_not_carry_the_whole_person_list_as_its_key(self):
        tasks = self.tasks()
        self.assertTrue(all(',' not in task['person'] for task in tasks),
                        'a queue task belongs to one person: the others are in the label')
class PortalViewOffset(unittest.TestCase):
    """A portal may count views from zero: the round says 369 where the sheet says image 370. The offset the sheet
    declares is applied, and a round naming a book the sheet does not have stops the run instead of marking nothing."""

    def files(self, offset_column=False, unit='DEMO-1'):
        tmp = Path(tempfile.mkdtemp())
        miss = tmp / 'm.json'
        miss.write_text(json.dumps(dict(people=[person('P1', 1770)])), encoding='utf-8')
        sheet = tmp / 'books.tsv'
        head = HEADER.rstrip('\n') + '\tkind' + ('\tview_offset\n' if offset_column else '\n')
        sheet.write_text(head + 'DEMO-1\tZorvalo\t1700\t1800\t640\t\t' + ('1\n' if offset_column else '\n'),
                         encoding='utf-8')
        log = tmp / 'l.tsv'
        log.write_text(LOG_HEADER + 'DEMO-1\t100\t1750\t-\t\n', encoding='utf-8')
        reviewed = tmp / 'r.json'
        reviewed.write_text(json.dumps(dict(
            readings=[dict(key='r1', manifestation=dict(unit=unit, view='369'))],
            reviews=[dict(reading='r1', status='possible-duplicate')])), encoding='utf-8')
        return str(miss), str(sheet), str(log), str(reviewed)

    def run_it(self, offset_column=False, unit='DEMO-1'):
        miss, sheet, log, reviewed = self.files(offset_column, unit)
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = Q.main(['--missing', miss, '--books', sheet, '--log', log, '--ready', '--revisado', reviewed])
        return code, out.getvalue(), err.getvalue()

    def rows(self, out):
        lines = out.splitlines()
        return [dict(zip(lines[0].split('\t'), line.split('\t'))) for line in lines[1:]]

    def test_a_portal_that_counts_from_zero_is_converted_to_the_sheet_image(self):
        code, out, _ = self.run_it(offset_column=True)
        self.assertEqual(code, 0)
        self.assertEqual([(r['vista'], r['revisado']) for r in self.rows(out)], [('370', 'posible-duplicado')],
                         'the round view 369 is the sheet image 370 once the declared offset is applied')

    def test_without_the_offset_the_same_round_marks_nothing(self):
        code, out, _ = self.run_it(offset_column=False)
        self.assertEqual(code, 0)
        self.assertNotIn('posible-duplicado', out, 'without the offset declared, nothing is matched, as before')

    def test_a_round_naming_a_book_the_sheet_does_not_have_stops_the_run(self):
        code, out, err = self.run_it(offset_column=True, unit='OTRO-LIBRO')
        self.assertEqual(code, 2, 'a round and a sheet that do not share their labels must not pass in silence')
        self.assertIn('not a book of the books sheet', err)

    def test_a_reading_of_an_unknown_book_without_a_decision_does_not_stop_the_run(self):
        miss, sheet, log, reviewed = self.files(offset_column=True)
        data = json.loads(Path(reviewed).read_text(encoding='utf-8'))
        data['readings'].append(dict(key='r2', manifestation=dict(unit='NO-ESTA', view='5')))
        Path(reviewed).write_text(json.dumps(data), encoding='utf-8')
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = Q.main(['--missing', miss, '--books', sheet, '--log', log, '--ready', '--revisado', reviewed])
        self.assertEqual(code, 0, 'a partial sheet is not a reason to stop when nothing was decided on that book')
        self.assertIn('posible-duplicado', out.getvalue())

    def test_a_sheet_offset_that_is_not_a_number_is_said_out_loud(self):
        miss, sheet, log, reviewed = self.files(offset_column=True)
        lines = Path(sheet).read_text(encoding='utf-8').splitlines()
        cells = lines[1].split('\t')
        cells[-1] = 'mucho'
        Path(sheet).write_text('\n'.join([lines[0], '\t'.join(cells)]) + '\n', encoding='utf-8')
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = Q.main(['--missing', miss, '--books', sheet, '--log', log, '--ready', '--revisado', reviewed])
        self.assertEqual(code, 0)
        self.assertIn('is not a number', err.getvalue())


def test_a_couple_column_names_the_person(tmp_path):
    # el carril escribe la persona como pareja, o como uno de sus dos lados: las tres valen como nombre
    for header in ('persona_o_pareja', 'esposo', 'esposa'):
        path = tmp_path / f'{header}.tsv'
        path.write_text(f'{header}\tsosa\tacta\tparroquia\nAna x Luis\t1\tmatrimonio\tZorvalo\n', encoding='utf-8')
        rows, sin_ark = Q.read_filas(str(path))
        assert rows[0]['persona'] == 'Ana x Luis' and rows[0]['acta'] == 'matrimonio', header
        assert sin_ark == 1, header


def test_the_sheet_reads_the_names_a_lane_writes(tmp_path):
    # volumen, parroquia, desde y hasta son la misma hoja que book, place, first_year y last_year
    path = tmp_path / 'books.tsv'
    path.write_text('volumen\tparroquia\tdesde\thasta\ttotal\nDEMO-209/3\tZorvalo\t1700\t1720\t120\n', encoding='utf-8')
    books = Q.read_books(str(path))
    assert books[0]['book'] == 'DEMO-209/3' and books[0]['place'] == 'Zorvalo'
    assert books[0]['first_year'] == 1700 and books[0]['last_year'] == 1720 and books[0]['total'] == 120


def test_an_explicit_name_wins_over_a_spouse_column(tmp_path):
    # persona y esposo en el mismo fichero: manda la persona, no la última columna que se lea
    path = tmp_path / 'filas.tsv'
    path.write_text('persona\tesposo\tacta\nAna x Luis\tLuis\tmatrimonio\n', encoding='utf-8')
    rows, _ = Q.read_filas(str(path))
    assert rows[0]['persona'] == 'Ana x Luis'


def test_two_sides_of_a_couple_and_no_name_column_are_refused(tmp_path):
    # esposo y esposa sin columna de nombre: el fichero no dice de quién habla, y elegir una sería inventarlo
    path = tmp_path / 'filas.tsv'
    path.write_text('esposo\tesposa\tacta\nLuis\tAna\tmatrimonio\n', encoding='utf-8')
    with pytest.raises(SystemExit) as caught:
        Q.read_filas(str(path))
    assert 'two sides of a couple' in str(caught.value) and 'persona' in str(caught.value)


def test_a_single_side_of_a_couple_names_the_person(tmp_path):
    path = tmp_path / 'filas.tsv'
    path.write_text('esposa\tacta\nAna\tmatrimonio\n', encoding='utf-8')
    rows, _ = Q.read_filas(str(path))
    assert rows[0]['persona'] == 'Ana'


def _lane_files(tmp_path, filas, books_rows=None, log_lines=None):
    lane = tmp_path / 'carril.tsv'
    lane.write_text('carril\tpersona_o_pareja\tsosa\tparroquia\ttramo\testado\n' + ''.join(l + '\n' for l in filas),
                    encoding='utf-8')
    sheet = tmp_path / 'books.tsv'
    sheet.write_text(HEADER + ''.join('\t'.join(r) + '\n' for r in (books_rows or [])), encoding='utf-8')
    log = tmp_path / 'libros.tsv'
    log.write_text(LOG_HEADER + ''.join(l + '\n' for l in (log_lines or [])), encoding='utf-8')
    return lane, sheet, log


def test_a_lane_table_and_a_sheet_give_the_folio_to_open(tmp_path, capsys):
    # el carril trae persona, parroquia y tramo; la hoja dice que libro los cubre; el folio sale con su libro y su vista
    lane, sheet, log = _lane_files(
        tmp_path,
        ['N5\tA. Ruiz y M. Pons\t1\tVillazul\t1710-1715\tbuscada'],
        [('Villazul casados', 'Villazul', '1709', '1723', '176')],
        ['Villazul casados\t41\t1711-05-12\t\t', 'Villazul casados\t70\t1719-06-03\t\t'])
    code = Q.main(['--filas', str(lane), '--desde-filas', '--books', str(sheet), '--log', str(log),
                   '--desde-ultima'])
    out, err = capsys.readouterr()
    assert code == 0
    assert out.splitlines()[0] == '\t'.join(Q.READY)
    cells = dict(zip(Q.READY, out.splitlines()[1].split('\t')))
    assert cells['persona'] == 'A. Ruiz y M. Pons'
    assert cells['coleccion'] == 'Villazul casados'
    assert cells['vista'] != '-', 'el folio dice que vista abrir'
    assert 'no ark' in err, 'la fila del carril no trae ark y el aviso lo dice'


def test_a_window_no_book_covers_leaves_the_row_out_and_names_it(tmp_path, capsys):
    lane, sheet, log = _lane_files(
        tmp_path,
        ['N5\tB. Sanz y C. Mora\t2\tZorvalo\t1695-1700\tbuscada'],
        [('Villazul casados', 'Villazul', '1709', '1723', '176')],
        [])
    code = Q.main(['--filas', str(lane), '--desde-filas', '--books', str(sheet), '--log', str(log)])
    out, err = capsys.readouterr()
    assert code == 0
    assert out.splitlines() == ['\t'.join(Q.READY)], 'sin libro no hay folio'
    assert 'no book covers 1695 in Zorvalo' in err


def test_a_row_with_no_window_of_years_is_left_out(tmp_path, capsys):
    lane, sheet, log = _lane_files(
        tmp_path,
        ['N5\tC. Villazul\t3\tVillazul\t-\tbuscada'],
        [('Villazul casados', 'Villazul', '1709', '1723', '176')],
        [])
    code = Q.main(['--filas', str(lane), '--desde-filas', '--books', str(sheet), '--log', str(log)])
    out, err = capsys.readouterr()
    assert code == 0
    assert out.splitlines() == ['\t'.join(Q.READY)]
    assert 'no window of years' in err


def test_a_stopped_reading_is_resumed_where_it_stopped(tmp_path, capsys):
    # parada: la siguiente lectura de ese libro empieza en la vista donde se paro, no en la que tocaria por fecha
    lane, sheet, log = _lane_files(
        tmp_path,
        ['N5\tD. Villazul y E. Zorvalo\t4\tVillazul\t1718-1722\tbuscada'],
        [('Villazul casados', 'Villazul', '1709', '1723', '176')],
        ['Villazul casados\t43\t1712-01-20\tparada: sigo en la 44\t'])
    code = Q.main(['--filas', str(lane), '--desde-filas', '--books', str(sheet), '--log', str(log)])
    out, err = capsys.readouterr()
    assert code == 0
    cells = dict(zip(Q.READY, out.splitlines()[1].split('\t')))
    assert cells['vista'] == '43', 'se retoma la vista donde se paro'
    assert cells['retomar'].startswith('parada:')


def test_without_relevo_the_gate_holds_the_folio_back(tmp_path, capsys):
    lane, sheet, log = _lane_files(
        tmp_path,
        ['N5\tD. Villazul y E. Zorvalo\t4\tVillazul\t1718-1722\tbuscada'],
        [('Villazul casados', 'Villazul', '1709', '1723', '176')],
        ['Villazul casados\t43\t1712-01-20\t\t', 'Villazul casados\t70\t1719-06-03\t\t'])
    code = Q.main(['--filas', str(lane), '--desde-filas', '--books', str(sheet), '--log', str(log),
                   '--desde-ultima', '--exigir-relevo'])
    out, err = capsys.readouterr()
    assert code == 0
    assert out.splitlines() == ['\t'.join(Q.READY)]
    assert 'held back' in err


def test_desde_filas_without_the_sheet_says_what_it_needs(tmp_path, capsys):
    lane, _sheet, _log = _lane_files(tmp_path, ['N5\tA. Ruiz\t1\tVillazul\t1710-1715\tbuscada'])
    code = Q.main(['--filas', str(lane), '--desde-filas'])
    out, err = capsys.readouterr()
    assert code == 2
    assert out == ''
    assert '--desde-filas needs --books' in err


def test_desde_filas_without_the_lane_table_says_what_it_needs(capsys):
    code = Q.main(['--desde-filas'])
    out, err = capsys.readouterr()
    assert code == 2
    assert '--desde-filas needs --filas FILE' in err


def test_the_plain_filas_output_is_unchanged(tmp_path, capsys):
    # --filas solo sigue imprimiendo su tabla: --desde-filas no le cambia nada
    lane, _sheet, _log = _lane_files(tmp_path, ['N5\tA. Ruiz\t1\tVillazul\t1710-1715\tbuscada'])
    code = Q.main(['--filas', str(lane)])
    out, _err = capsys.readouterr()
    assert code == 0
    assert out.splitlines()[0] == 'persona\tsosa\tgeneracion\tacta\tparroquia\taños\tcoleccion\tvisor'


def test_a_lane_window_reads_the_years_it_writes():
    assert Q.year_window('1710-1715') == (1710, 1715)
    assert Q.year_window('c. 1778-1780') == (1778, 1780)
    assert Q.year_window('1710/15')[0] == 1710, 'un tramo abreviado vale por su primer ano entero'
    assert Q.year_window('-') is None
    assert Q.year_window('sin fecha') is None

def test_a_lane_row_with_no_parish_is_left_out_and_named(tmp_path, capsys):
    # sin parroquia no hay libro que elegir: la fila queda fuera y se nombra, no se abre el libro de otra parroquia
    lane, sheet, log = _lane_files(
        tmp_path,
        ['N5\tE. Villazul\t5\t\t1710-1715\tbuscada'],
        [('Villazul casados', 'Villazul', '1709', '1723', '176')],
        ['Villazul casados\t41\t1711-05-12\t\t'])
    code = Q.main(['--filas', str(lane), '--desde-filas', '--books', str(sheet), '--log', str(log)])
    out, err = capsys.readouterr()
    assert code == 0
    assert out.splitlines() == ['\t'.join(Q.READY)], 'sin parroquia no se ofrece ningun folio'
    assert 'with no parish, left out' in err


def test_a_book_of_unknown_place_does_not_serve_a_lane_row(tmp_path, capsys):
    # un libro sin lugar no vale para una fila que si trae parroquia: podria ser de otra
    lane, sheet, log = _lane_files(
        tmp_path,
        ['N5\tA. Ruiz\t1\tVillazul\t1710-1715\tbuscada'],
        [('sin lugar', '', '1709', '1723', '176')],
        [])
    code = Q.main(['--filas', str(lane), '--desde-filas', '--books', str(sheet), '--log', str(log)])
    out, err = capsys.readouterr()
    assert code == 0
    assert out.splitlines() == ['\t'.join(Q.READY)]
    assert 'no book covers 1710 in Villazul' in err


def test_the_flags_of_ready_are_refused_with_desde_filas(tmp_path, capsys):
    lane, sheet, log = _lane_files(tmp_path, ['N5\tA. Ruiz\t1\tVillazul\t1710-1715\tbuscada'],
                                   [('Villazul casados', 'Villazul', '1709', '1723', '176')], [])
    for flag in ('--json', '--por-persona', '--queue-jsonl'):
        code = Q.main(['--filas', str(lane), '--desde-filas', '--books', str(sheet), '--log', str(log), flag])
        out, err = capsys.readouterr()
        assert code == 2, flag
        assert out == '', flag
        assert 'do not apply with --desde-filas' in err
