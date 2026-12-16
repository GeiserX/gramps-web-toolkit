import json
import subprocess
import sys
from pathlib import Path

import pytest

from test_estimated_years import Tree

REPORT = Path(__file__).resolve().parent / 'gwt-report'
DAY = '1812-03-04'


def fixture():
    t = Tree()
    t.cite('c1', 's1')
    t.cite('c2', 's2')
    for key in ('c1', 'c2'):
        t.T['citations'][key]['gramps_id'] = key.upper()
    t.ev('e1', 'Death', 1812)
    t.ev('e2', 'Census', 1812)
    for key, cite in [('e1', 'c1'), ('e2', 'c2')]:
        t.T['events'][key].update(gramps_id=key.upper(), date={'dateval': [4, 3, 1812, False]}, citation_list=[cite])
    t.person('pa', ['e1', 'e2'])
    return t


def row(**changes):
    return dict(person='PA', original_id='original-7', act_event='E1', citation='C1', locator='demo f. 7v act 3',
                role='subject', evidence='original', reading='documented', literal='labrador', observed_on=DAY) | changes


def occupation(t, key='occ1', literal='labrador', cites=(), date=(4, 3, 1812)):
    t.ev(key, 'Occupation')
    t.T['events'][key].update(gramps_id=key.upper(), description=literal, citation_list=list(cites),
                              date={'dateval': [*date, False]})
    t.T['people']['pa']['event_ref_list'].append({'ref': key, 'role': 'Primary'})


def invoke(tmp_path, t, readings, *, flags=('--private-local',), raw=False):
    dump, manifest = tmp_path / 'tree.json', tmp_path / 'readings.json'
    dump.write_text(json.dumps({k: list(v.values()) for k, v in t.T.items()}))
    manifest.write_text(readings if raw else json.dumps({'schema_version': 1, 'readings': readings}))
    before = [p.read_bytes() for p in (dump, manifest)]
    result = subprocess.run([sys.executable, '-B', str(REPORT), 'occupation-review', str(dump),
                             '--readings', str(manifest), *flags], cwd=tmp_path, capture_output=True,
                            text=True, timeout=10)
    assert [p.read_bytes() for p in (dump, manifest)] == before
    assert set(tmp_path.iterdir()) == {dump, manifest}
    return result


def result(tmp_path, t, readings, **kwargs):
    proc = invoke(tmp_path, t, readings, **kwargs)
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


def without_literal(reading, **changes):
    return {k: v for k, v in row(reading=reading, **changes).items() if k not in ('literal', 'observed_on')}


def test_same_original_image_index_and_citation_and_other_person(tmp_path):
    t = fixture()
    t.ev('other-death', 'Death', 1822)
    t.person('pb', ['other-death'])
    t.T['people']['pb']['event_ref_list'].append({'role': 'Witness', 'ref': 'e1'})
    items = [row(), without_literal('not_reviewed', evidence='image'), row(evidence='index'), row(evidence='citation'),
             row(person='PB', role='other', literal='sastre')]
    data = result(tmp_path, t, items)
    assert (data['input_people'], data['input_originals'], data['input_person_original_pairs'], data['reading_rows']) == (2, 1, 2, 5)
    assert data['status_counts'] == {'review_new_occupation': 1, 'review_person_role': 1}
    assert data['candidates'] == [dict(person='PA', observed_on=DAY, literal='labrador', status='review_new_occupation',
                                      citations=['C1'], original_ids=['original-7'])]
    assert data['documents'][1]['readings'][0]['literal'] == 'sastre'
    assert data['documents'][1]['readings'][0]['locator'] == 'demo f. 7v act 3'
    assert data['documents'][1]['readings'][0]['role'] == 'other'
    assert data == result(tmp_path, t, list(reversed(items)))
    assert data['auto_applied'] == 0


