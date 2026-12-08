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


def seg(**over):
    row = {'cota': '3 E 99/12', 'segmento': 'vol. 2', 'ark': 'abc123xyz456', 'titulo': 'Baptemes, mariages, sepultures',
           'anios': [1680, 1699], 'vistas': 214}
    row.update(over)
    return row


class SegmentsTest(unittest.TestCase):
    def test_a_well_formed_registry_has_no_problems(self):
        rows = [seg(), seg(segmento='vol. 3', ark='def123xyz456', anios=[1700, 1712], serie_rango=[1680, 1750],
                           pieza_fecha='1705-03', ficha_hija=True)]
        self.assertEqual(A.check_segments(rows), [])

    def test_empty_or_not_a_list_is_refused(self):
        self.assertEqual(len(A.check_segments([])), 1)
        self.assertEqual(len(A.check_segments({'cota': 'x'})), 1)

    def test_missing_and_unknown_fields_are_named(self):
        row = seg(extra=1)
        del row['titulo']
        got = A.check_segments([row])
        self.assertIn('segment 1: missing titulo', got)
        self.assertIn('segment 1: unknown field extra', got)

    def test_blank_text_is_refused(self):
        self.assertEqual(len(A.check_segments([seg(cota='  ')])), 1)

    def test_ark_must_be_twelve_characters_exactly(self):
        for bad in ('abc123xyz45', 'abc123xyz4567', 'abc123xyz45!', 7):
            self.assertEqual(len(A.check_segments([seg(ark=bad)])), 1, bad)

    def test_the_same_ark_twice_is_flagged(self):
        got = A.check_segments([seg(), seg(segmento='vol. 3')])
        self.assertEqual(got, ['segment 2: ark abc123xyz456 is already segment 1'])

    def test_the_same_cota_and_segmento_twice_is_flagged(self):
        got = A.check_segments([seg(), seg(ark='def123xyz456')])
        self.assertEqual(got, ['segment 2: 3 E 99/12 / vol. 2 is already segment 1'])

    def test_year_ranges(self):
        for bad in ([1699, 1680], [1680], '1680-1699', [1680, '1699'], [999, 1000], [2000, 2101], [True, 2000]):
            self.assertEqual(len(A.check_segments([seg(anios=bad)])), 1, bad)
        self.assertEqual(A.check_segments([seg(anios=[1680, 1680])]), [])
        self.assertEqual(len(A.check_segments([seg(serie_rango=[1750, 1680])])), 1)

    def test_vistas_is_a_whole_number_of_at_least_one(self):
        for bad in (0, -3, 2.5, '214', True):
            self.assertEqual(len(A.check_segments([seg(vistas=bad)])), 1, bad)

    def test_pieza_fecha_forms_and_calendar(self):
        for ok in ('1705', '1705-03', '1705-03-31'):
            self.assertEqual(A.check_segments([seg(pieza_fecha=ok)]), [], ok)
        for bad in ('1705-00', '1705-13', '1705-03-00', '1705-03-32', '17050331', '05/03/1705', 1705):
            self.assertEqual(len(A.check_segments([seg(pieza_fecha=bad)])), 1, bad)

    def test_pieza_fecha_takes_ascii_digits_only(self):
        for bad in ('\u0661\u0667\u0660\u0665', '1705-\u0660\u0663', '1705-03-\u0660\u0661'):
            self.assertEqual(len(A.check_segments([seg(pieza_fecha=bad)])), 1, bad)

    def test_pieza_fecha_must_be_a_real_calendar_day(self):
        for bad in ('1805-02-31', '1805-04-31', '1805-02-29', '1900-02-29'):
            self.assertEqual(len(A.check_segments([seg(pieza_fecha=bad)])), 1, bad)
        for ok in ('1804-02-29', '2000-02-29', '1805-02-28', '1805-04-30'):
            self.assertEqual(A.check_segments([seg(pieza_fecha=ok)]), [], ok)

    def test_pieza_fecha_stays_inside_the_series_range_ends_included(self):
        self.assertEqual(A.check_segments([seg(serie_rango=[1680, 1750], pieza_fecha='1680')]), [])
        self.assertEqual(A.check_segments([seg(serie_rango=[1680, 1750], pieza_fecha='1750-12-31')]), [])
        self.assertEqual(A.check_segments([seg(serie_rango=[1680, 1750], pieza_fecha='1751')]), ['segment 1: pieza_fecha is outside serie_rango'])
        self.assertEqual(A.check_segments([seg(serie_rango=[1680, 1750], pieza_fecha='1679')]), ['segment 1: pieza_fecha is outside serie_rango'])

    def test_ficha_hija_is_true_or_false(self):
        self.assertEqual(A.check_segments([seg(ficha_hija=False)]), [])
        for bad in ('true', 1, None):
            self.assertEqual(len(A.check_segments([seg(ficha_hija=bad)])), 1, bad)

    def test_command_exit_codes_and_output(self):
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            good, bad = os.path.join(d, 'g.json'), os.path.join(d, 'b.json')
            json.dump([seg()], open(good, 'w'))
            json.dump([seg(vistas=0)], open(bad, 'w'))
            self.assertEqual(run('segments', '--file', good)[:2], (0, 'ok\t1 segments\n'))
            code, out, _ = run('segments', '--file', bad)
            self.assertEqual((code, out), (1, 'segment 1: vistas must be a whole number of at least 1\n'))
            code, _, err = run('segments', '--file', os.path.join(d, 'none.json'))
            self.assertEqual(code, 2)
            self.assertIn('cannot read', err)


if __name__ == '__main__':
    unittest.main()
