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


class Lactantes(Base):
    def window(self, edad):
        path = self.census('1\tBruno Ficticio\thijo\t%s\n' % edad)
        return json.loads(run([path, '--anio', '1750', '--json'])[1])['hogares'][0]['miembros'][0]['nacimiento']

    def test_under_one_year(self):
        for edad in ('6 meses', '1 mes', '15 días', '3 semanas'):
            self.assertEqual(self.window(edad), [1749, 1750], edad)

    def test_a_number_outside_its_unit_stays_unknown(self):
        for edad in ('30 meses', 'x meses', '2 lustros'):
            self.assertIsNone(self.window(edad), edad)

    def test_infant_units_keep_the_whole_window_and_reasonable_limits(self):
        for label in ('364 días', '52 semanas', '11 meses'):
            self.assertEqual(self.window(label), [1749, 1750])
        for label in ('365 días', '53 semanas', '12 meses', '-2 meses'):
            self.assertIsNone(self.window(label), label)
