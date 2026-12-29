"""gwt-books dup-acts: the same entry seen in more than one book. Every book and date is invented."""
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO

import gwt_books as B


def row(book, image, date, acts='', note=''):
    return {'book': book, 'image': str(image), 'date': date, 'note': note, 'seen': '2026-12-20',
            'acts': acts, 'priest': ''}


class DupActsTest(unittest.TestCase):
    def test_two_books_with_the_same_words_are_one_original_in_several_copies(self):
        found = B.dup_acts([row('DEMO-1', 10, '1692-03-02', 'bautismos'), row('DEMO-2', 55, '1692-03-02', 'Bautismos')])
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]['books'], ['DEMO-1', 'DEMO-2'])
        self.assertEqual(found[0]['verdict'], 'one original, several copies')

    def test_two_books_with_different_acts_only_ask_for_a_review(self):
        found = B.dup_acts([row('DEMO-1', 10, '1692-03-02', 'bautismos'), row('DEMO-3', 7, '1692-03-02', 'entierros')])
        self.assertEqual(found[0]['verdict'], 'review')

    def test_one_book_twice_on_a_date_is_not_a_copy_of_itself(self):
        self.assertEqual(B.dup_acts([row('DEMO-1', 10, '1692-03-02', 'bautismos'),
                                     row('DEMO-1', 11, '1692-03-02', 'bautismos')]), [])

    def test_nothing_read_on_either_is_no_evidence(self):
        found = B.dup_acts([row('DEMO-1', 10, '1692-03-02'), row('DEMO-2', 55, '1692-03-02')])
        self.assertEqual(found[0]['verdict'], 'review')

    def test_accents_and_case_do_not_split_the_same_words(self):
        found = B.dup_acts([row('DEMO-1', 10, '1692-03-02', 'BAUTISMOS, fol. 3'),
                            row('DEMO-2', 55, '1692-03-02', 'bautismos fol 3')])
        self.assertEqual(found[0]['verdict'], 'one original, several copies')

    def test_the_command_says_so_when_no_entry_repeats(self):
        d = tempfile.mkdtemp()
        log = os.path.join(d, 'l.tsv')
        with open(log, 'w', encoding='utf-8') as fh:
            fh.write('\t'.join(B.COLUMNS) + '\nDEMO-1\t10\t1692-03-02\t-\t2026-12-20\tbautismos\t-\n')
        out = StringIO()
        with redirect_stdout(out):
            B.main(['--log', log, 'dup-acts'])
        self.assertIn('no entry appears in more than one book', out.getvalue())

    def test_the_command_works_as_documented(self):
        # the docs say `gwt-books dup-acts --log libros.tsv`: --log after the command has to work, not exit 2
        d = tempfile.mkdtemp()
        log = os.path.join(d, 'l.tsv')
        with open(log, 'w', encoding='utf-8') as fh:
            fh.write('\t'.join(B.COLUMNS) + '\n'
                     'DEMO-1\t10\t1692-03-02\t-\t2026-12-20\tbautismos\t-\n'
                     'DEMO-2\t55\t1692-03-02\t-\t2026-12-21\tbautismos\t-\n')
        out = StringIO()
        with redirect_stdout(out):
            code = B.main(['dup-acts', '--log', log])
        self.assertEqual(code, 0)
        self.assertIn('one original, several copies', out.getvalue())

    def test_letters_nfkd_does_not_split_stay_letters(self):
        found = B.dup_acts([row('DEMO-1', 10, '1692-03-02', 'Straße'), row('DEMO-2', 55, '1692-03-02', 'strasse')])
        self.assertEqual(found[0]['verdict'], 'one original, several copies')

    def test_uppercase_letters_nfkd_does_not_split_stay_letters(self):
        # Ø, Æ, Ł... only reach the letter table if the text is lowered first: 'ØSTEN' is not 'STEN'
        self.assertEqual(B._folded('ØSTEN'), B._folded('\u00f8sten'))
        self.assertNotEqual(B._folded('ØSTEN'), B._folded('STEN'))
        found = B.dup_acts([row('DEMO-1', 10, '1692-03-02', 'ØSTEN'),
                            row('DEMO-2', 55, '1692-03-02', 'STEN')])
        self.assertNotEqual(found[0]['verdict'], 'one original, several copies')

    def test_the_json_lists_the_views_of_each_copy(self):
        d = tempfile.mkdtemp()
        log = os.path.join(d, 'l.tsv')
        with open(log, 'w', encoding='utf-8') as fh:
            fh.write('\t'.join(B.COLUMNS) + '\n'
                     'DEMO-1\t10\t1692-03-02\t-\t2026-12-20\tbautismos\t-\n'
                     'DEMO-2\t55\t1692-03-02\t-\t2026-12-21\tbautismos\t-\n')
        out = StringIO()
        with redirect_stdout(out):
            B.main(['--log', log, 'dup-acts', '--json'])
        found = json.loads(out.getvalue())
        self.assertEqual(found[0]['views'], ['DEMO-1:10', 'DEMO-2:55'])


