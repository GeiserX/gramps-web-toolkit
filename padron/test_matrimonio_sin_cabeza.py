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


class SinCabeza(Base):
    def test_a_spouse_is_never_reported_as_her_own_husband(self):
        path = self.census('1\tCora Inventada\tesposa\t38\n1\tBruno Ficticio\thijo\t10\n')
        code, out, _ = run([path, '--anio', '1750', '--json'])
        self.assertNotIn('matrimonio', json.loads(out)['hogares'][0])

    def test_ambiguous_or_unnamed_roles_do_not_confirm_a_couple(self):
        head, wife, child = '1\tAlda Zorvalo\tcabeza\t35\n', '1\tDina Zorvalo\tesposa\t32\n', '1\tTilo Zorvalo\thijo\t4\n'
        for body in (head + head + wife + child, head + wife + wife + child,
                     head + '1\t\tesposa\t32\n' + child, '1\t\tcabeza\t35\n' + wife + child):
            with self.subTest(body=body):
                code, out, _ = run([self.census(body), '--anio', '1750', '--json'])
                self.assertEqual(code, 0)
                self.assertNotIn('matrimonio', json.loads(out)['hogares'][0])
        code, out, _ = run([self.census(head + wife + child), '--anio', '1750', '--json'])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)['hogares'][0]['matrimonio']['novio'], 'Alda Zorvalo')

    def test_placeholders_are_not_names_for_a_marriage_lead(self):
        for role in ('cabeza', 'esposa'):
            for marker in ('?', 'No consta', 'N. N.', 'Alda?', 'ídem', '123'):
                with self.subTest(role=role, marker=marker):
                    head = marker if role == 'cabeza' else 'Alda Zorvalo'
                    spouse = marker if role == 'esposa' else 'Dina Zorvalo'
                    path = self.census(f'1\t{head}\tcabeza\t35\n1\t{spouse}\tesposa\t32\n1\tTilo Zorvalo\thijo\t10\n')
                    code, out, _ = run([path, '--anio', '1750', '--json'])
                    self.assertEqual(code, 0)
                    self.assertNotIn('matrimonio', json.loads(out)['hogares'][0])

    def test_an_actual_sheet_candidate_is_never_emitted_for_uncertain_roles(self):
        hoja = self.write('hojas.tsv', 'imagen\tacta\tfecha\tnovio\tpadres_novio\tnovia\tpadres_novia\n'
                          '15\t8\t1735-02-03\tAlda Zorvalo\t\tDina Quirell\t\n')
        for spouse in ('sin identificar', 'no legible', 'id.', 'no identificada',
                       'sin determinar', 'Dina Quirell'):
            with self.subTest(spouse=spouse):
                path = self.census(f'1\tAlda Zorvalo\tcabeza\t35\n1\t{spouse}\tesposa\t32\n1\tTilo Zorvalo\thijo\t10\n')
                args = [path, '--anio', '1750', '--hojas', hoja]
                code, out, _ = run(args + ['--json'])
                self.assertEqual(code, 0)
                household = json.loads(out)['hogares'][0]
                if spouse == 'Dina Quirell':
                    self.assertEqual(household['matrimonio']['ventana'], [1733, 1738])
                    self.assertEqual([c['acta'] for c in household['matrimonio']['candidatos']], ['8'])
                    self.assertIn('acta 8', run(args)[1])
                else:
                    self.assertNotIn('matrimonio', household)
                    self.assertNotIn('acta 8', run(args)[1])
