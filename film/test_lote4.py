import io
import unittest
from contextlib import redirect_stdout

from test_gwt_ad41 import MANIFEST, a, cli, payload
import gwt_film


class FilmLog(unittest.TestCase):
    def test_the_command_help_says_log_goes_either_side(self):
        out = io.StringIO()
        with redirect_stdout(out), self.assertRaises(SystemExit):
            gwt_film.main(['locate', '--help'])
        self.assertIn('accepted here or before the command', ' '.join(out.getvalue().split()))


class Halves(unittest.TestCase):
    def test_two_pages_cover_the_view_and_fit_one_request(self):
        for w, h in ((2700, 1900), (3000, 8000), (9001, 7003), (30000, 30000)):
            boxes = a.halves((w, h))
            for x, side in ((0, 'left'), (w // 2, 'right')):
                got = [tuple(map(int, box.split(','))) for box in boxes[side]]
                self.assertEqual(got[0][:2], (x, 0))
                self.assertEqual(sum(g[3] for g in got), h)
                self.assertTrue(all(g[2] * g[3] <= a.PIXEL_LIMIT for g in got))
                self.assertEqual(got[0][2], w // 2 if side == 'left' else w - w // 2)

    def test_the_command_downloads_no_image(self):
        code, out, err, calls, _ = cli(['halves', MANIFEST, '--vista', '1'], [payload()])
        self.assertEqual(code, 0, err)
        self.assertEqual(len(calls), 1)
        self.assertEqual(out['recortes'], {'left': ['0,0,1350,1900'], 'right': ['1350,0,1350,1900']})


if __name__ == '__main__':
    unittest.main()
