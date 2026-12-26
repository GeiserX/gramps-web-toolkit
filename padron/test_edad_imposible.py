import contextlib, io, json, os, subprocess, sys, tempfile, unittest
from gwt_padron import main


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stderr(err), contextlib.redirect_stdout(out):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()


class Base(unittest.TestCase):
    def write(self, name, data):
        if not hasattr(self, 'dir'):
            tmp = tempfile.TemporaryDirectory()
            self.addCleanup(tmp.cleanup)
            self.dir = tmp.name
        path = os.path.join(self.dir, name)
        with open(path, 'wb') as fh:
            fh.write(data if isinstance(data, bytes) else data.encode('utf-8'))
        return path

    def census(self, body, header='hogar\tnombre\trol\tedad\n'):
        return self.write('padron.tsv', header + body)


class Imposible(Base):
    def window(self, edad):
        path = self.census('1\tAlda Ficticia\tcabeza\t%s\n' % edad)
        return json.loads(run([path, '--anio', '1750', '--json'])[1])['hogares'][0]['miembros'][0]['nacimiento']

    def test_impossible_ages_give_no_window(self):
        for edad in ('-3', '131', '450'):
            self.assertIsNone(self.window(edad), edad)

    def test_limits_count(self):
        self.assertEqual(self.window('0'), [1749, 1751])
        self.assertEqual(self.window('120'), [1629, 1631])
        self.assertEqual(self.window('130'), [1619, 1621])

    def test_flags_impossible_age_without_losing_a_written_date(self):
        path = self.census('1\tAlda Zorvalo\tcabeza\t131\t1705\n', 'hogar\tnombre\trol\tedad\tnacido\n')
        code, out, _ = run([path, '--anio', '1750', '--json'])
        self.assertEqual(code, 0)
        plan = json.loads(out)['hogares'][0]['miembros'][0]['busqueda_actas']
        self.assertEqual(plan['aviso_edad'], 'edad-fuera-de-rango')
        self.assertEqual([(a['base'], a['fecha']) for a in plan['ventanas']], [('fecha-escrita', '1705')])
        self.assertIn('edad-fuera-de-rango', run([path, '--anio', '1750'])[1])

    def test_unreadable_age_has_no_impossible_integer_warning(self):
        path = self.census('1\tAlda Zorvalo\tcabeza\t?\n')
        code, out, _ = run([path, '--anio', '1750', '--json'])
        self.assertEqual(code, 0)
        self.assertNotIn('edad-fuera-de-rango', out)

    def test_unicode_and_out_of_bounds_window_keep_the_two_warnings_and_literal(self):
        for age in ('131', '１３１', '١٣١', '1_31'):
            with self.subTest(age=age):
                path = self.census(f'1\tAlda Zorvalo\tcabeza\t{age}\t1000\tVilla Zorvalo\n',
                                   'hogar\tnombre\trol\tedad\tnacido\tlugar_nacimiento\n')
                code, out, _ = run([path, '--anio', '1750', '--json'])
                self.assertEqual(code, 0)
                member = json.loads(out)['hogares'][0]['miembros'][0]
                self.assertIsNone(member['nacimiento'])
                self.assertEqual(member['candidatos'], [])
                self.assertEqual(member['busqueda_actas'], {'aviso': 'ventana-fuera-de-rango',
                    'aviso_edad': 'edad-fuera-de-rango', 'fecha_escrita': {'valor': '1000', 'precision': 'anio'}})
                _, text, _ = run([path, '--anio', '1750'])
                self.assertIn('fecha escrita: 1000', text)
                self.assertIn('edad-fuera-de-rango', text)
                self.assertNotIn('siguiente:', text)
