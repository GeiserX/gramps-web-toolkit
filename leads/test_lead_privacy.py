"""A private record cannot supply the evidence for a public search."""
import pytest

from test_gwt_leads import tree
import gwt_leads as leads


def test_private_primary_name_stays_out_of_tasks_and_parent_hints():
    data = tree()
    # Add an eligible same-surname branch end so public Father Test actually appears as a parent hint
    data['people']['sib'] = {
        'handle': 'sib', 'gramps_id': 'I8',
        'primary_name': {'first_name': 'Child', 'surname_list': [{'surname': 'Test'}]},
        'event_ref_list': [{'ref': 'eb8', 'role': 'Primary'}, {'ref': 'ed8', 'role': 'Primary'}],
        'parent_family_list': [], 'family_list': [],
    }
    data['events']['eb8'] = {'handle': 'eb8', 'type': {'string': 'Birth'}, 'date': {'dateval': [0, 0, 1892, False]}, 'place': '', 'citation_list': ['c']}
    data['events']['ed8'] = {'handle': 'ed8', 'type': {'string': 'Death'}, 'date': {'dateval': [0, 0, 1960, False]}, 'place': '', 'citation_list': ['c']}
    public_rows, _ = leads.leads(data, living_after=1925, parent_hints=True)
    assert any(r['person'] == 'I8' and 'Father Test' in r['what'] for r in public_rows)
    data['people']['fa']['primary_name']['private'] = True
    rows, held = leads.leads(data, living_after=1925, parent_hints=True)
    assert held['I2'] == 'private'
    assert not any(row['person'] == 'I2' for row in rows)
    assert 'Father Test' not in str(rows)


@pytest.mark.parametrize('kind', ['death', 'death-ref', 'birth', 'birth-ref'])
def test_private_event_cannot_release_a_person(kind):
    data = tree()
    person = data['people']['lo']
    if kind.startswith('death'):
        data['events']['eb9']['date']['dateval'][2] = 1995
        target = 'ed9'
    else:
        person['event_ref_list'].pop()
        target = 'eb9'
    if kind.endswith('-ref'):
        person['event_ref_list'][-1]['private'] = True
    else:
        data['events'][target]['private'] = True
    rows, held = leads.leads(data, living_after=1925)
    assert held['I9'] == 'living'
    assert not any(row['person'] == 'I9' for row in rows)


@pytest.mark.parametrize('kind', ['family', 'child-ref', 'child'])
def test_private_link_cannot_date_a_parent(kind):
    data = tree()
    data['people']['fa']['event_ref_list'] = []
    family = data['families']['f1']
    target = {'family': family, 'child-ref': family['child_ref_list'][0], 'child': data['people']['r']}[kind]
    target['private'] = True
    rows, held = leads.leads(data, living_after=1925)
    assert held['I2'] == 'living'
    assert not any(row['gap'] == 'marriage-missing-F1' for row in rows)


def test_private_reference_cannot_supply_a_year_or_place():
    data = tree()
    data['places']['pl'] = {'handle': 'pl', 'name': {'value': 'Villa Test'}, 'placeref_list': []}
    pub_rows, _ = leads.leads(data, living_after=1925)
    pub_facts = next(row['facts'] for row in pub_rows if row['person'] == 'I9')
    assert pub_facts.get('by') == '1870'
    assert pub_facts.get('bp') == 'Villa Test'
    data['people']['lo']['event_ref_list'][0]['private'] = True
    rows, _ = leads.leads(data, living_after=1925)
    facts = next(row['facts'] for row in rows if row['person'] == 'I9')
    assert 'by' not in facts
    assert 'bp' not in facts
