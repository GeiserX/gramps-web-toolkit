import pytest

import gwt_fetch.ad41_registres as R

PAGE = '''<table class="arc_tableau"><thead><tr>
<th>Vues</th><th>Cote</th><th>Commune</th><th>Paroisse</th><th>Description</th><th>Années</th><th>Remarques</th>
</tr></thead><tbody>
<tr class="impair"><td><div class="arc_div_dao_generic"><a href="/ark:/57457/vtademo0001aaa/daogrp/0/layout:table/idsearch:RECH_demo">
<img src="/archives/img/ico_visu.svg"></a></div></td><td>4 E 018/527</td><td>Villademo</td><td>Saint-Demo</td>
<td>Sépultures.</td><td>1666-1782</td><td></td></tr>
<tr class="pair"><td><div class="arc_div_dao_generic"><a href="/ark:/57457/vtademo0002bbb/daogrp/0/layout:table/idsearch:RECH_demo2">
<img src="/archives/img/ico_visu.svg"></a></div></td><td>4 E 018/209</td><td>Villademo</td><td>Saint-Demo-le-Haut</td>
<td>Baptêmes, mariages, sépultures.</td><td>1699-1700</td><td>Antiphonaire sur la couverture.</td></tr>
<tr class="impair"><td></td><td></td><td>Villademo</td><td>Saint-Demo</td><td>Sin cote.</td><td>1700-1701</td><td></td></tr>
</tbody></table>'''

CHALLENGE = ('<html><head><title>Making sure you&#39;re not a bot!</title></head><body>'
             '<script src="/.within.website/x/cmd/anubis/static/main.mjs"></script>Proof-of-Work</body></html>')


def test_the_header_says_which_column_is_which():
    assert R.header_columns(PAGE) == {'vues': 0, 'cote': 1, 'commune': 2, 'paroisse': 3,
                                      'description': 4, 'annees': 5, 'remarques': 6}


def test_a_row_is_one_register_with_its_lacuna_and_its_ark():
    found = R.rows(PAGE)
    assert [r['cote'] for r in found] == ['4 E 018/527', '4 E 018/209']
    second = found[1]
    assert second['commune'] == 'Villademo'
    assert second['paroisse'] == 'Saint-Demo-le-Haut'
    assert second['annees'] == '1699-1700'
    assert second['remarques'] == 'Antiphonaire sur la couverture.'
    assert second['ark'] == 'vtademo0002bbb'
    assert second['url'].endswith('/ark:/57457/vtademo0002bbb/daogrp/0/layout:table/idsearch:RECH_demo2')


def test_a_row_without_a_call_number_is_left_out():
    assert len(R.rows(PAGE)) == 2


def test_the_columns_are_read_by_name_not_by_position():
    swapped = PAGE.replace('<th>Vues</th><th>Cote</th>', '<th>Cote</th><th>Vues</th>')
    swapped = swapped.replace('<td><div class="arc_div_dao_generic"><a href="/ark:/57457/vtademo0001aaa/daogrp/0/layout:table/idsearch:RECH_demo">\n<img src="/archives/img/ico_visu.svg"></a></div></td><td>4 E 018/527</td>',
                              '<td>4 E 018/527</td><td><div class="arc_div_dao_generic"><a href="/ark:/57457/vtademo0001aaa/daogrp/0/layout:table/idsearch:RECH_demo">\n<img src="/archives/img/ico_visu.svg"></a></div></td>')
    assert R.rows(swapped)[0]['cote'] == '4 E 018/527'


def test_a_page_that_is_not_this_table_has_no_columns():
    assert R.header_columns('<table><tr><th>otra</th></tr></table>') == {}
    assert R.rows('<p>nada</p>') == []


def test_the_search_url_carries_commune_years_and_the_register_kind():
    url = R.search_url('Villa Demo', '1700', '1710')
    assert 'Rech_commune=Villa%20Demo' in url and 'RECH_unitdate_debut=1700' in url
    assert 'Rech_registre%5B0%5D=registre%2Bparoissial' in url


def test_keep_filters_by_commune_serie_and_years():
    found = R.rows(PAGE)
    assert [r['cote'] for r in R.keep(found, commune='villademo', serie='4 e 018/2')] == ['4 E 018/209']
    assert [r['cote'] for r in R.keep(found, first='1700', last='1705')] == ['4 E 018/527', '4 E 018/209']
    assert R.keep(found, commune='Otra') == []


def test_the_proof_of_work_gate_is_named_and_never_solved():
    with pytest.raises(SystemExit) as e:
        R.probe('Villademo', '1700', '1710', page=CHALLENGE)
    assert 'proof-of-work gate' in str(e.value) and '--page FILE' in str(e.value)


def test_a_page_saved_from_a_browser_needs_no_network():
    assert [r['cote'] for r in R.probe('Villademo', '1700', '1710', page=PAGE)] == ['4 E 018/527', '4 E 018/209']


def test_queue_rows_carry_parish_years_cote_and_viewer():
    [row, _] = R.queue_rows(R.rows(PAGE), name='Villademo')
    assert row == {'nombre': 'Villademo', 'sosa': '', 'gen': '', 'acta': '', 'parroquia': 'Saint-Demo',
                   'anios': '1666-1782', 'cote': '4 E 018/527',
                   'ark_vista1': 'https://www.archives41.fr/ark:/57457/vtademo0001aaa/daogrp/0/layout:table/idsearch:RECH_demo'}
