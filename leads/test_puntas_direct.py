"""Synthetic direct-ancestor graph and local input controls."""
import contextlib
import copy
import gzip
import io
import json

import pytest

import gwt_leads as L
from test_puntas_review import family, scope, tree

TODAY = (2026, 12, 23)


def direct_tree():
    t = tree()
    family(t, 'f-ancestor', 'ancestor', mother='outside')
    # The complete second branch must be traversed but cannot enter the queue as a row.
    t['families']['f-root']['mother_handle'] = 'secured'
    t['people']['secured']['family_list'].append('f-root')
    t['families'].pop('f-secured')
    t['people']['secured']['parent_family_list'].remove('f-secured')
    t['people']['ancestor']['family_list'].remove('f-secured')
    family(t, 'f-secured-parents', 'secured', father='grandchild', mother='great')
    t['families']['f-grandchild']['mother_handle'] = None
    t['people']['child']['family_list'].remove('f-grandchild')
    return t


def report(t, original=(), entries=None, deaths=()):
    return L.direct_puntas_review(t, 'I900', scope() if entries is None else entries, set(original), TODAY, deaths=set(deaths))


def by_id(t, original=(), entries=None, deaths=()):
    return {r['person']: r for r in report(t, original, entries, deaths)['rows']}


def test_direct_rows_only_minimal_ranked_by_checked_original_then_generation():
    t = direct_tree()
    t['people']['root']['private'] = True
    before = copy.deepcopy(t)
    assert list(by_id(t)) == ['I901', 'I903', 'I904', 'I905']
    d = report(t, [('I905', 'C905')])
    assert d == {'schema_version': 1, 'mode': 'direct-ancestors-review-only',
                 'summary': {'eligible_candidates': 4, 'tree_gaps': 'not-assessed'}, 'rows': [
        {'person': 'I905', 'generation': 2, 'reason': 'single-recorded-birth-parent', 'access': 'original-checked'},
        {'person': 'I901', 'generation': 1, 'reason': 'single-recorded-birth-parent', 'access': 'not-verified'},
        {'person': 'I903', 'generation': 2, 'reason': 'explicitly-open-filiation', 'access': 'not-verified'},
        {'person': 'I904', 'generation': 2, 'reason': 'single-recorded-birth-parent', 'access': 'not-verified'},
    ]}
    assert t == before


def test_an_explicitly_empty_family_is_not_no_family_or_a_missing_field():
    t = direct_tree()
    f = t['families']['f-ancestor']
    f['mother_handle'] = ''
    t['people']['outside']['family_list'].remove('f-ancestor')
    assert by_id(t)['I901']['reason'] == 'explicitly-open-filiation'
    assert 'I906' not in by_id(t)
    f.pop('mother_handle')
    assert 'I901' not in by_id(t)
    t['families'].pop('f-ancestor')
    t['people']['ancestor']['parent_family_list'] = []
    assert 'I901' not in by_id(t)


@pytest.mark.parametrize('role', ['Unknown', 'Adopted', None, 0, [], {}, {'string': None}, {'string': 'Birth', 'private': True}])
def test_an_invalid_or_private_empty_side_role_does_not_describe_a_gap(role):
    t = direct_tree()
    t['families']['f-ancestor']['child_ref_list'][0]['frel'] = role
    assert 'I901' not in by_id(t)


def test_forbidden_dispositions_validity_and_private_objects():
    t = direct_tree()
    assert by_id(t, entries={'I901': 'reserved', 'I905': 'protected'}) == {}
    t['people']['outside']['private'] = True
    assert not {'I901', 'I905', 'I906'} & set(by_id(t))
    t = direct_tree()
    t['people']['ancestor']['private'] = True
    assert by_id(t) == {}  # a hidden immediate parent does not become a gap or a path to grandparents
    t = direct_tree()
    t['people']['unrelated']['gramps_id'] = 'I901'
    assert by_id(t) == {}


def test_strict_century_and_no_death_from_relatives_or_conflicting_evidence():
    for date, included in [({'dateval': [22, 12, 1926, False]}, True),
                           ({'dateval': [23, 12, 1926, False]}, False),
                           ({'year': 1926}, False), ({'year': 1925}, True)]:
        t = direct_tree()
        t['events']['ev-ancestor']['date'] = date
        assert ('I901' in by_id(t)) == included
    t['people']['ancestor']['living'] = True
    assert 'I901' not in by_id(t)
    t['people']['ancestor'].pop('living')
    t['events']['death'] = {'handle': 'death', 'type': 'Death', 'date': {'year': 1700}}
    t['people']['ancestor']['event_ref_list'].append({'ref': 'death', 'role': 'Primary'})
    assert 'I901' not in by_id(t)  # disjoint chronology is not hidden by the age cutoff


DEATH = ('I901', 'E901', 'C910')


