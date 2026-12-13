import datetime, io, os, stat, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch
import gwt_tablon as tablon
from gwt_tablon import main

def run(argv):
    out = io.StringIO()
    with redirect_stderr(io.StringIO()), redirect_stdout(out):
        code = main(argv)
    return code, out.getvalue()

def run_err(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stderr(err), redirect_stdout(out):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()

class Tablon(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix='.tsv', delete=False)
        self.tmp.close()
        os.unlink(self.tmp.name)
    def tearDown(self):
        for path in (self.tmp.name, self.tmp.name + '.lock'):
            if os.path.exists(path):
                os.unlink(path)
    def apuntar(self, rama, estado, agente='ana', nota=''):
        argv = ['apuntar', self.tmp.name, '--agente', agente, '--rama', rama, '--estado', estado]
        if nota:
            argv += ['--nota', nota]
        return run(argv)

    def test_apuntar_y_leer(self):
        code, _ = self.apuntar('pueblo-inventado', 'ocupado', nota='leyendo bautismos 1780-90')
        self.assertEqual(code, 0)
        code, out = run(['leer', self.tmp.name])
        self.assertEqual(code, 0)
        self.assertIn('pueblo-inventado\tocupado\tana\t', out)
        self.assertIn('leyendo bautismos 1780-90', out)
    def test_last_row_wins(self):
        self.apuntar('pueblo-inventado', 'ocupado')
        self.apuntar('pueblo-inventado', 'leido')
        _, out = run(['leer', self.tmp.name])
        self.assertIn('pueblo-inventado\tleido\t', out)
        self.assertNotIn('pueblo-inventado\tocupado\t', out)
        self.assertEqual(out.count('pueblo-inventado'), 1)
    def test_rama_filter(self):
        self.apuntar('a', 'ocupado')
        self.apuntar('b', 'libre')
        _, out = run(['leer', self.tmp.name, '--rama', 'b'])
        self.assertIn('b\tlibre', out)
        self.assertNotIn('a\tocupado', out)
    def test_bad_estado(self):
        code, _ = self.apuntar('x', 'ausente')
        self.assertEqual(code, 2)
        self.assertFalse(os.path.exists(self.tmp.name))
    def test_missing_agente(self):
        code, _ = run(['apuntar', self.tmp.name, '--agente', '', '--rama', 'x', '--estado', 'libre'])
        self.assertEqual(code, 2)
    def test_missing_file_reads_empty(self):
        code, out = run(['leer', self.tmp.name])
        self.assertEqual((code, out), (0, ''))
    def test_missing_file_warns_on_stderr(self):
        code, out, err = run_err(['leer', self.tmp.name])
        self.assertEqual((code, out), (0, ''))
        self.assertIn('no board yet', err)
    def test_help_mentions_the_no_shared_disk_loop(self):
        code, out, _ = run_err([])
        self.assertEqual(code, 0)
        self.assertIn('nuevas', out)
    def test_tabs_and_newlines_cleaned(self):
        self.apuntar('a\tb', 'ocupado', nota='uno\ndos')
        _, out = run(['leer', self.tmp.name])
        self.assertIn('a b\tocupado', out)
        self.assertIn('uno dos', out)
    def test_utc_timestamp_without_offset_and_cr_in_note(self):
        with open(self.tmp.name, 'w', encoding='utf-8') as f:
            f.write('2000-01-01T00:00:00\ta\tbranch\tocupado\told\n')
        self.apuntar('other', 'leido', nota='first\rsecond')
        code, out = run(['leer', self.tmp.name])
        self.assertEqual(code, 0)
        self.assertIn('ocupado?', out)
        self.assertIn('first second', out)

    def test_unknown_command(self):
        code, _ = run(['borrar', self.tmp.name])
        self.assertEqual(code, 2)
    def test_help(self):
        code, _ = run([])
        self.assertEqual(code, 0)
    def test_row_without_note_reads(self):
        with open(self.tmp.name, 'w', encoding='utf-8') as fh:
            fh.write('2026-01-01T00:00:00Z\tana\tpueblo-inventado\tocupado\n')
        code, out = run(['leer', self.tmp.name, '--caduca-minutos', '999999999'])
        self.assertEqual(code, 0)
        self.assertIn('pueblo-inventado\tocupado\tana', out)
    def test_abiertos_skips_busy_branches(self):
        self.apuntar('cerrada', 'ocupado')
        self.apuntar('abierta', 'libre')
        _, out = run(['leer', self.tmp.name, '--abiertos', '--caduca-minutos', '999999999'])
        self.assertIn('abierta', out)
        self.assertNotIn('cerrada', out)
    def test_a_stale_busy_row_prints_ocupado_questioned(self):
        old_hora = (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=2)).strftime('%Y-%m-%dT%H:%M:%SZ')
        with open(self.tmp.name, 'w', encoding='utf-8') as fh:
            fh.write(f'{old_hora}\tana\tcolgada\tocupado\n')
        _, out = run(['leer', self.tmp.name])
        self.assertIn('colgada\tocupado?\tana', out)
    def test_a_fresh_busy_row_is_not_stale(self):
        self.apuntar('fresca', 'ocupado')
        _, out = run(['leer', self.tmp.name])
        self.assertIn('fresca\tocupado\t', out)
    def test_empty_rama_refused(self):
        code, _ = run(['apuntar', self.tmp.name, '--agente', 'ana', '--rama', ' ', '--estado', 'libre'])
        self.assertEqual(code, 2)
        self.assertFalse(open(self.tmp.name).read() if os.path.exists(self.tmp.name) else False)
    def test_env_var(self):
        self.apuntar('x', 'ocupado')
        old = os.environ.get('GWT_TABLON')
        os.environ['GWT_TABLON'] = self.tmp.name
        try:
            _, out = run(['leer'])
        finally:
            del os.environ['GWT_TABLON']
            if old is not None:
                os.environ['GWT_TABLON'] = old
        self.assertIn('x\tocupado', out)

