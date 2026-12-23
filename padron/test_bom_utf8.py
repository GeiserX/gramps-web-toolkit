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


class Bom(Base):
    def test_a_bom_is_not_part_of_the_first_column(self):
        for head in ('', '# nota inventada\n'):
            path = self.write('p.tsv', '\ufeff' + head + 'hogar\tnombre\trol\tedad\n1\tAlda Ficticia\tcabeza\t40\n')
            code, out, err = run([path, '--anio', '1750'])
            self.assertEqual(code, 0, err)
            self.assertIn('Alda Ficticia', out)
