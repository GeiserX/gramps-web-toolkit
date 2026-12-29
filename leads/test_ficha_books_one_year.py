"""A window that is one year, or has one end only. Invented data."""
import pytest

import gwt_leads as L
from test_ficha_books import HEAD, books

SHEET = HEAD + 'Saint-Demo\tDEMO-1\t1742-1743\tdeath\t\t\t\n'


def ficha(lo, hi):
    return {'key': 'I1:death:-', 'act': 'death', 'parish': 'Saint-Demo', 'window_from': lo, 'window_to': hi}


@pytest.mark.parametrize('text', ['1742', '1742-', '-1742'])
def test_a_year_alone_is_a_window_of_that_year(text):
    assert L.window_of_text(text) == (1742, 1742)


def test_a_one_year_window_opens_the_book_that_holds_it(tmp_path):
    [r] = L.fit_books('Saint-Demo', 'death', '1742', books(tmp_path, SHEET))
    assert (r['book_fit'], r['cote']) == ('full', 'DEMO-1')
    [r] = L.fit_books('Saint-Demo', 'death', '1742', books(tmp_path, SHEET.replace('1742-1743', '1740-1741')))
    assert (r['book_fit'], r['next']) == ('none', 'next-book')


@pytest.mark.parametrize('lo,hi,next_', [(1742, None, 'next-book'), (1742, 1743, '')])
def test_a_window_with_one_end_says_so(tmp_path, lo, hi, next_):
    [r] = L.close_books([ficha(lo, hi)], books(tmp_path, SHEET))
    assert (r['book_fit'], r['next']) == ('full', next_)
    assert bool(r['reason']) is bool(next_)
