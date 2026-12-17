"""Invented competing candidates; no identity verdict or tree reads."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gwt_who as W


def manifest():
    def candidate(cid, occupation):
        return dict(candidate_id=cid, facts={
            'father-occupation': dict(value_id=occupation, verified=True),
            'mother-origin': dict(value_id='V-SAME', verified=True),
            'spouse': dict(value_id=cid + '-S', verified=True),
        })
    return dict(schema_version=1, candidates=[candidate('DEMO-A','O-A'), candidate('DEMO-B','O-B')], known_fields=[],
                checks=[dict(field=field, source_key=source, images=images, locator_verified=True, comparable=True)
                        for field, source, images in [('father-occupation','ACT-P',1), ('mother-origin','ACT-M',1),
                                                      ('spouse','ACT-S',2)]])


def test_returns_smallest_distinguishing_check_not_candidate_identity():
    data = manifest()
    before = json.dumps(data)
    assert W.discriminant(data) == dict(schema_version=1, status='check-field', candidate_count=2,
        checks=[dict(field='father-occupation', source_key='ACT-P', images=1)], scope='next checks only; no identity verdict')
    assert json.dumps(data) == before


@pytest.mark.parametrize('change', ['same-value', 'unverified-fact', 'unread-fact', 'wrong-role', 'unverified-source', 'incomparable', 'known'])
def test_weak_or_shared_field_is_not_a_discriminant(change):
    m = manifest()
    m['checks'] = m['checks'][:2]
    a = m['candidates'][0]['facts']
    if change == 'same-value': a['father-occupation']['value_id'] = 'O-B'
    if change == 'unverified-fact': a['father-occupation']['verified'] = False
    if change == 'unread-fact': del a['father-occupation']
    if change == 'wrong-role': a['mother-occupation'] = a.pop('father-occupation')
    if change == 'unverified-source': m['checks'][0]['locator_verified'] = False
    if change == 'incomparable': m['checks'][0]['comparable'] = False
    if change == 'known': m['known_fields'] = ['father-occupation']
    assert W.discriminant(m)['status'] == 'no-single-verified-check'


def test_ties_keep_distinct_checks_once_and_missing_third_rival_never_disappears():
    m = manifest()
    m['checks'][2]['images'] = 1
    m['checks'].append(dict(m['checks'][0]))
    assert [r['field'] for r in W.discriminant(m)['checks']] == ['father-occupation', 'spouse']
    m['candidates'].append(dict(candidate_id='DEMO-C', facts={}))
    assert W.discriminant(m)['checks'] == []


@pytest.mark.parametrize('error', ['duplicate', 'no-rival', 'invalid-flag', 'boolean-cost', 'url', 'contradictory-cost'])
def test_bad_input_produces_no_result(error):
    m = manifest()
    if error == 'duplicate': m['candidates'].append(dict(m['candidates'][0]))
    if error == 'no-rival': m['candidates'].pop()
    if error == 'invalid-flag': m['checks'][0]['locator_verified'] = 'yes'
    if error == 'boolean-cost': m['checks'][0]['images'] = True
    if error == 'url': m['checks'][0]['source_key'] = 'https://example.org/p'
    if error == 'contradictory-cost': m['checks'].append(m['checks'][0] | dict(images=2))
    with pytest.raises(ValueError):
        W.discriminant(m)


def test_cli_does_not_load_dump_or_echo_private_candidate_markers(tmp_path, capsys, monkeypatch):
    m = manifest() | dict(note='PRIVATE-NOTE')
    f = tmp_path/'matrix.json'
    f.write_text(json.dumps(m))
    def forbidden(*a, **k):
        raise AssertionError('any dump read is outside the command')
    monkeypatch.setattr(W.sib, 'load_dump', forbidden)
    assert W.main(['discriminant', str(f)]) == 0
    out = capsys.readouterr().out
    assert 'DEMO-A' not in out and 'O-A' not in out and 'PRIVATE-NOTE' not in out
    assert json.loads(out)['checks'][0]['source_key'] == 'ACT-P'
