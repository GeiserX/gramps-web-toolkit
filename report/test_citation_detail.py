import copy
import json

import pytest

from gwt_citation_detail import compare
from gwt_report import main


def fixtures():
    dump = {'objects': {'citations': [{'handle':'hc', 'gramps_id':'C901', 'source_handle':'hs',
        'page':'Libro Ejemplo, folio 7v, asiento 9', 'note_list':['hn']}],
        'events': [{'handle':'he', 'gramps_id':'E901', 'citation_list':['hc'], 'note_list':[],
                    'date':{'dateval':[7,2,1824,False]}, 'place':'hp', 'description':'Texto de ejemplo.'}],
        'sources':[{'handle':'hs','gramps_id':'S901'}], 'places':[{'handle':'hp','gramps_id':'P901'}],
        'notes':[{'handle':'hn','gramps_id':'N901','text':{'string':'Testigo: Alba Quirell\nNaturaleza: Villaejemplo'}}]}}
    row = {'case':'demo-A', 'event':'E901', 'citation':'C901', 'field':'testigo', 'role':'testigo',
           'value':'Alba Quirell', 'scope':'checked'}
    return dump, row


def statuses(dump, *rows):
    out = compare(dump, {'schema_version':1,'proposals':list(rows)})
    return {case: r['status'] for r in out['rows'] for case in r['cases']}


@pytest.mark.parametrize('carrier', ['citations','events','sources','notes'])
def test_native_protection_never_treated_as_missing(carrier):
    dump, row = fixtures()
    dump['objects'][carrier][0]['private'] = True
    assert statuses(dump, row) == {'demo-A':'held-protected'}


def test_scope_protection_holds_every_field_of_same_act_and_citation():
    dump, row = fixtures()
    assert statuses(dump, dict(row, scope='protected'), dict(row, case='demo-B', field='nota')) == {
        'demo-A':'held-protected', 'demo-B':'held-protected'}
    assert statuses(dump, dict(row, scope='unverified')) == {'demo-A':'held-scope'}


def test_known_protection_beats_incomplete_other_carrier_and_does_not_echo(capsys, tmp_path):
    dump, row = fixtures()
    dump['objects']['citations'][0]['note_list'] = ['unavailable']
    dump['objects']['events'][0]['note_list'] = ['hn']
    dump['objects']['notes'][0]['private'] = True
    f = tmp_path/'snapshot.json'; f.write_text(json.dumps(dump))
    p = tmp_path/'proposals.json'; p.write_text(json.dumps({'schema_version':1, 'proposals':[row]}))
    assert main(['citation-detail-review',str(f),'--proposals',str(p),'--private-local','--counts-only']) == 0
    raw = capsys.readouterr().out
    assert json.loads(raw)['counts'] == {'held-protected':1}
    assert all(word not in raw for word in ('Alba','Quirell','N901','C901','E901','demo-A'))


def attested(row):
    return dict(row, attested={'carrier':'citation-note','note':'N901','clause':'Testigo: Alba Quirell',
                               **{k:row[k] for k in ('field','role','value')}})


@pytest.mark.parametrize('change', [dict(value='Brineda Almarzo'), dict(field='padrino'), dict(role='otro-rol')])
def test_attestation_cannot_be_reused_after_proposal_binding_changes(change):
    dump, row = fixtures()
    with pytest.raises(ValueError):
        statuses(dump, dict(attested(row), **change))


def test_attestation_on_correct_note_cannot_cover_value_absent_from_the_line():
    dump, row = fixtures()
    attest = attested(row)
    attest['attested']['clause'] = 'Naturaleza: Villaejemplo'
    with pytest.raises(ValueError):
        statuses(dump, attest)


@pytest.mark.parametrize('field,value', [('fecha','1824-02-07'), ('lugar','P901')])
def test_date_and_place_cannot_be_promoted_from_attested_text(field,value):
    dump, row = fixtures()
    proposal = attested(dict(row,field=field,value=value))
    proposal['attested']['clause'] = 'Valor anotado: ' + value
    dump['objects']['notes'][0]['text']['string'] = proposal['attested']['clause']
    with pytest.raises(ValueError):
        statuses(dump,proposal)


