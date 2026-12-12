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


def rows(*pairs):
    return [{'image': str(i), 'date': d} for i, d in pairs]


class GapsTest(unittest.TestCase):
    def gaps(self, *pairs, days=60):
        acts, problems = A.read_acts(rows(*pairs))
        self.assertEqual(problems, [])
        return A.find_gaps(acts, days)

    def test_exactly_the_limit_is_not_a_gap_one_day_more_is(self):
        self.assertEqual(self.gaps((10, '1674-01-01'), (11, '1674-03-02')), [])
        self.assertEqual(self.gaps((10, '1674-01-01'), (11, '1674-03-03')),
                         [('gap', 10, '1674-01-01', 11, '1674-03-03', 61, 0)])

    def test_images_between_are_counted(self):
        got = self.gaps((10, '1674-01-01'), (14, '1674-06-01'))
        self.assertEqual(got[0][5:], (151, 3))

    def test_the_order_of_the_rows_does_not_matter(self):
        got = self.gaps((14, '1674-06-01'), (10, '1674-01-01'))
        self.assertEqual(got, [('gap', 10, '1674-01-01', 14, '1674-06-01', 151, 3)])

    def test_acts_on_one_image_keep_their_listed_order(self):
        self.assertEqual(self.gaps((10, '1674-01-15'), (10, '1674-01-01'), (11, '1674-01-20'), days=10), [
            ('back', 10, '1674-01-15', 10, '1674-01-01', 14, 0), ('gap', 10, '1674-01-01', 11, '1674-01-20', 19, 0)])

    def test_a_long_jump_back_is_flagged_as_back(self):
        self.assertEqual(self.gaps((10, '1674-06-01'), (11, '1674-01-01')),
                         [('back', 10, '1674-06-01', 11, '1674-01-01', 151, 0)])
        self.assertEqual(self.gaps((10, '1674-03-02'), (11, '1674-01-01')), [])

    def test_gaps_are_between_neighbours_only(self):
        got = self.gaps((1, '1674-01-01'), (2, '1674-02-01'), (3, '1674-03-01'), (4, '1674-04-01'))
        self.assertEqual(got, [])

    def test_the_days_limit_is_the_one_given(self):
        self.assertEqual(len(self.gaps((1, '1674-01-01'), (2, '1674-01-12'), days=10)), 1)
        self.assertEqual(self.gaps((1, '1674-01-01'), (2, '1674-01-11'), days=10), [])

    def test_gaps_cross_a_year_and_a_leap_day(self):
        self.assertEqual(self.gaps((1, '1675-12-20'), (2, '1676-02-20')), [('gap', 1, '1675-12-20', 2, '1676-02-20', 62, 0)])
        self.assertEqual(self.gaps((1, '1676-02-28'), (2, '1676-04-28')), [])
        self.assertEqual(len(self.gaps((1, '1676-02-28'), (2, '1676-04-29'))), 1)
        self.assertEqual(len(self.gaps((1, '1675-02-28'), (2, '1675-04-30'))), 1)
        self.assertEqual(self.gaps((1, '1675-02-28'), (2, '1675-04-29')), [])

    def test_rows_not_understood_are_reported_with_their_line(self):
        acts, problems = A.read_acts(rows((1, '1674-02-31'), (2, '1674-13-01'), (3, '16740101'), (4, '1674-01-1'),
                                          ('x', '1674-01-01'), ('-3', '1674-01-01'), ('', '1674-01-01'),
                                          ('\u0661', '1674-01-01'), (5, '\u0661\u0666\u0667\u0664-01-01'), (6, '1674-01-01')))
        self.assertEqual(acts, [(6, A.datetime.date(1674, 1, 1), 11)])
        self.assertEqual([p.split(':')[0] for p in problems], ['line %d' % n for n in range(2, 11)])

    def test_command_output_and_exit_codes(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            good, bad, nohead = (os.path.join(d, n) for n in ('g.csv', 'b.csv', 'n.csv'))
            open(good, 'w').write('image,date\n10,1674-01-01\n11,1674-01-20\n14,1674-06-01\n')
            open(bad, 'w').write('image,date,note\n10,1674-01-01,x\n11,1674-02-30,y\n')
            open(nohead, 'w').write('10,1674-01-01\n')
            code, out, _ = run('gaps', '--file', good)
            self.assertEqual((code, out.splitlines()), (0, ['gap\t11 1674-01-20\t14 1674-06-01\t132 days\t2 images between',
                                                              'read\t3 acts\t0 rows not understood']))
            code, out, _ = run('gaps', '--file', bad)
            self.assertEqual(code, 1)
            self.assertIn('line 3: date must be a real day', out)
            self.assertIn('read\t1 acts\t1 rows not understood', out)
            self.assertEqual(run('gaps', '--file', nohead)[0], 2)
            self.assertEqual(run('gaps', '--file', os.path.join(d, 'none.csv'))[0], 2)
            self.assertEqual(run('gaps', '--file', good, '--days', '0')[0], 2)


class ByteOrderMarkTest(unittest.TestCase):
    """Excel and Notepad save a file with a byte order mark; both file commands read it."""

    def test_gaps_reads_a_csv_with_a_bom(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'a.csv')
            open(path, 'wb').write(b'\xef\xbb\xbfimage,date\r\n10,1674-01-01\r\n14,1674-06-01\r\n')
            code, out, _ = run('gaps', '--file', path)
            self.assertEqual((code, out.splitlines()[0]), (0, 'gap\t10 1674-01-01\t14 1674-06-01\t151 days\t3 images between'))

    def test_segments_reads_a_json_with_a_bom(self):
        import json
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 's.json')
            open(path, 'wb').write(b'\xef\xbb\xbf' + json.dumps([seg()]).encode('utf-8'))
            self.assertEqual(run('segments', '--file', path)[:2], (0, 'ok\t1 segments\n'))

    def test_a_file_without_a_bom_still_reads(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'a.csv')
            open(path, 'w').write('image,date\n10,1674-01-01\n')
            self.assertEqual(run('gaps', '--file', path)[0], 0)


if __name__ == '__main__':
    unittest.main()
