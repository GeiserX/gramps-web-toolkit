"""Invented query fingerprints for two listings of the same index."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gwt_independent as I


def manifest():
    search = dict(dataset='DATA-DEMO', version='ED-3', scope='FULL-DEMO', query='a'*64,
                  behavior='EXACT-DEMO', mode='index-only', origin_verified=True, equivalent_behavior=True)
    return dict(schema_version=1, previous=search | dict(portal='PORTAL-A', completed_verified=True),
                planned=search | dict(portal='PORTAL-B'))


def test_exact_shared_version_and_completed_query_only_suggest_reuse():
    assert I.index_reuse(manifest()) == dict(schema_version=1, status='review-reuse',
        scope='index lookup cue only; not a search result, reading or negative on an original')


@pytest.mark.parametrize('change', [dict(portal='PORTAL-A'), dict(dataset='DATA-OTHER'), dict(version='ED-2'), dict(scope='PARTIAL-DEMO'),
    dict(query='b'*64), dict(behavior='FUZZY-DEMO'), dict(mode='original-images'),
    dict(origin_verified=False), dict(equivalent_behavior=False)])
def test_changed_scope_or_semantics_do_not_borrow_prior_search(change):
    m = manifest()
    m['planned'].update(change)
    assert I.index_reuse(m)['status'] == 'insufficient'


def test_unfinished_prior_lookup_and_unverified_prior_source_do_not_count():
    m = manifest()
    m['previous']['completed_verified'] = False
    assert I.index_reuse(m)['status'] == 'insufficient'
    m = manifest()
    m['previous']['origin_verified'] = False
    assert I.index_reuse(m)['status'] == 'insufficient'


@pytest.mark.parametrize('change', [dict(query='raw name search'), dict(portal='https://example.org'),dict(equivalent_behavior='yes')])
def test_invalid_proof_is_rejected(change):
    m = manifest()
    m['planned'].update(change)
    with pytest.raises(ValueError): I.index_reuse(m)


def test_cli_leaves_notes_and_query_fingerprints_out_of_output(tmp_path, capsys):
    p = tmp_path/'index.json'
    raw = json.dumps(manifest() | dict(note='PRIVATE-CONTROL'))
    p.write_text(raw)
    assert I.main(['index-reuse',str(p)]) == 0
    out = capsys.readouterr().out
    assert json.loads(out)['status'] == 'review-reuse'
    assert 'a'*64 not in out and 'PRIVATE-CONTROL' not in out and 'PORTAL' not in out and p.read_text() == raw
