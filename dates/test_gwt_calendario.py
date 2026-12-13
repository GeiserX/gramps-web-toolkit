import io, unittest
from contextlib import redirect_stderr
from gwt_calendario import easter_gregorian, easter_julian, first_advent, main

EASTERS = {1900: (4, 15), 1961: (4, 2), 2000: (4, 23), 2008: (3, 23), 2016: (3, 27), 2024: (3, 31),
           2025: (4, 20), 2038: (4, 25), 1783: (4, 20), 1583: (4, 10)}

def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stderr(err):
        import contextlib
        with contextlib.redirect_stdout(out):
            code = main(argv)
    return code, out.getvalue().strip()

class Computus(unittest.TestCase):
    def test_known_easters(self):
        for year, (month, day) in EASTERS.items():
            got = easter_gregorian(year)
            self.assertEqual((got.month, got.day), (month, day), year)
    def test_julian_1900_is_april_9_julian(self):
        got = easter_julian(1900)
        self.assertEqual((got.month, got.day), (4, 9))  # 22 April Gregorian, the Orthodox Easter of 1900
    def test_julian_2024_is_april_22_julian(self):
        got = easter_julian(2024)
        self.assertEqual((got.month, got.day), (4, 22))  # 5 May Gregorian
    def test_first_advent_is_between_nov_27_and_dec_3(self):
        for year in (1700, 1783, 1900, 2023, 2025):
            day = first_advent(year)
            self.assertEqual(day.weekday(), 6)
            self.assertTrue((day.month == 11 and day.day >= 27) or (day.month == 12 and day.day <= 3))

class Cli(unittest.TestCase):
    def test_pascua(self):
        code, out = run(['pascua', '1783'])
        self.assertEqual((code, out), (0, '1783-04-20'))
    def test_pascua_before_1583_needs_juliana(self):
        code, _ = run(['pascua', '1500'])
        self.assertEqual(code, 2)
        code, out = run(['pascua', '1500', '--juliana'])
        self.assertEqual(code, 0)
        self.assertEqual(out, '1500-04-19')
    def test_julian_movable_feasts_can_fall_on_a_century_leap_day(self):
        self.assertEqual(run(['movil', 'quinquagesima', '1400', '--juliana']), (0, '1400-02-29'))
        self.assertEqual(run(['dia', '1400-02-29', '--juliana']), (0, 'quinquagesima'))
        self.assertEqual(run(['dia', '1400-02-29'])[0], 2)
        self.assertEqual(run(['dia', '1401-02-29', '--juliana'])[0], 2)
        self.assertEqual(run(['movil', 'septuagesima', '1500', '--juliana']), (0, '1500-02-16'))

    def test_movil_ramos(self):
        code, out = run(['movil', 'domingo de ramos', '1783'])
        self.assertEqual((code, out), (0, '1783-04-13'))
    def test_movil_french_name(self):
        code, out = run(['movil', 'Vendredi Saint', '1783'])
        self.assertEqual((code, out), (0, '1783-04-18'))
    def test_movil_fixed_feast(self):
        code, out = run(['movil', 'Todos los Santos', '1783'])
        self.assertEqual((code, out), (0, '1783-11-01'))
    def test_movil_adviento(self):
        code, out = run(['movil', 'adviento', '2025'])
        self.assertEqual((code, out), (0, '2025-11-30'))
    def test_movil_unknown_feast(self):
        code, _ = run(['movil', 'san nicomedes', '1783'])
        self.assertEqual(code, 2)
    def test_dia_easter(self):
        code, out = run(['dia', '1783-04-20'])
        self.assertEqual((code, out), (0, 'pascua de resurreccion'))
    def test_dia_fixed(self):
        code, out = run(['dia', '1783-11-01'])
        self.assertEqual((code, out), (0, 'todos los santos'))
    def test_dia_none(self):
        code, _ = run(['dia', '1783-05-13'])
        self.assertEqual(code, 1)
    def test_dia_adviento(self):
        code, out = run(['dia', '2025-11-30'])
        self.assertEqual((code, out), (0, 'adviento'))
    def test_dia_bad_date(self):
        code, _ = run(['dia', 'ayer'])
        self.assertEqual(code, 2)
    def test_command_folded(self):
        code, out = run(['Pascua', '1783'])
        self.assertEqual((code, out), (0, '1783-04-20'))
        code, out = run(['día', '1783-04-20'])
        self.assertEqual((code, out), (0, 'pascua de resurreccion'))
    def test_bad_command(self):
        code, _ = run(['volar'])
        self.assertEqual(code, 2)
    def test_help(self):
        code, _ = run([])
        self.assertEqual(code, 0)
    def test_pascua_1583_first_gregorian(self):
        code, out = run(['pascua', '1583'])
        self.assertEqual((code, out), (0, '1583-04-10'))
    def test_pascua_9999_last_year(self):
        code, _ = run(['pascua', '9999'])
        self.assertEqual(code, 0)
        code, _ = run(['pascua', '10000'])
        self.assertEqual(code, 2)
    def test_bad_year(self):
        code, _ = run(['pascua', 'mil'])
        self.assertEqual(code, 2)
    def test_missing_args(self):
        code, _ = run(['pascua'])
        self.assertEqual(code, 2)

class AntesDe1583(unittest.TestCase):
    def test_movil_movable_feast_before_1583_needs_juliana(self):
        code, _ = run(['movil', 'domingo de ramos', '1500'])
        self.assertEqual(code, 2)
        code, out = run(['movil', 'domingo de ramos', '1500', '--juliana'])
        self.assertEqual(code, 0)
        self.assertEqual(out, '1500-04-12')  # one week before julian Easter 1500-04-19
    def test_movil_fixed_feast_before_1583_is_answered(self):
        code, out = run(['movil', 'navidad', '1500'])
        self.assertEqual((code, out), (0, '1500-12-25'))
    def test_dia_before_1583_skips_movable_but_keeps_fixed_and_advent(self):
        code, _ = run(['dia', '1500-04-01'])  # gregorian Easter 1500: no movable answer without --juliana
        self.assertEqual(code, 1)
        code, out = run(['dia', '1500-12-25'])
        self.assertEqual((code, out), (0, 'navidad'))
        code, advent = run(['movil', 'adviento', '1500'])
        self.assertEqual(code, 0)
        self.assertEqual(run(['dia', advent]), (0, 'adviento'))


if __name__ == '__main__':
    unittest.main()
