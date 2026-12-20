"""Synthetic-only place clues: no maps, archives, trees or network."""
import json
from dataclasses import replace
from datetime import date, timedelta
from itertools import combinations

import pytest

from gwt_core.historic_street import Demarcation, StreetObservation, street_parish_clues


OBS = StreetObservation('CASE-1', 'baptism', 'confirmed', 'confirmed', 'LOCAL-A', 'ST-A',
                        '1840', 'OBS-1', True, '1840', ('PRIOR-Z', 'PRIOR-A'))


def allocation(parish='PAR-A', start='1840-01-01', end='1840-12-31',
               extent='whole-street', evidence='MAP-A'):
    return Demarcation('LOCAL-A', 'ST-A', parish, date.fromisoformat(start), date.fromisoformat(end),
                        extent, evidence)


def test_exact_l_v1_input_and_per_parish_audit():
    out = street_parish_clues(OBS, [allocation()])
    assert json.loads(json.dumps(out)) == out
    assert out['l_input'] == {
        'schema_version': 1,
        'target': {'target_key': 'CASE-1', 'act_kind': 'baptism', 'direct_status': 'confirmed',
                   'prior_places': ['PRIOR-Z', 'PRIOR-A']},
        'signals': [{'rule': 'historic-street-parish', 'source_kind': 'historical-boundary',
                     'place_relation': 'dated-jurisdiction', 'evidence_id': 'OBS-1', 'observed_on': '1840',
                     'place_ids': ['PAR-A'], 'identity_status': 'confirmed', 'linked_to_target': True,
                     'time_fit': 'verified'}],
    }
    assert out['candidates'] == [{'target_key': 'CASE-1', 'place_id': 'PAR-A',
                                  'reason': 'single-parish-throughout-observed-period',
                                  'evidence_ids': ['OBS-1', 'MAP-A'], 'status': 'may-prioritise'}]
    assert OBS.prior_places == ('PRIOR-Z', 'PRIOR-A')


def test_crossed_street_keeps_both_even_if_one_source_claims_whole_street():
    west, east = allocation(), allocation('PAR-B', extent='part-of-street', evidence='MAP-B')
    out = street_parish_clues(OBS, [east, west, east])
    assert out == street_parish_clues(OBS, [west, east])
    assert out['status'] == 'alternative'
    assert out['l_input']['signals'][0]['place_ids'] == ['PAR-A', 'PAR-B']
    assert out['l_input']['signals'][0]['time_fit'] == 'verified'
    assert {c['place_id']: c['evidence_ids'] for c in out['candidates']} == {
        'PAR-A': ['OBS-1', 'MAP-A'], 'PAR-B': ['OBS-1', 'MAP-B']}


def test_boundaries_can_change_within_year_without_resolving_which_applies():
    table = [allocation(end='1840-03-03'), allocation('PAR-B', start='1840-03-04', evidence='MAP-B')]
    for seen in ('1840', '1840-03'):
        out = street_parish_clues(replace(OBS, observed_on=seen, search_on=seen), table)
        sig = out['l_input']['signals'][0]
        assert sig['observed_on'] == seen and out['status'] == 'alternative'
        assert sig['place_ids'] == ['PAR-A', 'PAR-B'] and sig['time_fit'] == 'verified'
    for seen, expected in [('1840-03-03', 'PAR-A'), ('1840-03-04', 'PAR-B'), ('1840-02', 'PAR-A')]:
        result = street_parish_clues(replace(OBS, observed_on=seen, search_on=seen), table)
        assert result['status'] == 'may-prioritise'
        assert result['l_input']['signals'][0]['observed_on'] == seen
        assert result['l_input']['signals'][0]['place_ids'] == [expected]


def test_incomplete_coverage_or_partial_street_never_priority():
    for table in ([allocation(extent='part-of-street')], [allocation(end='1840-12-30')],
                  [allocation(end='1840-05-31'), allocation(start='1840-06-02', evidence='MAP-B')]):
        out = street_parish_clues(OBS, table)
        assert out['status'] == 'alternative'
        assert out['l_input']['signals'][0]['place_ids'] == ['PAR-A']
        assert out['l_input']['signals'][0]['time_fit'] == 'unverified'


def test_several_partial_street_records_still_do_not_prove_whole_street_coverage():
    a = allocation(extent='part-of-street')
    b = allocation('PAR-B', extent='part-of-street', evidence='MAP-B')
    out = street_parish_clues(OBS, [a, b])
    assert out['status'] == 'alternative'
    assert out['l_input']['signals'][0]['place_ids'] == ['PAR-A', 'PAR-B']
    assert out['l_input']['signals'][0]['time_fit'] == 'unverified'


def test_contiguous_verified_periods_same_parish_preserve_their_evidence():
    a, b = allocation(end='1840-02-29'), allocation(start='1840-03-01', evidence='MAP-B')
    out = street_parish_clues(OBS, [b, a, b])
    assert out['status'] == 'may-prioritise'
    assert out['candidates'][0]['evidence_ids'] == ['OBS-1', 'MAP-A', 'MAP-B']