if __name__ == '__main__':
    unittest.main()


def sheet(path, rows, header='book\tplace\tportal\n'):
    with open(path, 'w', encoding='utf-8') as fh:
        fh.write(header + ''.join('\t'.join(r) + '\n' for r in rows))
    return str(path)


class PortalsTest(unittest.TestCase):
    """The same act seen through two portals is one original, not two: the catalogue's portal column says so."""

    def test_two_portals_with_the_same_words_are_one_original(self):
        with tempfile.TemporaryDirectory() as tmp:
            cat = sheet(os.path.join(tmp, 'c.tsv'),
                        [('DEMO-1', 'Zorvalo', 'FamiliaSearch'), ('DEMO-2', 'Zorvalo', 'Geneanet')])
            found = B.dup_acts([row('DEMO-1', 10, '1692-03-02', 'bautismos'),
                                row('DEMO-2', 55, '1692-03-02', 'bautismos')],
                               B.book_places(cat), B.book_portals(cat))
        self.assertEqual(found[0]['portals'], ['FamiliaSearch', 'Geneanet'])
        self.assertEqual(found[0]['verdict'], 'one original, several portals')

    def test_one_portal_keeps_the_plain_verdict(self):
        with tempfile.TemporaryDirectory() as tmp:
            cat = sheet(os.path.join(tmp, 'c.tsv'),
                        [('DEMO-1', 'Zorvalo', 'FamiliaSearch'), ('DEMO-2', 'Zorvalo', 'FamiliaSearch')])
            found = B.dup_acts([row('DEMO-1', 10, '1692-03-02', 'bautismos'),
                                row('DEMO-2', 55, '1692-03-02', 'bautismos')],
                               B.book_places(cat), B.book_portals(cat))
        self.assertEqual(found[0]['portals'], ['FamiliaSearch'])
        self.assertEqual(found[0]['verdict'], 'one original, several copies')

    def test_a_sheet_without_the_portal_column_says_nothing_about_portals(self):
        with tempfile.TemporaryDirectory() as tmp:
            cat = sheet(os.path.join(tmp, 'c.tsv'), [('DEMO-1', 'Zorvalo'), ('DEMO-2', 'Zorvalo')],
                        header='book\tplace\n')
            found = B.dup_acts([row('DEMO-1', 10, '1692-03-02', 'bautismos'),
                                row('DEMO-2', 55, '1692-03-02', 'bautismos')],
                               B.book_places(cat), B.book_portals(cat))
        self.assertEqual(found[0]['portals'], [])
        self.assertEqual(found[0]['verdict'], 'one original, several copies')

    def test_the_table_names_the_portals_between_the_books_and_the_views(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = os.path.join(tmp, 'l.tsv')
            with open(log, 'w', encoding='utf-8') as fh:
                fh.write('book\timage\tdate\tnote\tseen\tacts\tpriest\n'
                         'DEMO-1\t10\t1692-03-02\t\t2026-12-20\tbautismos\t\n'
                         'DEMO-2\t55\t1692-03-02\t\t2026-12-20\tbautismos\t\n')
            cat = sheet(os.path.join(tmp, 'c.tsv'),
                        [('DEMO-1', 'Zorvalo', 'FamiliaSearch'), ('DEMO-2', 'Zorvalo', 'Geneanet')])
            out = StringIO()
            with redirect_stdout(out):
                B.main(['dup-acts', '--log', log, '--books', cat])
        lines = out.getvalue().splitlines()
        self.assertEqual(lines[0], 'date\tplace\tbooks\tportals\tviews\tacts\tverdict')
        self.assertIn('FamiliaSearch,Geneanet', lines[1])
        self.assertIn('one original, several portals', lines[1])


def test_view_states_says_read_not_read_and_not_opened():
    # tres estados por vista: leida (hay acta), no leida (se abrio y no habia acta, con su nota) y sin abrir
    rows = [row('DEMO-1', 1, '1750-01-02', 'bautismos'), row('DEMO-1', 3, '1750-02-02', note='sin acta: leidas v0120 y v0124')]
    states = B.view_states(rows, total=5)
    assert [(s['image'], s['state']) for s in states[:2]] == [(1, 'leida'), (3, 'no leida')]
    assert states[1]['note'] == 'sin acta: leidas v0120 y v0124'
    assert states[-1]['state'] == 'sin abrir' and states[-1]['missing'] == [2, 4, 5]


def test_the_handover_page_lists_the_states_and_the_note_of_each_negative(tmp_path):
    log = tmp_path / 'l.tsv'
    log.write_text('book\timage\tdate\tnote\tseen\tacts\tpriest\n'
                   'DEMO-1\t1\t1750-01-02\t\t2026-12-20\tbautismos\t\n'
                   'DEMO-1\t3\t1750-02-02\tsin acta: leidas v0120 y v0124\t2026-12-20\t\t\n', encoding='utf-8')
    out = StringIO()
    with redirect_stdout(out):
        B.main(['relevo', '--book', 'DEMO-1', '--log', str(log), '--total', '5', '--estados'])
    text = out.getvalue()
    assert '## Estado de las vistas' in text
    assert '1\tleida\t1750-01-02\t-' in text
    assert '3\tno leida\t1750-02-02\tsin acta: leidas v0120 y v0124' in text
    assert '2 de 5' in text or 'sin abrir' in text


class DupActsTable(unittest.TestCase):
    """One row per entry and one column per portal, with whether the original has been read: two portals holding the
    same entry are one original, so it is not certified twice and not left uncertified either."""

    def found(self, *rows, portals=None):
        return B.dup_acts(list(rows), portals=portals or {'DEMO-1': 'familysearch', 'DEMO-2': 'geneanet'})

    def test_two_portals_with_the_same_entry_are_one_original_and_both_show_up(self):
        entry = self.found(row('DEMO-1', 10, '1692-03-02', 'bautismos'), row('DEMO-2', 55, '1692-03-02', 'bautismos'))
        self.assertEqual(entry[0]['verdict'], 'one original, several portals')
        self.assertEqual(entry[0]['by_portal'], {'familysearch': ['DEMO-1:10'], 'geneanet': ['DEMO-2:55']})
        self.assertTrue(entry[0]['original_read'], 'a view with its acts read is an original read')

    def test_the_table_gives_a_column_per_portal(self):
        out = StringIO()
        with redirect_stdout(out):
            B.print_table(self.found(row('DEMO-1', 10, '1692-03-02', 'bautismos'),
                                     row('DEMO-2', 55, '1692-03-02', 'bautismos')))
        lines = out.getvalue().splitlines()
        self.assertEqual(lines[0], 'date\tplace\toriginal_read\tfamilysearch\tgeneanet\tverdict')
        self.assertEqual(lines[1].split('\t')[2:5], ['si', 'DEMO-1:10', 'DEMO-2:55'])

    def test_an_entry_nobody_read_says_no(self):
        entry = self.found(row('DEMO-1', 10, '1692-03-02'), row('DEMO-2', 55, '1692-03-02'))
        self.assertFalse(entry[0]['original_read'])
        out = StringIO()
        with redirect_stdout(out):
            B.print_table(entry)
        self.assertEqual(out.getvalue().splitlines()[1].split('\t')[2], 'no')

    def test_a_portal_that_has_nothing_on_that_entry_prints_a_dash(self):
        two = self.found(row('DEMO-1', 10, '1692-03-02', 'bautismos'), row('DEMO-2', 55, '1692-03-02', 'bautismos'))
        one = B.dup_acts([row('DEMO-3', 8, '1701-05-05', 'bautismos'), row('DEMO-4', 9, '1701-05-05', 'bautismos')],
                         portals={'DEMO-3': 'familysearch', 'DEMO-4': 'familysearch'})
        out = StringIO()
        with redirect_stdout(out):
            B.print_table(two + one)
        lines = out.getvalue().splitlines()
        self.assertEqual(lines[0].split('\t')[3:5], ['familysearch', 'geneanet'])
        self.assertEqual(lines[1].split('\t')[3:5], ['DEMO-1:10', 'DEMO-2:55'])
        self.assertEqual(lines[2].split('\t')[3:5], ['DEMO-3:8;DEMO-4:9', '-'],
                         'the portal that has nothing on that entry prints a dash, not a blank')


class DupActsDashIsNotAReading(unittest.TestCase):
    """The log writes "none" as a lone dash. Counting that dash as a reading says an entry was read when nobody
    opened it, which is the mistake the table exists to stop."""

    def found(self, note, acts=''):
        return B.dup_acts([row('DEMO-1', 10, '1692-03-02', acts, note), row('DEMO-2', 55, '1692-03-02', acts, note)],
                          portals={'DEMO-1': 'familysearch', 'DEMO-2': 'geneanet'})

    def test_a_dash_note_is_not_a_reading(self):
        for note in ('-', '\u2013', '\u2014'):
            entry = self.found(note)
            self.assertFalse(entry[0]['original_read'], f'note {note!r} says nothing was read')
            self.assertEqual(entry[0]['verdict'], 'review', f'note {note!r} is no evidence either')

    def test_a_dash_act_is_not_a_reading(self):
        self.assertFalse(self.found('-', acts='-')[0]['original_read'])

    def test_a_real_note_is_still_a_reading(self):
        self.assertTrue(self.found('fol. 3, bautismos')[0]['original_read'])
