import io, json, os, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout

import gwt_report as R

LEDGER_HEAD = 'person_key\tperson_label\tsource\tquery\tdate\tresult\tevidence\tagent\tnext_date\tcontrol\n'
COVERAGE_HEAD = 'rama\tlibro\tark_o_item\tvue_imagen\taños\tcomuna\thallazgo_o_vacio\tfecha\tagente\n'
CLUES_HEAD = 'person\tkind\tbook\tark\timage\tyear\tstate\tnote\tdate\tagent\n'

LEDGER_ROWS = [
    ('ana-example', 'Ana Example', 'familysearch', 'Santomera bautismos', '2026-12-03 10:11', 'hit', 'ark1', 'a1', '', ''),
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

    def test_one_report_for_the_day_in_spanish(self):
        code, out, _ = run(['daily', '--date', '2026-12-03', '--ledger', self.ledger,
                            '--coverage', self.coverage, '--clues', self.clues])
        self.assertEqual(code, 0)
        self.assertIn('Informe del 2026-12-03', out)
        self.assertIn('Búsquedas: 3 (1 hit, 1 none, 1 blocked)', out)
        self.assertIn('Ana Example — familysearch (Santomera bautismos)', out)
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

    def test_no_log_is_bad_input(self):
        code, _, _ = run(['daily', '--date', '2026-12-03'])
        self.assertEqual(code, 2)

    def test_a_missing_file_is_bad_input(self):
        code, _, _ = run(['daily', '--date', '2026-12-03', '--ledger', '/nonexistent/x.tsv'])
        self.assertEqual(code, 2)

    def test_a_bad_date_is_bad_input(self):
        code, _, _ = run(['daily', '--date', '03-12-2026', '--ledger', self.ledger])
        self.assertEqual(code, 2)


if __name__ == '__main__':
    unittest.main()