@pytest.mark.parametrize('cites,date,status,expected_count', [
    (('c1',), (2, 1, 1810), 'already_cited', 0),
    (('c2',), (4, 3, 1812), 'review_add_citation', 1),
    ((), (4, 3, 1812), 'review_add_citation', 1),
    (('c2',), (3, 3, 1812), 'review_existing_date', 0),
])
def test_existing_occupation_does_not_create_duplicate(tmp_path, cites, date, status, expected_count):
    t = fixture()
    occupation(t, cites=cites, date=date)
    data = result(tmp_path, t, [row()])
    assert data['status_counts'] == {status: 1}
    assert data['candidate_count'] == expected_count
    if expected_count:
        assert data['candidates'][0]['occupation_event'] == 'OCC1'
        assert data['candidates'][0]['citations'] == ['C1']


@pytest.mark.parametrize('reading,evidence,status', [
    ('no_occupation', 'original', 'no_occupation_in_this_reading'),
    ('no_occupation', 'index', 'not_read_from_original'),
    ('uncertain', 'original', 'uncertain'),
    ('not_reviewed', 'original', 'not_reviewed'),
    ('inaccessible', 'image', 'inaccessible'),
])
def test_reading_statuses_stay_separate(tmp_path, reading, evidence, status):
    data = result(tmp_path, fixture(), [without_literal(reading, evidence=evidence)], flags=('--private-local', '--counts-only'))
    assert data['status_counts'] == {status: 1}
    assert data['candidate_count'] == 0 and 'candidates' not in data and 'documents' not in data


@pytest.mark.parametrize('changes,status', [
    ({'act_event': 'E1', 'citation': 'C2'}, 'unresolved_act_or_citation'),
    ({'observed_on': '1812-03-05'}, 'review_occupation_date'),
    ({'observed_on': None}, 'review_occupation_date'),
    ({'evidence': 'index'}, 'not_read_from_original'),
    ({'person': 'P-MISSING'}, 'unresolved_person'),
])
def test_unknown_or_unbound_evidence_never_proposes(tmp_path, changes, status):
    r = row(**changes)
    if r['observed_on'] is None:
        del r['observed_on']
    data = result(tmp_path, fixture(), [r])
    assert data['status_counts'] == {status: 1}
    assert not data['candidates']


def test_duplicate_spellings_and_other_occupations_hold(tmp_path):
    for values, status in [(['Lábrador'], 'review_literal_variant'),
                           (['labrador', 'labrador'], 'review_duplicate_occupations'),
                           (['sastre'], 'review_other_occupation')]:
        t = fixture()
        for i, literal in enumerate(values):
            occupation(t, key=f'occ{i}', literal=literal)
        data = result(tmp_path, t, [row()])
        assert data['status_counts'] == {status: 1} and data['candidate_count'] == 0


def test_two_true_originals_can_support_one_event_but_ambiguous_batches_hold(tmp_path):
    t = fixture()
    other = row(original_id='original-8', act_event='E2', citation='C2', locator='demo f. 8r')
    data = result(tmp_path, t, [row(), other])
    assert data['input_originals'] == 2 and data['candidate_count'] == 1
    assert data['candidates'][0]['citations'] == ['C1', 'C2']
    assert data['candidates'][0]['original_ids'] == ['original-7', 'original-8']
    data = result(tmp_path, t, [row(), other | {'literal': 'sastre'}])
    assert data['status_counts'] == {'review_candidate_overlap': 2} and data['candidate_groups_held'] == 2
    assert not data['candidates']
    data = result(tmp_path, t, [row(), other | {'original_id': 'original-7', 'literal': 'sastre'}])
    assert data['status_counts'] == {'review_conflicting_original': 1} and not data['candidates']


@pytest.mark.parametrize('edit,status', [
    (lambda t: t.T['sources'].clear(), 'unresolved_act_or_citation'),
    (lambda t: t.T['people']['pa'].update(event_ref_list=[{'role': 'Witness', 'ref': 'e1'}]), 'not_explicitly_deceased'),
    (lambda t: t.T['people']['pa']['event_ref_list'].append({'role': 'Primary', 'ref': 'e1'}), 'unresolved_events'),
    (lambda t: t.T['events']['e1'].update(private='yes'), 'unresolved_events'),
    (lambda t: t.T['events']['e1'].update(tag_list=['missing']), 'unresolved_events'),
    (lambda t: t.T['events']['e1']['date'].update(newyear=1), 'review_occupation_date'),
])
def test_ineligible_or_malformed_tree_holds(tmp_path, edit, status):
    t = fixture()
    edit(t)
    data = result(tmp_path, t, [row()])
    assert data['status_counts'] == {status: 1} and not data['candidates']
    if status != 'review_occupation_date':
        assert not data['documents']


