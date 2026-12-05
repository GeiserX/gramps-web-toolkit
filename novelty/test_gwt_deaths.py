import io, os, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
import gwt_deaths as d

HEADER = 'groom\tbride\tgroom_father\tgroom_mother\tbride_father\tbride_mother\tdate\n'
ROWS = [
    ('Luis', 'Ana', 'Juan Roda', 'Maria Soler', 'Pedro Gil', 'Rosa Cano', '1801-02-03'),
    ('Hugo', 'Eva', 'Juan Roda', 'Maria Soler difunta', 'Mario Ruiz difunto', 'Lola Mir', '1808'),
    ('Dani', 'Ines', 'JUAN RODA difunto', 'maria  soler (+)', 'Tomas Pons', 'Elena Bas', '1815-06-01'),
]


def write(rows, header=HEADER):
    p = os.path.join(tempfile.mkdtemp(), 'w.tsv')
    with open(p, 'w', encoding='utf-8') as f:
        f.write(header + ''.join('\t'.join(r) + '\n' for r in rows))
    return p


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = d.main(list(argv))
    return code, out.getvalue()


def find(rows, name):
    got = [i for i in d.listing(d.S.read_rows(write(rows))) if i['name'] == name]
    return got[0]


class Deaths(unittest.TestCase):
    def test_the_split_of_the_dead_mark(self):
        self.assertEqual(d.split_dead('Maria Soler difunta'), ('Maria Soler', True))
        self.assertEqual(d.split_dead('Juan (+)'), ('Juan', True))
        self.assertEqual(d.split_dead('Juan \u2020'), ('Juan', True))
        self.assertEqual(d.split_dead('Juan Roda'), ('Juan Roda', False))
        self.assertEqual(d.split_dead('finado Pedro'), ('Pedro', True))

    def test_named_without_mark_the_latest_unmarked_wedding_and_dead_by_the_earliest_marked(self):
        roda = find(ROWS, 'Juan Roda')
        self.assertEqual((roda['named_without_mark'], roda['dead_by'], roda['conflict']), (1808, 1815, False))
        maria = find(ROWS, 'Maria Soler')
        self.assertEqual((maria['named_without_mark'], maria['dead_by']), (1801, 1808))

    def test_french_marks_are_read_and_removed_from_the_name(self):
        for text in ('Jean Pierre feu', 'Jean Pierre FEUE', 'Jean Pierre d\u00e9funt', 'Jean Pierre defunte', 'Jean Pierre d\u00e9c\u00e9d\u00e9e',
                     'Jean Pierre decede', 'Jean Pierre d\u00e9funts', 'feu Jean Pierre'):
            self.assertEqual(d.split_dead(text), ('Jean Pierre', True), text)
        self.assertEqual(d.split_dead('Jean Feuillet'), ('Jean Feuillet', False))

    def test_a_french_wedding_marks_the_parents(self):
        rows = [('A', 'B', 'Jean Pierre feu', 'Marie d\u00e9funte', 'P', 'Q', '1820'), ('C', 'D', 'Jean Pierre', 'Marie', 'R', 'S', '1810')]
        got = find(rows, 'Jean Pierre')
        self.assertEqual((got['named_without_mark'], got['dead_by']), (1810, 1820))
        self.assertEqual(find(rows, 'Marie')['dead_by'], 1820)

    def test_spelling_and_marks_do_not_split_a_person(self):
        self.assertEqual(len(find(ROWS, 'Juan Roda')['evidence']), 3)

    def test_a_parent_seen_alive_after_a_death_mark_is_a_conflict(self):
        rows = [('A', 'B', 'Juan Roda', 'Maria Soler', 'P', 'Q', '1800'),
                ('C', 'D', 'Juan Roda difunto', 'Maria Soler', 'R', 'S', '1805'),
                ('E', 'F', 'Juan Roda', 'Maria Soler', 'T', 'U', '1810')]
        roda = find(rows, 'Juan Roda')
        self.assertTrue(roda['conflict'])
        self.assertEqual((roda['named_without_mark'], roda['dead_by']), (1810, 1805))

    def test_conflicts_are_listed_before_an_earlier_death_bound(self):
        rows = [('A', 'B', 'Juan Roda', 'Maria Soler', 'Zed Zulu difunto', 'Q', '1801'),
                ('C', 'D', 'Juan Roda difunto', 'Maria Soler', 'R', 'S', '1805'),
                ('E', 'F', 'Juan Roda', 'Maria Soler', 'T', 'U', '1810')]
        self.assertEqual(d.listing(d.S.read_rows(write(rows)))[0]['name'], 'Juan Roda')

    def test_alive_and_dead_in_the_same_year_is_not_a_conflict(self):
        rows = [('A', 'B', 'Juan Roda', 'Maria Soler', 'P', 'Q', '1805'), ('C', 'D', 'Juan Roda difunto', 'Maria Soler', 'R', 'S', '1805')]
        self.assertFalse(find(rows, 'Juan Roda')['conflict'])

    def test_only_alive_or_only_dead_gives_one_bound(self):
        pedro = find(ROWS, 'Pedro Gil')
        self.assertEqual((pedro['named_without_mark'], pedro['dead_by']), (1801, None))
        mario = find(ROWS, 'Mario Ruiz')
        self.assertEqual((mario['named_without_mark'], mario['dead_by']), (None, 1808))

    def test_two_couples_with_the_same_father_name_stay_apart(self):
        rows = [('A', 'B', 'Juan Roda', 'Ana Gil', 'P', 'Q', '1800'), ('C', 'D', 'Juan Roda', 'Eva Mir', 'R', 'S', '1820')]
        got = [i for i in d.listing(d.S.read_rows(write(rows))) if i['name'] == 'Juan Roda']
        self.assertEqual(sorted(i['named_without_mark'] for i in got), [1800, 1820])

    def test_a_row_without_a_year_or_name_adds_nothing(self):
        rows = [('A', 'B', '', 'Maria Soler', 'P', 'Q', 'sin fecha')]
        self.assertEqual(d.listing(d.S.read_rows(write(rows))), [])
        self.assertEqual(run('--rows', write(rows))[0], 0)

    def test_the_bride_side_is_read_too(self):
        self.assertEqual(find(ROWS, 'Lola Mir')['named_without_mark'], 1808)
        self.assertEqual(find(ROWS, 'Lola Mir')['evidence'][0]['child'], 'Eva')

    def test_output_and_exit_codes(self):
        code, out = run('--rows', write(ROWS))
        self.assertEqual(code, 1)
        self.assertIn('Juan Roda\tJuan Roda x Maria Soler\tnamed without mark 1808, dead by 1815', out)
        self.assertEqual(run('--rows', '/nonexistent/x.tsv')[0], 2)
        self.assertIn('"dead_by": 1815', run('--rows', write(ROWS), '--json')[1])

    def test_spanish_headers(self):
        header = 'novio\tnovia\tpadre del novio\tmadre del novio\tfecha\n'
        rows = [('A', 'B', 'Gil Mar difunto', 'Ana Sol', '1790')]
        got = find_in(write(rows, header), 'Gil Mar')
        self.assertEqual(got['dead_by'], 1790)


def find_in(path, name):
    return [i for i in d.listing(d.S.read_rows(path)) if i['name'] == name][0]


if __name__ == '__main__':
    unittest.main()
