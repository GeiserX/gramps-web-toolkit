"""gwt-negative on invented searches."""
import contextlib, io, os, tempfile, unittest
import gwt_negative as N

HEAD = 'registro\trango\tmetodo\tvariantes\tactos_leidos\tsin_error\tfecha\tno_cubierto\tresultado\n'
FULL = ['Book A', 'ims 1-90', 'OCR + lectura manual', 'Sefra; Siefre', 'si', '90', '2026-12-08', '', 'not found']


def run(*rows, extra=()):
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, 'n.tsv')
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write(HEAD + ''.join('\t'.join(r) + '\n' for r in rows))
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = N.main(['--negatives', path, *extra])
    return code, out.getvalue()


def row(**kw):
    r = dict(zip(N.COLUMNS, FULL))
    r.update(kw)
    return [r[c] for c in N.COLUMNS]


class Negative(unittest.TestCase):
    def test_a_complete_search_is_firme(self):
        assert run(row())[1] == 'Book A\tfirme\n'

    def test_basic_variants_are_never_firme(self):
        out = run(row(variantes='basicas: Sefra; Siefre'))[1]
        assert 'PARCIAL' in out and 'only the basic spelling variants were searched' in out
        out = run(row(variantes='Sefra; Siefre (basic)'))[1]
        assert 'PARCIAL' in out
        assert run(row(variantes='Sefra; Siefre'))[1] == 'Book A\tfirme\n'  # full sweep stays firme

    def test_margin_only_is_never_firme(self):
        out = run(row(actos_leidos='no'))[1]
        assert 'PARCIAL' in out and 'the acts were not read' in out

    def test_each_missing_fact_makes_it_partial(self):
        for col in ('rango', 'metodo', 'variantes', 'sin_error', 'fecha'):
            assert 'PARCIAL' in run(row(**{col: ''}))[1], col

    def test_placeholders_count_as_empty(self):
        for junk in ('-', 'n/a', '0', 'no', 'ninguno', '?'):
            for col in ('rango', 'metodo', 'variantes'):
                assert 'PARCIAL' in run(row(**{col: junk}))[1], (col, junk)
        assert run(row(no_cubierto='ninguno'))[1] == 'Book A\tfirme\n'

    def test_images_read_must_match_the_range(self):
        assert '12 of 90 images read without error' in run(row(sin_error='12'))[1]
        assert 'no count' in run(row(sin_error='²'))[1]
        assert 'no count' in run(row(sin_error='0'))[1] and 'no count' in run(row(sin_error='n/a'))[1]
        assert run(row(rango='ims 1-50; ims 60-99', sin_error='90'))[1] == 'Book A\tfirme\n'

    def test_overlapping_spans_are_counted_once(self):
        assert run(row(rango='ims 1-90; ims 50-100', sin_error='100'))[1] == 'Book A\tfirme\n'
        assert '90 of 100 images read without error' in run(row(rango='ims 1-90; ims 50-100', sin_error='90'))[1]
        assert '180 of 90 images read without error' in run(row(rango='ims 1-90; ims 1-90', sin_error='180'))[1]

    def test_one_image_counts_as_one(self):
        assert run(row(rango='im 57', sin_error='1'))[1] == 'Book A\tfirme\n'
        assert '2 of 1 images' in run(row(rango='im 57', sin_error='2'))[1]

    def test_the_method_is_one_of_a_closed_list(self):
        for m in ('lectura manual', 'OCR + lectura manual', 'ocr+lectura manual', 'Manual reading'):
            assert run(row(metodo=m))[1] == 'Book A\tfirme\n', m
        assert 'OCR only' in run(row(metodo='OCR'))[1]
        for m in ('OCR; lectura: no', 'OCR, lectura pendiente', 'OCR, sin revision manual', 'OCR, not manually read',
                  'lectura no realizada', 'OCR regex', 'OCR, sin lectura'):
            assert 'not recognised' in run(row(metodo=m))[1], m

    def test_a_range_that_runs_backwards_is_not_verified(self):
        assert 'range cannot be verified' in run(row(rango='ims 90-1'))[1]
        assert 'range cannot be verified' in run(row(rango='the whole book'))[1]

    def test_a_range_with_missing_endpoint_is_not_verified(self):
        for bad in ('ims 1-', 'ims 1 - ', 'ims 1 to', 'ims 1 a', 'ims 1-90-', 'ims 1-; ims 2-5'):
            out = run(row(rango=bad, sin_error='1'))[1]
            assert 'PARCIAL' in out and 'range cannot be verified' in out, bad
        assert run(row(rango='ims 1', sin_error='1'))[1] == 'Book A\tfirme\n'
        assert run(row(rango='ims 1-90', sin_error='90'))[1] == 'Book A\tfirme\n'

    def test_oversized_integer_in_sin_error_or_range_exits_2(self):
        huge = '9' * 5000
        for kw in ({'sin_error': huge}, {'rango': f'ims 1-{huge}'}):
            with tempfile.TemporaryDirectory() as d:
                path = os.path.join(d, 'n.tsv')
                with open(path, 'w', encoding='utf-8') as fh:
                    fh.write(HEAD + '\t'.join(row(**kw)) + '\n')
                err = io.StringIO()
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                    code = N.main(['--negatives', path])
                self.assertEqual(code, 2, kw)
                self.assertIn('gwt-negative:', err.getvalue())

    def test_a_number_without_a_prefix_is_not_an_image(self):
        for r in ('libro 1, ims 2-90', 'ims 1-90; 120-130', 'ims 1-90 y 120-130', 'ims 40-60; 1-50'):
            out = run(row(rango=r, sin_error='90'))[1]
            assert 'PARCIAL' in out and 'range has unprefixed numbers' in out, r
        assert run(row(rango='ims 1-90; ims 120-130', sin_error='101'))[1] == 'Book A\tfirme\n'
        assert 'range cannot be verified' in run(row(rango='1-90'))[1]

    def test_the_result_must_be_a_not_found_value(self):
        assert 'not-found value' in run(row(resultado='FOUND Sefra im 4'))[1]
        assert run(row(resultado='No aparece'))[1] == 'Book A\tfirme\n'

    def test_the_date_must_be_a_real_iso_date(self):
        for bad in ('hoy', '08/12/2026', '2026-13-40', '20261208', '2026-W50-2'):
            assert 'real YYYY-MM-DD' in run(row(fecha=bad))[1], bad

    def test_something_not_covered_makes_it_partial(self):
        out = run(row(no_cubierto='ims 91-120'))[1]
        assert 'PARCIAL' in out and 'not covered: ims 91-120' in out

    def test_json_and_bad_input(self):
        code, out = run(row(), extra=('--json',))
        assert code == 0 and '"verdict": "firme"' in out
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'n.tsv')
            open(path, 'w').write('registro\n')
            with contextlib.redirect_stderr(io.StringIO()):
                assert N.main(['--negatives', path]) == 2


if __name__ == '__main__':
    unittest.main()
