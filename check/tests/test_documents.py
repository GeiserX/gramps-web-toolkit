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


def _visible_death(d, person_index):
    gid = f'E09{person_index:02d}'
    handle = 'fixtureDeath' + str(person_index)
    d['events'].append(dict(d['events'][0], gramps_id=gid, handle=handle, private=False,
                            type='Death', date=selftest._date(1890), citation_list=[]))
    d['people'][person_index]['event_ref_list'].append({'ref': handle, 'role': 'Primary'})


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
    _visible_death(d, 0)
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
    _visible_death(d, 0)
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
    _visible_death(d, 0)
    d['people'][1]['event_ref_list'] = [{'ref': 'missing', 'role': 'Primary'}]
    _visible_death(d, 1)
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
    _visible_death(d, 0)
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


STATS_FLAGS = ('--estadisticas-privadas', '--volcado-autorizado')


def test_private_stats_accept_real_style_root_and_include_private_branch_without_ids(tmp_path, capsys):
    d = selftest.clean_tree()
    d['people'][0].update(gramps_id='P77001', private=True)
    d['people'][2]['private'] = True
    d['events'][0]['private'] = True
    d['sources'][0]['private'] = True
    d['families'][0]['private'] = True
    d['families'][0]['child_ref_list'][0]['private'] = True
    d['people'][0]['event_ref_list'][0]['private'] = True
    r = [{'evento': 'E0001', 'cita': 'C0001', 'nivel': 'original_cotejado'}]
    code, out, err = run(tmp_path, capsys, d, r, *STATS_FLAGS, '--directos', 'P77001')
    assert code == 0 and not err
    assert out['alcance_declarado'] == 'directos'
    assert out['poblacion'] == {'personas_del_volcado': 8, 'familias_del_volcado': 3,
                                'personas_en_denominador': 7, 'familias_en_denominador': 3}
    assert out['por_tipo']['nacimiento']['estados']['original_cotejado'] == 1
    assert out['por_tipo']['matrimonio']['denominador'] == 3
    assert not any(x in json.dumps(out) for x in ('P77001', 'I0003', 'E0001', 'C0001', 'F0001', 'S0001'))
    code, out, _ = run(tmp_path, capsys, d, None, '--directos', 'P77001')
    assert (code, out) == (2, None)
    code, out, _ = run(tmp_path, capsys, d)
    assert code == 0 and 'I0003' not in json.dumps(out) and 'E0001' not in json.dumps(out)


@pytest.mark.parametrize('flag', STATS_FLAGS)
def test_private_stats_require_both_flags(tmp_path, capsys, flag):
    code, out, err = run(tmp_path, capsys, selftest.clean_tree(), None, flag)
    assert (code, out) == (2, None) and err


def test_aggregate_exposes_exclusions_and_counts_subject_once(tmp_path, capsys):
    d = selftest.clean_tree()
    d['people'][0]['private'] = []
    d['families'][0]['private'] = []
    d['events'].append(dict(d['events'][1], handle='anotherBirth', gramps_id='E0999', citation_list=['hC0001']))
    d['people'][1]['event_ref_list'].append({'ref': 'anotherBirth', 'role': 'Primary'})
    code, out, err = run(tmp_path, capsys, d, None, *STATS_FLAGS)
    assert code == 0 and not err
    assert out['alcance_declarado'] == 'volcado_completo'
    assert out['poblacion']['personas_del_volcado'] == 8
    assert out['poblacion']['personas_en_denominador'] == 7
    assert out['poblacion']['familias_en_denominador'] == 2
    b = out['por_tipo']['nacimiento']
    assert sum(b['estados'].values()) == b['denominador'] == 7
    assert b['varios_eventos'] == 1
    assert b['estados']['no_verificada'] == 1


def test_corrupt_gzip_is_rejected_without_traceback(tmp_path, capsys):
    import gzip
    p = tmp_path / 'damaged.json.gz'
    raw = bytearray(gzip.compress(b'{"inventado": true}'))
    raw[10] = 255  # reserved DEFLATE block type
    p.write_bytes(raw)
    assert main(['documentos', str(p)]) == 2
    out, err = capsys.readouterr()
    assert not out and 'no válidos' in err and 'Traceback' not in err