def recent_person_and_death():
    t = direct_tree()
    t['events']['ev-ancestor']['date'] = {'year': 1960}
    t['citations']['death-cite'] = {'handle': 'death-cite', 'gramps_id': 'C910', 'source_handle': 'source-example'}
    t['events']['death'] = {'handle': 'death', 'gramps_id': 'E901', 'type': 'Death',
                            'date': {'year': 2000}, 'citation_list': ['death-cite']}
    t['people']['ancestor']['event_ref_list'].append({'ref': 'death', 'role': 'Primary'})
    return t


def test_positive_attestation_for_own_death_can_include_a_more_recently_born_person():
    t = recent_person_and_death()
    assert 'I901' not in by_id(t)  # a visible link alone is not evidence of the death
    assert 'I901' in by_id(t, deaths=[DEATH])
    for other in [('I900', 'E901', 'C910'), ('I901', 'E900', 'C910'), ('I901', 'E901', 'C999')]:
        assert 'I901' not in by_id(t, deaths=[other])
    t['people']['ancestor']['event_ref_list'][-1]['role'] = 'Witness'
    assert 'I901' not in by_id(t, deaths=[DEATH])
    t['people']['ancestor']['event_ref_list'][-1]['role'] = 'Primary'
    t['sources']['source-example']['private'] = True
    assert 'I901' not in by_id(t, deaths=[DEATH])


def test_burial_cannot_reuse_citation_from_somebody_elses_baptism():
    t = recent_person_and_death()
    t['events']['death']['type'] = 'Burial'
    t['events']['ev-unrelated']['type'] = 'Baptism'
    t['events']['ev-unrelated']['citation_list'] = ['death-cite']
    assert 'I901' not in by_id(t)
    assert 'I901' not in by_id(t, deaths=[DEATH])


@pytest.mark.parametrize('private', [True, False])
def test_death_shared_as_primary_by_two_people_cannot_be_own(private):
    t = recent_person_and_death()
    t['people']['unrelated']['private'] = private
    t['people']['unrelated']['event_ref_list'].append({'ref': 'death', 'role': 'Primary'})
    assert 'I901' not in by_id(t)
    assert 'I901' not in by_id(t, deaths=[DEATH])


@pytest.mark.parametrize('private', [True, False])
def test_death_reused_as_a_family_event_cannot_prove_the_persons_own_death(private):
    t = recent_person_and_death()
    assert 'I901' in by_id(t, deaths=[DEATH])
    t['families']['f-outside'].update(private=private, event_ref_list=[{'ref': 'death', 'role': 'Family'}])
    rejected = report(t, deaths=[DEATH])
    assert 'I901' not in {row['person'] for row in rejected['rows']}
    assert rejected == report(t)  # no reason or hint about the family event appears in the public result


def test_death_evidence_requires_a_unique_visible_event():
    t = recent_person_and_death()
    t['events']['ev-unrelated']['gramps_id'] = 'E901'
    assert 'I901' not in by_id(t, deaths=[DEATH])
    t = recent_person_and_death()
    t['events']['death']['private'] = True
    assert 'I901' not in by_id(t, deaths=[DEATH])


@pytest.mark.parametrize('invalid', ['private-source','private-citation','not-own','dangling','wrong-person','duplicate','index-only'])
def test_access_needs_positive_evidence_matching_a_unique_visible_original_citation_for_the_person(invalid):
    t = direct_tree()
    evidence = {('I901', 'C901')}
    if invalid == 'private-source':
        t['sources']['source-example']['private'] = True
    elif invalid == 'private-citation':
        t['citations']['synthetic-cite-ancestor']['private'] = True
    elif invalid == 'not-own':
        t['events']['ev-ancestor']['citation_list'] = ['synthetic-cite-root']
    elif invalid == 'dangling':
        t['citations'].pop('synthetic-cite-ancestor')
    elif invalid == 'wrong-person':
        evidence = {('I900', 'C901')}
    elif invalid == 'duplicate':
        t['citations']['duplicate'] = dict(t['citations']['synthetic-cite-ancestor'])
    else:
        evidence = set()
    assert by_id(t, evidence)['I901']['access'] == 'not-verified'


def test_cycle_duplicate_relationship_and_uncertain_birth_are_not_followed():
    t = direct_tree()
    t['families']['f-outside']['father_handle'] = 'root'
    t['people']['root']['family_list'].append('f-outside')
    with pytest.raises(L.BadInput, match='cycle'):
        report(t)
    t = direct_tree()
    family(t, 'f-duplicate', 'ancestor', father='outside')
    assert 'I901' not in by_id(t)
    t = direct_tree()
    t['families']['f-ancestor']['child_ref_list'][0]['mrel'] = 'Unknown'
    assert 'I901' not in by_id(t)


