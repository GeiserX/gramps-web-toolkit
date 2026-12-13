"""Regression tests using only synthetic records."""
import csv
import io
import json

import pytest

import gwt_changes as changes
import gwt_estimated_batch as batch
import gwt_estimated_years as years
import gwt_missing_acts as missing
import gwt_naming as naming
import gwt_pedigree_reports as pedigree
import gwt_report as R
import test_changes
import test_estimated_batch
import test_gwt_report
import test_missing_acts
import test_naming
import test_occupations


def digest(new, private=False):
    old = R.load(test_gwt_report.OLD)
    return R.render(new, R.digest(old, new, include_private=private), '', 'en', 'md')


@pytest.mark.parametrize(('kind', 'handle', 'hidden'), [
    ('citations', 'hC1', 'https://archive.example.org'),
    ('sources', 'hS1', 'Greenford parish register'),
    ('notes', 'hN1', 'https://archive.example.org'),
    ('places', 'hP1', '1890, Greenford'),
    ('events', 'hE1', 'new citation:'),
])
def test_digest_omits_private_related_data(kind, handle, hidden):
    new = R.load(test_gwt_report.NEW)
    new[kind][handle]['private'] = True
    assert hidden not in digest(new)
    assert hidden in digest(new, True)


def test_private_birth_and_private_name_do_not_reappear_in_digest():
    new = R.load(test_gwt_report.NEW)
    person = new['people']['hI12']
    person['primary_name']['private'] = True
    person['event_ref_list'] = [{'ref': 'hE1', 'private': True}]
    person['birth_ref_index'] = 0
    normal = digest(new)
    assert 'Lena' not in normal and 'born 1890' not in normal
    assert 'Lena Gale, born 1890' in digest(new, True)


def test_family_event_has_no_private_spouse_in_digest():
    new = R.load(test_gwt_report.NEW)
    new['families']['hF3']['event_ref_list'] = [{'ref': 'hE1'}]
    new['people']['hI4']['private'] = True
    assert 'Ugo' not in digest(new)
    assert 'Ugo' in digest(new, True)


def test_changes_hides_private_people_and_private_years():
    old, new = test_changes.tree(), test_changes.tree(1801, extra=True)
    new['people']['n']['private'] = True
    old['people']['a']['private'] = True
    report = changes.report(old, new)
    assert report['people_added_deceased'] == [] and report['people_added_other'] == 2
    assert report['year_moves'] == []
    old['people']['a']['private'] = False
    new['events']['b1']['private'] = True
    assert '1801' not in json.dumps(changes.report(old, new))


def test_changes_refuses_unrelated_snapshots(tmp_path, capsys):
    paths = []
    for i in (1, 2):
        data = {k: list(v.values()) for k, v in test_changes.tree().items()}
        path = tmp_path / f'{i}.json'
        path.write_text(json.dumps(dict(data, tree=f'PRIVATE_TREE_{i}')))
        paths.append(str(path))
    assert R.main(['changes', *paths]) == 2
    out = capsys.readouterr()
    assert not out.out and 'PRIVATE_TREE' not in out.err


def test_missing_act_couples_need_two_visible_parents():
    t = test_missing_acts.tree(private=True, marriage_cited=False)
    assert not missing.report(t.T, 'r')['couples']


def test_missing_act_place_and_citation_privacy():
    t = test_missing_acts.tree()
    t.T['events']['fd']['place'] = 'p'
    t.T['places']['p'] = {'private': True, 'name': {'value': 'Invented place'}}
    t.T['citations']['c']['private'] = True
    out = missing.report(t.T, 'r')
    assert 'Invented place' not in json.dumps(out)
    assert 'F' in test_missing_acts.by_person(out)
    assert 'Invented place' in json.dumps(missing.report(t.T, 'r', include_private=True))