@pytest.mark.parametrize('reverse', [False, True])
def test_private_directs_do_not_traverse_conflicting_or_one_sided_relationships(tmp_path, capsys, reverse):
    d = selftest.clean_tree()
    f = d['families'][0]
    bad = dict(f['child_ref_list'][0], frel='Adopted')
    f['child_ref_list'].insert(0 if reverse else 1, bad)
    code, out, err = run(tmp_path, capsys, d, None, *STATS_FLAGS, '--directos', 'I0001')
    assert code == 0 and not err
    assert out['poblacion']['personas_en_denominador'] == 1 and out['vinculos_indeterminados'] == 1
    f['child_ref_list'].remove(bad)
    d['people'][0]['parent_family_list'] = []  # the family mentions the child, but not the reverse
    code, out, err = run(tmp_path, capsys, d, None, *STATS_FLAGS, '--directos', 'I0001')
    assert code == 0 and out['poblacion']['personas_en_denominador'] == 1 and out['vinculos_indeterminados'] == 1
    d['people'][0]['parent_family_list'] = [f['handle']]
    d['people'][1]['family_list'] = []  # no reciprocal link from the father
    code, out, err = run(tmp_path, capsys, d, None, *STATS_FLAGS, '--directos', 'I0001')
    assert code == 0 and out['poblacion']['personas_en_denominador'] == 4 and out['vinculos_indeterminados'] == 1


def test_stats_keep_document_and_source_coverage_separate(tmp_path, capsys):
    d = selftest.clean_tree()
    d['people'][0]['event_ref_list'].append({'ref': 'missing', 'role': 'Primary'})
    _, result, _ = run(tmp_path, capsys, d, None, *STATS_FLAGS)
    b = result['por_tipo']['nacimiento']
    assert (b['evento_registrado'], b['evento_con_cita_y_fuente_validas'], b['referencia_indeterminada']) == (8, 1, 1)
    assert b['estados']['original_cotejado'] == 0
    assert not result['autorizacion_verificada_por_comando'] and result['solo_uso_privado']
    d['sources'][0]['private'] = []
    _, result, _ = run(tmp_path, capsys, d, None, *STATS_FLAGS)
    b = result['por_tipo']['nacimiento']
    assert (b['evento_registrado'], b['evento_con_cita_y_fuente_validas'], b['referencia_indeterminada']) == (8, 0, 1)


def test_private_parser_does_not_echo_values_or_paths(tmp_path, capsys):
    p = str(tmp_path / 'PRIVATE-PATH-WHOOPS')
    with pytest.raises(SystemExit, match='2'):
        main(['documentos', p, *STATS_FLAGS, '--unexpected-private-value=SECRET'])
    out, err = capsys.readouterr()
    from gwt_check.documents import PRIVATE_ERROR
    assert not out and err == PRIVATE_ERROR + '\n'
    assert main(['documentos', p, *STATS_FLAGS]) == 2
    out, err = capsys.readouterr()
    assert not out and err == PRIVATE_ERROR + '\n'


@pytest.mark.parametrize('kind', ['dump', 'manifest'])
@pytest.mark.parametrize('test', ['size', 'gzip', 'depth'])
def test_private_bounds_close_without_disclosure(tmp_path, capsys, monkeypatch, kind, test):
    import gzip
    from gwt_check import documents
    path = tmp_path / 'private-file.json'
    manifest = tmp_path / 'private-manifest.json'
    path.write_text(json.dumps({'objects': selftest.clean_tree()}))
    if test == 'size':
        monkeypatch.setattr(documents, 'DUMP_LIMIT' if kind == 'dump' else 'MANIFEST_LIMIT', 200)
        payload = b' ' * 300
    elif test == 'gzip':
        monkeypatch.setattr(documents, 'DUMP_LIMIT' if kind == 'dump' else 'MANIFEST_LIMIT', 200)
        payload = gzip.compress(b' ' * 250)
    else:
        payload = b'[' * 80 + b'0' + b']' * 80
    (path if kind == 'dump' else manifest).write_bytes(payload)
    opts = ['--evidencia', str(manifest)] if kind == 'manifest' else []
    assert main(['documentos', str(path), *STATS_FLAGS, *opts]) == 2
    assert capsys.readouterr() == ('', documents.PRIVATE_ERROR + '\n')


@pytest.mark.parametrize('root', ['', '   ', 'I9999'])
def test_private_empty_or_unknown_root_fails_closed(tmp_path, capsys, root):
    from gwt_check.documents import PRIVATE_ERROR
    code, out, err = run(tmp_path, capsys, selftest.clean_tree(), None, *STATS_FLAGS, '--directos', root)
    assert code == 2 and out is None and err == PRIVATE_ERROR + '\n'


def test_ordinary_empty_root_fails_closed(tmp_path, capsys):
    code, out, err = run(tmp_path, capsys, selftest.clean_tree(), None, '--directos', '')
    assert code == 2 and out is None and 'no válidos' in err


