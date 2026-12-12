import copy
import hashlib
import json

import pytest

from gwt_check import selftest
from gwt_check.cli import main


def run(tmp_path, capsys, d, reviews=None, *flags, stale=False):
    path = tmp_path / 'dump.json'
    path.write_text(json.dumps({'tree': 'invented', 'objects': d}), encoding='utf-8')
    args = ['documentos', str(path), *flags]
    if reviews is not None:
        manifest = tmp_path / 'review.json'
        sha = '0' * 64 if stale else hashlib.sha256(path.read_bytes()).hexdigest()
        manifest.write_text(json.dumps({'dump_sha256': sha, 'revisiones': reviews}), encoding='utf-8')
        args.extend(['--evidencia', str(manifest)])
    code = main(args)
    out, err = capsys.readouterr()
    return code, json.loads(out) if out else None, err


def row(data, key, gid, field):
    group = 'personas' if key == 'persona' else 'parejas'
    return next(r['documentos'][field] for r in data[group] if r[key] == gid)


def test_document_state_distinguishes_original_from_citation_and_media(tmp_path, capsys):
    for level in ('pista', 'indice', 'original_cotejado', None):
        d = selftest.clean_tree()
        d['citations'][0]['page'] = 'Acta original cotejada (texto sintético, no recibo)'
        d['people'][0]['primary_name']['first_name'] = 'Zorvalo'
        d['notes'][0]['text'] = 'Nota ficticia para control privado'
        d['media'][0]['path'] = 'partida-ficticia.jpg'
        reviews = [{'evento': 'E0001', 'cita': 'C0001', 'nivel': level}] if level else None
        code, output, _ = run(tmp_path, capsys, d, reviews)
        assert code == 0
        assert row(output, 'persona', 'I0001', 'nacimiento') == [
            {'evento': 'E0001', 'estado': level or 'no_verificada'}]
        assert row(output, 'persona', 'I0001', 'entierro') == [{'estado': 'sin_evento'}]
        encoded = json.dumps(output)
        assert all(text not in encoded for text in ('Acta original', 'Zorvalo', 'Nota ficticia', 'partida-ficticia.jpg'))


def test_person_and_family_event_types_are_not_substitutes(tmp_path, capsys):
    d = selftest.clean_tree()
    e = d['events'][0]
    e.update(type='Baptism', citation_list=[])
    p = d['people'][0]
    death = copy.deepcopy(e)
    death.update(type='Burial', handle='testBurial', gramps_id='E0999')
    d['events'].append(death)
    p['event_ref_list'].append({'ref': 'testBurial', 'role': 'Primary'})
    code, out, _ = run(tmp_path, capsys, d, None, '--directos', 'I0001')
    assert code == 0
    assert row(out, 'persona', 'I0001', 'nacimiento') == [{'estado': 'sin_evento'}]
    assert row(out, 'persona', 'I0001', 'bautismo') == [{'evento': 'E0001', 'estado': 'sin_cita'}]
    assert row(out, 'persona', 'I0001', 'defuncion') == [{'estado': 'sin_evento'}]
    assert row(out, 'persona', 'I0001', 'entierro') == [{'evento': 'E0999', 'estado': 'sin_cita'}]
    assert row(out, 'pareja', 'F0001', 'matrimonio')[0]['evento'] == 'E0201'
    assert {'I0002', 'I0003'} <= {r['persona'] for r in out['personas']}
    assert 'I0008' not in {r['persona'] for r in out['personas']}
    p['event_ref_list'][0]['role'] = 'Godparent'
    d['families'][0]['event_ref_list'] = []
    _, out, _ = run(tmp_path, capsys, d, None, '--directos', 'I0001')
    assert row(out, 'persona', 'I0001', 'bautismo') == [{'estado': 'sin_evento'}]
    assert row(out, 'pareja', 'F0001', 'matrimonio') == [{'estado': 'sin_evento'}]


def test_unattached_stale_or_duplicate_evidence_fails_whole_report(tmp_path, capsys):
    d = selftest.clean_tree()
    r = {'evento': 'E0001', 'cita': 'C0001', 'nivel': 'original_cotejado'}
    for reviews, stale in [([r], True), ([r, r], False), ([{**r, 'cita': 'C0002'}], False),
                           ([{**r, 'nivel': 'guess'}], False)]:
        code, out, err = run(tmp_path, capsys, d, reviews, stale=stale)
        assert (code, out) == (2, None) and err


def test_private_reference_is_not_treated_as_a_missing_event(tmp_path, capsys):
    d = selftest.clean_tree()
    d['people'][0]['event_ref_list'][0]['private'] = True
    code, out, _ = run(tmp_path, capsys, d)
    assert code == 0
    assert row(out, 'persona', 'I0001', 'nacimiento') == [{'estado': 'no_verificada'}]
    assert 'E0001' not in json.dumps(out)


