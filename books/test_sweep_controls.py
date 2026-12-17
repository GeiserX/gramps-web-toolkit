"""Invented blind sweep controls, kept out of ordinary sweep state."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gwt_sweep as S


def payload():
    scope = dict(schema_version=1, edition='ED-DEMO', book='BOOK-DEMO', batch='B-01', first_image=40, last_image=55)
    return (scope | {'controls': [dict(image=42, side='right', entry=3, legible=True, verified_before_batch=True)]},
            scope | {'observations': [dict(image=42, side='right', entry=3)]})


def test_exact_check_is_detected_without_exposing_controls_or_coverage():
    controls, read = payload()
    result = S.check_controls(controls, read)
    assert result == dict(schema_version=1, status='controls-observed', eligible=1, detected=1, omitted=0,
                          scope='control check only; not coverage or a negative finding')


@pytest.mark.parametrize('change', [dict(image=43), dict(side='left'), dict(entry=4)])
def test_coincident_date_but_different_image_side_or_entry_is_not_a_hit(change):
    controls, read = payload()
    controls['controls'][0]['date'] = '1750-01-01'
    read['observations'][0].update(date='1750-01-01', **change)
    out = S.check_controls(controls, read)
    assert (out['status'], out['eligible'], out['detected'], out['omitted']) == ('review-needed', 1, 0, 1)


@pytest.mark.parametrize('change', [dict(legible=False), dict(verified_before_batch=False)])
def test_unreadable_or_posthoc_control_is_not_counted(change):
    controls, read = payload()
    controls['controls'][0].update(change)
    assert S.check_controls(controls, read)['status'] == 'no-control'


@pytest.mark.parametrize('change', [dict(book='OTHER'), dict(batch='B-02'), dict(edition='ED-OTHER'), dict(last_image=56)])
def test_other_scope_does_not_score_controls(change):
    controls, read = payload()
    read.update(change)
    got = S.check_controls(controls, read)
    assert got['status'] == 'scope-mismatch' and 'eligible' not in got


def test_duplicates_count_once_and_conflicting_eligibility_is_rejected():
    controls, read = payload()
    controls['controls'] *= 2
    read['observations'] *= 2
    assert S.check_controls(controls, read)['detected'] == 1
    controls['controls'].append(controls['controls'][0] | {'legible': False})
    with pytest.raises(ValueError):
        S.check_controls(controls, read)


@pytest.mark.parametrize('change', [dict(image=56), dict(entry=True), dict(side='unknown')])
def test_invalid_observation_fails_closed(change):
    controls, read = payload()
    read['observations'][0].update(change)
    with pytest.raises(ValueError):
        S.check_controls(controls, read)


def test_cli_cannot_read_or_change_state_and_keeps_controls_private(tmp_path, capsys, monkeypatch):
    cp, rp, state = (tmp_path/name for name in ('controls.json', 'read.json', 'state.json'))
    controls, read = payload()
    controls['note'] = 'NEVER-RETURN-THIS'
    for f, data in ((cp, controls), (rp, read), (state, {'opaque': 'unchanged'})):
        f.write_text(json.dumps(data))
    before = [p.read_bytes() for p in (cp, rp, state)]
    def forbidden(*args):
        raise AssertionError('sweep state must not be accessed')
    monkeypatch.setattr(S, 'load', forbidden)
    monkeypatch.setattr(S, 'save', forbidden)
    assert S.main(['--state', str(state), 'check-controls', '--controls', str(cp), '--observations', str(rp)]) == 0
    got = capsys.readouterr()
    assert 'NEVER-RETURN-THIS' not in got.out and '42' not in got.out and not got.err
    assert [p.read_bytes() for p in (cp, rp, state)] == before
