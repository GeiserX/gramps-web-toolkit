import json
import os
import tempfile

import gwt_fetch.ad41_catalogue as C

PAGE = '''<table><tbody>
<tr class="arc_impair type-notice-etatcivil ">
<td><div class="arc_notice_header"><div class="arc_notice_header_content"><div class="title"><h3>
<div class="arc_div_dao_generic"><a href="/ark:/57457/vtademo0001aaa/daogrp/0/layout:linear/idsearch:RECH_demo" target="mywindow">
<img src="/x.jpg"></a><p class="nb_vues">217 vues </p></div>
<span class="cote">E-dépôt 039/1</span>
<div id="valtit_1_2" class="togshort"><span class="unittitle"> - Baptêmes (1591-1635),...</span></div>
<div id="valtit_long_1_2" class="toglong"><span class="unittitle"> - Baptêmes (décembre 1591-janvier 1635), sépultures (1614-1622).</span></div>
<span class="date">1591-1635</span></h3></div></div></div>
<div class="arc_notice_content"><div class="items"><strong class="arc_libelle_strong">Commune&nbsp;: </strong>Villa<mark class="arc_mark">demo</mark>-sur-Fleuve (Loir-et-Cher, France) - </div></div>
</td></tr>
<tr class="arc_pair type-notice-etatcivil ">
<td><div class="arc_notice_header"><div class="arc_notice_header_content"><div class="title"><h3>
<div class="arc_div_dao_generic"><a href="/ark:/57457/vtademo0002bbb/daogrp/0/layout:linear/idsearch:RECH_demo2">
<img src="/y.jpg"></a><p class="nb_vues">88 vues </p></div>
<span class="cote">E-dépôt 039/2</span>
<div id="valtit_2_2" class="toglong"><span class="unittitle"> - Mariages (1700-1720).</span></div>
<span class="date">1700-1720</span></h3></div></div></div>
<div class="arc_notice_content"><div class="items"><strong class="arc_libelle_strong">Commune&nbsp;: </strong>Villa demo-sur-Fleuve (Loir-et-Cher, France) - </div></div>
</td></tr>
<tr class="arc_impair type-notice-etatcivil "><td><span class="cote">E-dépôt 039/3</span></td></tr>
</tbody></table>
<p>12 réponses dans 3 inventaires</p>
<ul><li><a href="https://www.archives41.fr/archive/resultats/simple/lineaire/FRAD041_IR_E_DEPOT_EC?RECH_S=Demo&amp;type=simple">FRAD041_IR_E_DEPOT_EC - 12 résultat(s)</a></li></ul>
'''


def test_search_url_is_the_sites_own_simple_search():
    assert C.search_url(' Demo Zorvalo ') == 'https://www.archives41.fr/archives/recherche/simple?RECH_S=Demo%20Zorvalo'


def test_a_notice_gives_cote_commune_years_views_title_and_ark():
    rows = C.notices(PAGE)
    assert [r['cote'] for r in rows] == ['E-dépôt 039/1', 'E-dépôt 039/2']
    first = rows[0]
    assert first['ark'] == 'vtademo0001aaa'
    assert first['views'] == 217
    assert first['years'] == '1591-1635'
    assert first['title'].startswith('- Baptêmes (décembre 1591-janvier 1635)')
    assert first['commune'] == 'Villademo-sur-Fleuve'
    assert first['url'].endswith('/ark:/57457/vtademo0001aaa/daogrp/0/layout:linear/idsearch:RECH_demo')


def test_a_row_without_an_ark_or_a_cote_is_left_out():
    assert len(C.notices(PAGE)) == 2


def test_total_and_fonds_come_from_the_page():
    assert C.total(PAGE) == (12, 3)
    [only] = C.fonds(PAGE)
    assert only['count'] == 12 and only['fonds'] == 'FRAD041_IR_E_DEPOT_EC'