@pytest.mark.parametrize('reverse', [False, True])
def test_private_directs_two_conflicting_fathers_stay_indeterminate(tmp_path, capsys, reverse):
    d = selftest.clean_tree()
    child, father, mother, other = d['people'][0], d['people'][1], d['people'][2], d['people'][3]
    f = d['families'][0]
    f2 = dict(f, handle='hF0099', gramps_id='F0099')
    f2['child_ref_list'] = [dict(f['child_ref_list'][0])]
    f2['father_handle'] = other['handle']
    d['families'].insert(0 if reverse else 1, f2)
    child['parent_family_list'] = ([f2['handle'], f['handle']] if reverse else [f['handle'], f2['handle']])
    other['family_list'] = [*other.get('family_list', []), f2['handle']]
    mother['family_list'] = [*mother.get('family_list', []), f2['handle']]
    code, out, err = run(tmp_path, capsys, d, None, *STATS_FLAGS, '--directos', 'I0001')
    assert code == 0 and not err
    assert out['poblacion']['personas_en_denominador'] == 4  # root, mother, her parents; no father branch
    assert out['vinculos_indeterminados'] == 2


def test_private_input_limits_raise_instead_of_reading_more(tmp_path, monkeypatch):
    import gzip
    from gwt_check import documents
    payload = json.dumps({'objects': selftest.clean_tree()}).encode()
    path = tmp_path / 'dump.json'
    path.write_bytes(payload)
    monkeypatch.setattr(documents, 'DUMP_LIMIT', len(payload) + 10)
    assert documents._bounded_input(path, documents.DUMP_LIMIT) == payload
    monkeypatch.setattr(documents, 'DUMP_LIMIT', len(payload) - 1)
    with pytest.raises(ValueError):
        documents._bounded_input(path, documents.DUMP_LIMIT)
    packed = gzip.compress(payload)
    monkeypatch.setattr(documents, 'DUMP_LIMIT', len(payload) + 10)
    assert documents._unpack(packed, documents.DUMP_LIMIT) == payload
    monkeypatch.setattr(documents, 'DUMP_LIMIT', len(payload) - 1)
    with pytest.raises(ValueError):
        documents._unpack(packed, documents.DUMP_LIMIT)
    documents._check_depth('{"a": [1, {"b": 2}]}')
    with pytest.raises(ValueError):
        documents._check_depth('[' * (documents.JSON_DEPTH + 1) + '0')


@pytest.mark.parametrize('flags', [
    ('--estadisticas-priv', '--volcado-autorizado'),
    ('--estadisticas-privadas', '--volcado-autor'),
    ('--estad', '--volcado'),
    ('--estadisticas-privadas=yes', '--volcado-autorizado'),
    ('--volcado-autorizado', '--estadisticas-privadas=no'),
])
def test_abbreviated_or_valued_private_flags_use_fixed_diagnostic(tmp_path, capsys, flags):
    from gwt_check.documents import PRIVATE_ERROR
    path = tmp_path / 'dump.json'
    path.write_text(json.dumps({'objects': selftest.clean_tree()}))
    with pytest.raises(SystemExit, match='2'):
        main(['documentos', str(path), *flags])
    out, err = capsys.readouterr()
    assert not out and err == PRIVATE_ERROR + '\n'  # fixed text proves no value is echoed


def test_ordinary_abbreviations_of_ordinary_options_still_work(tmp_path, capsys):
    code, out, err = run(tmp_path, capsys, selftest.clean_tree(), None, '--direct', 'I0001')
    assert code == 0 and not err and out['personas'][0]['persona'] == 'I0001'


@pytest.mark.parametrize('reverse', [False, True])
def test_private_directs_reject_ancestry_cycles(tmp_path, capsys, reverse):
    d = selftest.clean_tree()
    grandfather = d['people'][3]  # I0004 becomes his own grandson: I0004 as child of F0001
    f = d['families'][0]
    ref = dict(f['child_ref_list'][0], ref=grandfather['handle'])
    f['child_ref_list'].insert(0 if reverse else 1, ref)
    grandfather['parent_family_list'] = [f['handle']]
    code, out, err = run(tmp_path, capsys, d, None, *STATS_FLAGS, '--directos', 'I0001')
    assert code == 0 and not err
    assert out['vinculos_indeterminados'] == 2  # both edges of the cycle, either row order
    assert out['parejas_indeterminadas'] == 2  # both families depending on the cycle
    assert out['por_tipo']['matrimonio']['denominador'] == 1  # only the valid independent branch couple
    assert out['poblacion']['personas_en_denominador'] == 6  # the cyclic ancestor leaves the scope
    again = run(tmp_path, capsys, d, None, *STATS_FLAGS, '--directos', 'I0001')[1]
    assert again == out


