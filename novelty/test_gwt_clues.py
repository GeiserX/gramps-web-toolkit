import io, os, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
import gwt_clues as c

ROW = dict(person='Ana Sample x Luis Example', kind='godmother', book='Sample baptisms 1790-1800', ark='3:1:AAAA',
           image='69', year='1794', state='clue', note='', agent='a1')


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = c.main(argv)
    return code, out.getvalue(), err.getvalue()


class Clues(unittest.TestCase):
    def setUp(self):
        self.f = tempfile.mktemp(suffix='.tsv')

    def tearDown(self):
        if os.path.exists(self.f):
            os.remove(self.f)

    def add(self, **kw):
        return c.add(self.f, {**ROW, **kw})

    def test_fold_ignores_case_accents_and_spaces(self):
        self.assertEqual(c.fold('  José  ZORVALO '), 'jose zorvalo')

    def test_add_writes_a_header_once_and_refuses_an_exact_repeat(self):
        self.assertTrue(self.add())
        self.assertFalse(self.add(person='ana  SAMPLE x luis example'))
        self.assertTrue(self.add(image='70'))
        with open(self.f, encoding='utf-8') as fh:
            text = fh.read().splitlines()
        self.assertEqual(text[0].split('\t')[0], 'person')
        self.assertEqual(len(text), 3)

    def test_add_refuses_what_it_cannot_use(self):
        for bad in (dict(state='maybe'), dict(person=' '), dict(book=''), dict(image='')):
            with self.assertRaises(ValueError):
                self.add(**bad)

    def test_spanish_state_words_are_read(self):
        self.add(state='indicio')
        self.add(image='71', state='hecho')
        self.assertEqual([r['state'] for r in c.read(self.f)], ['clue', 'fact'])

    def test_tabs_and_line_breaks_in_a_field_do_not_break_the_row(self):
        self.add(note='a\tb\nc')
        self.assertEqual(c.read(self.f)[0]['note'], 'a b c')

    def test_tally_counts_a_page_once_and_alerts_at_the_threshold(self):
        for img in ('69', '70', '70'):
            self.add(image=img)
        self.add(image='71', book='Another book')
        rows = c.read(self.f)
        self.assertEqual(c.tally(rows, 4)[0]["appearances"], 3)
        self.assertEqual(c.tally(rows, 4)[0]['alerts'], [])
        self.assertEqual(c.tally(rows, 3)[0]['alerts'], ['3 appearances, threshold 3'])
        self.assertEqual(c.tally(rows, 3)[0]['books'], 2)

    def test_one_page_under_two_kinds_is_one_appearance(self):
        self.add(kind='godmother')
        self.add(kind='witness')
        self.assertEqual(c.tally(c.read(self.f), 2)[0]['appearances'], 1)
        self.assertEqual(c.tally(c.read(self.f), 2)[0]['alerts'], [])

    def test_a_marriage_or_a_child_alerts_on_its_own(self):
        self.add(kind='marriage', image='80')
        self.add(person='Other Person', kind='child', image='81')
        got = {p['person']: p['alerts'] for p in c.tally(c.read(self.f), 9)}
        self.assertEqual(got['Ana Sample x Luis Example'], ['a marriage turned up'])
        self.assertEqual(got['Other Person'], ['a child turned up'])

    def test_spanish_marriage_and_child_kinds_from_locales_alert(self):
        self.add(person='Eva Sample', kind='matrimonio', image='82')
        self.add(person='Oto Example', kind='hijo', image='83')
        got = {p['person']: p['alerts'] for p in c.tally(c.read(self.f), 9)}
        self.assertEqual(got['Eva Sample'], ['a marriage turned up'])
        self.assertEqual(got['Oto Example'], ['a child turned up'])

    def test_one_person_under_two_spellings_is_one_line(self):
        self.add(person='José Sample')
        self.add(person='jose sample', image='70')
        res = c.tally(c.read(self.f))
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0]['appearances'], 2)

    def test_command_line(self):
        argv = ['add', '--file', self.f, '--person', 'Ana Sample', '--kind', 'witness', '--book', 'B', '--image', '5']
        self.assertEqual(run(argv + ['--state', 'clue'])[1], 'added\n')
        self.assertEqual(run(argv + ['--state', 'clue'])[1], 'already logged\n')
        self.assertEqual(run(argv + ['--state', 'x'])[0], 2)
        code, out, _ = run(['tally', '--file', self.f, '--threshold', '1'])
        self.assertEqual(code, 0)
        self.assertIn('ALERT: 1 appearances, threshold 1', out)
        self.assertEqual(run(['tally', '--file', self.f, '--threshold', '0'])[0], 2)
        self.assertIn('Ana Sample', run(['list', '--file', self.f, '--person', 'ana'])[1])
        self.assertEqual(run(['list', '--file', self.f, '--person', 'zzz'])[1], '')
        self.assertEqual(run(['tally', '--file', self.f, '--json'])[1].count('"person"'), 1)

    def test_a_comment_line_in_the_log_does_not_break_the_next_add(self):
        self.add()
        with open(self.f, 'a', encoding='utf-8') as fh:
            fh.write('# review session 2\n')
        self.assertTrue(self.add(image='70'))
        self.assertEqual([r['image'] for r in c.read(self.f)], ['69', '70'])

    def test_a_quote_in_a_field_survives_the_round_trip(self):
        self.add(note='"el viejo" said the priest')
        self.assertEqual(c.read(self.f)[0]['note'], '"el viejo" said the priest')

    def test_a_log_without_a_final_newline_keeps_its_last_row(self):
        self.add()
        with open(self.f, 'rb+') as fh:
            fh.seek(-1, 2)
            fh.truncate()
        self.assertTrue(self.add(image='70'))
        self.assertEqual([r['image'] for r in c.read(self.f)], ['69', '70'])

    def test_a_page_with_and_without_its_ark_is_one_appearance(self):
        self.add(ark='')
        self.add()
        self.assertEqual(c.tally(c.read(self.f))[0]['appearances'], 1)


    def test_an_append_reads_a_log_with_carriage_return_records(self):
        with open(self.f, 'w', encoding='utf-8', newline='') as fh:
            fh.write('\t'.join(c.COLS) + '\r' + '\t'.join(ROW.get(k, '') or '2026-01-01' for k in c.COLS) + '\r')
        self.assertEqual(len(c.read(self.f)), 1)
        self.assertFalse(self.add())
        self.assertTrue(self.add(image='70'))
        self.assertEqual(len(c.read(self.f)), 2)

if __name__ == '__main__':
    unittest.main()
