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


class SinEdad(Base):
    def seguir(self, body):
        return run(['seguir', self.census(body), '--anio', '1750', '--nombre', 'Bruno', '--nacido-esperado', '1740'])

    def test_an_undated_namesake_is_not_a_discard(self):
        code, out, err = self.seguir('1\tBruno Ficticio\thijo\t\n')
        self.assertEqual((code, out), (3, ''))
        self.assertIn('no quedan descartados', err)
        self.assertNotIn('Ficticio', err)

    def test_found_still_warns(self):
        code, _, err = self.seguir('1\tBruno Ficticio\thijo\t10\n2\tBruno Inventado\thijo\t\n')
        self.assertEqual(code, 0)
        self.assertIn('1 con ese nombre', err)

    def test_written_date_needs_no_age_and_dated_nonmatch_stays_one(self):
        path = self.census('1\tBruno Zorvalo\thijo\t\t1740\n', 'hogar\tnombre\trol\tedad\tnacido\n')
        base = ['seguir', path, '--anio', '1750', '--nombre', 'Bruno', '--nacido-esperado']
        self.assertEqual(run(base + ['1740'])[0], 0)
        self.assertEqual(run(base + ['1700']), (1, '', ''))
