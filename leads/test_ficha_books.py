import pytest

import gwt_leads as L
import test_gwt_leads as G
from test_ficha import placed

HEAD = 'place\tcote\tyears\trecords\tarchive\tlacunae\tnote\n'
SHEET = HEAD + (
    'Saint-Demo\tDEMO-1\t1700-1750\tbirth,death\tDEMO-AD\t1720-1725\t\n'
    'Saint-Demo\tDEMO-2\t1751-1780\tbirth\t\t\t\n'
    'Demo-Registre\tDEMO-3\t1600-1700\tbirth\t\t\tParoisse de Val-Demo (1602-1610); Paroisse de Mont-Demo (1650-1660)\n')


def books(tmp_path, text=SHEET):
    path = tmp_path / 'books.tsv'
    path.write_text(text, encoding='utf-8')
    return L.load_books(str(path))


def fit(tmp_path, window, parish='Saint-Demo', act='baptism'):
    return L.fit_books(parish, act, window, books(tmp_path))


def test_a_book_that_holds_the_window(tmp_path):
    [r] = fit(tmp_path, '1701-1710', 'Saint-Demo, Departement Demo')
    assert (r['book_fit'], r['cote'], r['book_years']) == ('full', 'DEMO-1', '1700-1750')


def test_overlapping_books_cut_the_window(tmp_path):
    got = fit(tmp_path, '1745-1760')
    assert [(r['book_fit'], r['cote'], r['window']) for r in got] == [
        ('slice', 'DEMO-1', (1745, 1750)), ('slice', 'DEMO-2', (1751, 1760))]
    assert [r['cote'] for r in fit(tmp_path, '1775-1800')] == ['DEMO-2']


@pytest.mark.parametrize('window', ['1800-1810', '1721-1724', '1690-1699'])
def test_no_real_overlap_is_next_book(tmp_path, window):
    [r] = fit(tmp_path, window)
    assert (r['book_fit'], r['next'], r['reason']) == ('none', 'next-book', 'ningun libro solapa la ventana')


def test_a_lacuna_takes_its_years_out(tmp_path):
    assert [r['window'] for r in fit(tmp_path, '1718-1727')] == [(1718, 1719), (1726, 1727)]


def test_the_range_of_the_parish_beats_the_volume(tmp_path):
    [r] = fit(tmp_path, '1603-1605', 'Val-Demo')
    assert (r['book_fit'], r['book_years']) == ('full', '1602-1610')
    assert fit(tmp_path, '1620-1630', 'Val-Demo')[0]['book_fit'] == 'none'


def test_only_the_first_range_of_the_text_is_the_window(tmp_path):
    assert L.window_of_text('1676-1700, boda del hijo en 1718') == (1676, 1700)
    assert fit(tmp_path, '1701-1710, boda del hijo en 1790')[0]['book_fit'] == 'full'


def test_the_act_must_be_one_the_book_holds(tmp_path):
    assert fit(tmp_path, '1701-1710', act='marriage')[0]['book_fit'] == 'none'


@pytest.mark.parametrize('parish', ['Murcia, Region de Murcia', 'Saint', 'DEMO-1', '',
                                    'necesita parroquia (Saint-Demo)'])
def test_only_the_exact_parish_name_opens_a_book(tmp_path, parish):
    assert fit(tmp_path, '1701-1710', parish)[0]['book_fit'] == 'none'


def test_a_missing_sheet_warns_and_every_ficha_is_none(tmp_path, capsys):
    t = G.LeadsTest('test_id_order_breaks_a_tie_with_the_id')
    t.setUp()
    path = t.dump(placed())
    code, out, err = t.cli('--format', 'ficha', '--books', str(tmp_path / 'none.tsv'), path)
    t.tearDown()
    lines = [line.split('\t') for line in out.splitlines()]
    assert code == 0 and 'no such books sheet' in err
    assert {line[lines[0].index('book_fit')] for line in lines[1:]} == {'none'}


def test_a_bad_sheet_stops(tmp_path):
    with pytest.raises(L.BadInput):
        books(tmp_path, HEAD + 'Saint-Demo\tDEMO-1\t1700\tcensus\t\t\t\n')


def test_a_ficha_that_needs_a_parish_says_so(tmp_path):
    [r] = fit(tmp_path, '1701-1710', 'necesita parroquia (Saint-Demo)')
    assert (r['book_fit'], r['reason']) == ('none', 'necesita parroquia')


@pytest.mark.parametrize('parish', ['Eglise Demo, Saint-Demo, Departement Demo',
                                    'Pays Demo, Departement Demo, Saint-Demo'])
def test_a_later_level_of_the_chain_names_the_parish(tmp_path, parish):
    assert fit(tmp_path, '1701-1710', parish)[0]['cote'] == 'DEMO-1'


def test_the_first_level_that_names_a_book_wins(tmp_path):
    sheet = HEAD + 'Val-Demo\tDEMO-7\t1600-1650\tbirth\t\t\t\nSaint-Demo\tDEMO-1\t1700-1750\tbirth\t\t\t\n'
    [r] = L.fit_books('Val-Demo, Saint-Demo', 'baptism', '1701-1710', books(tmp_path, sheet))
    assert (r['book_fit'], r['reason']) == ('none', 'ningun libro solapa la ventana')


@pytest.mark.parametrize('cells', ['1793-An 10\tbirth\t\t', '1700-1750\tbirth\t\tAn 3'])
def test_a_row_with_unreadable_years_is_skipped_with_a_warning(tmp_path, capsys, cells):
    got = books(tmp_path, SHEET + f'Val-Demo\tDEMO-9\t{cells}\t\n')
    assert [b['cote'] for b in got] == ['DEMO-1', 'DEMO-2', 'DEMO-3']
    assert 'line 5' in capsys.readouterr().err


def test_a_sheet_with_no_usable_row_stops(tmp_path):
    with pytest.raises(L.BadInput, match='no usable row'):
        books(tmp_path, HEAD + 'Val-Demo\tDEMO-9\t1793-An 10\tbirth\t\t\t\n')