@pytest.mark.parametrize('items', [
    [row(literal='labra[dor]')], [row(literal='labrador？')], [row(observed_on='1812-02-30')],
    [row(locator='demo\u202ebogus')], [row(role='witness-as-subject')], [row(), row()],
    [row(), row(original_id='different-original')], [row(operation='apply')],
])
def test_invalid_manifest_outputs_no_partial_result(tmp_path, items):
    proc = invoke(tmp_path, fixture(), items)
    assert proc.returncode == 2 and not proc.stdout
    assert 'invalid occupation-review input' in proc.stderr and 'demo' not in proc.stderr


def test_explicit_local_flag_duplicate_json_key_and_gramp_id(tmp_path):
    t = fixture()
    assert invoke(tmp_path, t, [row()], flags=()).returncode == 2
    proc = invoke(tmp_path, t, '{"schema_version":1,"schema_version":1,"readings":[]}', raw=True)
    assert proc.returncode == 2 and not proc.stdout
    t.person('duplicate', ['e1'])
    t.T['people']['duplicate']['gramps_id'] = 'PA'
    proc = invoke(tmp_path, t, [row()])
    assert proc.returncode == 2 and not proc.stdout


def test_known_original_without_tree_provenance_is_counted_but_not_promoted(tmp_path):
    unlinked = {k: v for k, v in row().items() if k not in ('act_event', 'citation')}
    data = result(tmp_path, fixture(), [unlinked])
    assert data['input_originals'] == 1
    assert data['status_counts'] == {'review_unlinked_original': 1}
    assert data['candidate_count'] == 0
    assert invoke(tmp_path, fixture(), [unlinked | {'act_event': 'E1'}]).returncode == 2


def test_citation_already_used_with_two_literals_is_reconciliation_not_noop(tmp_path):
    t = fixture()
    occupation(t, cites=['c1'])
    occupation(t, key='occ2', literal='sastre', cites=['c1'], date=(1, 1, 1809))
    data = result(tmp_path, t, [row()])
    assert data['status_counts'] == {'review_other_occupation': 1}
    assert not data['candidates']


def test_non_original_reading_for_unproved_death_has_no_details(tmp_path):
    t = fixture()
    t.T['people']['pa']['event_ref_list'] = [{'ref': 'e2', 'role': 'Primary'}]
    data = result(tmp_path, t, [without_literal('inaccessible', evidence='image')])
    assert data['status_counts'] == {'not_explicitly_deceased': 1}
    assert 'PA' not in json.dumps(data)


def test_gramps_ids_allow_accents_but_are_never_folded(tmp_path):
    t = fixture()
    t.T['people']['pa']['gramps_id'] = 'PÁ'
    data = result(tmp_path, t, [row(person='PÁ'), row(person='PA')])
    assert data['status_counts'] == {'review_new_occupation': 1, 'unresolved_person': 1}
    assert [c['person'] for c in data['candidates']] == ['PÁ']


def shared_book(t, left='Folio 7v act 3', right='Folio 7v act 3'):
    t.T['citations']['c1'].update(source_handle='s1', page=left)
    t.T['citations']['c2'].update(source_handle='s1', page=right)
    t.T['events']['e1']['citation_list'].append('c2')


def test_two_citation_ids_for_one_source_and_locator_are_held(tmp_path):
    t = fixture()
    shared_book(t)
    items = [row(), row(citation='C2')]
    data = result(tmp_path, t, items)
    assert data['input_originals'] == 1 and data['input_person_original_pairs'] == 1
    assert data['status_counts'] == {'review_citation_alias': 1}
    assert data['candidates'] == []
    assert len(data['documents'][0]['readings']) == 2
    assert data['candidate_groups_held'] == 0  # held as a pair before a candidate group is formed
    assert result(tmp_path, t, items, flags=('--private-local', '--counts-only'))['status_counts'] == data['status_counts']


