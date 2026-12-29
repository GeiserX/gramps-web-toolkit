"""Fictional records: the derived verdict, derived dates and dependent acts of the marriage and baptism comparison."""
from datetime import date
import json

import pytest

from gwt_check import derived_dates as D
from gwt_check import wedding_baptism as W
from test_wedding_baptism import fixture, person, place


def single():
    data = fixture()
    data['bodas'] = [b for b in data['bodas'] if b['id'] == 'M1-A']
    return data


def baptisms(result):
    return [b for row in result['bodas'] for b in row['bautismos']]


def test_one_fitting_baptism_is_a_candidate_with_its_anchors():
    result = W.cross(single())['resultados'][0]
    b, = baptisms(result)
    assert result['veredicto'] == 'candidato' and b['veredicto'] == 'candidato'
    assert b['anclas'] == {'coinciden': ['origen', 'padre', 'madre'], 'diferencias': [], 'faltan': [], 'dudosos': [],
                           'fechas_derivadas': False, 'depende_de_otra_acta': False}
    assert result['estado'] == 'candidato_pendiente_de_original'  # the states are unchanged


@pytest.mark.parametrize(('baptism_father', 'verdict'), [(None, 'candidato'), ('Padre ?', 'competir')])
def test_a_crossed_marriage_keeps_its_anchors_but_leaves_the_verdict_to_the_baptism(baptism_father, verdict):
    data = single()
    if baptism_father is not None:
        data['bautismos'][0]['persona']['padre'] = baptism_father
    output = W.cross(data)
    result, = output['resultados']
    wedding, = result['bodas']
    baptism, = wedding['bautismos']
    assert wedding['estado'] == 'cruce_realizado' and 'veredicto' not in wedding
    assert wedding['anclas'] == {'coinciden': [], 'diferencias': [], 'faltan': [], 'dudosos': [],
                                 'fechas_derivadas': False, 'depende_de_otra_acta': False}
    assert baptism['veredicto'] == result['veredicto'] == verdict
    assert output['confirma_filiacion'] is False


def test_a_doubtful_field_competes_and_never_becomes_a_candidate():
    data = single()
    data['bautismos'][0]['persona']['padre'] = 'Padre ?'
    result = W.cross(data)['resultados'][0]
    assert result['veredicto'] == 'competir'
    assert [b['veredicto'] for b in baptisms(result)] == ['competir']


def test_two_equal_baptisms_compete_and_none_is_a_candidate():
    data = single()
    other = json.loads(json.dumps(data['bautismos'][0]))
    other.update(id='B2', asiento=place('LB-2', '010r', '4'))
    data['bautismos'].append(other)
    result = W.cross(data)['resultados'][0]
    assert result['estado'] == 'ambiguo' and result['veredicto'] == 'competir'


def test_no_baptism_is_insufficient():
    data = single()
    data['bautismos'] = []
    result = W.cross(data)['resultados'][0]
    assert result['veredicto'] == 'insuficiente'
    assert [r['veredicto'] for r in result['bodas']] == ['insuficiente']


def test_no_marriage_is_insufficient():
    data = single()
    data['bodas'] = []
    assert W.cross(data)['resultados'][0]['veredicto'] == 'insuficiente'


@pytest.mark.parametrize('side', ['bodas', 'bautismos'])
def test_a_dependent_act_holds_a_candidate_back(side):
    data = single()
    data[side][0]['depende_de'] = 'B1' if side == 'bodas' else 'M1-A'
    result = W.cross(data)['resultados'][0]
    b, = baptisms(result)
    assert result['veredicto'] == 'competir' and b['veredicto'] == 'competir'
    assert b['anclas']['depende_de_otra_acta'] is True
    assert b['estado'] == 'compatible_pendiente_de_original'


def test_a_dependent_act_never_lifts_a_weaker_verdict():
    data = single()
    data['bautismos'][0]['persona']['padre'] = 'Padre ?'
    data['bautismos'][0]['depende_de'] = 'M1-A'
    assert W.cross(data)['resultados'][0]['veredicto'] == 'competir'
    data['bautismos'] = []
    assert W.cross(data)['resultados'][0]['veredicto'] == 'insuficiente'


def test_a_dependency_on_an_unknown_id_is_refused_without_showing_it():
    data = single()
    data['bodas'][0]['depende_de'] = 'NOEXISTE'
    with pytest.raises(W.BatchError) as e:
        W.cross(data)
    assert 'NOEXISTE' not in str(e.value) and 'depende_de' in str(e.value)


