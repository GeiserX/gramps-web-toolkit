import csv, io, json, os, tempfile, unittest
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
    with open(p, 'w', encoding='utf-8', newline='') as f:
        f.write(header)
        csv.writer(f, delimiter='\t', lineterminator='\r\n').writerows(rows)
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
        self.assertEqual(out.encode('utf-8'), (
            b'3\tJuan Roda x Maria Soler\t1735-1780\t\tAna (paternal, via Luis Roda, 1800); '
            b'Beto (paternal, via Luis Roda, 1803); Cleo (paternal, via Hugo Roda, 1795)\n'
            b'2\tPedro Gil x Rosa Cano\t1740-1785\t\tAna (maternal, via Eva Gil, 1800); '
            b'Beto (maternal, via Eva Gil, 1803)\n'
            b'1\tTomas Mir\t1750-1795\tone name only\tDani (maternal, via Lola Mir, 1810)\n'))
        self.assertEqual(run('--rows', '/nonexistent/x.tsv')[0], 2)

    def test_distinct_declared_origins_are_kept_per_appearance_and_flagged(self):
        header = HEADER.rstrip('\n') + '\tmaternal_grandmother_origin\n'
        rows = [('Ana', 'Luis Roda', 'Eva Gil', '1800-03-04', 'B1', '10', 'Juan Roda', 'Maria Soler', 'Pedro Gil', 'Rosa Cano', 'Villa Cobre'),
                ('Beto', 'Luis Roda', 'Eva Gil', '1803-05-01', 'B1', '33', 'Juan Roda', 'Maria Soler', 'Pedro Gil', 'Rosa Cano', 'Puerto Tinta')]
        gil = by_names(write(rows, header))[('Pedro Gil', 'Rosa Cano')]
        self.assertEqual(gil['group_basis'], 'names-only')
        self.assertEqual([c['child'] for c in gil['grandchildren']], ['Ana', 'Beto'])
        self.assertTrue(gil['origins_differ'])
        self.assertEqual(gil['origins']['grandmother'], ['Villa Cobre', 'Puerto Tinta'])
        self.assertEqual(gil['origins']['grandfather'], [])
        self.assertEqual([c['grandmother_origin'] for c in gil['grandchildren']], ['Villa Cobre', 'Puerto Tinta'])

    def test_a_missing_origin_stays_unknown_and_is_never_filled(self):
        header = HEADER.rstrip('\n') + '\tmaternal_grandmother_origin\n'
        rows = [('Ana', 'Luis Roda', 'Eva Gil', '1800-03-04', 'B1', '10', 'Juan Roda', 'Maria Soler', 'Pedro Gil', 'Rosa Cano', ''),
                ('Beto', 'Luis Roda', 'Eva Gil', '1803-05-01', 'B1', '33', 'Juan Roda', 'Maria Soler', 'Pedro Gil', 'Rosa Cano', 'Villa Cobre')]
        gil = by_names(write(rows, header))[('Pedro Gil', 'Rosa Cano')]
        self.assertFalse(gil['origins_differ'])
        self.assertEqual([c['grandmother_origin'] for c in gil['grandchildren']], ['', 'Villa Cobre'])   # the empty act stays empty

    def test_quoted_origin_keeps_literal_content_in_json_and_cannot_break_extended_tsv(self):
        header = HEADER.rstrip('\n') + '\tmaternal_grandmother_origin\n'
        literal = '  Puerto\tTinta\r\n \"zona\"  '
        path = write([ROWS[0] + (literal,), ROWS[1] + ('Villa Cobre',),
                      ROWS[1] + (' \t\n ',)], header)
        code, text, _ = run('--rows', path, '--json')
        self.assertEqual(code, 1)
        maternal = next(i for i in json.loads(text) if i['grandmother'] == 'Rosa Cano')
        self.assertEqual(maternal['origins']['grandmother'], [literal, 'Villa Cobre'])
        self.assertEqual(maternal['grandchildren'][-1]['grandmother_origin'], '')
        code, text, _ = run('--rows', path, '--with-origins')
        self.assertEqual(code, 1)
        groups = [line.split('\t') for line in text.splitlines()]
        self.assertEqual([len(group) for group in groups], [6, 6])
        maternal = next(group for group in groups if group[1] == 'Pedro Gil x Rosa Cano')
        self.assertTrue(maternal[2].startswith('heuristic '))
        self.assertEqual(json.loads(maternal[5])['origins']['grandmother'], [literal, 'Villa Cobre'])
        self.assertTrue(json.loads(maternal[5])['origins_differ'])
        self.assertNotIn(literal, run('--rows', path)[1])

    def test_json_output(self):
        code, out, _ = run('--rows', write(ROWS), '--json')
        self.assertEqual(code, 1)
        self.assertIn('"window": [', out)

    def test_spanish_headers_are_read(self):
        header = 'hijo\tpadre\tmadre\tfecha\tabuelo paterno\tabuela paterna\n'
        got = by_names(write([('A', 'B', 'C', '1800', 'Gil Mar', 'Ana Sol')], header))
        self.assertIn(('Gil Mar', 'Ana Sol'), got)


    def test_structured_output_preserves_doubt_per_appearance_without_changing_default_tsv(self):
        rows = [('A', 'B', 'C', '1800', 'DEMO', '1', 'Zorvalo?', 'Quirell', '', ''),
                ('D', 'B', 'C', '1801', 'DEMO', '2', 'Zorvalo', 'Quirell (doubt)', '', '')]
        path = write(rows)
        clean = write([r[:6] + ('Zorvalo', 'Quirell', '', '') for r in rows])
        self.assertEqual(run('--rows', path), run('--rows', clean))
        pairs = [('A', True, False), ('D', False, True)]
        def flags(appearances):
            return [(a['child'], a['grandfather_doubtful'], a['grandmother_doubtful']) for a in appearances]
        self.assertEqual(flags(json.loads(run('--rows', path, '--json')[1])[0]['grandchildren']), pairs)
        self.assertEqual(flags(json.loads(run('--rows', path, '--with-origins')[1].split('\t')[-1])['appearances']), pairs)

    def test_negative_window_parameters_rejected_before_input_is_read(self):
        from unittest.mock import patch
        for option in ('--span', '--min-parent-age'):
            with self.subTest(option=option), patch.object(g.S, 'read_rows', return_value=g.S.read_rows(write(ROWS))) as reader:
                code, out, err = run('--rows', 'fixture.tsv', option, '-1', '--json')
                self.assertEqual((code, out), (2, ''))
                self.assertIn(option, err)
                reader.assert_not_called()

    def test_zero_and_defaults_keep_the_documented_window(self):
        path = write(ROWS)
        for opts, expected in (((), [1735, 1780]), (('--span', '0'), [1780, 1780]),
                               (('--min-parent-age', '0'), [1750, 1795])):
            with self.subTest(opts=opts):
                code, out, err = run('--rows', path, '--json', *opts)
                self.assertEqual((code, err), (1, ''))
                self.assertEqual(json.loads(out)[0]['window'], expected)

if __name__ == '__main__':
    unittest.main()
