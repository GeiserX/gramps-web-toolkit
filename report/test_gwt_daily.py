import io, json, os, subprocess, sys, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import gwt_report as R

LEDGER_HEAD = 'person_key\tperson_label\tsource\tquery\tdate\tresult\tevidence\tagent\tnext_date\tcontrol\n'
COVERAGE_HEAD = 'rama\tlibro\tark_o_item\tvue_imagen\taños\tcomuna\thallazgo_o_vacio\tfecha\tagente\n'
CLUES_HEAD = 'person\tkind\tbook\tark\timage\tyear\tstate\tnote\tdate\tagent\n'
QUEUE_HEAD = ('id\tperson_key\tperson_label\tkind\tsource\tquery\tpriority\tstatus\tlane\tclaimed_at\tdone_at\t'
              'result\tevidence\ttries\tnext_at\tnote\ttoken\tlease_until\tdedupe_key\n')

LEDGER_ROWS = [
    ('ana-example', 'Ana Example', 'familysearch', 'Villazul bautismos', '2026-12-03 10:11', 'hit', 'ark1', 'a1', '', ''),
    ('luis-sample', 'Luis Sample', 'gazeta', 'Villazul 1880', '2026-12-03', 'none', '', 'a1', '', ''),
    ('rosa-prueba', 'Rosa Prueba', 'bvph', 'Murcia 1870', '2026-12-03', 'blocked', '', 'a2', '', ''),
    ('old-person', 'Old Person', 'familysearch', 'ayer', '2026-12-02', 'hit', 'ark9', 'a1', '', ''),
]
COVERAGE_ROWS = [
    ('rama1', 'Bautismos Villaejemplo 1788-1799', 'arkA', '12', '1790', 'Villaejemplo', 'vacio', '2026-12-03', 'a1'),
    ('rama1', 'Bautismos Villaejemplo 1788-1799', 'arkA', '13', '1790', 'Villaejemplo', 'hallazgo', '2026-12-03', 'a1'),
    ('rama2', 'Matrimonios Villanueva 1800-1810', 'arkB', '40', '1805', 'Villanueva', 'vacio', '2026-12-02', 'a1'),
]
CLUES_ROWS = [
    ('Ana Example x Luis Sample', 'godfather', 'Libro Uno', 'arkA', '10', '1790', 'clue', '', '2026-12-01', 'a1'),
    ('Ana Example x Luis Sample', 'witness', 'Libro Uno', 'arkA', '20', '1791', 'clue', '', '2026-12-02', 'a1'),
    ('Ana Example x Luis Sample', 'godmother', 'Libro Uno', 'arkA', '30', '1792', 'clue', '', '2026-12-03', 'a1'),
    ('Rosa Prueba', 'marriage', 'Libro Dos', 'arkB', '5', '1801', 'clue', '', '2026-12-03', 'a2'),
    ('Sin Prisa', 'godfather', 'Libro Uno', 'arkA', '40', '1793', 'clue', '', '2026-12-03', 'a2'),
]
QUEUE_ROWS = [
    ('q1', 'ana-example', 'Ana Example', 'search', 'familysearch', 'Villazul bautismos', '100', 'open',
     '', '', '', '', '', '0', '2020-01-01T00:00:00Z', '', '', '', ''),
    ('q2', 'luis-sample', 'Luis Sample', 'sweep', 'ad37', 'Bautismos 1790', '50', 'open',
     '', '', '', '', '', '0', '', '', '', '', ''),
    ('q10', 'rosa-prueba', 'Rosa Prueba', 'sweep', 'bvph', 'Murcia 1870', '50', 'open',
     '', '', '', '', '', '0', '', '', '', '', ''),
    ('q11', 'cuarto-ejemplo', 'Cuarto Ejemplo', 'search', 'fs', 'equis', '10', 'open',
     '', '', '', '', '', '0', '', '', '', '', ''),
    ('q12', 'quinto-ejemplo', 'Quinto Ejemplo', 'search', 'fs', 'ygriega', '5', 'open',
     '', '', '', '', '', '0', '', '', '', '', ''),
    ('q13', 'sexto-ejemplo', 'Sexto Ejemplo', 'search', 'fs', 'zeta', '1', 'open',
     '', '', '', '', '', '0', '', '', '', '', ''),
    ('q3', 'futuro-ejemplo', 'Futuro Ejemplo', 'search', 'fs', 'manana', '900', 'open',
     '', '', '', '', '', '0', '2999-01-01', '', '', '', ''),
    ('q4', 'reclamada-ejemplo', 'Reclamada Ejemplo', 'search', 'fs', 'doble u', '80', 'claimed',
     'lane1', '2026-12-03', '', '', '', '1', '', '', 'tok', '2026-12-04', ''),
    ('q5', 'hecha-ejemplo', 'Hecha Ejemplo', 'search', 'fs', 'uve', '70', 'done',
     'lane1', '2026-12-02', '2026-12-02', 'hit', '', '1', '', '', '', '', ''),
]


