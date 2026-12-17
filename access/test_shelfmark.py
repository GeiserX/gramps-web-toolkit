"""Invented catalogues and their checked crosswalks, never external URLs."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gwt_access as A


def manifest():
    scope = dict(archive='DEP-DEMO', fund='F-DEMO', old_edition='E-01', new_edition='E-02', old='4 E 001/01')
    return dict(schema_version=1, query=scope, rows=[scope | dict(new='4 E 200/10', relation='same-unit',
                                                               custodian_attested=True, evidence_key='R-DEMO')])


def test_checked_direct_mapping_keeps_original_reference_in_view():
    out = A.shelfmark(manifest())
    assert out == dict(schema_version=1, status='review-new-reference', old='4 E 001/01',
                      candidates=[dict(new='4 E 200/10', relation='same-unit', evidence_key='R-DEMO')],
                      scope='catalogue crosswalk only; not evidence of coverage, access or an original read')


@pytest.mark.parametrize('field,value', [('archive','DEP-X'),('fund','F-X'),('old_edition','E-00'),('new_edition','E-03'),
                                        ('old','4 E 1/1'),('old','4 e 001/01')])
def test_exact_catalogue_scope_prevents_borrowing_a_crosswalk(field, value):
    m = manifest()
    m['rows'][0][field] = value
    assert A.shelfmark(m)['status'] == 'insufficient'


def test_split_scope_returns_both_choices_and_same_unit_conflict_abstains():
    m = manifest()
    m['rows'][0]['relation'] = 'split-unit'
    m['rows'].append(m['rows'][0] | dict(new='4 E 200/11'))
    out = A.shelfmark(m)
    assert out['status'] == 'review-split' and [c['new'] for c in out['candidates']] == ['4 E 200/10','4 E 200/11']
    m['rows'][0]['relation'] = 'same-unit'
    out = A.shelfmark(m)
    assert out['status'] == 'ambiguous' and out['candidates'] == []


def test_an_applicable_unattested_row_blocks_picking_one_new_reference():
    m = manifest()
    m['rows'].append(m['rows'][0] | dict(new='4 E 200/99', custodian_attested=False))
    out = A.shelfmark(m)
    assert out['status'] == 'insufficient' and out['candidates'] == []


def test_direct_rows_only_deduplicated_no_transitive_follow_through():
    m = manifest()
    m['rows'] *= 2
    m['rows'].append(m['rows'][0] | dict(old='4 E 200/10', new='4 E 200/99', old_edition='E-02', new_edition='E-03'))
    assert [c['new'] for c in A.shelfmark(m)['candidates']] == ['4 E 200/10']


@pytest.mark.parametrize('bad', [dict(new='https://example.org/book'), dict(custodian_attested='yes'), dict(evidence_key=''),
                                 dict(new_edition='E-01'), dict(relation='unknown')])
def test_malformed_crosswalk_row_does_not_output_a_reference(bad):
    m = manifest()
    m['rows'][0].update(bad)
    with pytest.raises(ValueError): A.shelfmark(m)


def test_cli_leaves_registry_and_manifest_alone(tmp_path, capsys):
    p = tmp_path/'crosswalk.json'
    m = manifest() | dict(notes='DO-NOT-LEAK-THIS')
    s = json.dumps(m)
    p.write_text(s)
    assert A.main(['shelfmark', str(p)]) == 0
    result = capsys.readouterr()
    assert json.loads(result.out)['status'] == 'review-new-reference' and 'DO-NOT-LEAK-THIS' not in result.out
    assert p.read_text() == s and not result.err


def test_inconsistent_renumberings_are_not_resolved_by_order():
    m = manifest()
    m['rows'].append(m['rows'][0] | dict(new='4 E 200/11'))
    assert A.shelfmark(m)['status'] == 'ambiguous'
    m['rows'].pop()
    m['rows'][0]['relation'] = 'split-unit'
    assert A.shelfmark(m)['status'] == 'insufficient'


def test_duplicate_manifest_key_is_fatal(tmp_path, capsys):
    p = tmp_path/'crosswalk.json'
    p.write_text('{"schema_version":1,' + json.dumps(manifest())[1:])
    assert A.main(['shelfmark', str(p)]) == 2
    assert not capsys.readouterr().out