def test_text_mention_needs_affirmative_exact_bound_proof():
    dump, row = fixtures()
    assert statuses(dump, row) == {'demo-A':'review-text-match'}
    assert statuses(dump, attested(row)) == {'demo-A':'covered-attested-text'}
    dump['objects']['notes'][0]['text']['string'] = 'No se confirma Testigo: Alba Quirell'
    assert statuses(dump, attested(row)) == {'demo-A':'held-stale-attestation'}
    assert statuses(dump, dict(row,value='Brineda Almarzo')) == {'demo-A':'review-not-matched'}


def test_other_carrier_missing_note_and_wrong_citation_binding():
    dump, row = fixtures()
    dump['objects']['citations'][0]['note_list'] = []
    dump['objects']['events'][0]['note_list'] = ['hn']
    assert statuses(dump, attested(row)) == {'demo-A':'held-stale-attestation'}
    dump['objects']['events'][0]['note_list'] = ['nonexistent']
    assert statuses(dump, row) == {'demo-A':'held-detail'}
    dump['objects']['events'][0]['citation_list'] = []
    assert statuses(dump, row) == {'demo-A':'held-link'}


def test_exact_tree_fields_win_but_do_not_convert_prose_to_structured_facts():
    dump, row = fixtures()
    date = dict(row, field='fecha', value='1824-02-07')
    assert statuses(dump, date) == {'demo-A':'covered-structured'}
    assert statuses(dump, dict(date,value='1824-02-08')) == {'demo-A':'held-stored-conflict'}
    assert statuses(dump, dict(row, field='lugar', value='P901')) == {'demo-A':'covered-structured'}
    assert statuses(dump, dict(row, field='lugar', value='p901')) == {'demo-A':'held-stored-conflict'}
    assert statuses(dump, dict(row, field='asiento', value='Libro Ejemplo, folio 7v, asiento 9')) == {'demo-A':'covered-structured'}
    dump['objects']['events'][0]['date']['modifier'] = 1
    assert statuses(dump, date) == {'demo-A':'review-not-matched'}


def test_dedupe_exact_value_per_binding_and_role_not_near_names_or_roles():
    dump, row = fixtures()
    proposals = [row, dict(row,case='demo-B',value='ALBA  QUIRELL'),
                 dict(row,case='demo-C',field='padrino'),dict(row,case='demo-D',value='Alba Quirel')]
    before = copy.deepcopy((dump,proposals))
    result = compare(dump,{'schema_version':1,'proposals':proposals})
    assert (result['proposals'],result['distinct'],result['duplicates']) == (4,3,1)
    assert {'cases':['demo-A','demo-B'],'status':'review-text-match'} in result['rows']
    assert (dump,proposals) == before


def test_two_variants_of_single_field_hold_instead_of_picking_a_value():
    dump, row = fixtures()
    a = dict(row, field='naturaleza',role='contrayente-1',value='Villaejemplo')
    b = dict(a,case='demo-B',value='Zorvalo')
    assert statuses(dump,a,b) == {'demo-A':'held-proposal-conflict','demo-B':'held-proposal-conflict'}
    assert 'held-proposal-conflict' not in statuses(dump,a,dict(b,role='contrayente-2')).values()


def test_invalid_rows_and_duplicate_gramp_ids_fail_closed(capsys, tmp_path):
    dump,row = fixtures()
    f = tmp_path/'dump.json'; f.write_text(json.dumps(dump))
    p = tmp_path/'proposals.json'; p.write_text(json.dumps({'schema_version':1,'proposals':[row,dict(row,field=[])]}))
    assert main(['citation-detail-review',str(f),'--proposals',str(p),'--private-local']) == 2
    got = capsys.readouterr(); assert got.out == '' and 'Quirell' not in got.err
    dump['objects']['citations'].append(dict(dump['objects']['citations'][0], handle='another'))
    with pytest.raises(ValueError):
        statuses(dump,row)


def test_plain_gwt_apply_snapshot_class_names():
    dump,row = fixtures()
    names = {'citations':'Citation','events':'Event','places':'Place','sources':'Source','notes':'Note'}
    snap = {'format':'gwt-apply-snapshot/1','objects':{names[k]:v for k,v in dump['objects'].items()}}
    assert statuses(snap,attested(row)) == {'demo-A':'covered-attested-text'}