def test_private_directs_accept_a_shared_ancestor(tmp_path, capsys):
    d = selftest.clean_tree()
    d['families'][1]['father_handle'] = d['people'][5]['handle']  # I0006 fathers both sides
    d['people'][5]['family_list'] = [*d['people'][5]['family_list'], d['families'][1]['handle']]
    d['people'][3]['family_list'] = []
    code, out, err = run(tmp_path, capsys, d, None, *STATS_FLAGS, '--directos', 'I0001')
    assert code == 0 and not err
    assert out['vinculos_indeterminados'] == 0 and out['parejas_indeterminadas'] == 0
    assert out['poblacion']['personas_en_denominador'] == 6  # shared grandfather counted once


def test_private_conflicting_filiation_excludes_the_wedding_but_keeps_the_clear_branch(tmp_path, capsys):
    d = selftest.clean_tree()
    child, mother, other = d['people'][0], d['people'][2], d['people'][3]
    f = d['families'][0]
    f2 = dict(f, handle='hF0099', gramps_id='F0099')
    f2['child_ref_list'] = [dict(f['child_ref_list'][0])]
    f2['father_handle'] = other['handle']
    d['families'].append(f2)
    child['parent_family_list'] = [f['handle'], f2['handle']]
    other['family_list'] = [*other.get('family_list', []), f2['handle']]
    mother['family_list'] = [*mother.get('family_list', []), f2['handle']]
    code, out, err = run(tmp_path, capsys, d, None, *STATS_FLAGS, '--directos', 'I0001')
    assert code == 0 and not err
    assert out['poblacion']['personas_en_denominador'] == 4  # root, mother, her parents
    assert out['parejas_indeterminadas'] == 2  # F0001 and F0099 weddings stay out
    assert out['poblacion']['familias_en_denominador'] == 1  # only the maternal grandparents' couple
    assert out['por_tipo']['matrimonio']['denominador'] == 1


def test_private_mode_rejects_non_utf8_dump_and_manifest(tmp_path, capsys):
    from gwt_check.documents import PRIVATE_ERROR
    path = tmp_path / 'dump.json'
    path.write_bytes(json.dumps({'objects': selftest.clean_tree()}).encode('utf-16'))
    assert main(['documentos', str(path), *STATS_FLAGS]) == 2
    assert capsys.readouterr() == ('', PRIVATE_ERROR + '\n')
    path.write_text(json.dumps({'objects': selftest.clean_tree()}))
    manifest = tmp_path / 'review.json'
    manifest.write_bytes('{"dump_sha256": "0"}'.encode('utf-16'))
    assert main(['documentos', str(path), *STATS_FLAGS, '--evidencia', str(manifest)]) == 2
    assert capsys.readouterr() == ('', PRIVATE_ERROR + '\n')


@pytest.mark.parametrize('reverse', [False, True])
def test_private_directs_accept_convergence_at_different_depths(tmp_path, capsys, reverse):
    d = selftest.clean_tree()
    root, father, mother, shared = d['people'][0], d['people'][1], d['people'][2], d['people'][5]
    f_root, f_mother = d['families'][0], d['families'][2]
    # I0006 fathers both the root (depth 1) and the root's mother (depth 2): valid convergence, not a cycle
    f_root['father_handle'] = shared['handle']
    father['family_list'] = []
    shared['family_list'] = ([f_mother['handle'], f_root['handle']] if reverse else [f_root['handle'], f_mother['handle']])
    if reverse:
        d['families'].reverse()
    code, out, err = run(tmp_path, capsys, d, None, *STATS_FLAGS, '--directos', 'I0001')
    assert code == 0 and not err
    assert out['vinculos_indeterminados'] == 0 and out['parejas_indeterminadas'] == 0
    assert out['poblacion']['personas_en_denominador'] == 4  # root, shared father, mother, her mother
    assert out['por_tipo']['matrimonio']['denominador'] == 2  # both couples keep their weddings
    again = run(tmp_path, capsys, d, None, *STATS_FLAGS, '--directos', 'I0001')[1]
    assert again == out


