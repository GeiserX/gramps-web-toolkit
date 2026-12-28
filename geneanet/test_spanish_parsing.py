"""Saved Geneanet pages with invented names and references."""
import pytest

import gwt_geneanet as geneanet


def test_spanish_dates_keep_the_day_place_and_qualifier():
    page = geneanet.parse_tree('Nacida el 29\xa0de febrero de 1844 (jueves) - Vexmere\n'
                               'Bautismo\nhacia 2 de marzo de 1844\nQuorlin\n')
    assert page['events'] == [
        dict(event='birth', date='1844-02-29', date_raw='29 de febrero de 1844', place='Vexmere'),
        dict(event='baptism', date='1844-03-02', date_raw='hacia 2 de marzo de 1844',
             qualifier='hacia', place='Quorlin')]
    assert page['warnings'] == []


@pytest.mark.parametrize('date', ['29 de febrero de 1843', '1 de mayo de 18430'])
def test_invalid_spanish_dates_keep_the_raw_date_and_place(date):
    page = geneanet.parse_tree(f'Nacimiento: {date} - Vexmere\n')
    assert page['events'] == [dict(event='birth', date='', date_raw=date, place='Vexmere')]
    assert 'date was not read' in page['warnings'][0]


def test_sources_end_at_the_tree_heading_and_do_not_generate_events():
    page = geneanet.parse_tree('Nacimiento\n1844\nFuentes\nNacimiento: Register 2, F 37\n'
                               'Bautismo: Register 3, fol 8v\nÁrbol genealógico (3)\nChart\n')
    assert page['events'] == [dict(event='birth', date='1844', date_raw='1844', place='')]
    assert page['sources'] == [
        {'for': 'Nacimiento', 'text': 'Register 2, F 37', 'folio': '37', 'from_member_tree': True},
        {'for': 'Bautismo', 'text': 'Register 3, fol 8v', 'folio': '8v', 'from_member_tree': True}]
    assert page['warnings'] == []


def test_sources_before_any_event_survive_menu_trimming():
    page = geneanet.parse_tree('Zorvex\nFuentes\nMatrimonio: Register 3, F. 22v\n')
    assert page['events'] == [] and not page['structured']
    assert page['sources'] == [
        {'for': 'Matrimonio', 'text': 'Register 3, F. 22v', 'folio': '22v', 'from_member_tree': True}]


def test_search_tree_separates_the_spouse_owner_and_generic_date():
    row = geneanet.parse_results_line('Zorvex Cónyuge : Velquim Árbol de fixture Fecha 1811 Vexmere'
                                      ' | https://example.invalid/tree', 'first')
    assert row['structured'] and not row['warnings']
    assert (row['name'], row['spouse'], row['source'], row['owner']) == ('Zorvex', 'Velquim', 'family tree', 'fixture')
    assert (row['event'], row['year'], row['place']) == ('Fecha', 1811, 'Vexmere')


def test_search_archive_keeps_the_collection_range_and_second_date_separate():
    row = geneanet.parse_results_line('Zorvex Archivos: Register 1700-1900 Nacimiento 1811 Vexmere Fecha 1812 Quorlin'
                                      ' | https://example.invalid/archive', 'second')
    assert row['structured'] and row['source'] == 'archives'
    assert row['collection'] == 'Register 1700-1900'
    assert (row['event'], row['year'], row['place']) == ('Nacimiento', 1811, 'Vexmere')
    assert row['extra'] == dict(event='Fecha', year=1812, place='Quorlin')


def test_fuentes_heading_with_trailing_colon_stays_a_source_section():
    page = geneanet.parse_tree('Fuentes:\nNacimiento: Register 2, F 37\nÁrbol genealógico\n')
    assert page['events'] == []
    assert page['sources'] == [{'for': 'Nacimiento', 'text': 'Register 2, F 37', 'folio': '37', 'from_member_tree': True}]


def test_spanish_digit_prefixed_month_abbreviation_is_parsed():
    page = geneanet.parse_tree('Nacimiento: 1 de 7bre de 1800 - Vexmere\n')
    assert page['events'] == [dict(event='birth', date='1800-09-01', date_raw='1 de 7bre de 1800', place='Vexmere')]
    assert page['warnings'] == []


def test_event_after_sources_block_without_heading_is_preserved():
    page = geneanet.parse_tree('Sources\nBirth: Index fol 12\nBorn 1800 - Vexmere\n')
    assert page['sources'] == [{'for': 'Birth', 'text': 'Index fol 12', 'folio': '12', 'from_member_tree': True}]
    assert page['events'] == [dict(event='birth', date='1800', date_raw='1800', place='Vexmere')]
