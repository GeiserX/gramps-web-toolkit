import io, os, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
from gwt_tablon import main

def run(argv):
    out = io.StringIO()
    with redirect_stderr(io.StringIO()), redirect_stdout(out):
        code = main(argv)
    return code, out.getvalue()

class Tablon(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.NamedTemporaryFile(suffix='.tsv', delete=False)
        self.tmp.close()
        os.unlink(self.tmp.name)
    def tearDown(self):
        if os.path.exists(self.tmp.name):
            os.unlink(self.tmp.name)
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
    def test_tabs_and_newlines_cleaned(self):
        self.apuntar('a\tb', 'ocupado', nota='uno\ndos')
        _, out = run(['leer', self.tmp.name])
        self.assertIn('a b\tocupado', out)
        self.assertIn('uno dos', out)
    def test_unknown_command(self):
        code, _ = run(['borrar', self.tmp.name])
        self.assertEqual(code, 2)
    def test_help(self):
        code, _ = run([])
        self.assertEqual(code, 0)
    def test_row_without_note_reads(self):
        with open(self.tmp.name, 'w', encoding='utf-8') as fh:
            fh.write('2026-01-01T00:00:00Z\tana\tpueblo-inventado\tocupado\n')
        code, out = run(['leer', self.tmp.name])
        self.assertEqual(code, 0)
        self.assertIn('pueblo-inventado\tocupado\tana', out)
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

if __name__ == '__main__':
    unittest.main()