def write(tmp, name, head, rows):
    p = os.path.join(tmp, name)
    with open(p, 'w', encoding='utf-8') as f:
        f.write(head)
        for r in rows:
            f.write('\t'.join(r) + '\n')
    return p


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = R.main(argv)
    return code, out.getvalue(), err.getvalue()


class Daily(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.mkdtemp()
        self.ledger = write(tmp, 'l.tsv', LEDGER_HEAD, LEDGER_ROWS)
        self.coverage = write(tmp, 'c.tsv', COVERAGE_HEAD, COVERAGE_ROWS)
        self.clues = write(tmp, 'k.tsv', CLUES_HEAD, CLUES_ROWS)
        self.queue = write(tmp, 'q.tsv', QUEUE_HEAD, QUEUE_ROWS)

    def test_one_report_for_the_day_in_spanish(self):
        code, out, _ = run(['daily', '--date', '2026-12-03', '--ledger', self.ledger,
                            '--coverage', self.coverage, '--clues', self.clues])
        self.assertEqual(code, 0)
        self.assertIn('Informe del 2026-12-03', out)
        self.assertIn('Búsquedas: 3 (1 hit, 1 none, 1 blocked)', out)
        self.assertIn('Ana Example — familysearch (Villazul bautismos)', out)
        self.assertNotIn('Old Person', out)
        self.assertIn('Lecturas: 2 imágenes en 1 libro', out)
        self.assertIn('Bautismos Villaejemplo 1788-1799 13 (Villaejemplo 1790)', out)
        self.assertIn('Indicios nuevos: 3', out)

    def test_a_datetime_row_belongs_to_its_day(self):
        code, out, _ = run(['daily', '--date', '2026-12-03', '--ledger', self.ledger])
        self.assertEqual(code, 0)
        self.assertIn('Búsquedas: 3', out)

    def test_the_threshold_alert_fires_the_day_it_is_reached(self):
        _, out, _ = run(['daily', '--date', '2026-12-03', '--clues', self.clues])
        self.assertIn('Ana Example x Luis Sample (3 apariciones)', out)
        self.assertIn('Rosa Prueba (marriage)', out)
        self.assertNotIn('Sin Prisa (', out)

    def test_an_old_alert_does_not_fire_again(self):
        _, out, _ = run(['daily', '--date', '2026-12-02', '--clues', self.clues])
        self.assertNotIn('Alertas', out)

    def test_reread_does_not_cross_threshold_again(self):
        with open(self.clues, 'a', encoding='utf-8') as stream:
            row = CLUES_ROWS[0][:-2] + ('2026-12-04', 'a2')
            stream.write('\t'.join(row) + '\n')
        code, out, _ = run(['daily', '--date', '2026-12-04', '--clues', self.clues, '--json'])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)['clues'], {'new': 1, 'alerts': []})

    def test_new_godmother_clue_on_counted_page_does_not_repeat_threshold(self):
        clues_cli = Path(__file__).resolve().parents[1] / 'novelty' / 'gwt_clues.py'
        with tempfile.TemporaryDirectory() as folder:
            clues = os.path.join(folder, 'clues.tsv')
            for day, kind, page in ((1, 'witness', 1), (2, 'witness', 2), (3, 'witness', 3), (4, 'godmother', 3)):
                result = subprocess.run([sys.executable, str(clues_cli), 'add', '--file', clues,
                    '--person', 'Fictional Label X', '--kind', kind, '--book', 'Book-X', '--ark', 'Source-X',
                    '--image', str(page), '--state', 'clue', '--date', f'2026-01-{day:02d}'],
                    capture_output=True, text=True, check=True)
                self.assertEqual(result.stdout.strip(), 'added')
            for day, expected in ((2, False), (3, True), (4, False)):
                args = ['daily', '--date', f'2026-01-{day:02d}', '--clues', clues]
                code, text, _ = run(args)
                json_code, output, _ = run([*args, '--json'])
                self.assertEqual((code, json_code), (0, 0))
                self.assertEqual('3 apariciones' in text, expected)
                self.assertEqual(json.loads(output)['clues'], {'new': 1, 'alerts': [
                    {'person': 'Fictional Label X', 'appearances': 3, 'kind': ''}] if expected else []})

    def test_reread_for_filtered_agent_not_credit_for_anothers_new_page(self):
        with open(self.clues, 'a', encoding='utf-8') as stream:
            row = CLUES_ROWS[0][:-2] + ('2026-12-03', 'a2')
            stream.write('\t'.join(row) + '\n')
        _, out, _ = run(['daily', '--date', '2026-12-03', '--clues', self.clues, '--agent', 'a2', '--json'])
        self.assertEqual([a['kind'] for a in json.loads(out)['clues']['alerts']], ['marriage'])

    def test_invalid_and_future_dates_do_not_help_cross_the_threshold(self):
        rows = [CLUES_ROWS[0][:-2] + ('', 'a1'), CLUES_ROWS[1][:-2] + ('2026-12-02suffix', 'a1'),
                CLUES_ROWS[2], CLUES_ROWS[0][:-2] + ('2026-12-04', 'a1')]
        with tempfile.TemporaryDirectory() as folder:
            clues = write(folder, 'clues.tsv', CLUES_HEAD, rows)
            code, out, _ = run(['daily', '--date', '2026-12-03', '--clues', clues, '--json'])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)['clues'], {'new': 1, 'alerts': []})

    def test_basic_iso_date_shape_is_not_a_written_calendar_date(self):
        rows = [CLUES_ROWS[1][:-2] + ('20261203', 'a1'), CLUES_ROWS[1][:-2] + ('2026-12-03', 'a1')]
        with tempfile.TemporaryDirectory() as folder:
            clues = write(folder, 'clues.tsv', CLUES_HEAD, rows)
            code, out, _ = run(['daily', '--date', '2026-12-03', '--clues', clues, '--json'])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)['clues'], {'new': 1, 'alerts': []})

    def test_row_with_impossible_date_warns_and_is_not_counted(self):
        rows = [CLUES_ROWS[1][:-2] + ('2026-02-30', 'a1'), CLUES_ROWS[1][:-2] + ('2026-12-03', 'a1')]
        with tempfile.TemporaryDirectory() as folder:
            clues = write(folder, 'clues.tsv', CLUES_HEAD, rows)
            code, out, err = run(['daily', '--date', '2026-12-03', '--clues', clues, '--json'])
        self.assertEqual(code, 0)
        self.assertIn("row 1: unusable date '2026-02-30'", err)
        self.assertEqual(json.loads(out)['clues'], {'new': 1, 'alerts': []})

    def test_iso_datetime_is_read_in_its_written_day(self):
        rows = [CLUES_ROWS[3][:-2] + ('2026-12-03T23:59:00-08:00', 'a2')]
        with tempfile.TemporaryDirectory() as folder:
            clues = write(folder, 'clues.tsv', CLUES_HEAD, rows)
            _, out, _ = run(['daily', '--date', '2026-12-03', '--clues', clues, '--json'])
        self.assertEqual(len(json.loads(out)['clues']['alerts']), 1)

    def test_agent_filter_keeps_one_agent(self):
        _, out, _ = run(['daily', '--date', '2026-12-03', '--ledger', self.ledger, '--agent', 'A2'])
        self.assertIn('Búsquedas: 1', out)
        self.assertNotIn('Ana Example', out)

    def test_a_day_with_no_activity_exits_1(self):
        code, out, _ = run(['daily', '--date', '2026-12-04', '--ledger', self.ledger,
                            '--coverage', self.coverage, '--clues', self.clues])
        self.assertEqual(code, 1)
        self.assertIn('Sin actividad el 2026-12-04.', out)

    def test_english_output(self):
        _, out, _ = run(['daily', '--date', '2026-12-03', '--coverage', self.coverage, '--lang', 'en'])
        self.assertIn('Report for 2026-12-03', out)
        self.assertIn('Readings: 2 images in 1 book', out)

    def test_json_output(self):
        code, out, _ = run(['daily', '--date', '2026-12-03', '--clues', self.clues, '--json'])
        data = json.loads(out)
        self.assertEqual(data['clues']['new'], 3)
        self.assertEqual(len(data['clues']['alerts']), 2)
        self.assertEqual(code, 0)

    def test_the_queue_state_joins_the_report(self):
        code, out, _ = run(['daily', '--date', '2026-12-03', '--ledger', self.ledger, '--queue', self.queue])
        self.assertEqual(code, 0)
        self.assertIn('Cola: 9 (7 open', out)
        self.assertIn('pendientes ahora: q1 Ana Example — familysearch (Villazul bautismos)', out)

    def test_only_open_tasks_due_now_are_listed(self):
        _, out, _ = run(['daily', '--date', '2026-12-03', '--queue', self.queue])
        self.assertIn('pendientes ahora: q1 ', out)
        self.assertNotIn('q3 ', out)
        self.assertNotIn('q4 ', out)
        self.assertNotIn('q5 ', out)

    def test_due_tasks_are_ordered_by_priority(self):
        _, out, _ = run(['daily', '--date', '2026-12-03', '--queue', self.queue])
        self.assertLess(out.index('pendientes ahora: q1 '), out.index('pendientes ahora: q2 '))
        self.assertLess(out.index('pendientes ahora: q2 '), out.index('pendientes ahora: q10 '))

    def test_the_text_lists_at_most_five_due_tasks(self):
        _, out, _ = run(['daily', '--date', '2026-12-03', '--queue', self.queue])
        self.assertIn('pendientes ahora: q12 ', out)
        self.assertNotIn('q13', out)

    def test_a_quiet_day_with_a_queue_still_reports(self):
        code, out, _ = run(['daily', '--date', '2026-12-04', '--queue', self.queue])
        self.assertEqual(code, 0)
        self.assertIn('Cola: 9', out)

    def test_queue_json(self):
        code, out, _ = run(['daily', '--date', '2026-12-03', '--queue', self.queue, '--json'])
        data = json.loads(out)
        self.assertEqual(data['queue']['by_status'], {'open': 7, 'claimed': 1, 'done': 1})
        self.assertEqual([d['id'] for d in data['queue']['due']], ['q1', 'q2', 'q10', 'q11', 'q12', 'q13'])
        self.assertEqual(code, 0)

    def test_english_queue_output(self):
        _, out, _ = run(['daily', '--date', '2026-12-03', '--queue', self.queue, '--lang', 'en'])
        self.assertIn('Queue: 9', out)
        self.assertIn('due: q1 ', out)

    def test_no_log_is_bad_input(self):
        code, _, _ = run(['daily', '--date', '2026-12-03'])
        self.assertEqual(code, 2)

    def test_a_missing_file_is_bad_input(self):
        code, _, _ = run(['daily', '--date', '2026-12-03', '--ledger', '/nonexistent/x.tsv'])
        self.assertEqual(code, 2)

    def test_a_bad_date_is_bad_input(self):
        code, _, _ = run(['daily', '--date', '03-12-2026', '--ledger', self.ledger])
        self.assertEqual(code, 2)

    def test_impossible_calendar_date_is_bad_input(self):
        code, out, _ = run(['daily', '--date', '2026-02-30', '--ledger', self.ledger, '--json'])
        self.assertEqual((code, out), (2, ''))


if __name__ == '__main__':
    unittest.main()
