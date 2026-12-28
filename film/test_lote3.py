import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import gwt_fulltext as F


class NegativeCaution(unittest.TestCase):
    def run_it(self, name, content, *argv):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d, name)
            path.write_text(content, encoding='utf-8')
            err = io.StringIO()
            with redirect_stdout(io.StringIO()), redirect_stderr(err):
                code = F.main([argv[0], *argv[1:], str(path)])
        return code, err.getvalue()

    def test_an_empty_scan_prints_the_caution(self):
        code, err = self.run_it('t.txt', 'nada aqui\n', 'scan', '--name', 'Zzyzx')
        self.assertEqual(code, 1)
        self.assertIn('no hit is not absence', err)

    def test_an_empty_transcript_prints_the_caution(self):
        data = json.dumps({'stuff': {'regions': []}})
        code, err = self.run_it('r.json', data, 'transcript')
        self.assertEqual(code, 1)
        self.assertIn('no hit is not absence', err)

    def test_a_hit_prints_none(self):
        self.assertNotIn('not absence', self.run_it('t.txt', 'Zzyzx\n', 'scan', '--name', 'Zzyzx')[1])


if __name__ == '__main__':
    unittest.main()
