"""gwt-independent on invented clues: the same wedding under two ARKs is one clue."""
import contextlib, io, os, tempfile, unittest
import gwt_independent as I

HEAD = 'hypothesis\tark\tplace\tdate\ttipo\tfolio\tnivel\n'


def run(body, *extra):
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, 'c.tsv')
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write(HEAD + body)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = I.main(['--clues', path, *extra])
    return code, out.getvalue()


class Independent(unittest.TestCase):
    def test_two_profiles_of_one_wedding_count_once(self):
        _, out = run('H1\t1:1:AAAA-001\tVilla\t1805-05-02\tmatrimonio\t\tindice\n'
                     'H1\t1:1:AAAA-002\tvilla\t1805-05-02\tMatrimonio\t\tindice\n')
        assert 'hipotesis\t2 clues, 1 acts' in out

    def test_another_folio_is_another_act(self):
        _, out = run('H1\ta\tVilla\t1805-05-02\tmatrimonio\t12\tacta\n'
                     'H1\tb\tVilla\t1805-05-02\tmatrimonio\t13\tacta\n')
        assert 'corroborada' in out and '2 acts, 2 checked' in out

    def test_index_only_group_is_not_proven(self):
        _, out = run('H1\ta\tVilla\t1805-05-02\tmatrimonio\t\tindice\n'
                     'H1\tb\tVilla\t1810-01-01\tbautismo\t\tindice\n')
        assert 'hipotesis' in out and out.count('independencia no comprobada') == 2

    def test_index_cards_with_folios_are_not_checked(self):
        _, out = run('H1\ta\tVilla\t1805-05-02\tmatrimonio\t12\tindice\n'
                     'H1\tb\tVilla\t1810-01-01\tbautismo\t14\tindice\n')
        assert 'hipotesis' in out and '0 checked' in out

    def test_the_same_day_in_other_formats_is_one_act(self):
        _, out = run('H1\ta\tVilla\t1805-05-02\tmatrimonio\t\tacta\n'
                     'H1\tb\tVilla\t2 May 1805\tmatrimonio\t\tacta\n'
                     'H1\tc\tVilla\t2 mayo 1805\tmatrimonio\t\tacta\n'
                     'H1\td\tVilla\t02/05/1805\tmatrimonio\t\tacta\n')
        assert 'hipotesis' in out and '4 clues, 1 acts' in out

    def test_place_marks_and_tipo_words_do_not_split_an_act(self):
        _, out = run('H1\ta\tSaint-Arnoult\t1805-05-02\tmatrimonio\t\tacta\n'
                     'H1\tb\tsaint arnoult\t1805-05-02\tBoda\t\tacta\n')
        assert '2 clues, 1 acts' in out

    def test_an_unreadable_date_or_empty_field_is_never_grouped_or_counted(self):
        _, out = run('H1\ta\tVilla\tcirca 1805\tmatrimonio\t\tacta\n'
                     'H1\tb\tVilla\tcirca 1805\tmatrimonio\t\tacta\n'
                     'H1\tc\t\t1805-05-02\tmatrimonio\t\tacta\n')
        assert '3 acts, 0 checked' in out and out.count('revisar a mano') == 3

    def test_a_row_that_bridges_two_groups_joins_them(self):
        _, out = run('H1\ta\tVilla\t1805-05-02\tmatrimonio\t12\tacta\n'
                     'H1\tb\tVilla\t1805-05-02\tmatrimonio\t\tindice\n'
                     'H1\tc\tVilla\t1805-05-02\tmatrimonio\t12\tacta\n')
        assert '3 clues, 1 acts' in out

    def test_two_checked_acts_corroborate_and_one_does_not(self):
        _, out = run('H1\ta\tVilla\t1805-05-02\tmatrimonio\t12\tacta\n'
                     'H1\tb\tVilla\t1810-01-01\tbautismo\t\tacta\n'
                     'H2\tc\tVilla\t1812-01-01\tbautismo\t\tacta\n')
        assert 'H1\tcorroborada' in out and 'H2\thipotesis' in out

    def test_json_and_bad_input(self):
        code, out = run('H1\ta\tVilla\t1805-01-01\tmatrimonio\t\tacta\n', '--json')
        assert code == 0 and '"checked": 1' in out
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'c.tsv')
            open(path, 'w').write('hypothesis\tark\n')
            with contextlib.redirect_stderr(io.StringIO()):
                assert I.main(['--clues', path]) == 2


if __name__ == '__main__':
    unittest.main()
