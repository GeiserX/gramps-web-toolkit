"""Invented paired columns in one physical bilingual act."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gwt_transcription_review as T


def field(state, key=None):
    return dict(state=state, value_id=key)


def manifest():
    scope = dict(book='DEMO-B', edition='DEMO-E', image=40, entry='ACT-3')
    return dict(schema_version=1, paired_verified=True,
        left=scope | dict(column='left', language='es', full_column_checked=True,
                          fields={'father':field('present','P-A'),'mother':field('present','P-B'), 'birth-place':field('present','PL-A')}),
        right=scope | dict(column='right', language='fr', full_column_checked=True,
                          fields={'father':field('present','P-A'),'mother':field('present','P-C'), 'birth-place':field('not-stated')}))


def test_pairs_role_bound_clauses_without_returning_the_readings():
    got = T.parallel_columns(manifest())
    assert got == dict(schema_version=1, status='review-columns', results=[
        dict(field='birth-place', status='only-left'), dict(field='father', status='same-reviewed-key'),
        dict(field='mother', status='review-difference')], scope='paired reading only; not two originals or a translated fact')


@pytest.mark.parametrize('change', [dict(image=41),dict(edition='OTHER'),dict(book='OTHER'),dict(entry='ACT-4'),
                                   dict(column='left'),dict(language='es')])
def test_shared_heading_does_not_prove_same_act(change):
    m = manifest()
    m['right'].update(change)
    assert T.parallel_columns(m)['status'] == 'keep-separate'


def test_unreadable_unchecked_or_partial_columns_do_not_become_omissions():
    for state in ('unreadable','unchecked'):
        m = manifest()
        m['right']['fields']['birth-place'] = field(state)
        assert T.parallel_columns(m)['results'][0]['status'] == 'review-unread'
    m = manifest()
    m['right']['full_column_checked'] = False
    assert T.parallel_columns(m)['results'][0]['status'] == 'review-unread'
    m = manifest()
    del m['right']['fields']['birth-place']
    assert T.parallel_columns(m)['results'][0]['status'] == 'review-unread'
    m['paired_verified'] = False
    assert T.parallel_columns(m)['status'] == 'keep-separate'


def test_unknown_field_or_unattached_value_fails_closed():
    m = manifest()
    m['right']['fields']['birth-place'] = field('not-stated','PL-SECRET')
    with pytest.raises(ValueError): T.parallel_columns(m)
    m = manifest()
    m['left']['fields']['free-prose'] = field('present','P-A')
    with pytest.raises(ValueError): T.parallel_columns(m)


def test_cli_does_not_echo_identifier_values_and_bytes_stay_equal(tmp_path,capsys):
    p = tmp_path/'columns.json'
    raw = json.dumps(manifest() | dict(note='DO-NOT-RETURN'))
    p.write_text(raw)
    assert T.main(['parallel-columns',str(p)]) == 0
    got = capsys.readouterr()
    assert json.loads(got.out)['status'] == 'review-columns' and not got.err
    assert all(v not in got.out for v in ('DO-NOT-RETURN','DEMO-B','ACT-3','PL-A','P-C')) and p.read_text() == raw
