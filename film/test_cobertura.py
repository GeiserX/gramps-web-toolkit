"""gwt-fulltext cobertura: how far a negative reaches. Invented words and references."""
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

import gwt_fulltext as T


class Cobertura(unittest.TestCase):
    def test_missing_images_and_noise_words(self):
        with tempfile.TemporaryDirectory() as d:
            answer, arkmap = os.path.join(d, 'r.json'), os.path.join(d, 'm.tsv')
            entries = [{'id': f'ark:/1/DEMO-{n}', 'content': {'textDocument': f'cura Zorvalo parroco palabra{"abc"[n]}'}}
                       for n in range(3)]
            json.dump({'entries': entries}, open(answer, 'w'))
            with open(arkmap, 'w') as fh:
                fh.write('image\treference\n' + ''.join(f'{n + 1}\tark:/1/DEMO-{n}\n' for n in range(5)))
            out = io.StringIO()
            with redirect_stdout(out), redirect_stderr(io.StringIO()):
                self.assertEqual(T.main(['cobertura', answer, '--arkmap', arkmap]), 0)
                self.assertEqual(T.main(['cobertura', answer]), 2)
                self.assertEqual(T.main(['cobertura', answer, '--total', '2']), 2)
            self.assertIn('3 of 5 images', out.getvalue())
            self.assertIn('not in the answer: 2 images', out.getvalue())
            self.assertIn('ruido: cura, parroco, zorvalo', out.getvalue())


if __name__ == '__main__':
    unittest.main()
