import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout

import gwt_ad37 as A

UUID = '01234567-89ab-cdef-0123-456789abcdef'


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = A.main(['crop-js', '--uuid', UUID, *argv])
    return code, out.getvalue(), err.getvalue()


class CropJs(unittest.TestCase):
    def test_the_script_checks_the_origin_and_says_a_dead_session(self):
        code, out, _ = run('--region', '0,0,0.5,1', '--scale', '2')
        self.assertEqual(code, 0)
        self.assertIn('location.origin !== CFG.host', out)
        self.assertIn('not a missing image', out)
        cfg = json.loads(out.split('const CFG = ')[1].split(';\n')[0])
        self.assertEqual((cfg['max'], cfg['region'], cfg['url']), (5800, [0, 0, 0.5, 1], A.image_url(UUID)))

    def test_above_the_cap_it_refuses_and_names_the_largest_scale(self):
        code, out, err = run('--region', '0,0,1,1', '--scale', '2', '--width', '3000')
        self.assertEqual((code, out), (2, ''))
        self.assertIn('1.933', err)
        self.assertEqual(run('--region', '0,0,1,1', '--scale', '1.933', '--width', '3000')[0], 0)

    def test_a_region_outside_the_image_is_refused(self):
        for bad in ('0.6,0,0.5,1', '0,0,0,1', 'a,b,c,d', '0,0,1'):
            self.assertEqual(run('--region', bad)[0], 2, bad)


if __name__ == '__main__':
    unittest.main()