def test_depende_de_must_be_a_key():
    data = single()
    data['bodas'][0]['depende_de'] = 'dos palabras'
    with pytest.raises(W.BatchError):
        W.cross(data)


def test_the_dependency_is_not_a_conflict_between_two_cards_of_one_act():
    data = fixture()
    data['bodas'][0]['depende_de'] = 'B1'
    result = W.cross(data)['resultados'][0]
    assert result['bodas'][0]['boda_indice']['fichas'] == ['M1-A', 'M1-B']
    assert 'caras_de_boda_en_conflicto' not in json.dumps(result)


def test_republican_day_and_its_one_day_margin():
    # Year 4 began on 23 September 1795, so 12 brumaire is day 42 of the year.
    assert D.republican('rep:4:brumaire:12') == (date(1795, 11, 2), date(1795, 11, 4))
    assert D.republican('rep:1:vendemiaire:1') == (date(1792, 9, 21), date(1792, 9, 23))


def test_republican_month_and_year_cover_every_day_of_them():
    assert D.republican('rep:2:nivose') == (date(1793, 12, 20), date(1794, 1, 20))
    first, last = D.republican('rep:14')
    assert first == date(1805, 9, 22) and last == date(1806, 1, 1)


def test_year_14_ends_on_10_nivose_and_nothing_after_it_is_accepted():
    assert D.republican('rep:14:nivose:10') == (date(1805, 12, 30), date(1806, 1, 1))
    assert D.republican('rep:14:nivose') == (date(1805, 12, 21), date(1806, 1, 1))
    for text in ('rep:14:nivose:11', 'rep:14:nivose:15', 'rep:14:pluviose', 'rep:14:fructidor:30',
                 'rep:14:complementaire:1', 'rep:14:germinal:1'):
        with pytest.raises(ValueError):
            D.republican(text)


def test_the_extra_days_exist_only_in_the_leap_years():
    assert D.republican('rep:3:complementaire:6')[0] == date(1795, 9, 21)
    for text in ('rep:4:complementaire:6', 'rep:3:complementaire:7', 'rep:3:brumaire:31', 'rep:0', 'rep:15',
                 'rep:4:brumario:1', 'rep:4:brumaire:0', 'rep:x'):
        with pytest.raises(ValueError):
            D.republican(text)


def test_two_consecutive_years_make_one_range_and_nothing_else_does():
    assert D.year_range('1793/1794') == (date(1793, 1, 1), date(1794, 12, 31))
    for text in ('1793/1795', '1794/1793', '1793/1793', '93/94'):
        with pytest.raises(ValueError):
            D.year_range(text)
    assert D.derived('1793-05-01') is None and D.derived(None) is None and D.derived(1793) is None


def test_a_derived_date_is_flagged_and_does_not_pass_for_the_written_one():
    data = single()
    data['bodas'][0]['fecha'] = 'rep:4:brumaire:12'
    data['bautismos'][0]['fecha'] = '1774'
    result = W.cross(data)['resultados'][0]
    b, = baptisms(result)
    assert result['veredicto'] == 'candidato' and b['anclas']['fechas_derivadas'] is True
    assert result['bodas'][0]['diana_bautismo']['anterior_a'] == '1795-11-04'


def test_a_republican_marriage_before_the_baptism_is_not_a_match():
    data = single()
    data['bodas'][0]['fecha'] = 'rep:2:brumaire:1'
    data['bautismos'][0]['fecha'] = '1795'
    result = W.cross(data)['resultados'][0]
    assert result['veredicto'] == 'insuficiente' and baptisms(result)[0]['veredicto'] == 'insuficiente'


def test_a_year_range_is_never_read_as_an_order():
    data = single()
    data['bodas'][0]['fecha'] = '1798/1799'
    data['bautismos'][0]['fecha'] = '1798'
    result = W.cross(data)['resultados'][0]
    assert result['veredicto'] != 'candidato'


@pytest.mark.parametrize('text', ['rep:4:brumaire:31', '1793/1795', 'rep:15', '1827-13', 'junio 1827'])
def test_a_wrong_date_is_refused_where_it_stands_and_never_shown(text):
    data = single()
    data['bodas'][0]['fecha'] = text
    with pytest.raises(W.BatchError) as e:
        W.cross(data)
    assert text not in str(e.value) and 'fecha' in str(e.value) and 'bodas' in str(e.value)


