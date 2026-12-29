import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import gwt_viewmap as V


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.sheet = str(Path(self.dir.name, 's.tsv'))

    def run_it(self, command, *extra):
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            code = V.main([command, '--hoja', self.sheet, '--libro', 'DEMO', *map(str, extra)])
        return code, out.getvalue().strip()


class Folios(Base):
    def anchor(self, vue, folio, lado='v', caras=2):
        return self.run_it('folio-alta', '--vue', vue, '--folio', folio, '--lado', lado, '--caras', caras)[0]

    def test_between_two_anchors_that_agree_both_ways(self):
        self.anchor(3, 1)
        self.anchor(9, 7)
        self.assertEqual(self.run_it('folio', '--vue', 5), (0, '3v 4r'))
        self.assertEqual(self.run_it('vista', '--folio', 4, '--lado', 'r'), (0, '5'))
        self.assertEqual(self.run_it('vista', '--folio', 3, '--lado', 'v'), (0, '5'))

    def test_one_side_is_not_confirmed(self):
        self.anchor(3, 1)
        code, out = self.run_it('folio', '--vue', 5)
        self.assertEqual(code, 1)
        self.assertIn('sin confirmar', out)

    def test_anchors_that_disagree_give_no_answer(self):
        self.anchor(3, 1)
        self.anchor(9, 8)
        self.assertEqual(self.run_it('folio', '--vue', 5), (1, ''))

    def test_faces_per_view_cannot_change_inside_a_book(self):
        self.anchor(3, 1)
        self.assertEqual(self.anchor(4, 2, caras=1), 2)


class Turns(Base):
    def test_a_view_wins_over_the_whole_unit(self):
        self.run_it('giro', '--vue', 'todas', '--grados', 180)
        self.run_it('giro', '--vue', 14, '--grados', 0)
        self.assertEqual(self.run_it('giro', '--vue', 14), (0, '0'))
        self.assertEqual(self.run_it('giro', '--vue', 15), (0, '180'))


class Start(Base):
    def test_halving_reaches_the_first_view_of_the_book(self):
        args = ('--film', 'DEMO-F', '--total', 200)
        opened = []
        code, out = self.run_it('corte', *args)
        while code == 1:
            vue = int(out.split()[-1])
            opened.append(vue)
            code, out = self.run_it('corte', *args, '--vue', vue, '--lado', 'dentro' if vue >= 137 else 'antes')
        self.assertEqual(out, 'it starts at vue 137')
        self.assertLessEqual(len(opened), 9)

    def test_contradictions_and_a_book_that_is_not_there(self):
        args = ('--film', 'DEMO-F')
        self.run_it('corte', *args, '--vue', 10, '--lado', 'dentro')
        err = io.StringIO()
        with redirect_stdout(io.StringIO()), redirect_stderr(err):
            V.main(['corte', '--hoja', self.sheet, '--libro', 'DEMO', *args, '--vue', '20', '--lado', 'antes'])
        self.assertIn('they contradict each other', err.getvalue())
        Path(self.sheet).unlink()
        self.assertEqual(self.run_it('corte', *args, '--total', 5, '--vue', 5, '--lado', 'antes'), (1, ''))


if __name__ == '__main__':
    unittest.main()