def test_no_private_birth_replacement_or_private_supporting_evidence():
    t = test_estimated_batch.tree()
    t.T['events']['kb']['private'] = True
    row = test_estimated_batch.row_of(t)
    assert row['sources'] == ['d'] and row['rule'] == 'event-25'
    t.T['people']['x']['event_ref_list'].append({'ref': 'kb', 'role': 'Primary'})
    assert test_estimated_batch.row_of(t) is None


@pytest.mark.parametrize('target', ['citations', 'sources'])
def test_private_or_dangling_death_citation_cannot_qualify_batch(target):
    t = test_estimated_batch.tree()
    rows = batch.report(t.T)['rows']
    next(iter(t.T[target].values()))['private'] = True
    assert not batch.server_rows(t.T, rows)
    t.T[target].clear()
    assert not batch.server_rows(t.T, rows)


def test_private_person_without_explicit_death_is_not_identified_by_estimates():
    t = test_missing_acts.tree(private=True, f_events=('fb',))
    result = years.report(t.T, 'r', include_private=True)
    assert result['excluded_possibly_living'] == 1
    assert '"F"' not in json.dumps(result)


def test_repeated_ancestors_are_estimated_once():
    t = test_missing_acts.tree()
    t.T['families']['fg']['mother_handle'] = 'm'
    result = years.report(t.T, 'r')
    assert [r['person'] for r in result['people']].count('M') == 1


def test_batches_preserve_unrelated_files_and_quote_ids(tmp_path):
    unrelated = tmp_path / 'lote-notes.csv'
    unrelated.write_text('keep')
    rows = [dict(person='SYNTH,1', birth_year=1800, rule='siblings', sources=['E"1'])]
    batch.write_batches(tmp_path, batch.csv_batches(rows))
    assert unrelated.read_text() == 'keep'
    data = list(csv.reader(io.StringIO((tmp_path / 'lote-001.csv').read_text())))
    assert data[1] == ['SYNTH,1', 'Birth', '1800', 'siblings', 'E"1']


@pytest.mark.parametrize('target', ['child', 'childref', 'grandparent', 'living-grandparent', 'family'])
def test_naming_respects_private_family_members_and_links(target):
    t = test_naming.tree(test_naming.kids4())
    if target == 'living-grandparent':
        t.T['people']['g']['event_ref_list'] = []
    else:
        obj = {'child': t.T['people']['k1'], 'grandparent': t.T['people']['g'],
               'family': t.T['families']['fr'], 'childref': t.T['families']['fr']['child_ref_list'][0]}
        obj[target]['private'] = True
    slots = test_naming.slots(naming.report(t.T, 'r'))
    assert 'father-father' not in slots
    if target != 'living-grandparent':
        assert 'father-father' in test_naming.slots(naming.report(t.T, 'r', include_private=True))


def test_side_family_cannot_introduce_new_naming_couples():
    t = test_naming.tree(test_naming.kids4())
    t.person('other', ['d'])
    t.family('other', 'f', 'other', ['k1'])
    t.T['people']['f']['family_list'].append('other')
    assert 'other' not in [r['family'] for r in naming.report(t.T, 'r')['couples']]


def test_conflict_on_child_link_blocks_the_slot():
    tree = test_occupations.tree()
    tree['tags']['t'] = {'name': 'conflicting'}
    tree['families']['f']['child_ref_list'][0]['tag_list'] = ['t']
    assert pedigree.ancestry(tree, 'child')[0] == {1: 'child'}


def test_private_root_never_counts_as_excluded_ancestor():
    tree = test_occupations.tree()
    tree['people']['p'].update(primary_name={'first_name': 'Synthetic'}, private=True)
    assert 'private_excluded' not in pedigree.completeness(tree, 'p')


def test_digest_follows_private_ownership_through_a_media_cycle():
    new = R.load(test_gwt_report.NEW)
    new['people']['hI9']['media_list'] = [{'ref': 'nested'}]
    new['media']['nested'] = dict(handle='nested', citation_list=['nested-citation'])
    new['citations']['nested-citation'] = dict(handle='nested-citation', media_list=[{'ref': 'last'}])
    new['media']['last'] = dict(handle='last', desc='Synthetic private scan', citation_list=['nested-citation'])
    assert 'Synthetic private scan' not in digest(new)
    assert 'Synthetic private scan' in digest(new, True)


