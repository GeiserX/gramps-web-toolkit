import copy
import gzip
import hashlib
import json

from gwt_check import selftest
from gwt_check.cli import main


def fixture():
    d = selftest.clean_tree()
    p = copy.deepcopy(d['people'][1])
    p.update(handle='hI0050', gramps_id='I0050', family_list=[], event_ref_list=[{'ref': 'eventNew', 'role': 'Primary'}])
    p['primary_name']['first_name'] = 'Quirell'
    d['people'].append(p)
    d['families'][1]['child_ref_list'].append(dict(d['families'][1]['child_ref_list'][0], ref=p['handle']))
    e = dict(d['events'][0], handle='eventNew', gramps_id='EV0050', type='Birth', citation_list=['hC0001'])
    d['events'].append(e)
    return d


def invoke(tmp_path, capsys, d, ids, *, review=None, root='I0001', compressed=False, stale=False):
    path = tmp_path / 'source.json'
    raw = json.dumps({'objects': d}, ensure_ascii=False).encode('utf-8')
    path.write_bytes(gzip.compress(raw) if compressed else raw)
    before = path.read_bytes()
    args = ['ficha', str(path), '--raiz', root]
    for pid in ids:
        args.extend(['--persona', pid])
    if review is not None:
        manifest = tmp_path / 'manifest.json'
        manifest.write_text(json.dumps({'dump_sha256': '0' * 64 if stale else hashlib.sha256(before).hexdigest(),
                                        'revisiones': review}), encoding='utf-8')
        args.extend(['--evidencia', str(manifest)])
    code = main(args)
    result = capsys.readouterr()
    assert path.read_bytes() == before
    return code, json.loads(result.out) if result.out else None, result.err


def test_direct_collateral_same_card_and_document_contract(tmp_path, capsys):
    d = fixture()
    reviews = [{'evento': 'EV0050', 'cita': 'C0001', 'nivel': 'original_cotejado'}]
    code, out, _ = invoke(tmp_path, capsys, d, ['I0002', 'I0050', 'I0002'], review=reviews, compressed=True)
    assert code == 0 and out['solo_uso_privado'] is True and out['schema_version'] == 1
    direct, lateral = out['personas']
    assert set(direct) == set(lateral)
    assert (direct['id'], lateral['id']) == ('I0002', 'I0050')
    assert (direct['parentesco_registrado'], lateral['parentesco_registrado']) == ('directo', 'colateral')
    assert lateral['nombre'].startswith('Quirell')
    assert direct['familias'][0]['documentos']['matrimonio'][0]['evento'] == 'E0201'
    assert lateral['documentos']['nacimiento'] == [{'evento': 'EV0050', 'estado': 'original_cotejado'}]
    assert lateral['documentos']['bautismo'] == [{'estado': 'sin_evento'}]
    assert lateral['eventos'][0]['referencias'][0]['page'] == 'folio 1'
    assert lateral['eventos'][0]['referencias'][0]['titulo_fuente'] == d['sources'][0]['title']
    _, without, _ = invoke(tmp_path, capsys, d, ['I0050'])
    assert without['personas'][0]['documentos']['nacimiento'][0]['estado'] == 'no_verificada'


def test_private_root_anchor_and_no_disclosure_of_hidden_fields(tmp_path, capsys):
    d = fixture()
    d['people'][0].update(private=True)
    d['people'][0]['primary_name']['first_name'] = 'OcultaZorvalo'
    d['notes'][0]['text'] = 'No revelar nota'
    d['media'][0]['path'] = 'archivo-privado-ficticio.jpg'
    d['citations'][0].update(private=True, page='Referencia privada')
    code, out, _ = invoke(tmp_path, capsys, d, ['I0001', 'I0050', 'I9999'])
    assert code == 0
    root, lateral, missing = out['personas']
    assert root == {'id': 'I0001', 'estado': 'no_disponible'}
    assert missing == {'id': 'I9999', 'estado': 'no_disponible'}
    assert lateral['parentesco_registrado'] == 'colateral'
    assert lateral['eventos'][0]['referencias'] == []
    serialized = json.dumps(out)
    assert not any(s in serialized for s in ('OcultaZorvalo', 'No revelar nota', 'archivo-privado', 'Referencia privada', 'hI0001'))
    code, _, _ = invoke(tmp_path, capsys, d, ['I0001', 'I9999'])
    assert code == 1


