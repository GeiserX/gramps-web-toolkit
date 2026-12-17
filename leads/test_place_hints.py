"""Invented local inputs for the additive place-hint contract."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(__file__))
import gwt_leads as L


CASES = [
    ('witness-locality', 'witness-act', 'presence', 'death', 'alternative'),
    ('civil-death-origin', 'civil-death', 'origin', 'baptism', 'alternative'),
    ('bride-parish', 'bride-document', 'residence', 'marriage', 'may-prioritise'),
    ('padron-origin', 'household-register', 'origin', 'birth', 'alternative'),
    ('institution-locality', 'institution-mention', 'institution', 'burial', 'alternative'),
    ('historic-street-parish', 'historical-boundary', 'dated-jurisdiction', 'birth', 'may-prioritise'),
]


def manifest(rule=CASES[0]):
    name, source, relation, act, _ = rule
    return dict(schema_version=1,
                target=dict(target_key=f'{act}:I-DEMO', act_kind=act, direct_status='confirmed', prior_places=['P-OLD']),
                signals=[dict(rule=name, source_kind=source, place_relation=relation, evidence_id='EV-1',
                              observed_on='1840-03', place_ids=['P-NEW'], identity_status='confirmed',
                              linked_to_target=True, time_fit='verified', literal='not in output')])


@pytest.mark.parametrize('rule', CASES)
def test_an_attested_signal_adds_a_route_without_replacing_the_previous_place(rule):
    m = manifest(rule)
    report = L.place_hints(m)
    assert report['prior_places'] == ['P-OLD']
    assert report['place_ids'] == ['P-OLD', 'P-NEW']
    assert len(report['routes']) == 1
    route = report['routes'][0]
    assert route['place_id'] == 'P-NEW' and route['status'] == rule[-1]
    assert route['observations'] == [dict(rule=rule[0], evidence_id='EV-1', observed_on='1840-03')]
    assert 'not in output' not in str(report)


@pytest.mark.parametrize('field,value,reason', [
    ('identity_status', 'unresolved', 'identity-unresolved'),
    ('linked_to_target', False, 'not-linked-to-target'),
    ('observed_on', None, 'date-not-recorded'),
    ('act_kind', 'marriage', 'incompatible-signal'),
    ('direct_status', 'unresolved', 'direct-line-unresolved'),
    ('source_kind', 'witness-act', 'incompatible-signal'),
    ('place_relation', 'residence', 'incompatible-signal'),
])
def test_uncertain_or_incompatible_evidence_adds_no_route(field, value, reason):
    m = manifest(CASES[1])
    (m['target'] if field in ('act_kind', 'direct_status') else m['signals'][0])[field] = value
    report = L.place_hints(m)
    assert report['routes'] == [] and report['place_ids'] == ['P-OLD']
    assert report['held'] == [dict(evidence_id='EV-1', reason=reason)]


def test_a_bride_or_boundary_claim_cannot_erase_ambiguity():
    for case in (CASES[2], CASES[5]):
        m = manifest(case)
        m['signals'][0]['place_ids'] = ['P-NEW', 'P-OTHER']
        assert [r['status'] for r in L.place_hints(m)['routes']] == ['alternative', 'alternative']
        m['signals'][0].update(place_ids=['P-NEW'], time_fit='unverified')
        assert L.place_hints(m)['routes'][0]['status'] == 'alternative'


def test_distinct_possible_priorities_are_retained_without_picking_one():
    m = manifest(CASES[2])
    m['signals'].append(dict(m['signals'][0], evidence_id='EV-2', place_ids=['P-OTHER']))
    assert [r['status'] for r in L.place_hints(m)['routes']] == ['alternative', 'alternative']


def test_equal_ids_are_deduplicated_but_similar_ids_and_source_observations_are_not():
    m = manifest()
    m['signals'] += [dict(m['signals'][0], evidence_id='EV-2', observed_on='1840', place_ids=['P-NEW', 'p-NEW']),
                     dict(m['signals'][0])]
    m['target']['prior_places'].append('P-NEW')
    report = L.place_hints(m)
    assert [r['place_id'] for r in report['routes']] == ['P-NEW', 'p-NEW']
    assert [(x['evidence_id'], x['observed_on']) for x in report['routes'][0]['observations']] == [('EV-1', '1840-03'), ('EV-2', '1840')]
    assert report['place_ids'] == ['P-OLD', 'P-NEW', 'p-NEW']


@pytest.mark.parametrize('case', ['duplicate-key', 'bad-schema', 'non-bool', 'bad-date', 'empty-places', 'raw-url', 'duplicate-place'])
def test_place_hint_cli_returns_no_report_for_invalid_input(tmp_path, case):
    m = manifest()
    s = m['signals'][0]
    if case == 'bad-schema': m['schema_version'] = True
    if case == 'non-bool': s['linked_to_target'] = 'yes'
    if case == 'bad-date': s['observed_on'] = '1840-02-30'
    if case == 'empty-places': s['place_ids'] = []
    if case == 'raw-url': s['evidence_id'] = 'https://example.org/secret'
    if case == 'duplicate-place': s['place_ids'] = ['P-NEW', 'P-NEW']
    text = '{"schema_version":1,"schema_version":1}' if case == 'duplicate-key' else json.dumps(m)
    path = tmp_path / 'input.json'
    path.write_text(text, encoding='utf-8')
    process = subprocess.run([sys.executable, str(Path(L.__file__)), 'place-hints', str(path)], capture_output=True, text=True)
    assert process.returncode == 2 and not process.stdout and 'gwt-leads place-hints:' in process.stderr
    assert text == path.read_text(encoding='utf-8')


def test_padron_residence_is_not_origin_and_origin_is_not_the_brides_parish():
    padron = manifest(CASES[3])
    padron['signals'][0].update(place_relation='residence')
    assert L.place_hints(padron)['held'][0]['reason'] == 'incompatible-signal'
    bride = manifest(CASES[2])
    bride['signals'][0].update(place_relation='origin')
    assert L.place_hints(bride)['held'][0]['reason'] == 'incompatible-signal'


def test_conflicting_claims_for_one_signal_cannot_establish_priority():
    m = manifest(CASES[2])
    m['signals'].append(dict(m['signals'][0], observed_on='1840-05', place_ids=['P-OTHER']))
    with pytest.raises(ValueError, match='conflicting place hints'):
        L.place_hints(m)


def test_ambiguous_geography_does_not_veto_a_separate_verified_priority():
    m = manifest(CASES[2])
    extra = manifest(CASES[5])['signals'][0]
    m['signals'].append(dict(extra, evidence_id='EV-2', place_ids=['P-NEW', 'P-OTHER']))
    assert [(r['place_id'], r['status']) for r in L.place_hints(m)['routes']] == [
        ('P-NEW', 'may-prioritise'), ('P-OTHER', 'alternative'),
    ]


def test_disjoint_contemporary_hints_leave_every_place_as_an_alternative():
    m = manifest(CASES[2])
    extra = manifest(CASES[5])['signals'][0]
    m['signals'].append(dict(extra, evidence_id='EV-2', place_ids=['P-B', 'P-C']))
    report = L.place_hints(m)
    assert [(r['place_id'], r['status']) for r in report['routes']] == [
        ('P-NEW', 'alternative'), ('P-B', 'alternative'), ('P-C', 'alternative'),
    ]


def test_overlapping_contemporary_hints_keep_the_single_common_place_prioritised():
    m = manifest(CASES[2])
    extra = manifest(CASES[5])['signals'][0]
    m['signals'].append(dict(extra, evidence_id='EV-2', place_ids=['P-NEW', 'P-C']))
    report = L.place_hints(m)
    assert [(r['place_id'], r['status']) for r in report['routes']] == [
        ('P-NEW', 'may-prioritise'), ('P-C', 'alternative'),
    ]


def test_narrowing_ambiguous_hints_without_a_single_attestation_stay_alternatives():
    m = manifest(CASES[2])
    m['signals'][0]['place_ids'] = ['P-NEW', 'P-B']
    extra = manifest(CASES[5])['signals'][0]
    m['signals'].append(dict(extra, evidence_id='EV-2', place_ids=['P-NEW', 'P-C']))
    report = L.place_hints(m)
    assert [r['status'] for r in report['routes']] == ['alternative', 'alternative', 'alternative']


def test_ordinary_hints_never_veto_a_verified_priority():
    pairs = [(CASES[2], CASES[0]), (CASES[2], CASES[3]),
             (('historic-street-parish', 'historical-boundary', 'dated-jurisdiction', 'death', 'may-prioritise'), CASES[4])]
    for priority_rule, ordinary in pairs:
        m = manifest(priority_rule)
        extra = manifest(ordinary)['signals'][0]
        m['signals'].append(dict(extra, evidence_id='EV-2', place_ids=['P-B']))
        report = L.place_hints(m)
        assert [(r['place_id'], r['status']) for r in report['routes']] == [
            ('P-NEW', 'may-prioritise'), ('P-B', 'alternative'),
        ]


def test_unverified_contemporary_hint_does_not_veto_a_verified_priority():
    m = manifest(CASES[2])
    extra = manifest(CASES[5])['signals'][0]
    m['signals'].append(dict(extra, evidence_id='EV-2', time_fit='unverified', place_ids=['P-B']))
    report = L.place_hints(m)
    assert [(r['place_id'], r['status']) for r in report['routes']] == [
        ('P-NEW', 'may-prioritise'), ('P-B', 'alternative'),
    ]