def test_private_name_cannot_qualify_a_named_ancestor():
    tree = test_occupations.tree()
    tree['people']['p']['primary_name'] = dict(first_name='Synthetic', private=True)
    assert not pedigree.evidence_fan(tree, 'child', [])['rows']
    assert not pedigree.completeness(tree, 'child', 1)['rows'][0]['people']
    assert pedigree.evidence_fan(tree, 'child', [], include_private=True)['rows']


@pytest.mark.parametrize('target', ['event', 'reference'])
def test_conflicted_evidence_does_not_qualify_a_sourced_ancestor(target):
    tree = test_occupations.tree()
    tree['people']['p']['primary_name'] = dict(first_name='Synthetic')
    tree['tags']['t'] = dict(name='conflict')
    obj = tree['events']['o'] if target == 'event' else tree['people']['p']['event_ref_list'][1]
    obj['tag_list'] = ['t']
    assert pedigree.evidence_fan(tree, 'child', [])['rows'][0]['stage'] == 'no-source'
    assert not pedigree.completeness(tree, 'child', 1)['rows'][0]['people']


@pytest.mark.parametrize('target', ['family', 'child', 'marriage', 'godparent'])
def test_conflicted_estimate_inputs_are_ignored(target):
    t = test_estimated_batch.tree()
    t.T['tags']['t'] = dict(name='conflict')
    family = t.T['families']['f']
    t.ev('mar', 'Marriage', 1820)
    t.ev('bp', 'Baptism', 1815)
    family['event_ref_list'] = [dict(ref='mar', role='Family')]
    refs = t.T['people']['x']['event_ref_list']
    refs.append(dict(ref='bp', role='Godparent'))
    obj = {'family': family, 'child': family['child_ref_list'][0],
           'marriage': family['event_ref_list'][0], 'godparent': refs[-1]}[target]
    obj['tag_list'] = ['t']
    row = test_estimated_batch.row_of(t)
    rules = {row['rule'], *row['others']}
    excluded = {'family': {'child-25', 'marriage-25'}, 'child': {'child-25'},
                'marriage': {'marriage-25'}, 'godparent': {'padrino'}}
    assert rules.isdisjoint(excluded[target])


def test_age_estimate_cites_the_dated_event_with_the_age():
    t = test_estimated_batch.tree()
    t.ev('undated', 'Death', age='70')
    t.ev('burial', 'Burial', 1861, age='60')
    refs = t.T['people']['x']['event_ref_list']
    refs.insert(0, dict(ref='undated', role='Primary'))
    refs.append(dict(ref='burial', role='Primary'))
    row = test_estimated_batch.row_of(t)
    assert (row['birth_year'], row['sources']) == (1801, ['burial'])


@pytest.mark.parametrize('which', ['old', 'new'])
@pytest.mark.parametrize('where', ['event', 'reference'])
def test_visibility_changes_do_not_reveal_the_other_year(which, where):
    old, new = test_changes.tree(1800), test_changes.tree(1801)
    tree = old if which == 'old' else new
    obj = tree['events']['b1'] if where == 'event' else tree['people']['a']['event_ref_list'][0]
    obj['private'] = True
    assert changes.report(old, new)['year_moves'] == []


def test_hidden_birth_cannot_be_replaced_by_a_guess_to_identify_a_person():
    t = test_missing_acts.tree(f_events=('fb',))
    t.T['events']['fb']['private'] = True
    result = years.report(t.T, 'r')
    assert result['excluded_possibly_living'] == 1
    assert 'F' not in [row['person'] for row in result['people']]


def test_hidden_undated_birth_blocks_a_batch_even_with_a_cited_death():
    t = test_estimated_batch.tree()
    t.ev('hidden', 'Birth')
    t.T['people']['x']['event_ref_list'].append(dict(ref='hidden', role='Primary', private=True))
    assert not batch.report(t.T)['rows']