def test_private_adoptive_unilateral_and_cyclic_edges_do_not_assert_kin(tmp_path, capsys):
    for shape in ('private', 'adopted', 'unilateral', 'no_backlink', 'cycle', 'hypothesis'):
        d = fixture()
        f = d['families'][1]
        link = f['child_ref_list'][-1]
        p = d['people'][-1]
        if shape == 'private':
            link.update(private=True)
        elif shape == 'adopted':
            link.update(frel='adopted', mrel='adopted')
        elif shape == 'unilateral':
            p['parent_family_list'] = []
        elif shape == 'no_backlink':
            f['child_ref_list'].pop()
        elif shape == 'hypothesis':
            d['tags'].append({'handle': 'weakTest', 'gramps_id': 'T0999', 'name': 'Hipótesis'})
            f['tag_list'] = ['weakTest']
        elif shape == 'cycle':
            f['father_handle'] = p['handle']
            f['mother_handle'] = None
            p['family_list'] = [f['handle']]
        code, out, _ = invoke(tmp_path, capsys, d, ['I0050'])
        assert code == 0
        assert out['personas'][0]['parentesco_registrado'] == 'indeterminado'
        assert out['personas'][0]['padres_registrados'] == []


def test_bad_scope_and_stale_evidence_fail_before_emitting_any_profile(tmp_path, capsys):
    d = fixture()
    reviews = [{'evento': 'EV0050', 'cita': 'C0001', 'nivel': 'original_cotejado'}]
    for kwargs in ({'root': 'I0099'}, {'root': 'no'}, {'review': reviews, 'stale': True},
                   {'review': [dict(reviews[0], cita='C0099')]}):
        assert invoke(tmp_path, capsys, d, ['I0050'], **kwargs)[:2] == (2, None)
    assert invoke(tmp_path, capsys, d, ['I0050', 'nombre no permitido'])[:2] == (2, None)
    assert invoke(tmp_path, capsys, d, ['I0050'] * 101)[:2] == (2, None)


def test_hidden_events_places_and_ambiguous_citation_ids_stay_out(tmp_path, capsys):
    d = fixture()
    d['people'][-1]['event_ref_list'].append({'ref': 'hE0102', 'role': 'Primary', 'private': True})
    d['places'][0].update(private=True, title='Lugar oculto')
    d['events'][-1]['place'] = d['places'][0]['handle']
    d['citations'].append(dict(d['citations'][0], handle='duplicateCite'))
    code, data, _ = invoke(tmp_path, capsys, d, ['I0050'])
    assert code == 0
    row = data['personas'][0]
    assert [e['id'] for e in row['eventos']] == ['EV0050']
    assert row['eventos'][0]['lugar'] == '' and row['eventos'][0]['referencias'] == []
    assert row['documentos']['nacimiento'][0]['estado'] == 'no_verificada'
    assert 'Lugar oculto' not in json.dumps(data)



def test_root_descendant_and_recent_profile_are_not_conflated(tmp_path, capsys):
    d = fixture()
    next(e for e in d['events'] if e['gramps_id'] == 'E0008')['date'] = selftest._date(2010)
    code, out, _ = invoke(tmp_path, capsys, d, ['I0002', 'I0001', 'I0008'], root='I0002')
    assert code == 0
    root, descendant, recent = out['personas']
    assert (root['parentesco_registrado'], descendant['parentesco_registrado']) == ('raiz', 'descendiente')
    assert recent == {'id': 'I0008', 'estado': 'no_disponible'}


def test_name_privacy_is_independent_on_profiles_and_related_labels(tmp_path, capsys):
    d = fixture()
    for i, flag in ((0, True), (1, 'yes'), (2, None), (3, 1)):
        d['people'][i]['primary_name'].update(private=flag, first_name='Reservado Quirell')
    d['people'][4]['primary_name']['surname_list'].append({'surname': 'Reservado Zorvalo', 'private': 'unknown'})
    d['people'][-1]['primary_name']['private'] = False
    code, out, _ = invoke(tmp_path, capsys, d, ['I0001', 'I0002', 'I0050'])
    assert code == 0 and 'Reservado' not in json.dumps(out)
    child, direct, collateral = out['personas']
    assert child['nombre'] == direct['nombre'] == ''
    assert all(not p['nombre'] for p in child['padres_registrados'])
    household = direct['familias'][0]
    assert household['pareja'] == {'id': 'I0003', 'nombre': ''}
    assert {'id': 'I0001', 'nombre': ''} in household['hijos_registrados']
    assert collateral['nombre'].startswith('Quirell')
    assert any(p['nombre'] for p in collateral['padres_registrados'])