def board(rows):
    path = os.path.join(tempfile.mkdtemp(), 'b.tsv')
    with open(path, 'w', encoding='utf-8') as fh:
        fh.write(''.join('\t'.join(r) + '\n' for r in rows))
    return path

A1 = ('2026-01-01T10:00:00Z', 'ana', 'libro-1', 'ocupado', 'leyendo')
A2 = ('2026-01-01T12:00:00Z', 'ana', 'libro-1', 'leido', 'im.1-9')
B1 = ('2026-01-01T11:00:00Z', 'beto', 'libro-2', 'ocupado', '')
B2 = ('2026-01-01T09:00:00Z', 'beto', 'libro-3', 'libre')

class Fusion(unittest.TestCase):
    def test_merge_orders_by_hora_and_drops_identical_rows(self):
        one, two = board([A2, A1]), board([B1, A1, B2])
        code, out, _ = run_err(['fusionar', one, two])
        self.assertEqual(code, 0)
        lines = out.splitlines()
        self.assertEqual([ln.split('\t')[0] for ln in lines], [B2[0], A1[0], B1[0], A2[0]])
        self.assertEqual(len(lines), 4)

    def test_last_row_of_a_branch_wins_after_merging(self):
        one, two = board([A1]), board([A2])
        out_path = os.path.join(tempfile.mkdtemp(), 'm.tsv')
        code, _, err = run_err(['fusionar', two, one, '--salida', out_path])
        self.assertEqual(code, 0)
        self.assertIn('2 rows in', err)
        _, out = run(['leer', out_path])
        self.assertEqual(out.strip(), 'libro-1\tleido\tana\t2026-01-01T12:00:00Z\tim.1-9')

    def test_equal_horas_keep_the_order_of_the_files(self):
        late_a = ('2026-01-01T10:00:00Z', 'ana', 'x', 'ocupado', '')
        late_b = ('2026-01-01T10:00:00Z', 'beto', 'x', 'libre', '')
        _, out, _ = run_err(['fusionar', board([late_a]), board([late_b])])
        self.assertEqual([ln.split('\t')[1] for ln in out.splitlines()], ['ana', 'beto'])

    def test_a_short_row_is_left_out_and_said(self):
        bad = board([A1, ('solo', 'dos')])
        code, out, err = run_err(['fusionar', bad, board([B1])])
        self.assertEqual(code, 0)
        self.assertEqual(len(out.splitlines()), 2)
        self.assertIn('1 rows with fewer than 4 columns', err)

    def test_merge_needs_two_boards_that_exist(self):
        self.assertEqual(run_err(['fusionar', board([A1])])[0], 2)
        self.assertEqual(run_err(['fusionar', board([A1]), '/nonexistent/x.tsv'])[0], 2)

    def test_nuevas_prints_only_rows_the_base_lacks(self):
        mine, base = board([A1, A2, B1]), board([A1])
        _, out, _ = run_err(['nuevas', mine, '--base', base])
        self.assertEqual([ln.split('\t')[0] for ln in out.splitlines()], [A2[0], B1[0]])
        self.assertEqual(run_err(['nuevas', mine])[0], 2)

    def test_resumen_counts_by_last_state_and_lists_the_busy(self):
        path = board([A1, A2, B1, B2])
        _, out, _ = run_err(['resumen', path])
        lines = out.splitlines()
        self.assertEqual(lines[0], 'ocupado: 1\tleido: 1\tlibre: 1')
        self.assertEqual(lines[1:], ['ocupado\tlibro-2\tbeto\t' + B1[0]])

    def test_resumen_of_a_missing_board_is_all_zero(self):
        _, out, _ = run_err(['resumen', '/nonexistent/x.tsv'])
        self.assertEqual(out.strip(), 'ocupado: 0\tleido: 0\tlibre: 0')
    def test_quick_updates_of_one_branch_all_survive_a_merge(self):
        path = board([])
        stamp = datetime.datetime(2026, 1, 1, 10, 0, 0, tzinfo=datetime.timezone.utc)
        ticks = [stamp + datetime.timedelta(microseconds=n) for n in range(3)]

        class Clock(datetime.datetime):
            @classmethod
            def now(cls, tz=None):
                return ticks.pop(0)

        with patch.object(tablon.datetime, 'datetime', Clock):
            for estado in ('ocupado', 'libre', 'ocupado'):
                run(['apuntar', path, '--agente', 'ana', '--rama', 'x', '--estado', estado])
        _, out, _ = run_err(['fusionar', path, board([])])
        self.assertEqual([ln.split('\t')[3] for ln in out.splitlines()], ['ocupado', 'libre', 'ocupado'])

    def test_apuntar_ends_an_unterminated_last_row_first(self):
        path = board([])
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write('\t'.join(A1))  # no final newline
        run(['apuntar', path, '--agente', 'ana', '--rama', 'libro-1', '--estado', 'leido'])
        rows = [ln.split('\t') for ln in open(path, encoding='utf-8').read().splitlines()]
        self.assertEqual([len(r) for r in rows], [5, 5])
        self.assertEqual(run(['leer', path])[1].split('\t')[1], 'leido')

    def test_fractional_seconds_sort_in_time(self):
        late = ('2026-01-01T10:00:00.500000Z', 'ana', 'x', 'libre', '')
        early = ('2026-01-01T10:00:00Z', 'ana', 'x', 'ocupado', '')
        _, out, _ = run_err(['fusionar', board([late]), board([early])])
        self.assertEqual([ln.split('\t')[3] for ln in out.splitlines()], ['ocupado', 'libre'])

    def test_a_failed_salida_keeps_the_board_it_would_replace(self):
        one, two = board([A1]), board([B1])
        before = open(one, encoding='utf-8').read()
        with patch.object(tablon.os, 'replace', side_effect=OSError('invented: disk full')):
            code, _, _ = run_err(['fusionar', one, two, '--salida', one])
        self.assertEqual(code, 2)
        self.assertEqual(open(one, encoding='utf-8').read(), before)
        self.assertEqual([n for n in os.listdir(os.path.dirname(one)) if n.startswith('.gwt-tablon-')], [])
        self.assertEqual(run_err(['fusionar', one, two, '--salida', one])[0], 0)
        self.assertEqual(len(open(one, encoding='utf-8').read().splitlines()), 2)

    def test_a_salida_keeps_the_mode_of_the_board_it_replaces_or_is_not_written(self):
        one, two = board([A1]), board([B1])
        os.chmod(one, 0o664)
        self.assertEqual(run_err(['fusionar', one, two, '--salida', one])[0], 0)
        self.assertEqual(stat.S_IMODE(os.stat(one).st_mode), 0o664)
        before = open(one, encoding='utf-8').read()
        with patch.object(tablon.os, 'fchmod', side_effect=PermissionError('invented: mode not kept')):
            code, _, _ = run_err(['fusionar', one, board([B2]), '--salida', one])
        self.assertEqual(code, 2)
        self.assertEqual(open(one, encoding='utf-8').read(), before)
        self.assertEqual(stat.S_IMODE(os.stat(one).st_mode), 0o664)

    def test_apuntar_and_a_merge_into_the_board_hold_its_lock_while_they_touch_it(self):
        one, two = board([A1]), board([B1])
        held, real_open, real_replace = [], open, os.replace

        def probe():  # a second writer of the board would wait here
            with real_open(one + '.lock', 'a', encoding='utf-8') as other:
                try:
                    tablon.fcntl.flock(other, tablon.fcntl.LOCK_EX | tablon.fcntl.LOCK_NB)
                    held.append(False)
                except BlockingIOError:
                    held.append(True)

        def opening(path, *args, **kwargs):
            if path == one:
                probe()
            return real_open(path, *args, **kwargs)

        def replacing(src, dst):
            probe()
            return real_replace(src, dst)

        with patch.object(tablon, 'open', side_effect=opening, create=True), \
                patch.object(tablon.os, 'replace', side_effect=replacing):
            self.assertEqual(run_err(['fusionar', one, two, '--salida', one])[0], 0)
            self.assertEqual(held, [True, True])  # reading the board, then the rename over it
            self.assertEqual(run(['apuntar', one, '--agente', 'ana', '--rama', 'libro-9', '--estado', 'ocupado'])[0], 0)
        self.assertEqual(held, [True, True, True])
        self.assertEqual(len(open(one, encoding='utf-8').read().splitlines()), 3)

if __name__ == '__main__':
    unittest.main()
