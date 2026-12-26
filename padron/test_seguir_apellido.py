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


class Apellido(Base):
    def seguir(self, apellido):
        path = self.census('1\tBruno Ficticiano\thijo\t10\n2\tBruno Ficti Inventado\thijo\t10\n3\tBruno Dela-Nada\thijo\t10\n')
        return run(['seguir', path, '--anio', '1750', '--nombre', 'Bruno', '--apellido', apellido, '--nacido-esperado', '1740'])

    def test_whole_words_only(self):
        code, out, _ = self.seguir('Ficti')
        self.assertIn('hogar 2', out)
        self.assertNotIn('hogar 1', out)

    def test_the_given_name_is_not_a_surname(self):
        self.assertEqual(self.seguir('Bruno')[0], 1)

    def test_compound_and_hyphenated(self):
        self.assertIn('hogar 3', self.seguir('dela nada')[1])
        self.assertIn('hogar 3', self.seguir('Nada')[1])

    def test_murcia_uses_literal_surname_fields(self):
        path = self.census('1\tBruno Zorvalo\tDela-Nada\tQuirell\thijo\t10\n',
                           'num_familia\tnombre\tapellido1\tapellido2\trol\tedad\n')
        cmd = ['seguir', path, '--anio', '1750', '--nombre', 'Bruno', '--nacido-esperado', '1740', '--apellido']
        for wanted, code in [('Zorvalo', 1), ('Dela Nada', 0), ('Quirell', 0), ('Nada Quirell', 1)]:
            self.assertEqual(run(cmd + [wanted])[0], code, wanted)

    def test_hyphenated_given_name_is_removed_before_surname_tokenization(self):
        path = self.census('1\tMaría-José Zorvalo-Quirell\thijo\t10\n')
        cmd = ['seguir', path, '--anio', '1750', '--nombre', 'María-José', '--nacido-esperado', '1740', '--apellido']
        self.assertEqual(run(cmd + ['José'])[0], 1)
        self.assertEqual(run(cmd + ['Zorvalo Quirell'])[0], 0)

    def test_transcribed_punctuation_separates_but_does_not_shorten_surname_words(self):
        path = self.census('1\tAlda Niebla, Luna\thijo\t10\n')
        cmd = ['seguir', path, '--anio', '1750', '--nombre', 'Alda', '--nacido-esperado', '1740', '--apellido']
        for wanted, code in [('Niebla', 0), ('NIEBLA, Luna', 0), ('Luna', 0), ('Nieb', 1), ('Nieblares', 1)]:
            self.assertEqual(run(cmd + [wanted])[0], code, wanted)
