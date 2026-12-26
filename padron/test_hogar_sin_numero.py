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


class SinHogar(Base):
    def test_blank_household_ids_do_not_make_a_family(self):
        path = self.census('\tAlda Ficticia\tcabeza\t40\n\tCora Inventada\tesposa\t38\n\tBruno Ficticio\thijo\t10\n')
        code, out, _ = run([path, '--anio', '1750'])
        self.assertEqual(out.count('hogar '), 3)
        self.assertNotIn('matrimonio', out)

    def test_missing_family_number_does_not_merge_a_hamlet(self):
        head = 'paraje\tnum_familia\tnombre\tapellido1\trol\tedad\n'
        path = self.census('Paraje Inventado\t\tAlda\tFicticia\tcabeza\t40\nParaje Inventado\t\tCora\tInventada\tesposa\t38\nParaje Inventado\t\tBruno\tFicticio\thijo\t10\n', head)
        code, out, _ = run([path, '--anio', '1750'])
        self.assertEqual(code, 0)
        self.assertNotIn('matrimonio', out)
        for name in ('Alda Ficticia', 'Cora Inventada', 'Bruno Ficticio'):
            self.assertIn(name, out)
        self.assertIn('paraje: Paraje Inventado', out)
