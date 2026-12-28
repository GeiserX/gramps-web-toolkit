"""Province constraints on invented register entries."""
import pytest

import gwt_georef as geo


VILLAGE = dict(handle='v', name='Vexmere', placeref_list=[{'ref': 'm'}])
DISTRICT = dict(handle='m', name='Quorlin', type='Municipality', lat=1, long=2,
                placeref_list=[{'ref': 'v'}, {'ref': 'missing'}, {'ref': 'p'}])
PROVINCE = dict(handle='p', name={'value': 'Zórvex'}, place_type={'string': 'Province'}, lat=3, long=4)
LOCAL = dict(pueblo='Vexmere', provincia='ZORVEX', lat=10, lon=20, calidad='exacta', koha='local')
OTHER = dict(LOCAL, provincia='Norvax', lat=11, calidad='aproximada', koha='other')


def test_province_beyond_a_district_and_a_cycle_selects_the_local_namesake():
    [row] = geo.proposals([VILLAGE, DISTRICT, PROVINCE], [OTHER, LOCAL, dict(LOCAL, provincia='', lat=12)])
    assert (row['estado'], row['lat'], row['lon']) == ('propuesta', '10.00000', '20.00000')
    assert (row['fuente'], row['calidad']) == ('local', 'exacta')


@pytest.mark.parametrize('province', ['Norvax', ''])
def test_a_wrong_or_missing_province_leaves_the_name_match_for_review(province):
    [row] = geo.proposals([VILLAGE, DISTRICT, PROVINCE], [dict(OTHER, provincia=province)])
    assert (row['estado'], row['lat'], row['lon'], row['calidad']) == ('ambiguo', '', '', '')
    assert row['fuente'] == ('Vexmere (Norvax)' if province else 'Vexmere')


def test_conflicting_provinces_block_even_a_single_register_hit():
    other = dict(handle='q', name='Norvax', type={'value': 'Province'}, lat=5, long=6)
    village = dict(VILLAGE, placeref_list=[{'ref': 'm'}, {'ref': 'q'}])
    [row] = geo.proposals([village, DISTRICT, PROVINCE, other], [LOCAL])
    assert (row['estado'], row['lat'], row['lon']) == ('ambiguo', '', '')


def test_no_province_leaves_name_matching_intact_and_no_name_match_stays_unmatched():
    [row] = geo.proposals([VILLAGE, DISTRICT], [LOCAL])
    assert row['estado'] == 'propuesta'
    [row] = geo.proposals([VILLAGE, DISTRICT, PROVINCE], [])
    assert row['estado'] == 'sin-pista'