def test_missing_date_keeps_all_options_without_producing_a_route_priority():
    old = allocation('PAR-OLD', '1810-01-01', '1810-12-31')
    a = street_parish_clues(replace(OBS, observed_on=None), [old, allocation()])
    assert a['status'] == 'held'
    assert a['l_input']['target']['prior_places'] == ['PRIOR-Z', 'PRIOR-A']
    assert a['l_input']['signals'][0]['observed_on'] is None
    assert a['l_input']['signals'][0]['place_ids'] == ['PAR-A', 'PAR-OLD']
    assert a['l_input']['signals'][0]['time_fit'] == 'unverified'
    assert [r['status'] for r in a['candidates']] == ['held', 'held']


@pytest.mark.parametrize('field,value', [('identity_status', 'unresolved'),
                                        ('direct_status', 'unresolved'), ('linked_to_target', False)])
def test_known_boundary_is_not_an_identity(field, value):
    a = street_parish_clues(replace(OBS, **{field: value}), [allocation()])
    assert a['status'] == a['candidates'][0]['status'] == 'held'
    assert a['l_input']['target']['prior_places'] == ['PRIOR-Z', 'PRIOR-A']
    assert a['l_input']['signals'][0]['time_fit'] == 'verified'


def test_unknown_street_and_outside_validity_are_not_negative():
    rows = [replace(allocation(), locality_id='LOCAL-B'), replace(allocation(), street_id='st-A'),
            allocation(start='1900-01-01', end='1900-12-31')]
    out = street_parish_clues(OBS, rows)
    assert out['status'] == 'held' and out['reason'] == 'no-documented-allocation'
    assert out['l_input']['signals'] == out['candidates'] == []
    assert out['l_input']['target']['prior_places'] == ['PRIOR-Z', 'PRIOR-A']


@pytest.mark.parametrize('value', ['1840-2', '1840-02-30', '1839-02-29', '1840-00', '0000',
                                  '1840?', '1840-01-01T00:00', '１８４０', True, 1840, ''])
def test_no_invented_or_invalid_dates(value):
    with pytest.raises(ValueError):
        replace(OBS, observed_on=value)


@pytest.mark.parametrize('value', ['https://invalid.test/name', 'LA CALLE', ' x', '', 'A'*97, 'X\nY', '.DOC'])
def test_reject_nonopaque_ids(value):
    with pytest.raises(ValueError):
        replace(OBS, street_id=value)


def test_opaque_ids_can_be_unicode_and_are_not_normalized_or_folded():
    o = replace(OBS, street_id='É-1:_+a.b', locality_id='_Δ')
    row = replace(allocation(), locality_id='_Δ', street_id='É-1:_+a.b')
    wrong = replace(row, street_id='é-1:_+a.b', parish_id='PAR-B')
    assert street_parish_clues(o, [wrong, row])['l_input']['signals'][0]['place_ids'] == ['PAR-A']


def test_validates_previous_routes_and_documentary_fields():
    with pytest.raises(ValueError):
        replace(OBS, prior_places=('OLD', 'OLD'))
    with pytest.raises(ValueError):
        replace(OBS, linked_to_target='true')
    with pytest.raises(ValueError):
        allocation(start='1840-03-01', end='1840-02-29')
    with pytest.raises(ValueError):
        allocation(extent='unknown')
    with pytest.raises(ValueError):
        replace(allocation(), evidence_id='')


def test_last_supported_day_has_no_ordinal_overflow():
    last = replace(OBS, observed_on='9999-12-31', search_on='9999-12-31')
    table = [allocation(start='9999-01-01', end='9999-12-31')]
    assert street_parish_clues(last, table)['status'] == 'may-prioritise'


def test_interval_union_agrees_with_per_day_oracle_in_a_leap_month():
    low = date(1840, 2, 1)
    ranges = [(0, 0), (0, 13), (0, 14), (0, 28), (1, 28), (13, 28), (14, 28), (15, 28), (28, 28)]
    o = replace(OBS, observed_on='1840-02', search_on='1840-02')
    for size in range(1, 4):
        for spans in combinations(ranges, size):
            table = [allocation(start=(low + timedelta(days=a)).isoformat(),
                                end=(low + timedelta(days=b)).isoformat(), evidence=f'MAP-{i}')
                     for i, (a, b) in enumerate(spans)]
            days = {day for a, b in spans for day in range(a, b + 1)}
            fit = street_parish_clues(o, table)['l_input']['signals'][0]['time_fit']
            assert (fit == 'verified') == (len(days) == 29), spans


@pytest.mark.parametrize('search_on', ['1811', '1841', None])
def test_year_of_event_search_does_not_borrow_later_street_observation(search_on):
    table = [allocation(), allocation('PAR-OLD', '1800-01-01', '1839-12-31', evidence='MAP-OLD')]
    out = street_parish_clues(replace(OBS, search_on=search_on), table)
    sig = out['l_input']['signals'][0]
    assert out['status'] == 'alternative' and out['search_on'] == search_on
    assert sig['observed_on'] == '1840' and sig['time_fit'] == 'unverified'
    assert sig['place_ids'] == ['PAR-A', 'PAR-OLD']


def test_last_year_only_street_observation_can_cover_narrower_sought_period():
    out = street_parish_clues(replace(OBS, search_on='1840-02-01'), [allocation()])
    assert out['l_input']['signals'][0]['observed_on'] == '1840'
    assert out['status'] == 'may-prioritise'
