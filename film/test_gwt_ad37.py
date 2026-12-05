"""gwt-ad37: addresses and crop boxes. Every ark and uuid is invented."""
import io
import os
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwt_ad37 as A

ARK = 'abc123xyz456'
UUID = '01234567-89ab-cdef-0123-456789abcdef'


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = A.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class AddressTest(unittest.TestCase):
    def test_register_page(self):
        self.assertEqual(A.register_url(ARK), 'https://archives.touraine.fr/ark:/37621/abc123xyz456')

    def test_list_address(self):
        self.assertEqual(A.list_url(ARK, 400), 'https://archives.touraine.fr/visualizer/api?arkName=abc123xyz456&start=0&end=400&group=0')

    def test_image_address(self):
        self.assertEqual(A.image_url(UUID), 'https://archives.touraine.fr/images/' + UUID + '.jpg')

    def test_short_ark_refused(self):
        with self.assertRaises(ValueError):
            A.register_url('abc123')

    def test_ark_with_a_symbol_refused(self):
        with self.assertRaises(ValueError):
            A.register_url('abc123xyz45/')

    def test_long_ark_refused(self):
        with self.assertRaises(ValueError):
            A.list_url(ARK + 'x', 10)

    def test_count_below_one_refused(self):
        with self.assertRaises(ValueError):
            A.list_url(ARK, 0)

    def test_uuid_with_a_path_refused(self):
        with self.assertRaises(ValueError):
            A.image_url('../' + UUID)

    def test_uuid_trailing_text_refused(self):
        with self.assertRaises(ValueError):
            A.image_url(UUID + 'x')


class HalvesTest(unittest.TestCase):
    def test_two_pages_and_scale(self):
        got = A.halves(3000, 1950, 1500)
        self.assertEqual(got['left'], (0, 0, 1500, 1950))
        self.assertEqual(got['right'], (1500, 0, 3000, 1950))
        self.assertEqual(got['size'], (1500, 1950))

    def test_odd_width_loses_no_column(self):
        got = A.halves(3001, 100, 1500)
        self.assertEqual(got['left'][2], got['right'][0])
        self.assertEqual(got['right'][2], 3001)

    def test_height_scales_with_the_page_not_the_double_page(self):
        self.assertEqual(A.halves(3000, 1000, 750)['size'], (750, 500))

    def test_zero_width_refused(self):
        with self.assertRaises(ValueError):
            A.halves(1, 100, 1500)

    def test_zero_height_refused(self):
        with self.assertRaises(ValueError):
            A.halves(3000, 0, 1500)

    def test_zero_target_refused(self):
        with self.assertRaises(ValueError):
            A.halves(3000, 100, 0)


class ScanTest(unittest.TestCase):
    def test_probes_every_nth_up_to_the_last_index(self):
        got = A.scan(630, 100, 5000, 3500, 12)
        self.assertEqual(got['probes'], [0, 100, 200, 300, 400, 500, 600])
        self.assertEqual(got['strip'], (0, 0, 5000, 420))

    def test_a_probe_lands_on_the_last_index_when_it_divides_evenly(self):
        self.assertEqual(A.scan(200, 100, 3000, 1950, 12)['probes'][-1], 200)

    def test_a_tiny_strip_still_cuts_a_row(self):
        self.assertEqual(A.scan(10, 5, 3000, 4, 12)['strip'][3], 1)

    def test_every_zero_refused(self):
        with self.assertRaises(ValueError):
            A.scan(630, 0, 3000, 1950, 12)

    def test_strip_zero_and_over_a_hundred_refused(self):
        for strip in (0, 101):
            with self.assertRaises(ValueError):
                A.scan(630, 100, 3000, 1950, strip)

    def test_count_zero_refused(self):
        with self.assertRaises(ValueError):
            A.scan(0, 100, 3000, 1950, 12)


class CliTest(unittest.TestCase):
    def test_register(self):
        self.assertEqual(run('register', '--ark', ARK)[1].strip(), A.register_url(ARK))

    def test_list_default_count_is_400(self):
        self.assertIn('end=400', run('list', '--ark', ARK)[1])

    def test_image(self):
        self.assertEqual(run('image', '--uuid', UUID)[1].strip(), A.image_url(UUID))

    def test_halves_lines(self):
        code, out, _ = run('halves', '--width', '3000', '--height', '1950')
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines(), ['left\t0 0 1500 1950', 'right\t1500 0 3000 1950', 'size\t1500 1950'])

    def test_scan_lines(self):
        code, out, _ = run('scan', '--count', '630', '--every', '100', '--width', '5000', '--height', '3500')
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines(), ['probes\t0 100 200 300 400 500 600', 'strip\t0 0 5000 420'])

    def test_scan_bad_strip_exits_2(self):
        code, _, err = run('scan', '--count', '630', '--every', '100', '--width', '5000', '--height', '3500', '--strip', '0')
        self.assertEqual(code, 2)
        self.assertIn('percentage', err)

    def test_bad_ark_exits_2(self):
        code, _, err = run('register', '--ark', 'x')
        self.assertEqual(code, 2)
        self.assertIn('12 letters', err)


if __name__ == '__main__':
    unittest.main()