def test_malformed_ids_and_privacy_marks_hide_rows_but_keep_public_controls(tmp_path, capsys):
    d = selftest.clean_tree()
    d['people'][2]['gramps_id'] = 'I0003 nota ficticia'
    d['people'][3]['private'] = None
    d['families'].append(dict(d['families'][0], handle='testFamily', gramps_id='F0777 ruta privada'))
    d['events'].append(dict(d['events'][0], handle='testBirth', gramps_id='E0777 nota ficticia'))
    d['people'][0]['event_ref_list'] += [{'ref': 'testBirth', 'role': 'Primary'}]
    d['people'][0]['event_ref_list'][0]['private'] = []
    _, out, _ = run(tmp_path, capsys, d)
    packed = json.dumps(out)
    assert all(x not in packed for x in ('ruta privada', 'nota ficticia', 'I0003', 'E0001', 'E0777', 'F0777'))
    assert row(out, 'persona', 'I0001', 'nacimiento') == [{'estado': 'no_verificada'}]
    assert row(out, 'persona', 'I0002', 'nacimiento')[0]['evento'] == 'E0002'


def test_private_or_malformed_source_cannot_promote_eligible_public_citation(tmp_path, capsys):
    r = {'evento': 'E0001', 'cita': 'C0001', 'nivel': 'original_cotejado'}
    for source_patch in ({'private': True}, {'private': []}, {'gramps_id': 'S0001 ruta privada'}):
        d = selftest.clean_tree()
        d['sources'][0].update(source_patch)
        code, out, err = run(tmp_path, capsys, d, [r])
        assert (code, out) == (2, None) and err and 'ruta privada' not in err
        code, out, _ = run(tmp_path, capsys, d)
        assert code == 0 and row(out, 'persona', 'I0001', 'nacimiento') == [
            {'evento': 'E0001', 'estado': 'no_verificada'}]
    d = selftest.clean_tree()
    d['sources'][0]['private'] = False
    code, out, _ = run(tmp_path, capsys, d, [r])
    assert code == 0 and row(out, 'persona', 'I0001', 'nacimiento') == [
        {'evento': 'E0001', 'estado': 'original_cotejado'}]


@pytest.mark.parametrize('reverse', [False, True])
def test_review_cannot_refer_to_duplicate_event_or_citation(tmp_path, capsys, reverse):
    r = {'evento': 'E0001', 'cita': 'C0001', 'nivel': 'original_cotejado'}
    for bucket in ('events', 'citations'):
        d = selftest.clean_tree()
        d[bucket].append(dict(d[bucket][0], handle='testDuplicate'))
        if reverse:
            d[bucket].reverse()
        if bucket == 'events':
            next(e for e in d['events'] if e['handle'] == 'testDuplicate')['type'] = 'Death'
        if bucket == 'events':
            d['people'][0]['event_ref_list'].append({'ref': 'testDuplicate', 'role': 'Primary'})
        code, out, err = run(tmp_path, capsys, d, [r])
        assert (code, out) == (2, None) and err
    d = selftest.clean_tree()
    d['events'].append(dict(d['events'][0], handle='testPrivateDuplicate', private=True))
    code, out, err = run(tmp_path, capsys, d, [r])
    assert (code, out) == (2, None) and err


def test_corrupt_event_reference_is_indeterminate_without_a_traceback(tmp_path, capsys):
    d = selftest.clean_tree()
    d['people'][0]['event_ref_list'] = ['not a reference', {'ref': ['bad'], 'role': 'Primary'},
                                        {'ref': 'bad', 'role': {'string': 'Primary'}}]
    d['people'][1]['event_ref_list'] = {'ref': 'hE0002', 'role': 'Primary'}
    code, out, err = run(tmp_path, capsys, d)
    assert code == 0 and not err
    assert row(out, 'persona', 'I0001', 'nacimiento') == [{'estado': 'no_verificada'}]
    assert row(out, 'persona', 'I0002', 'nacimiento') == [{'estado': 'no_verificada'}]
    assert row(out, 'pareja', 'F0001', 'matrimonio')[0]['evento'] == 'E0201'


def test_document_command_is_listed_in_general_help(capsys):
    with pytest.raises(SystemExit, match='0'):
        main(['--help'])
    out, err = capsys.readouterr()
    assert 'documentos' in out and not err
    with pytest.raises(SystemExit, match='0'):
        main(['documentos', '--help'])
    out, err = capsys.readouterr()
    assert '--evidencia' in out and not err


def test_only_the_highest_explicitly_reviewed_eligible_citation_counts(tmp_path, capsys):
    d = selftest.clean_tree()
    d['events'][0]['citation_list'].append('hC0002')
    entries = [{'evento': 'E0001', 'cita': 'C0001', 'nivel': 'indice'},
               {'evento': 'E0001', 'cita': 'C0002', 'nivel': 'pista'}]
    code, out, err = run(tmp_path, capsys, d, entries)
    assert code == 0 and not err
    assert row(out, 'persona', 'I0001', 'nacimiento') == [{'evento': 'E0001', 'estado': 'indice'}]


