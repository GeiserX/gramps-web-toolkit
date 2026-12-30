import datetime, io, os, subprocess, sys, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwt_ledger as L

CLI = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'gwt-ledger')


def run(*argv):
    out = io.StringIO()
    with redirect_stdout(out):
        code = L.main(list(argv))
    return code, out.getvalue()


DIARIO = ('person_key\tperson_label\tsource\tquery\tdate\tresult\tevidence\tagent\tnext_date\tcontrol\n'
          'P1\tAna Zorvalo\tbeniel-bautismos-1793-1798\tAna Zorvalo 1795\t1795-06-17\tnone\tvista 87\tlane-a\t'
          '1799-01-01\t\n'
          'P1\tAna Zorvalo\tad41-209-2\tZorvalo\t1699-07-17\thit\tv0164\tlane-b\t\t\n'
          'P2\tPedro Zorvalo\tad37-vernou\tMorier\t1700-01-18\tpartial\tv0012\tlane-c\t1701-01-01\t\n'
          'P3\tMaria Zorvalo\tmurcia-santa-maria\tZorvalo 1798\t1798-11-30\tnone\tvista 195\tlane-a\t\t\n')


class SplitTest(unittest.TestCase):
    """`gwt-ledger split`: one file per front, an index, a state sheet per front, and an `otros` file so no line
    is lost. The diary is read and never written."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.diary = os.path.join(self.dir.name, 'diario.tsv')
        self.out = os.path.join(self.dir.name, 'frentes')
        with open(self.diary, 'w', encoding='utf-8') as f:
            f.write(DIARIO)

    def tearDown(self):
        self.dir.cleanup()

    def run_err(self, *argv):
        """Exit code and both streams: a refusal writes to stderr."""
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = L.main(list(argv))
        return code, out.getvalue() + err.getvalue()

    def split(self, *extra):
        return run('split', self.diary, '--frente', 'beniel=beniel', '--frente', 'ad41=ad41',
                   '--frente', 'ad37=ad37', '--frente', 'murcia=murcia', '--out', self.out, *extra)

    def read(self, name):
        with open(os.path.join(self.out, name), encoding='utf-8') as f:
            return f.read()

    def test_one_file_per_front_with_its_header_and_its_rows(self):
        code, out = self.split()
        self.assertEqual(code, 0, out)
        beniel = self.read('beniel.tsv').splitlines()
        self.assertEqual(beniel[0].split('\t')[:3], ['person_key', 'person_label', 'source'])
        self.assertEqual(len(beniel), 2)
        self.assertIn('beniel-bautismos-1793-1798', beniel[1])
        self.assertNotIn('ad41', beniel[1])
        self.assertEqual(len(self.read('ad37.tsv').splitlines()), 2)

    def test_the_index_says_how_many_lines_and_where_each_front_starts_and_ends(self):
        self.split()
        index = [l.split('\t') for l in self.read('indice.tsv').splitlines()]
        self.assertEqual(index[0], ['frente', 'filas', 'primera_linea', 'ultima_linea', 'fichero'])
        rows = {r[0]: r for r in index[1:]}
        self.assertEqual(rows['beniel'][1:], ['1', '2', '2', 'beniel.tsv'])   # row 1 is the header
        self.assertEqual(rows['ad41'][2:4], ['3', '3'])
        self.assertEqual(rows['otros'][1], '0')

    def test_the_state_sheet_carries_the_last_row_of_each_front(self):
        self.split()
        estado = [l.split('\t') for l in self.read('estado.tsv').splitlines()]
        self.assertEqual(estado[0], ['frente', 'filas', 'primera_fecha', 'ultima_fecha', 'ultimo_libro',
                                     'ultima_busqueda', 'ultimo_resultado', 'siguiente'])
        ad37 = {r[0]: r for r in estado[1:]}['ad37']
        self.assertEqual(ad37[4:], ['ad37-vernou', 'Morier', 'partial', '1701-01-01'])

    def test_a_line_no_front_claims_is_kept_in_otros_and_nothing_is_lost(self):
        with open(self.diary, 'a', encoding='utf-8') as f:
            f.write('P9\tOtra\tdesconocido\tx\t\t\t\t\t\t\n')
        code, _out = self.split()
        self.assertEqual(code, 0)
        otros = self.read('otros.tsv').splitlines()
        self.assertEqual(len(otros), 2)
        self.assertIn('desconocido', otros[1])
        total = sum(len(self.read('%s.tsv' % n).splitlines()) - 1 for n in ('beniel', 'ad41', 'ad37', 'murcia'))
        with open(self.diary, encoding='utf-8') as f:
            rows = len([l for l in f.read().splitlines() if l.strip()]) - 1     # the header is not a row
        self.assertEqual(total + len(otros) - 1, rows)

    def test_the_first_front_that_matches_wins(self):
        # both patterns match the ad41 row; the first front named takes it, the second keeps the ad37 row
        code, _out = run('split', self.diary, '--frente', 'primero=ad41', '--frente', 'segundo=ad',
                         '--out', self.out)
        self.assertEqual(code, 0)
        primero = self.read('primero.tsv').splitlines()
        self.assertEqual(len(primero), 2)
        self.assertIn('ad41-209-2', primero[1])
        segundo = self.read('segundo.tsv').splitlines()
        self.assertEqual(len(segundo), 2)
        self.assertIn('ad37-vernou', segundo[1])

    def test_a_front_with_no_line_stops_with_one_and_still_writes_the_rest(self):
        code, out = run('split', self.diary, '--frente', 'beniel=beniel', '--frente', 'mallorca=palma',
                        '--out', self.out)
        self.assertEqual(code, 1)
        self.assertIn('mallorca', out)
        self.assertEqual(len(self.read('beniel.tsv').splitlines()), 2)
        self.assertEqual(len(self.read('otros.tsv').splitlines()), 4)     # header and the three unclaimed rows

    def test_a_front_that_is_not_nombre_patron_is_refused_and_nothing_is_written(self):
        code, _out = run('split', self.diary, '--frente', 'beniel', '--out', self.out)
        self.assertEqual(code, 2)
        self.assertFalse(os.path.exists(self.out))

    def test_the_diary_is_never_written(self):
        before = open(self.diary, 'rb').read()
        self.split()
        self.assertEqual(open(self.diary, 'rb').read(), before)
        code, _out = run('split', self.diary, '--frente', 'todo=.', '--out', self.dir.name)
        self.assertEqual(code, 0)
        self.assertEqual(open(self.diary, 'rb').read(), before)           # still the same bytes

    def test_a_front_named_like_one_of_the_split_files_is_refused(self):
        for name in ('otros', 'indice', 'estado'):
            code, _out = run('split', self.diary, '--frente', '%s=beniel' % name, '--out', self.out)
            self.assertEqual(code, 2, name)
            self.assertFalse(os.path.exists(self.out))

    def test_two_fronts_with_the_same_name_are_refused(self):
        code, _out = run('split', self.diary, '--frente', 'beniel=a', '--frente', 'beniel=b', '--out', self.out)
        self.assertEqual(code, 2)
        self.assertFalse(os.path.exists(self.out))

    def test_an_empty_pattern_is_refused(self):
        code, _out = run('split', self.diary, '--frente', 'beniel=', '--out', self.out)
        self.assertEqual(code, 2)
        self.assertFalse(os.path.exists(self.out))

    def test_a_symlinked_output_file_cannot_write_over_the_diary(self):
        os.makedirs(self.out)
        os.symlink(self.diary, os.path.join(self.out, 'beniel.tsv'))
        before = open(self.diary, 'rb').read()
        code, _out = run('split', self.diary, '--frente', 'beniel=beniel', '--out', self.out)
        self.assertEqual(code, 2)
        self.assertEqual(open(self.diary, 'rb').read(), before)

    def test_an_output_file_that_is_the_diary_by_name_is_refused(self):
        code, _out = run('split', self.diary, '--frente', 'diario=beniel', '--out', self.dir.name)
        self.assertEqual(code, 2)
        self.assertEqual(len(open(self.diary, encoding='utf-8').read().splitlines()), 5)

    def test_a_tabbed_diary_without_a_header_is_refused_instead_of_losing_its_first_row(self):
        with open(self.diary, 'w', encoding='utf-8') as f:
            f.write('P1\tAna Zorvalo\tbeniel-bautismos\tAna 1795\nP2\tPedro\tad41-209-2\tZorvalo\n')
        code, out = self.run_err('split', self.diary, '--frente', 'beniel=beniel', '--out', self.out)
        self.assertEqual(code, 2)
        self.assertIn('header', out)
        self.assertFalse(os.path.exists(self.out))

    def test_a_form_feed_inside_a_row_does_not_split_it(self):
        with open(self.diary, 'w', encoding='utf-8') as f:
            f.write('person_key\tsource\tquery\nP1\tbeniel-bautismos\tAna\x0cZorvalo\n')
        code, _out = run('split', self.diary, '--frente', 'beniel=beniel', '--out', self.out)
        self.assertEqual(code, 0)
        self.assertEqual(len(self.read('beniel.tsv').split('\n')[:-1]), 2)   # the form feed stays inside its row

    def test_a_diary_that_is_not_utf8_is_a_clean_refusal(self):
        with open(self.diary, 'wb') as f:
            f.write(b'person_key\tsource\tquery\nP1\tbeniel\tAna \xff\n')
        code, out = self.run_err('split', self.diary, '--frente', 'beniel=beniel', '--out', self.out)
        self.assertEqual(code, 2)
        self.assertIn('UTF-8', out)
        self.assertFalse(os.path.exists(self.out))

    def test_a_column_the_diary_does_not_have_warns_and_matches_the_whole_line(self):
        err = io.StringIO()
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = L.main(['split', self.diary, '--frente', 'beniel=beniel', '--columna', 'sorce',
                           '--out', self.out])
        self.assertEqual(code, 0)
        self.assertIn('no \'sorce\' column', err.getvalue())
        self.assertEqual(len(self.read('beniel.tsv').splitlines()), 2)

    def test_a_column_that_the_diary_does_not_have_matches_the_whole_line(self):
        with open(self.diary, 'w', encoding='utf-8') as f:
            f.write('linea suelta de Beniel\nlinea suelta de AD41\n')
        code, _out = run('split', self.diary, '--frente', 'beniel=beniel', '--frente', 'ad41=ad41',
                         '--out', self.out)
        self.assertEqual(code, 0)
        self.assertEqual(self.read('beniel.tsv').splitlines(), ['linea suelta de Beniel'])


class LedgerTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, 'buscado.tsv')

    def tearDown(self):
        self.dir.cleanup()

    def add(self, person='Ana Velande Almarzo', source='FamilySearch', query='Ana Velande bautismo 1850-1860',
            result='none', agent='lane-1'):
        return run('--ledger', self.path, 'add', '--person', person, '--label', person, '--source', source,
                   '--query', query, '--result', result, '--agent', agent, '--control-ok', 'fixture-control')

    def test_normalize_strips_accents_and_punctuation(self):
        self.assertEqual(L.normalize('  Velándé, JOSÉ «Pepe»  1890-1900 '), 'velande jose pepe 1890 1900')
        self.assertEqual(L.key('José Pérez'), L.key('jose-perez'))

    def test_variantes_counts_hits_and_searches_per_query(self):
        self.assertEqual(self.add(person='Elena Quarvan Delmor', query='quarvan', result='none')[0], 0)
        self.assertEqual(self.add(person='Elena Quarvan Delmor', query='quarvan', result='hit',
                                  agent='lane-2')[0], 0)
        self.assertEqual(self.add(person='Elena Quarvan Delmor', query='quarban', result='none')[0], 0)
        self.assertEqual(self.add(person='Rosa Zorvel Harlo', query='quarvan', result='hit')[0], 0)
        code, out = run('--ledger', self.path, 'variantes', '--name', 'elena-quarvan-delmor')
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines(),
                         ['variant\thits\tsearches', 'quarvan\t1\t2', 'quarban\t0\t1'])

    def test_variantes_orders_by_hits_then_searches(self):
        self.assertEqual(self.add(person='Elena Quarvan Delmor', query='quarvan', result='hit')[0], 0)
        self.assertEqual(self.add(person='Elena Quarvan Delmor', query='quarban', result='none')[0], 0)
        self.assertEqual(self.add(person='Elena Quarvan Delmor', query='quarbon', result='none',
                                  agent='lane-2')[0], 0)
        self.assertEqual(self.add(person='Elena Quarvan Delmor', query='quarbon', result='hit')[0], 0)
        code, out = run('--ledger', self.path, 'variantes', '--name', 'Elena Quarvan Delmor')
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines(),
                         ['variant\thits\tsearches', 'quarbon\t1\t2', 'quarvan\t1\t1', 'quarban\t0\t1'])

    def test_variantes_refuses_a_name_that_normalizes_to_nothing(self):
        code, _ = run('--ledger', self.path, 'variantes', '--name', '...')
        self.assertEqual(code, 2)

    def test_check_on_empty_ledger_says_not_done(self):
        code, out = run('--ledger', self.path, 'check', '--person', 'x', '--query', 'anything')
        self.assertEqual((code, out), (1, ''))

    def test_add_then_check_exact_and_fuzzy(self):
        self.add()
        code, out = run('--ledger', self.path, 'check', '--person', 'ana-velande-almarzo',
                        '--source', 'familysearch', '--query', 'Ana Velande bautismo 1850-1860')
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith('1.00\tana-velande-almarzo\tAna Velande Almarzo\tfamilysearch\t'))
        # Reworded with accents and a different order still counts as done.
        code, _ = run('--ledger', self.path, 'check', '--person', 'Ana Velande Almarzo',
                      '--source', 'FamilySearch', '--query', 'bautismo de Ana Velándé, 1850-1860')
        self.assertEqual(code, 0)

    def test_check_is_scoped_by_person_and_source(self):
        self.add()
        self.assertEqual(run('--ledger', self.path, 'check', '--person', 'Luis Torma',
                             '--query', 'Ana Velande bautismo 1850-1860')[0], 1)
        self.assertEqual(run('--ledger', self.path, 'check', '--person', 'Ana Velande Almarzo', '--source',
                             'gaceta', '--query', 'Ana Velande bautismo 1850-1860')[0], 1)
        # A different search on the same person and source is not done.
        self.assertEqual(run('--ledger', self.path, 'check', '--person', 'Ana Velande Almarzo', '--source',
                             'familysearch', '--query', 'defunciones Almarzo 1900-1910 viuda')[0], 1)
        # Without --person, the check looks across everyone.
        self.assertEqual(run('--ledger', self.path, 'check', '--query', 'Ana Velande bautismo 1850 1860')[0], 0)

    def test_short_query_is_covered_by_a_longer_logged_one(self):
        self.add(query='Brenta del Campo bautismos 1801-1850 libro 3 Ana Velande hija de Pedro Velande y Juana Almarzo')
        code, _ = run('--ledger', self.path, 'check', '--person', 'Ana Velande Almarzo',
                      '--query', 'Brenta del Campo bautismos 1801-1850')
        self.assertEqual(code, 0)

    def test_a_different_name_after_a_shared_prefix_is_not_done(self):
        # Two searches of one archive catalogue share the long prefix and differ in one surname.
        # The old scoring matched them (4 of 5 words covered, character ratio over 0.8) and the
        # second search was skipped as already done.
        self.add(source='archive', query='Real Chancilleria de Granada: Velande Brenta')
        for q in ('Real Chancilleria de Granada: Almarzo', 'Real Chancilleria de Granada: Velande Campo',
                  'Ana Velande bautismo 1850-1870'):
            self.assertEqual(run('--ledger', self.path, 'check', '--person', 'Ana Velande Almarzo', '--source',
                                 'archive', '--query', q)[0], 1, q)
        # A typo or a dropped particle in the same search still counts as done.
        for q in ('Real Chancilleria Granada: Velande Brentba', 'real chancillería de granada velande brenta'):
            self.assertEqual(run('--ledger', self.path, 'check', '--person', 'Ana Velande Almarzo', '--source',
                                 'archive', '--query', q)[0], 0, q)

    def test_typo_rule_is_one_edit_and_spares_identifiers(self):
        self.assertTrue(L.words_covered({'velanda'}, {'velande'}))
        self.assertFalse(L.words_covered({'brentaa1'}, {'brenta1'}))
        self.assertFalse(L.words_covered({'a123456'}, {'a123457'}))
        self.assertFalse(L.words_covered({'velandexx'}, {'velande'}))
        # One logged word cannot cover two new ones.
        self.assertFalse(L.words_covered({'antonio', 'antonia'}, {'antonio'}))

    def test_tabs_and_newlines_in_values_cannot_break_the_file(self):
        self.add(query='line one\nline\ttwo')
        rows = L.read_rows(self.path)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['query'], 'line one line two')
        with open(self.path) as f:
            self.assertEqual(len(f.read().splitlines()), 2)

    def test_invalid_result_is_refused(self):
        with self.assertRaises(SystemExit), redirect_stdout(io.StringIO()):
            import contextlib
            with contextlib.redirect_stderr(io.StringIO()):
                self.add(result='maybe')
        self.assertFalse(os.path.exists(self.path))

    def test_list_and_stats(self):
        self.add()
        self.add(query='padron 1860', result='hit', agent='lane-2')
        self.add(person='Luis Torma', source='gaceta', query='edicto 1902', result='blocked')
        code, out = run('--ledger', self.path, 'list', '--person', 'ana velande almarzo')
        self.assertEqual((code, len(out.splitlines())), (0, 2))
        code, out = run('--ledger', self.path, 'stats')
        lines = out.splitlines()
        self.assertIn('rows\t3', lines)
        self.assertIn('persons\t2', lines)
        self.assertIn('result\tnone\t1', lines)
        self.assertIn('source\tfamilysearch\t2', lines)

    def test_concurrent_writers_lose_nothing(self):
        # 16 processes x 25 rows each, all appending at once through the CLI.
        n_proc, n_rows = 16, 25
        script = ('import sys; sys.path.insert(0, %r); import gwt_ledger as L\n'
                  'for i in range(%d): L.main(["--ledger", %r, "add", "--person", "p%%s" %% sys.argv[1], '
                  '"--source", "s", "--query", "q %%d " %% i + "x" * 500, "--result", "none"])'
                  % (os.path.dirname(L.__file__), n_rows, self.path))
        procs = [subprocess.Popen([sys.executable, '-c', script, str(k)]) for k in range(n_proc)]
        self.assertEqual([p.wait() for p in procs], [0] * n_proc)
        with open(self.path) as f:
            lines = f.read().splitlines()
        self.assertEqual(lines[0], '\t'.join(L.COLUMNS))
        self.assertEqual(len(lines), 1 + n_proc * n_rows)
        self.assertTrue(all(len(l.split('\t')) == len(L.COLUMNS) for l in lines))

    def test_ledger_dir_writes_one_file_per_lane_and_reads_them_all(self):
        self.add(query='Ana Velande defuncion 1890', agent='lane-old')  # the shared ledger from before
        lanes = os.path.join(self.dir.name, 'lanes')
        for agent, query in (('Lane A', 'Ana Velande bautismo 1850'), ('lane-b', 'Ana Velande boda 1875')):
            self.assertEqual(run('--ledger', self.path, '--ledger-dir', lanes, 'add', '--person', 'Ana Velande Almarzo',
                                 '--source', 'FamilySearch', '--query', query, '--result', 'none', '--control-ok', 'fixture-control', '--agent', agent)[0], 0)
        self.assertEqual(sorted(os.listdir(lanes)), ['lane-a.tsv', 'lane-a.tsv.lock',
                                                     'lane-b.tsv', 'lane-b.tsv.lock'])
        with open(self.path) as f:
            self.assertEqual(len(f.read().splitlines()), 2)  # the shared file got no new rows
        for query in ('Ana Velande bautismo 1850', 'Ana Velande boda 1875', 'Ana Velande defuncion 1890'):
            code, _ = run('--ledger', self.path, '--ledger-dir', lanes, 'check', '--person', 'Ana Velande Almarzo',
                          '--source', 'FamilySearch', '--query', query, '--any-result')
            self.assertEqual(code, 0, query)  # a row of lane A is seen from lane B, and the old ledger still counts
        self.assertIn('rows\t3', run('--ledger', self.path, '--ledger-dir', lanes, 'stats')[1])
        self.assertEqual(run('--ledger', self.path, 'check', '--person', 'Ana Velande Almarzo', '--source', 'FamilySearch',
                             '--query', 'Ana Velande boda 1875')[0], 1)  # without the dir, the lane files are not read

    def test_ledger_dir_add_needs_an_agent(self):
        err = io.StringIO()
        with redirect_stderr(err), self.assertRaises(SystemExit):
            run('--ledger', self.path, '--ledger-dir', self.dir.name, 'add', '--person', 'x', '--source', 's',
                '--query', 'q', '--result', 'none', '--control-ok', 'fixture-control', '--agent', '')
        self.assertIn('add needs --agent', err.getvalue())

    def test_cli_launcher(self):
        self.add()
        p = subprocess.run([sys.executable, CLI, '--ledger', self.path, 'check', '--query', 'ana velande bautismo 1850 1860'],
                           capture_output=True, text=True, check=False)
        self.assertEqual(p.returncode, 0, p.stderr)
        env = dict(os.environ, GWT_LEDGER=self.path)
        p = subprocess.run([sys.executable, CLI, 'stats'], capture_output=True, text=True, env=env, check=False)
        self.assertIn('rows\t1', p.stdout)

    def test_blocked_and_denied_rows_are_listed_but_not_done(self):
        # A search that never ran is not a negative: check prints the row and still answers "not done".
        for result in ('blocked', 'denied'):
            self.path = os.path.join(self.dir.name, result + '.tsv')
            self.add(person='Ana Velande', query='registro civil birth act', result=result)
            argv = ('--ledger', self.path, 'check', '--person', 'ana-velande', '--query', 'registro civil birth act')
            code, out = run(*argv)
            self.assertEqual(code, 1, result)
            self.assertIn(result, out)
            self.assertEqual(run(*argv, '--any-result'), (0, out))  # the old meaning: any matching row
            self.add(person='Ana Velande', query='registro civil birth act', result='none')
            self.assertEqual(run(*argv)[0], 0, result)

    def test_a_row_whose_next_date_has_arrived_is_not_done(self):
        for next_date, want in (('2000-01-01', 1), (datetime.date.today().isoformat(), 1), ('2999-01-01', 0)):
            self.path = os.path.join(self.dir.name, next_date + '.tsv')
            run('--ledger', self.path, 'add', '--person', 'ana', '--source', 'fs', '--query', 'q uno',
                '--result', 'none', '--control-ok', 'fixture-control', '--next-date', next_date)
            argv = ('--ledger', self.path, 'check', '--query', 'q uno')
            self.assertEqual(run(*argv)[0], want, next_date)
            self.assertEqual(run(*argv, '--any-result')[0], 0, next_date)

    def test_queries_in_other_scripts_keep_their_letters(self):
        self.assertEqual(L.normalize('Иван Петров, 1880'), 'иван петров 1880')
        self.assertEqual(L.normalize('Ørsted'), 'ørsted')
        self.assertEqual(L.normalize('Ἀλέξανδρος'), 'αλεξανδροσ')  # casefold folds the final sigma
        self.assertEqual(L.normalize('李 小龍'), '李 小龍')
        self.assertEqual(L.normalize('snake_case'), 'snake case')  # underscore stays a separator, as before
        run('--ledger', self.path, 'add', '--person', 'Hans Ørsted', '--source', 'kirkebog', '--query', 'Ørsted 1777',
            '--result', 'none', '--control-ok', 'fixture-control')
        row = L.read_rows(self.path)[0]
        self.assertEqual((row['person_key'], row['query']), ('hans-ørsted', 'ørsted 1777'))
        self.assertEqual(run('--ledger', self.path, 'check', '--person', 'Hans Ørsted', '--query', 'Ørsted 1777')[0], 0)

    def test_two_different_cyrillic_names_do_not_match(self):
        run('--ledger', self.path, 'add', '--person', 'Ivan Petrov', '--source', 'metryki',
            '--query', 'Иван Петров 1880', '--result', 'none', '--control-ok', 'fixture-control')
        self.assertEqual(L.read_rows(self.path)[0]['query'], 'иван петров 1880')
        self.assertEqual(run('--ledger', self.path, 'check', '--query', 'Мария Сидорова'), (1, ''))
        self.assertEqual(run('--ledger', self.path, 'check', '--query', 'Мария Сидорова 1880'), (1, ''))
        self.assertEqual(run('--ledger', self.path, 'check', '--query', 'Иван Петров 1880')[0], 0)

    def test_nothing_left_after_normalising_exits_2_never_a_wildcard(self):
        self.add()
        for argv in (('check', '--query', '!!! ...'), ('check', '--person', '«»', '--query', 'Ana Velande'),
                     ('list', '--person', '...'),
                     ('add', '--person', '?', '--source', 's', '--query', 'q', '--result', 'none', '--control-ok', 'fixture-control'),
                     ('add', '--person', 'x', '--source', 's', '--query', '—', '--result', 'none', '--control-ok', 'fixture-control')):
            err = io.StringIO()
            with self.assertRaises(SystemExit) as e, redirect_stderr(err):
                run('--ledger', self.path, *argv)
            self.assertEqual(e.exception.code, 2, argv)
            self.assertIn('nothing left to match after normalising', err.getvalue())
        self.assertEqual(len(L.read_rows(self.path)), 1)

    def test_legacy_ascii_rows_still_match(self):
        # Rows written by the old ASCII-only normalize: lowercase, no accents, words joined by single spaces.
        with open(self.path, 'w', encoding='utf-8') as f:
            f.write('\t'.join(L.COLUMNS) + '\n')
            f.write('jose-velande-dorvay\tJose\tfamilysearch\tvelande jose bautismo 1850 1860\t2026-01-01\tnone\t\ta1\t\n')
        for person, query in (('José Velándé Dorvay', 'Velándé, JOSÉ: bautismo 1850-1860'),
                              ('jose-velande-dorvay', 'bautismo de Jose Velande 1850 1860')):
            code, out = run('--ledger', self.path, 'check', '--person', person, '--source', 'FamilySearch',
                            '--query', query, '--any-result')
            self.assertEqual(code, 0, query)
        self.assertEqual(run('--ledger', self.path, 'check', '--exact', '--source', 'familysearch',
                             '--query', 'VELÁNDÉ José bautismo 1850/1860', '--any-result')[0], 0)

    def test_next_date_and_due(self):
        run('--ledger', self.path, 'add', '--person', 'x', '--source', 's', '--query', 'q one', '--result', 'denied',
            '--next-date', '2026-11-14')
        run('--ledger', self.path, 'add', '--person', 'y', '--source', 's', '--query', 'q two', '--result', 'none', '--control-ok', 'fixture-control')
        self.assertEqual(run('--ledger', self.path, 'due', '--on', '2026-11-13'), (0, ''))
        code, out = run('--ledger', self.path, 'due', '--on', '2026-11-14')
        self.assertEqual(code, 0)
        self.assertIn('q one', out)
        self.assertNotIn('q two', out)

    def test_bad_dates_are_refused(self):
        for argv in (('add', '--person', 'x', '--source', 's', '--query', 'q', '--result', 'denied',
                      '--next-date', '14/11/2026'), ('due', '--on', '2026-13-01')):
            with self.assertRaises(SystemExit) as e, redirect_stderr(io.StringIO()):
                run('--ledger', self.path, *argv)
            self.assertEqual(e.exception.code, 2)
        self.assertFalse(os.path.exists(self.path))

    def test_eight_column_ledger_reads_and_takes_new_rows_as_is(self):
        with open(self.path, 'w', encoding='utf-8') as f:
            f.write('\t'.join(L.COLUMNS[:-1]) + '\n')
            f.write('ana\tAna\tfs\told query here\t2026-01-01\tnone\t\ta1\n')
        run('--ledger', self.path, 'add', '--person', 'b', '--source', 's', '--query', 'new q', '--result', 'denied',
            '--next-date', '2026-12-01')
        rows = L.read_rows(self.path)
        self.assertEqual([(r['person_key'], r['next_date']) for r in rows], [('ana', ''), ('b', '2026-12-01')])
        self.assertIn('new q', run('--ledger', self.path, 'due', '--on', '2026-12-01')[1])
    def dated(self, date, result, query='Ana Velande bautismo 1850-1860', source='familysearch'):
        run('--ledger', self.path, 'add', '--person', 'ana', '--source', source, '--query', query,
            '--result', result, '--date', date)

    def test_equal_scores_list_the_newest_first(self):
        # An old `none` must not hide a newer `hit`: a caller that reads the first row reuses the newest.
        self.dated('2026-01-01', 'none')
        self.dated('2026-06-01', 'hit')
        self.dated('2026-03-01', 'partial')  # backfilled later, but older: the date wins over file order
        self.dated('2026-06-01', 'blocked')  # same day as the hit, logged after it
        code, out = run('--ledger', self.path, 'check', '--source', 'familysearch',
                        '--query', 'Ana Velande bautismo 1850-1860')
        self.assertEqual(code, 0)
        self.assertEqual([line.split('\t')[6] for line in out.splitlines()], ['blocked', 'hit', 'partial', 'unproven'])
        # A better score still comes first: a newer row that only matches with a typo goes last.
        self.dated('2027-01-01', 'hit', query='Ana Velande bautizmo 1850-1860')
        out = run('--ledger', self.path, 'check', '--query', 'Ana Velande bautismo 1850-1860')[1]
        self.assertEqual(out.splitlines()[-1].split('\t')[6], 'hit')
        self.assertEqual(out.splitlines()[0].split('\t')[6], 'blocked')

    def test_exact_needs_the_same_source_and_the_identical_query(self):
        self.dated('2026-01-01', 'none', query='Ana Velande bautismo 1850-1860 Almarzo')  # fuzzy match only
        self.dated('2026-01-02', 'none', source='gaceta')                             # other source
        self.dated('2026-01-03', 'hit', query='ANA Velándé, bautismo 1850 1860')        # same once normalized
        base = ('--ledger', self.path, 'check', '--source', 'FamilySearch', '--query', 'Ana Velande bautismo 1850-1860')
        self.assertEqual(len(run(*base)[1].splitlines()), 2)
        code, out = run(*base, '--exact', '--threshold', '0')
        self.assertEqual(code, 0)
        self.assertEqual([line.split('\t')[6] for line in out.splitlines()], ['hit'])
        # A reworded query is done for the fuzzy check, not for --exact.
        reworded = ('--ledger', self.path, 'check', '--source', 'familysearch', '--query', 'bautismo de Ana Velande 1850-1860')
        self.assertEqual(run(*reworded)[0], 0)
        self.assertEqual(run(*reworded, '--exact'), (1, ''))
        # --exact refuses to run without a source, so it can never match across sites.
        for src in ((), ('--source', ''), ('--source', '!!')):
            with self.assertRaises(SystemExit) as e, redirect_stderr(io.StringIO()):
                run('--ledger', self.path, 'check', *src, '--query', 'Ana Velande bautismo 1850-1860', '--exact')
            self.assertEqual(e.exception.code, 2)

    def test_an_unreadable_ledger_exits_2_not_1(self):
        with tempfile.TemporaryDirectory() as td:
            bad = os.path.join(td, 'buscado.tsv')
            os.mkdir(bad)  # exists, but cannot be read as a file
            for cmd in (['check', '--query', 'ana'], ['list', '--person', 'ana'], ['stats']):
                err = io.StringIO()
                with redirect_stderr(err):
                    code, _ = run('--ledger', bad, *cmd)
                self.assertEqual(code, 2, cmd)
                self.assertIn('cannot read the ledger', err.getvalue())
            with open(os.path.join(td, 'latin1.tsv'), 'wb') as f:
                f.write(b'ana\tAna\tfs\tana\t2026-01-01\tnone\t\xe9\n')
            with redirect_stderr(io.StringIO()):
                code, _ = run('--ledger', os.path.join(td, 'latin1.tsv'), 'check', '--query', 'ana')
            self.assertEqual(code, 2)

if __name__ == '__main__':
    unittest.main()


class FullTextNeverProvesANone(unittest.TestCase):
    """An OCR or full-text sweep that finds nothing says its text is missing the act, not that the act is not in the
    book: Beniel 1824 came back "not there" from a transcription sweep over a stretch that does hold the entry."""

    def test_a_fulltext_source_never_proves_a_none(self):
        self.assertEqual(L.proven('none', 'run-1', 'fulltext'), 'unproven',
                         'a control that the text search works says nothing about the register behind it')

    def test_an_image_source_with_a_control_still_proves_it(self):
        self.assertEqual(L.proven('none', 'run-1', 'image'), 'none')

    def test_no_control_is_unproven_whatever_the_kind(self):
        for kind in ('image', 'index', 'fulltext', ''):
            self.assertEqual(L.proven('none', '', kind), 'unproven')

    def test_a_hit_or_a_partial_is_untouched_by_the_kind(self):
        for result in ('hit', 'partial', 'blocked'):
            self.assertEqual(L.proven(result, 'run-1', 'fulltext'), result)

    def test_the_registry_says_the_fulltext_source_is_one(self):
        reg = L.load_registry()
        self.assertEqual(L.source_kind(reg, 'familysearch-fulltext'), 'fulltext')
        self.assertNotEqual(L.source_kind(reg, 'familysearch'), 'fulltext')


class FullTextThroughTheCommands(unittest.TestCase):
    """Web's two gaps on the full-text rule: the plain `add` has to pass the source's kind, and reading a stored row
    has to know it too, or a full-text `none` already in a ledger keeps counting as a proven negative."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, 'buscado.tsv')

    def tearDown(self):
        self.dir.cleanup()

    def add(self, source, result='none', control='fixture-control'):
        return run('--ledger', self.path, 'add', '--person', 'Ana Zorvalo', '--source', source,
                   '--query', 'ana zorvalo 1824', '--result', result, '--control-ok', control)

    def test_the_plain_add_stores_a_fulltext_none_as_unproven(self):
        code, _ = self.add('familysearch-fulltext')
        self.assertEqual(code, 0)
        self.assertEqual([r['result'] for r in L.read_rows(self.path)], ['unproven'],
                         'the control proves the text search works, not that the register lacks the act')

    def test_the_plain_add_still_proves_a_none_from_an_image_source(self):
        self.add('familysearch')
        self.assertEqual([r['result'] for r in L.read_rows(self.path)], ['none'])

    def test_a_stored_fulltext_none_reads_as_unproven_and_is_not_a_done_search(self):
        # una fila escrita antes del arreglo: texto completo, con su control, guardada como none
        with open(self.path, 'w', encoding='utf-8') as fh:
            fh.write('\t'.join(L.COLUMNS) + '\n')
            fh.write('ana-zorvalo\tAna Zorvalo\tfamilysearch-fulltext\tana zorvalo 1824\t2026-01-05\tnone\t\tlane-1\t\tfixture-control\n')
        self.assertEqual([r['result'] for r in L.read_rows(self.path)], ['unproven'])
        code, _ = run('--ledger', self.path, 'check', '--person', 'Ana Zorvalo',
                      '--source', 'familysearch-fulltext', '--query', 'ana zorvalo 1824')
        self.assertEqual(code, 1, 'a full-text none cannot make the search count as done')

    def test_a_stored_image_none_still_reads_as_proven(self):
        with open(self.path, 'w', encoding='utf-8') as fh:
            fh.write('\t'.join(L.COLUMNS) + '\n')
            fh.write('ana-zorvalo\tAna Zorvalo\tfamilysearch\tana zorvalo 1824\t2026-01-05\tnone\t\tlane-1\t\tfixture-control\n')
        self.assertEqual([r['result'] for r in L.read_rows(self.path)], ['none'])