@pytest.mark.parametrize('reverse', [False, True])
def test_private_cycle_only_family_counts_once_as_indeterminate(tmp_path, capsys, reverse):
    d = selftest.clean_tree()
    grandfather = d['people'][3]  # I0004 becomes a child of his own son's couple (F0001)
    f_root, f_parents = d['families'][0], d['families'][1]
    ref = dict(f_root['child_ref_list'][0], ref=grandfather['handle'])
    f_root['child_ref_list'].insert(0 if reverse else 1, ref)
    grandfather['parent_family_list'] = [f_root['handle']]
    f_parents['mother_handle'] = ''  # F0002 keeps no valid link into the scope
    d['people'][4]['family_list'] = []
    code, out, err = run(tmp_path, capsys, d, None, *STATS_FLAGS, '--directos', 'I0001')
    assert code == 0 and not err
    assert out['vinculos_indeterminados'] == 2  # both cyclic edges
    assert out['parejas_indeterminadas'] == 2  # F0001 mixed and F0002 cyclic-only, each once
    assert out['por_tipo']['matrimonio']['denominador'] == 1  # only the valid independent branch
    assert out['poblacion']['personas_en_denominador'] == 5  # cyclic couple out of scope
    again = run(tmp_path, capsys, d, None, *STATS_FLAGS, '--directos', 'I0001')[1]
    assert again == out


def test_private_stats_admit_native_ev_without_aliasing_or_disclosure(tmp_path, capsys):
    d = selftest.clean_tree()
    birth, = (e for e in d['events'] if e['gramps_id'] == 'E0001')
    birth['gramps_id'] = 'EV0001'
    d['events'].append(dict(birth, handle='fixtureStandardBirth', gramps_id='E0001', citation_list=[]))
    d['people'][0]['event_ref_list'].append({'ref': 'fixtureStandardBirth', 'role': 'Primary'})
    code, out, err = run(tmp_path, capsys, d, None, *STATS_FLAGS, '--directos', 'I0001')
    b = out['por_tipo']['nacimiento']
    assert code == 0 and not err
    assert (b['evento_con_cita_y_fuente_validas'], b['varios_eventos']) == (1, 1)
    assert b['estados']['original_cotejado'] == 0
    review = [{'evento': 'EV0001', 'cita': 'C0001', 'nivel': 'original_cotejado'}]
    code, out, err = run(tmp_path, capsys, d, review, *STATS_FLAGS, '--directos', 'I0001')
    assert code == 0 and not err and out['por_tipo']['nacimiento']['estados']['original_cotejado'] == 1
    assert 'EV0001' not in json.dumps(out)
    code, out, err = run(tmp_path, capsys, d, review)
    assert code == 2 and out is None and err
    code, out, err = run(tmp_path, capsys, d)
    assert code == 0 and not err and row(out, 'persona', 'I0001', 'nacimiento') == [
        {'evento': 'E0001', 'estado': 'sin_cita'}]
    review[0]['evento'] = 'E0001'
    code, out, err = run(tmp_path, capsys, d, review, *STATS_FLAGS)
    assert code == 2 and out is None and err


@pytest.mark.parametrize('invalid', ['EV', 'ev0001', 'EV١٢', 'EV-0001', 'EV0001 note', 'duplicate'])
def test_private_stats_ev_reject_malformed_or_duplicate_ids(tmp_path, capsys, invalid):
    d = selftest.clean_tree()
    birth, = (e for e in d['events'] if e['gramps_id'] == 'E0001')
    birth['gramps_id'] = 'EV0001' if invalid == 'duplicate' else invalid
    if invalid == 'duplicate':
        d['events'].append(dict(birth, handle='fixtureDuplicateBirth'))
    code, out, err = run(tmp_path, capsys, d, None, *STATS_FLAGS, '--directos', 'I0001')
    b = out['por_tipo']['nacimiento']
    assert code == 0 and not err
    assert (b['evento_con_cita_y_fuente_validas'], b['referencia_indeterminada']) == (0, 1)



def test_ordinary_report_keeps_documented_historical_ancestors(tmp_path, capsys):
    d = selftest.clean_tree()
    d['events'][0]['date'] = selftest._date(1890)
    _visible_death(d, 0)
    d['events'][-1]['date'] = selftest._date(1970)
    code, out, err = run(tmp_path, capsys, d, None, '--directos', 'I0001')
    assert code == 0 and not err
    assert row(out, 'persona', 'I0001', 'defuncion')[0]['evento'] == 'E0900'
    assert row(out, 'persona', 'I0002', 'nacimiento')[0]['evento'] == 'E0002'
    assert row(out, 'pareja', 'F0001', 'matrimonio')[0]['evento'] == 'E0201'
