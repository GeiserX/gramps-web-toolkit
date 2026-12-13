import os, sys
sys.path.insert(0, os.path.dirname(__file__))
import pytest
import gwt_owc as o

OWC = '9ABC-123:111111111,222222222,333333333?cc=999999'


def test_bare_owc_splits_into_waypoint_path_and_collection():
    r = o.parse_owc(OWC)
    assert r['waypoint'] == '9ABC-123' and r['path'] == ['111111111', '222222222', '333333333']
    assert r['cc'] == '999999' and r['owc'] == OWC and r['depth'] == 3


def test_owc_inside_an_encoded_viewer_url_comes_out_the_same():
    url = ('https://www.familysearch.org/en/search/image/index?owc=9ABC-123%3A111111111%2C222222222%2C333333333'
           '%3Fcc%3D999999&cc=999999')
    assert o.parse_owc(url)['owc'] == OWC


def test_owc_without_a_collection_has_none_and_no_query_in_canonical_form():
    r = o.parse_owc('9ABC-123:111111111')
    assert r['cc'] is None and r['owc'] == '9ABC-123:111111111'


def test_ark_pasted_from_a_url_loses_its_query_tail():
    r = o.parse('https://www.familysearch.org/ark:/61903/3:1:AAAA-BBB-CC?i=12&cc=999999')
    assert r == {'kind': 'ark', 'ark': '3:1:AAAA-BBB-CC'}


def test_four_letter_last_group_ark_is_kept_whole():
    assert o.parse_ark('3:1:AAAA-BBBB-CCCC')['ark'] == '3:1:AAAA-BBBB-CCCC'


def test_three_letter_last_group_ark_is_kept_whole():
    assert o.parse_ark('3:1:AAAA-BBB-CCC')['ark'] == '3:1:AAAA-BBB-CCC'
    assert o.parse_ark('3:1:AAAA-BBB-CC')['ark'] == '3:1:AAAA-BBB-CC'


def test_owc_encoded_twice_comes_out_the_same():
    url = ('https://www.familysearch.org/en/search/image/index?owc=9ABC-123%253A111111111%252C222222222%252C333333333'
           '%253Fcc%253D999999')
    assert o.parse_owc(url)['owc'] == OWC


@pytest.mark.parametrize('bad', ['', 'hello', '9ABC:111111', '9ABC-123:12ab', '9ABC-123:111111?cc=x', 'zz-1:111111'])
def test_malformed_strings_are_refused(bad):
    with pytest.raises(ValueError):
        o.parse(bad)


def test_chain_walks_root_first():
    assert o.chain(OWC) == [['111111111'], ['111111111', '222222222'], ['111111111', '222222222', '333333333']]


def test_cli_exit_code_is_1_on_a_bad_string_and_never_echoes_it(capsys):
    assert o.main(['parse', 'secret-looking-text']) == 1
    out = capsys.readouterr().out
    assert 'secret-looking-text' not in out and 'error' in out


def test_nested_owc_cc_wins_regardless_of_outer_parameter_order():
    url1 = 'https://www.familysearch.org/en/search/image/index?owc=9ABC-123%3A111111%3Fcc%3D999999&cc=888888'
    url2 = 'https://www.familysearch.org/en/search/image/index?cc=888888&owc=9ABC-123%3A111111%3Fcc%3D999999'
    assert o.parse_owc(url1)['owc'] == '9ABC-123:111111?cc=999999'
    assert o.parse_owc(url2)['owc'] == '9ABC-123:111111?cc=999999'