def test_a_second_id_for_the_already_cited_locator_cannot_add_backing(tmp_path):
    t = fixture()
    shared_book(t)
    occupation(t, cites=('c1',))
    data = result(tmp_path, t, [row(citation='C2')])
    assert data['status_counts'] == {'review_citation_alias': 1}
    assert data['candidates'] == []
    assert result(tmp_path, t, [row()])['status_counts'] == {'already_cited': 1}


@pytest.mark.parametrize('different', ['Folio 8r act 4', 'Folio 7v act 4', ''])
def test_book_match_alone_does_not_identify_the_act(tmp_path, different):
    t = fixture()
    shared_book(t, right=different)
    second = row(original_id='original-8', act_event='E2', citation='C2', locator='different precise act')
    if not different:
        t.T['citations']['c1']['page'] = ' '
    data = result(tmp_path, t, [row(), second])
    assert data['input_originals'] == 2 and data['candidate_count'] == 1
    assert data['candidates'][0]['citations'] == ['C1', 'C2']
    occupation(t, cites=('c1',))
    data = result(tmp_path, t, [second])
    assert data['status_counts'] == {'review_add_citation': 1}
    assert data['candidates'][0]['citations'] == ['C2']


def test_declaring_two_original_ids_does_not_hide_duplicate_citation_locator(tmp_path):
    t = fixture()
    shared_book(t)
    second = row(original_id='original-8', act_event='E2', citation='C2')
    data = result(tmp_path, t, [row(), second])
    assert data['input_originals'] == 2  # supplied declarations, not independent originals verified by the tool
    assert data['status_counts'] == {'review_citation_alias': 2}
    assert data['candidates'] == [] and data['candidate_groups_held'] == 1


def test_locator_aliases_across_days_and_literals_still_hold(tmp_path):
    t = fixture()
    shared_book(t, right=' Folio 7v act 3 ')
    t.T['events']['e2']['date']['dateval'][0] = 5
    second = row(original_id='original-8', act_event='E2', citation='C2', observed_on='1812-03-05', literal='sastre')
    data = result(tmp_path, t, [row(), second])
    assert data['status_counts'] == {'review_citation_alias': 2}
    assert not data['candidates'] and data['candidate_groups_held'] == 2


def test_page_match_without_source_match_remains_distinct(tmp_path):
    t = fixture()
    t.T['citations']['c1']['page'] = 'Folio 7v act 3'
    t.T['citations']['c2']['page'] = 'Folio 7v act 3'
    second = row(original_id='original-8', act_event='E2', citation='C2')
    data = result(tmp_path, t, [row(), second])
    assert data['candidate_count'] == 1 and data['candidates'][0]['citations'] == ['C1', 'C2']


def family_marriage():
    t = fixture()
    t.ev('pb-death', 'Death', 1830)
    t.person('pb', ['pb-death'], families=['fr'])
    t.T['people']['pa']['family_list'] = ['fr']
    t.ev('mar', 'Marriage')
    t.T['events']['mar'].update(gramps_id='EM', date={'dateval': [4, 3, 1812, False]}, citation_list=['c2'])
    t.family('fr', 'pa', 'pb', events=['mar'])
    t.T['families']['fr']['gramps_id'] = 'FM'
    return t


def spouse(**changes):
    return row(act_event='EM', citation='C2', family='FM') | changes


def test_same_cited_marriage_can_propose_one_literal_for_each_spouse(tmp_path):
    t = family_marriage()
    items = [spouse(), spouse(person='PB', literal='sastre')]
    data = result(tmp_path, t, items)
    assert (data['input_people'], data['input_originals'], data['input_person_original_pairs']) == (2, 1, 2)
    assert [(c['person'], c['literal'], c['citations']) for c in data['candidates']] == [
        ('PA', 'labrador', ['C2']), ('PB', 'sastre', ['C2'])]
    assert all(d['readings'][0]['family'] == 'FM' for d in data['documents'])
    assert data['auto_applied'] == 0 and all('op' not in c for c in data['candidates'])
    assert data == result(tmp_path, t, list(reversed(items)))


