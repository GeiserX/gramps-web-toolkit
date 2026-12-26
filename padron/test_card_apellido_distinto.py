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


CARDS = ('card\ttype\tgiven\tsurname\tdate_iso\n1\tbautismo\tBruno\tInventado\t1740-01-01\n'
         '2\tbautismo\tBruno\tFicticio\t1740-01-01\n3\tbautismo\tBruno\t\t1740-01-01\n')


class Apellidos(Base):
    def test_only_a_contradiction_is_flagged(self):
        args = [self.census('1\tBruno Ficticio\thijo\t10\n'), '--anio', '1750', '--cards', self.write('c.tsv', CARDS)]
        cands = json.loads(run(args + ['--json'])[1])['hogares'][0]['miembros'][0]['candidatos']
        self.assertEqual([c.get('apellido_difiere', False) for c in cands], [True, False, False])
        out = run(args)[1]
        self.assertEqual(out.count('apellido distinto'), 1)

    def test_murcia_second_given_name_does_not_cancel_the_warning(self):
        path = self.census('1\tBruno Inventado\tFicticio\tZorvalo\thijo\t10\n',
                           'num_familia\tnombre\tapellido1\tapellido2\trol\tedad\n')
        args = [path, '--anio', '1750', '--cards', self.write('c.tsv', CARDS), '--json']
        code, out, _ = run(args)
        self.assertEqual(code, 0)
        cands = json.loads(out)['hogares'][0]['miembros'][0]['candidatos']
        self.assertEqual([c.get('apellido_difiere', False) for c in cands], [True, False, False])

    def test_warns_for_real_mismatch_not_indeterminate_surnames_or_shared_particles(self):
        simple = self.census('1\tMaría-José de la Niebla\thijo\t10\n')
        murcia = self.write('murcia.tsv', 'num_familia\tnombre\tapellido1\tapellido2\trol\tedad\n'
                           '1\tMaría-José\tde la Niebla\t\thijo\t10\n')
        for path in (simple, murcia):
            cards = ['?', 'No consta', 'de la Luna', 'Niebla', 'José', 'de la', 'ídem fila anterior',
                     'id. familia anterior', 'igual que arriba', 'lo mismo que el anterior']
            acts = self.write('c.tsv', 'card\ttype\tgiven\tsurname\tdate_iso\n' + ''.join(
                              f'{i}\tbautismo\tMaría-José\t{surname}\t1740-01-01\n' for i, surname in enumerate(cards)))
            code, out, _ = run([path, '--anio', '1750', '--cards', acts, '--json'])
            self.assertEqual(code, 0)
            candidates = json.loads(out)['hogares'][0]['miembros'][0]['candidatos']
            self.assertEqual([c.get('apellido_difiere', False) for c in candidates], [False, False, True, False, True, False, False, False, False, False])
