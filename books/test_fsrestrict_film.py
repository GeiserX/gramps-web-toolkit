import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import gwt_fsrestrict as R


class Film(unittest.TestCase):
    def test_a_film_or_dgs_number_answers_before_opening(self):
        with tempfile.TemporaryDirectory() as d:
            reg = str(Path(d, 'r.csv'))
            with redirect_stdout(io.StringIO()):
                for film, dgs, access in (('000000042', '000000043', 'restringido'), ('7', '8', 'abierto')):
                    R.main(['apuntar', '--registro', reg, '--pueblo', 'Villa Demo', '--parroquia', 'Demo', '--tipo',
                            'Bautismos', '--anos', '1700-1750', '--pelicula', film, '--dgs', dgs, '--acceso', access])
            for asked, code, lines in (('42', 1, 1), ('000000043', 1, 1), ('7', 0, 1), ('999', 0, 0)):
                out = io.StringIO()
                with redirect_stdout(out):
                    self.assertEqual(R.main(['--registro', reg, '--film', asked]), code, asked)
                self.assertEqual(len(out.getvalue().splitlines()), lines, asked)


if __name__ == '__main__':
    unittest.main()