def test_marriage_spouse_still_deduplicates_an_exact_existing_occupation(tmp_path):
    t = family_marriage()
    occupation(t, cites=['c2'])
    data = result(tmp_path, t, [spouse(), spouse(person='PB', literal='sastre')])
    assert data['status_counts'] == {'already_cited': 1, 'review_new_occupation': 1}
    assert [c['person'] for c in data['candidates']] == ['PB']


@pytest.mark.parametrize('change', [
    lambda t: t.T['people']['pa'].update(family_list=[]),
    lambda t: t.T['people']['pb'].update(family_list=[]),
    lambda t: t.T['people']['pb'].update(family_list=['fr', 'fr']),
    lambda t: t.T['families']['fr'].update(mother_handle='pa'),
    lambda t: t.T['families']['fr'].update(mother_handle='missing'),
    lambda t: t.T['people']['pb'].update(parent_family_list=['fr']),
    lambda t: t.T['families']['fr'].update(child_ref_list=[{'ref': 'pa'}]),
    lambda t: t.T['families']['fr']['event_ref_list'].append({'ref': 'mar', 'role': 'Family'}),
    lambda t: t.T['families']['fr']['event_ref_list'][0].update(role='Witness'),
    lambda t: t.T['families']['fr']['event_ref_list'][0].update(private='true'),
    lambda t: t.T['families']['fr'].update(tag_list=['missing']),
    lambda t: t.family('other', 'pa', 'pb', events=['mar']),
    lambda t: t.T['events']['mar'].update(type='Engagement'),
])
def test_ambiguous_marriage_chain_is_never_a_candidate(tmp_path, change):
    t = family_marriage()
    change(t)
    data = result(tmp_path, t, [spouse()])
    assert data['status_counts'] == {'unresolved_marriage_family': 1}
    assert not data['candidates'] and not data['documents']


def test_family_route_does_not_fall_back_to_a_personal_event_or_another_citation(tmp_path):
    t = family_marriage()
    t.T['people']['pa']['event_ref_list'].append({'ref': 'mar', 'role': 'Primary'})
    data = result(tmp_path, t, [spouse(family='OTHER')])
    assert data['status_counts'] == {'unresolved_marriage_family': 1} and not data['candidates']
    data = result(tmp_path, t, [spouse(citation='C1')])
    assert data['status_counts'] == {'unresolved_act_or_citation': 1} and not data['candidates']
    legacy = {k: v for k, v in spouse().items() if k != 'family'}
    assert result(tmp_path, t, [legacy])['status_counts'] == {'unresolved_marriage_family': 1}


def test_family_route_does_not_admit_father_witness_child_or_unproved_death(tmp_path):
    t = family_marriage()
    for handle, role in [('dad', 'Father'), ('wit', 'Witness'), ('child', 'Child')]:
        t.ev(f'{handle}-death', 'Death', 1830)
        t.person(handle, [f'{handle}-death'])
        t.T['people'][handle]['event_ref_list'].append({'ref': 'mar', 'role': role})
    t.T['people']['pa']['event_ref_list'] = []
    t.T['families']['fr']['child_ref_list'] = [{'ref':'child'}]
    items = [spouse(person=p) for p in ('PA', 'DAD', 'WIT', 'CHILD')]
    items.append(spouse(person='PB', role='other'))
    data = result(tmp_path, t, items)
    assert data['status_counts'] == {'not_explicitly_deceased': 1, 'unresolved_marriage_family': 3,
                                     'review_person_role': 1}
    assert not data['candidates']


