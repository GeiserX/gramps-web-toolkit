import json, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from gwt_consulta import main
from test_gwt_consulta import event, person

DUMP = {'objects': {
    'people': [
        person('I1', 'h1', 'Ana', ['Demo'], events=['e1', 'e2'], parents=['f0']),
        person('I2', 'h2', 'Ana', ['Demo'], events=['e3']),
        person('I3', 'h3', 'Juan', ['Demo'], events=['e4'], families=['f0']),
        person('I4', 'h4', 'Lola', ['Demo'], events=['e5']),
        person('I5', 'h5', 'Lola', ['Demo'], events=['e5']),
    ],
    'families': [{'handle': 'f0', 'father_handle': 'h3', 'child_ref_list': [{'ref': 'h1'}]}],
    'events': [event('e1', 'Birth', 1800, place='p1'), event('e2', 'Death', 1860), event('e3', 'Birth', 1830),
               event('e4', 'Birth', 1770), event('e5', 'Birth', 1995)],
    'places': [{'handle': 'p1', 'name': {'value': 'Villa Demo'}}],
}}


class Homonyms(unittest.TestCase):
    def run_it(self, *extra):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d, 'd.json')
            path.write_text(json.dumps(DUMP))
            out = StringIO()
            with redirect_stdout(out), redirect_stderr(StringIO()):
                code = main(['--dump', str(path), *extra])
        return code, out.getvalue()

    def test_every_repeated_name_is_listed_with_its_anchors(self):
        code, out = self.run_it('--homonimos')
        self.assertEqual(code, 0)
        self.assertIn('Ana Demo: 2 persona(s)', out)
        self.assertIn('1800-1860\tVilla Demo\tpadres: I3 Juan Demo', out)
        self.assertNotIn('Juan Demo: ', out)

    def test_a_name_only_the_living_carry_is_not_printed(self):
        out = self.run_it('--homonimos')[1]
        self.assertNotIn('Lola', out)
        self.assertNotIn('I4', out)

    def test_a_living_namesake_shows_only_the_mark(self):
        out = self.run_it('--homonimos', 'lola demo')[1]
        self.assertIn('I4\t(posiblemente vivo)', out)
        self.assertNotIn('1995', out)

    def test_an_unknown_name_exits_1(self):
        self.assertEqual(self.run_it('--homonimos', 'Nadie')[0], 1)


if __name__ == '__main__':
    unittest.main()