def test_event_date_keeps_range_quality_and_calendar_or_is_indeterminate(tmp_path, capsys):
    d = fixture()
    dates = [
        (dict(selftest._date(1869), modifier=4, quality=1, dateval=[0, 0, 1869, False, 0, 0, 1872, False]),
         'est. 1869..1872'),
        (dict(selftest._date(1869), quality=2), 'calc. 1869'),
        (dict(selftest._date(5, 3, 11), calendar=3), 'fr 0005-03-11'),
        (dict(selftest._date(1869), calendar=1), 'indeterminada'),
        (dict(selftest._date(1869), modifier=4), 'indeterminada'),
        (dict(selftest._date(1869), modifier=6, quality=1, dateval=[], text='1869'), 'est. 1869'),
        (dict(selftest._date(1869), private='unknown'), 'indeterminada'),
        (None, 'indeterminada'),
    ]
    for i, (date, _) in enumerate(dates):
        h = f'exampleDate{i}'
        d['events'].append(dict(d['events'][-1], handle=h, gramps_id=f'E08{i:02d}', type='Residence', date=date))
        d['people'][-1]['event_ref_list'].append({'ref': h, 'role': 'Primary'})
    code, out, _ = invoke(tmp_path, capsys, d, ['I0050'])
    assert code == 0
    events = out['personas'][0]['eventos']
    assert [e['fecha'] for e in events if e['tipo'] == 'residence'] == [expected for _, expected in dates]


def test_hidden_or_malformed_vital_date_cannot_open_a_profile(tmp_path, capsys):
    for flag in (True, 'unknown', None, 1):
        d = fixture()
        d['events'][-1]['gramps_id'] = 'E0050'
        d['events'][-1]['date']['private'] = flag
        d['people'][-1]['primary_name']['first_name'] = 'Perfil Reservado Quirell'
        code, out, _ = invoke(tmp_path, capsys, d, ['I0002', 'I0050'])
        assert code == 0
        assert out['personas'][1] == {'id': 'I0050', 'estado': 'no_disponible'}
        assert 'Perfil Reservado' not in json.dumps(out)
        source = tmp_path / 'source.json'
        assert main(['documentos', str(source)]) == 0
        old = json.loads(capsys.readouterr().out)
        assert 'I0050' in {r['persona'] for r in old['personas']}
    d = fixture()
    d['events'][-1]['date']['private'] = True
    d['events'].append(dict(d['events'][-1], handle='publicDeath', gramps_id='EV0051',
                            type='Death', date=selftest._date(1890), citation_list=[]))
    d['people'][-1]['event_ref_list'].append({'ref': 'publicDeath', 'role': 'Primary'})
    code, out, _ = invoke(tmp_path, capsys, d, ['I0050'])
    assert code == 0
    profile = out['personas'][0]
    assert {event['id']: event['fecha'] for event in profile['eventos']} == {'EV0050': 'indeterminada', 'EV0051': '1890'}


def test_event_shared_with_hidden_record_cannot_be_the_only_historical_proof(tmp_path, capsys):
    d = fixture()
    d['people'][7].update(private=True)
    d['people'][7]['event_ref_list'].append({'ref': 'eventNew', 'role': 'Primary'})
    code, out, _ = invoke(tmp_path, capsys, d, ['I0002', 'I0050'])
    assert code == 0
    assert out['personas'][1] == {'id': 'I0050', 'estado': 'no_disponible'}


def test_private_nested_place_name_does_not_fall_back_to_its_title(tmp_path, capsys):
    d = fixture()
    place = d['places'][0]
    place.update(private=False, name={'value': 'Lugar Reservado Quirell', 'private': 'unknown'},
                 title='Lugar Reservado Quirell')
    d['events'][-1]['place'] = place['handle']
    code, out, _ = invoke(tmp_path, capsys, d, ['I0050'])
    assert code == 0 and 'Lugar Reservado' not in json.dumps(out)
    assert out['personas'][0]['eventos'][0]['lugar'] == ''


def test_shared_vital_event_can_veto_a_profile_even_with_independent_old_event(tmp_path, capsys):
    d = fixture()
    d['events'].append(dict(d['events'][-1], handle='sharedContradiction', gramps_id='EV0051',
                            type='Death', date=selftest._date(1680), citation_list=[]))
    others = d['people'][7]
    target = d['people'][-1]
    ref = {'ref': 'sharedContradiction', 'role': 'Primary'}
    others['event_ref_list'].append(ref)
    target['event_ref_list'].append(ref)
    code, out, _ = invoke(tmp_path, capsys, d, ['I0002', 'I0050'])
    assert code == 0
    assert out['personas'][0]['estado'] == 'disponible'
    assert out['personas'][1] == {'id': 'I0050', 'estado': 'no_disponible'}