def test_a_page_with_no_results_says_zero_and_lists_nothing():
    empty = '<p>Les données de recherche sont sans réponse</p>'
    assert C.notices(empty) == [] and C.total(empty) is None


def test_the_series_keeps_only_its_own_call_numbers():
    rows = C.keep_serie(C.notices(PAGE), 'e-depot 039')
    assert [r['cote'] for r in rows] == ['E-dépôt 039/1', 'E-dépôt 039/2']
    assert C.keep_serie(C.notices(PAGE), '3 E') == []


def test_merging_keeps_the_day_a_call_number_first_appeared():
    first, fresh = C.merge(None, {'term': 'Demo', 'serie': '', 'probed': '2026-12-01', 'answers': 2,
                                  'cotes': {'E-dépôt 039/1': {'cote': 'E-dépôt 039/1', 'commune': 'Villademo'}}})
    assert fresh == ['E-dépôt 039/1'] and first['cotes']['E-dépôt 039/1']['seen'] == '2026-12-01'
    again, fresh2 = C.merge(first, {'term': 'Demo', 'serie': '', 'probed': '2026-12-29', 'answers': 3,
                                    'cotes': {'E-dépôt 039/1': {'cote': 'E-dépôt 039/1', 'commune': 'Villademo'},
                                              'E-dépôt 039/9': {'cote': 'E-dépôt 039/9', 'commune': 'Villademo'}}})
    assert fresh2 == ['E-dépôt 039/9']
    assert again['cotes']['E-dépôt 039/1']['seen'] == '2026-12-01'
    assert again['cotes']['E-dépôt 039/9']['seen'] == '2026-12-29'


def test_queue_rows_are_what_book_queue_filas_reads():
    record = {'term': 'Demo', 'serie': '', 'probed': '2026-12-29', 'answers': 2,
              'cotes': {r['cote']: r for r in C.notices(PAGE)}}
    [row, _] = C.queue_rows(record)
    assert row == {'nombre': 'Demo', 'sosa': '', 'gen': '', 'acta': '', 'parroquia': 'Villademo-sur-Fleuve',
                   'anios': '1591-1635', 'cote': 'E-dépôt 039/1',
                   'ark_vista1': 'https://www.archives41.fr/ark:/57457/vtademo0001aaa/daogrp/0/layout:linear/idsearch:RECH_demo'}


def test_a_saved_search_round_trips_and_a_bad_file_is_refused():
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, 'demo.json')
        assert C.load(path) is None
        C.save(path, {'term': 'Demo', 'serie': '', 'probed': '2026-12-29', 'answers': 1, 'cotes': {}})
        assert C.load(path)['term'] == 'Demo'
        open(path, 'w').write('[]')
        try:
            C.load(path)
        except SystemExit as e:
            assert 'is not a saved catalogue search' in str(e)
        else:
            raise AssertionError('a list is not a saved search')


CHALLENGE = ('<!doctype html><html lang="en"><head><title>Making sure you&#39;re not a bot!</title></head>'
             '<body><p>Proof-of-Work</p><script src="/.within.website/x/cmd/anubis/static/main.mjs"></script></body></html>')


def test_the_proof_of_work_gate_is_named_and_never_solved():
    assert C.is_challenge(CHALLENGE) is True
    assert C.is_challenge(PAGE) is False
    try:
        C.probe('Demo', page=CHALLENGE)
    except SystemExit as e:
        assert 'proof-of-work gate' in str(e) and '--page FILE' in str(e)
    else:
        raise AssertionError('the gate must stop the run')


def test_a_page_saved_from_a_browser_is_parsed_without_asking_anything(tmp_path):
    path = tmp_path / 'saved.html'
    path.write_text(PAGE, encoding='utf-8')
    record = C.probe('Demo', 'E-dépôt 039', page=C.from_page(str(path)), today='2026-12-29')
    assert record['probed'] == '2026-12-29' and record['answers'] == 12
    assert sorted(record['cotes']) == ['E-dépôt 039/1', 'E-dépôt 039/2']