def test_family_only_occupations_require_attestation_day_and_original(tmp_path):
    t = family_marriage()
    assert result(tmp_path, t, [spouse(observed_on='1812-03-05')])['status_counts'] == {'review_occupation_date': 1}
    assert result(tmp_path, t, [spouse(evidence='index')])['status_counts'] == {'not_read_from_original': 1}
    assert not result(tmp_path, t, [{k:v for k,v in spouse().items() if k != 'family'}])['candidates']
    unlinked = {k:v for k,v in spouse().items() if k not in ('act_event','citation')}
    assert invoke(tmp_path, t, [unlinked]).returncode == 2


def test_claimed_spouse_with_conflicting_personal_witness_role_is_held(tmp_path):
    t = family_marriage()
    t.T['people']['pb']['event_ref_list'].append({'ref': 'mar', 'role': 'Witness'})
    data = result(tmp_path, t, [spouse()])
    assert data['status_counts'] == {'unresolved_marriage_family': 1}
    assert not data['candidates']


def test_malformed_unrelated_family_reference_blocks_family_route_not_legacy(tmp_path):
    t = family_marriage()
    t.family('other', 'pa', 'pb')
    t.T['families']['other']['event_ref_list'] = {'ref': 'mar'}
    data = result(tmp_path, t, [spouse()])
    assert data['status_counts'] == {'unresolved_marriage_family': 1} and not data['candidates']
    assert result(tmp_path, t, [row()])['candidate_count'] == 1


def test_same_marriage_keeps_citation_alias_guard(tmp_path):
    t = family_marriage()
    t.T['events']['mar']['citation_list'].append('c1')
    t.T['citations']['c1'].update(source_handle='s2', page='folio 7 act 4')
    t.T['citations']['c2']['page'] = 'folio 7 act 4'
    occupation(t, cites=['c1'])
    data = result(tmp_path, t, [spouse()])
    assert data['status_counts'] == {'review_citation_alias': 1}
    assert not data['candidates']


def test_exact_family_cannot_borrow_event_from_another_union_of_same_two_people(tmp_path):
    t = family_marriage()
    t.family('other', 'pa', 'pb')
    t.T['families']['other']['gramps_id'] = 'OTHER'
    for handle in ('pa', 'pb'):
        t.T['people'][handle]['family_list'].append('other')
    data = result(tmp_path, t, [spouse(family='OTHER')])
    assert data['status_counts'] == {'unresolved_marriage_family': 1} and not data['candidates']


def test_conflict_tag_on_family_only_marriage_blocks_both_subjects(tmp_path):
    t = family_marriage()
    t.T['events']['mar']['tag_list'] = ['ct']
    t.T['tags']['ct'] = {'handle': 'ct', 'name': 'conflict', 'private': True}
    data = result(tmp_path, t, [spouse(), spouse(person='PB')])
    assert data['status_counts'] == {'unresolved_marriage_family': 2} and not data['candidates']


@pytest.mark.parametrize('modify', [
    lambda t: None,
    lambda t: t.T['people']['pb'].update(family_list=[]),
    lambda t: t.family('other', 'pa', 'pb', events=['mar']),
    lambda t: t.T['families']['fr']['event_ref_list'][0].update(role='Witness'),
    lambda t: t.T['families']['fr'].update(event_ref_list={'ref': 'mar'}),
])
def test_omitting_family_cannot_make_a_family_marriage_personal(tmp_path, modify):
    t = family_marriage()
    t.T['people']['pa']['event_ref_list'].append({'ref': 'mar', 'role': 'Primary'})
    modify(t)
    legacy = {k: v for k, v in spouse().items() if k != 'family'}
    data = result(tmp_path, t, [legacy])
    assert data['status_counts'] == {'unresolved_marriage_family': 1}
    assert not data['candidates']


def test_primary_marriage_without_any_family_event_reference_stays_eligible(tmp_path):
    t = family_marriage()
    t.T['families']['fr']['event_ref_list'] = []
    t.T['people']['pa']['event_ref_list'].append({'ref': 'mar', 'role': 'Primary'})
    legacy = {k: v for k, v in spouse().items() if k != 'family'}
    data = result(tmp_path, t, [legacy])
    assert data['status_counts'] == {'review_new_occupation': 1}
    assert data['candidates'][0]['person'] == 'PA'