@pytest.mark.parametrize('bucket', ['people', 'families', 'events', 'citations', 'sources'])
@pytest.mark.parametrize('reverse', [False, True])
@pytest.mark.parametrize('different_id', [False, True])
def test_duplicate_handles_fail_before_a_hidden_row_can_be_overwritten(tmp_path, capsys, bucket, reverse, different_id):
    d = selftest.clean_tree()
    pair = [dict(d[bucket][0], private=True), dict(d[bucket][0], private=False)]
    if different_id:
        pair[0].update(gramps_id=pair[1]['gramps_id'][0] + '9999', private=False)
        if bucket == 'events':
            pair[0]['type'] = 'Death'
    d[bucket][:1] = pair[::-1] if reverse else pair
    review = [{'evento': 'E0001', 'cita': 'C0001', 'nivel': 'original_cotejado'}]
    code, out, err = run(tmp_path, capsys, d, review)
    assert (code, out) == (2, None) and 'no válidos' in err


@pytest.mark.parametrize('reverse', [False, True])
def test_repeated_json_keys_are_rejected_in_both_manifest_and_dump(tmp_path, capsys, reverse):
    data = {'tree': 'invented', 'objects': selftest.clean_tree()}
    path = tmp_path / 'dump.json'
    payload = json.dumps(data)
    path.write_text(payload)
    manifest = tmp_path / 'review.json'
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    one, two = ('original_cotejado', 'pista') if reverse else ('pista', 'original_cotejado')
    manifest.write_text('{"dump_sha256": "%s", "revisiones": [{"evento":"E0001", "cita":"C0001", '
                        '"nivel":"%s", "nivel":"%s"}]}' % (digest, one, two))
    assert main(['documentos', str(path), '--evidencia', str(manifest)]) == 2
    out, err = capsys.readouterr()
    assert not out and 'no válidos' in err
    path.write_text(payload.replace('"tree": "invented"', '"tree": "invented", "tree": "also invented"', 1))
    assert main(['documentos', str(path)]) == 2
    out, err = capsys.readouterr()
    assert not out and 'no válidos' in err


@pytest.mark.parametrize('field,value', [('role', []), ('role', {'string': 1}), ('type', ['Birth'])])
def test_malformed_role_or_type_is_not_absence(tmp_path, capsys, field, value):
    d = selftest.clean_tree()
    if field == 'role':
        d['people'][0]['event_ref_list'][0][field] = value
    else:
        d['events'][0][field] = value
    code, out, err = run(tmp_path, capsys, d)
    assert code == 0 and not err
    assert row(out, 'persona', 'I0001', 'nacimiento') == [{'estado': 'no_verificada'}]
    assert row(out, 'pareja', 'F0001', 'matrimonio')[0]['evento'] == 'E0201'


def test_compressed_snapshot_is_checked_against_its_exact_bytes(tmp_path, capsys):
    import gzip
    from gwt_check.tree import APPLY_CLASSES, APPLY_SNAPSHOT
    d = selftest.clean_tree()
    payload = gzip.compress(json.dumps({'format': APPLY_SNAPSHOT,
                                        'objects': {k: d[v] for k, v in APPLY_CLASSES.items()}}).encode())
    path = tmp_path / 'dump.json.gz'
    path.write_bytes(payload)
    manifest = tmp_path / 'review.json'
    manifest.write_text(json.dumps({'dump_sha256': hashlib.sha256(payload).hexdigest(),
                                    'revisiones': [{'evento': 'E0001', 'cita': 'C0001', 'nivel': 'indice'}]}))
    assert main(['documentos', str(path), '--evidencia', str(manifest)]) == 0
    out, err = capsys.readouterr()
    assert not err and row(json.loads(out), 'persona', 'I0001', 'nacimiento') == [
        {'evento': 'E0001', 'estado': 'indice'}]


@pytest.mark.parametrize('private_index,visible_parent,visible_grandparents', [(2, 'I0002', ['I0004', 'I0005']),
                                                                                (1, 'I0003', ['I0006', 'I0007'])])
def test_directs_keep_the_visible_branch_without_returning_the_mixed_family(tmp_path, capsys, private_index,
                                                                          visible_parent, visible_grandparents):
    d = selftest.clean_tree()
    d['people'][private_index]['private'] = True
    code, out, err = run(tmp_path, capsys, d, None, '--directos', 'I0001')
    assert code == 0 and not err
    ids = {p['persona']: p['generacion'] for p in out['personas']}
    assert ids == {'I0001': 0, visible_parent: 1, **dict.fromkeys(visible_grandparents, 2)}
    assert 'F0001' not in {f['pareja'] for f in out['parejas']}
    assert 'E0201' not in json.dumps(out)
    d['families'][0]['child_ref_list'][0]['private'] = []
    code, out, _ = run(tmp_path, capsys, d, None, '--directos', 'I0001')
    assert code == 0 and [p['persona'] for p in out['personas']] == ['I0001']