def test_every_row_and_the_target_carry_anchors_even_without_a_cross():
    data = single()
    data['bautismos'] = []
    result = W.cross(data)['resultados'][0]
    row, = result['bodas']
    assert row['veredicto'] == 'insuficiente'
    assert row['anclas'] == {'coinciden': [], 'diferencias': [], 'faltan': [], 'dudosos': [],
                             'fechas_derivadas': False, 'depende_de_otra_acta': False}
    assert result['anclas'] == {'bodas': 1, 'bautismos_candidatos': 0, 'bautismos_que_compiten': 0,
                                'fechas_derivadas': False, 'depende_de_otra_acta': False}


def test_the_anchors_of_a_marriage_without_a_name_list_what_agrees():
    data = fixture()
    data['objetivos'][0]['adulto'] = 'Zorvalo Almarzo'
    data['bodas'] = [b for b in data['bodas'] if b['id'] == 'M1-A']
    data['bodas'][0]['novio']['nombre'] = None
    result = W.cross(data)['resultados'][0]
    row, = [r for r in result['bodas'] if r['estado'] == 'nombre_contrayente_no_transcrito']
    assert row['veredicto'] == 'competir' and 'nombre' in row['anclas']['faltan']
    assert {'origen', 'padre', 'madre'} <= set(row['anclas']['coinciden'])


def test_a_baptism_with_cards_in_conflict_competes_and_shows_where():
    data = single()
    second = json.loads(json.dumps(data['bautismos'][0]))
    second['id'] = 'B2'
    second['persona']['padre'] = 'Padre Distinto'
    data['bautismos'].append(second)
    b, = baptisms(W.cross(data)['resultados'][0])
    assert b['estado'] == 'fichas_bautismales_en_conflicto' and b['veredicto'] == 'competir'
    assert b['anclas']['diferencias'] == ['persona.padre'] and b['anclas']['depende_de_otra_acta'] is False


def test_a_dependency_cannot_point_at_its_own_row_or_its_own_act():
    data = single()
    data['bodas'][0]['depende_de'] = 'M1-A'
    with pytest.raises(W.BatchError) as e:
        W.cross(data)
    assert 'the act itself' in str(e.value)
    data = fixture()
    data['bodas'][0]['depende_de'] = 'M1-B'  # the other card of the same act
    with pytest.raises(W.BatchError):
        W.cross(data)


def test_an_id_in_both_lists_is_not_an_unambiguous_dependency():
    data = single()
    data['bautismos'][0]['id'] = 'X1'
    data['bodas'][0]['id'] = 'X1'
    data['bodas'][0]['depende_de'] = None
    assert W.cross(data)['resultados'][0]['veredicto'] == 'candidato'  # the same id in two lists is still allowed
    data['bodas'].append(json.loads(json.dumps(data['bodas'][0])))
    data['bodas'][1].update(id='M2', asiento=place('LM-2', '010v', '1'), depende_de='X1')
    with pytest.raises(W.BatchError) as e:
        W.cross(data)
    assert 'ambiguous' in str(e.value) and 'X1' not in str(e.value)


@pytest.mark.parametrize('spouse,state,verdict,slot', [
    (None, 'falta_conyuge', 'competir', 'faltan'),
    ('Otra Persona', 'conyuge_incompatible', 'insuficiente', 'diferencias'),
    ('Quirell Brine?', 'conyuge_dudoso', 'competir', 'dudosos')])
def test_the_anchors_name_the_spouse_where_the_spouse_is_the_problem(spouse, state, verdict, slot):
    data = single()
    data['bodas'][0]['novia'] = person(spouse)
    row, = W.cross(data)['resultados'][0]['bodas']
    assert row['estado'] == state and row['veredicto'] == verdict
    assert row['anclas'][slot] == ['conyuge']
    assert all(row['anclas'][other] == [] for other in ('faltan', 'diferencias', 'dudosos') if other != slot)


def test_another_groom_name_is_listed_as_the_field_that_differs():
    data = single()
    data['bodas'][0]['novio']['nombre'] = 'Mario Distinto'
    rows = W.cross(data)['resultados'][0]['bodas']
    assert all(r['anclas']['diferencias'] == ['nombre'] for r in rows if r['estado'] == 'nombre_contrayente_distinto')
