import io, os, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
import gwt_grandparents as g

HEADER = 'child\tfather\tmother\tdate\tbook\timage\tpaternal_grandfather\tpaternal_grandmother\tmaternal_grandfather\tmaternal_grandmother\n'
ROWS = [
    ('Ana', 'Luis Roda', 'Eva Gil', '1800-03-04', 'B1', '10', 'Juan Roda', 'Maria Soler', 'Pedro Gil', 'Rosa Cano'),
    ('Beto', 'Luis Roda', 'Eva Gil', '1803-05-01', 'B1', '33', 'Juan Roda', 'Maria Soler', 'Pedro Gil', 'Rosa Cano'),
    ('Cleo', 'Hugo Roda', 'Ines Pons', '1795', 'B1', '3', 'JUAN RODA', 'maria  soler', '', ''),
    ('Dani', 'Mario Ruiz', 'Lola Mir', '1810', 'B1', '90', '', '', 'Tomas Mir', ''),
    ('Eli', 'Mario Ruiz', 'Lola Mir', 'sin fecha', 'B1', '91', '', '', '', ''),
]


def write(rows, header=HEADER):
    d = tempfile.mkdtemp()
    p = os.path.join(d, 'rows.tsv')
    with open(p, 'w', encoding='utf-8') as f:
        f.write(header + ''.join('\t'.join(r) + '\n' for r in rows))
    return p


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = g.main(list(argv))
    return code, out.getvalue(), err.getvalue()


def by_names(path, **kw):
    rows = g.S.read_rows(path)
    return {(i['grandfather'], i['grandmother']): i for i in g.listing(rows, kw.get('span', 45), kw.get('age', 15))}


class Grandparents(unittest.TestCase):
    def test_a_couple_named_in_two_acts_is_listed_once_across_spelling(self):
        got = by_names(write(ROWS))
        roda = got[('Juan Roda', 'Maria Soler')]
        self.assertEqual([c['child'] for c in roda['grandchildren']], ['Ana', 'Beto', 'Cleo'])

    def test_the_window_ends_at_the_earliest_grandchild_minus_the_parent_age(self):
        roda = by_names(write(ROWS))[('Juan Roda', 'Maria Soler')]
        self.assertEqual(roda['window'], [1795 - 15 - 45, 1795 - 15])

    def test_span_and_parent_age_change_the_window(self):
        roda = by_names(write(ROWS), span=30, age=20)[('Juan Roda', 'Maria Soler')]
        self.assertEqual(roda['window'], [1795 - 20 - 30, 1795 - 20])

    def test_maternal_side_uses_the_mother_as_the_parent(self):
        gil = by_names(write(ROWS))[('Pedro Gil', 'Rosa Cano')]
        self.assertEqual({(c['side'], c['parent']) for c in gil['grandchildren']}, {('maternal', 'Eva Gil')})

    def test_one_name_only_is_partial_and_ranked_after_full_couples(self):
        rows = g.listing(g.S.read_rows(write(ROWS)), 45, 15)
        self.assertEqual([i['partial'] for i in rows], [False, False, True])
        self.assertEqual(rows[-1]['grandfather'], 'Tomas Mir')

    def test_a_full_couple_with_one_grandchild_beats_a_single_name_with_three(self):
        rows = [('A', 'p', 'q', '1800', 'B', '1', 'Solo Uno', '', '', ''), ('B', 'p', 'q', '1801', 'B', '2', 'Solo Uno', '', '', ''),
                ('C', 'p', 'q', '1802', 'B', '3', 'Solo Uno', '', '', ''), ('D', 'p', 'q', '1803', 'B', '4', 'Ab Cd', 'Ef Gh', '', '')]
        got = g.listing(g.S.read_rows(write(rows)), 45, 15)
        self.assertEqual([i['grandfather'] for i in got], ['Ab Cd', 'Solo Uno'])

    def test_the_bigger_couple_comes_first(self):
        rows = g.listing(g.S.read_rows(write(ROWS)), 45, 15)
        self.assertEqual(rows[0]['grandfather'], 'Juan Roda')

    def test_a_couple_with_no_dated_grandchild_has_no_window(self):
        rows = [('Eli', 'M', 'N', 'sin fecha', 'B', '1', 'Ab Cd', 'Ef Gh', '', '')]
        self.assertIsNone(by_names(write(rows))[('Ab Cd', 'Ef Gh')]['window'])

    def test_a_row_without_grandparents_adds_nothing(self):
        rows = [ROWS[4]]
        self.assertEqual(by_names(write(rows)), {})
        self.assertEqual(run('--rows', write(rows))[0], 0)

    def test_exit_codes_and_output(self):
        code, out, _ = run('--rows', write(ROWS))
        self.assertEqual(code, 1)
        self.assertIn('Juan Roda x Maria Soler\t1735-1780', out.splitlines()[0])
        self.assertEqual(run('--rows', '/nonexistent/x.tsv')[0], 2)

    def test_json_output(self):
        code, out, _ = run('--rows', write(ROWS), '--json')
        self.assertEqual(code, 1)
        self.assertIn('"window": [', out)

    def test_spanish_headers_are_read(self):
        header = 'hijo\tpadre\tmadre\tfecha\tabuelo paterno\tabuela paterna\n'
        got = by_names(write([('A', 'B', 'C', '1800', 'Gil Mar', 'Ana Sol')], header))
        self.assertIn(('Gil Mar', 'Ana Sol'), got)


if __name__ == '__main__':
    unittest.main()