def invoke(*args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        ret = L.main(['puntas', 'direct', *map(str, args)])
    return ret, out.getvalue(), err.getvalue()


def test_cli_dump_snapshot_tsv_and_bad_files_never_print_private_ids_or_paths(tmp_path):
    t = direct_tree()
    t['people']['root']['private'] = True
    t['people']['ancestor']['note'] = 'SYNTHETIC PRIVATE TEXT'
    dump = tmp_path / 'synthetic-dump.json'
    s = tmp_path / 'synthetic-scope.json'
    a = tmp_path / 'synthetic-access.json'
    s.write_text(json.dumps({'schema_version': 1, 'people': [{'person': 'I901', 'status': 'eligible'}]}))
    access = {'person': 'I901', 'citation': 'C901', 'access': 'original-checked'}
    a.write_text(json.dumps({'schema_version': 1, 'originals': [access]}))
    payload = {k: list(v.values()) for k, v in t.items()}
    dump.write_text(json.dumps({'objects': payload}))
    args = [dump, '--root', 'I900', '--scope', s, '--originals', a]
    code, out, err = invoke(*args)
    assert code == 0 and not err
    assert json.loads(out)['rows'] == [{'person': 'I901', 'generation': 1, 'reason': 'single-recorded-birth-parent', 'access': 'original-checked'}]
    native = {v: k for k, v in L.SNAPSHOT_KEYS.items()}
    dump.write_bytes(gzip.compress(json.dumps({'format': L.SNAPSHOT_FORMAT, 'objects': {native[k]: v for k, v in payload.items()}}).encode()))
    assert invoke(*args, '--format', 'tsv') == (0, 'person\tgeneration\treason\taccess\nI901\t1\tsingle-recorded-birth-parent\toriginal-checked\n', '')
    a.write_text(json.dumps({'schema_version': 1, 'originals': [access, access]}))
    code, out, err = invoke(*args)
    assert code == 2 and not out and str(a) not in err and 'C901' not in err
    a.write_text(json.dumps({'schema_version': 1, 'originals': [dict(access, access='index-only')]}))
    assert invoke(*args)[0] == 2
    # A conflicting privacy flag anywhere is never normalized by the decoder into a public object.
    dump.write_text(json.dumps(payload).replace('"private": true', '"private": true, "private": false'))
    assert invoke(*args[:5])[:2] == (2, '')


def test_empty_direct_review_is_not_a_census_and_does_not_signal_hidden_gaps(tmp_path):
    t = tree()
    t['families']['f-root']['child_ref_list'][0]['frel'] = 'Unknown'
    family(t, 'f-ancestor-empty', 'ancestor')
    entries = {'I901': 'eligible'}
    expected = report(t, entries=entries)
    assert expected['rows'] == []
    assert expected['summary'] == {'eligible_candidates': 0, 'tree_gaps': 'not-assessed'}
    # Changing an excluded record, including its protection and private text,
    # cannot change any visible result or count under the unverified bridge.
    t['families']['f-ancestor-empty']['private'] = True
    t['people']['ancestor']['note'] = 'SYNTHETIC PRIVATE TEXT'
    assert report(t, entries=entries) == expected
    t['families']['f-ancestor-empty']['father_handle'] = 'unrelated'
    t['people']['unrelated']['family_list'].append('f-ancestor-empty')
    assert report(t, entries=entries) == expected

    dump, scope_file = tmp_path / 'tree.json', tmp_path / 'scope.json'
    dump.write_text(json.dumps({k: list(v.values()) for k, v in t.items()}))
    scope_file.write_text('{"schema_version":1,"people":[{"person":"I901","status":"eligible"}]}')
    args = (dump, '--root', 'I900', '--scope', scope_file)
    code, out, err = invoke(*args)
    assert (code, json.loads(out), err) == (0, expected, '')
    assert invoke(*args, '--format', 'tsv') == (
        0, 'person\tgeneration\treason\taccess\n',
        'gwt-leads puntas direct: 0 eligible candidates; tree-wide gaps were not assessed\n',
    )


def test_cli_death_attestation_exact_private_input_with_no_evidence_in_output(tmp_path):
    t = recent_person_and_death()
    dump, scope_file, evidence = (tmp_path / x for x in ('dump', 'scope', 'evidence'))
    dump.write_text(json.dumps({k: list(v.values()) for k, v in t.items()}))
    scope_file.write_text('{"schema_version":1,"people":[{"person":"I901","status":"eligible"}]}')
    args = [dump, '--root', 'I900', '--scope', scope_file]
    assert json.loads(invoke(*args)[1])['rows'] == []
    row = {'person':'I901', 'event':'E901', 'citation':'C910', 'evidence':'own-death-checked'}
    evidence.write_text(json.dumps({'schema_version': 1, 'deaths': [row]}))
    code, out, err = invoke(*args, '--deaths', evidence)
    assert code == 0 and not err and [r['person'] for r in json.loads(out)['rows']] == ['I901']
    assert all(token not in out for token in ('E901', 'C910', 'own-death-checked'))
    for invalid in [[row, row], [dict(row, evidence='index-only')], [dict(row, event='bad')]]:
        evidence.write_text(json.dumps({'schema_version': 1, 'deaths': invalid}))
        assert invoke(*args, '--deaths', evidence)[:2] == (2, '')
