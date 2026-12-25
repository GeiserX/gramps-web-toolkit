import datetime
import json

import pytest

import gwt_request_plan as P


GAPS = {'schema_version': 1, 'people': [
    {'person': 'I-ab01', 'missing': ['birth', 'death'], 'priority': 'link-unproven', 'generation': 2},
], 'couples': [
    {'couple': ['I-Z9', 'I-Y8'], 'child_slot': 3, 'missing': ['marriage']},
    {'couple': ['I-Y8', 'I-Z9'], 'child_slot': 9, 'missing': ['marriage']},
    {'couple': ['I-X7'], 'child_slot': 4, 'missing': ['marriage']},
]}
BIRTH = 'birth:I-ab01'
DEATH = 'death:I-ab01'
MARRIAGE = 'marriage:I-Y8+I-Z9'
ADDRESS = 'archivo@example.org'
CASE = {'custodian': 'Archivo de Ejemplo', 'to': ADDRESS, 'route': 'mail',
        'reference': 'Libro X, folio 24v', 'reference_kind': 'act', 'reviewed_through': '2026-12-13'}


def sent(key, **fields):
    return {**{'to': ADDRESS, 'id': 'm1', 'date': '2026-12-12', 'topic': f'acta/{key}'}, **fields}


def build(*, cases=None, mail=None, hints=None, as_of=datetime.date(2026, 12, 13)):
    return {row['key']: row for row in P.plan(GAPS, cases or {}, mail, hints or {}, as_of)}


def test_inventory_joins_one_row_per_act_and_keeps_incomplete_couple():
    rows = build()
    assert list(rows) == [BIRTH, DEATH, MARRIAGE, 'marriage:slot-4']
    assert rows['marriage:slot-4']['status'] == 'unresolved-couple'
    assert rows[BIRTH]['priority'] == 'link-unproven'


def test_only_one_valid_matched_act_marker_is_already_requested():
    rows = build(cases={BIRTH: CASE}, mail=[sent(BIRTH, subject='Orientación anterior'), sent(DEATH, id='m2')])
    assert rows[BIRTH]['status'] == 'already-requested'
    assert rows[BIRTH]['sent'] == [{'id': 'm1', 'date': '2026-12-12'}]
    assert rows[DEATH]['status'] == 'already-requested'
    assert rows[MARRIAGE]['status'] == 'unverified-route'
    assert 'Orientación' not in json.dumps(rows, ensure_ascii=False)


def test_same_subject_recipient_or_reference_is_not_evidence_of_an_exact_request():
    generic = {'to': ADDRESS, 'id': 'm1', 'date': '2026-12-12', 'topic': 'orientacion',
               'subject': 'Petición', 'ref': CASE['reference']}
    rows = build(cases={BIRTH: CASE}, mail=[generic])
    assert rows[BIRTH]['status'] == 'candidate-for-review'
    assert rows[BIRTH]['reviewed_through'] == '2026-12-13'
    assert rows[BIRTH]['related_count'] == 1
    assert rows[BIRTH]['sent'] == []


def test_unreviewed_including_empty_export_never_means_not_requested():
    for mail, check in [(None, CASE), ([], {**CASE, 'reviewed_through': ''})]:
        assert build(cases={BIRTH: check}, mail=mail)[BIRTH]['status'] == 'unverified-history'


def test_history_with_more_recent_unclassified_mail_requires_recheck():
    later = {'to': ADDRESS, 'id': 'recent', 'date': '2026-12-14', 'topic': 'orientación'}
    assert build(cases={BIRTH: CASE}, mail=[later])[BIRTH]['status'] == 'unverified-history'


@pytest.mark.parametrize('route', ['wait', 'review', 'blocked'])
def test_route_restrictions_win_for_unrequested_records(route):
    assert build(cases={BIRTH: {**CASE, 'route': route}}, mail=[])[BIRTH]['status'] == route


def test_held_route_stays_visible_even_if_the_act_was_requested_before():
    row = build(cases={BIRTH: {**CASE, 'route': 'blocked'}}, mail=[sent(BIRTH)])[BIRTH]
    assert (row['status'], row['route']) == ('already-requested', 'blocked')


def test_index_or_catalogue_never_overrides_unknown_custody_or_reference():
    hints = {BIRTH: [{'archive': 'Catálogo de Ejemplo', 'series': 'Bautismos', 'access': 'letter'}]}
    assert build(hints=hints)[BIRTH]['status'] == 'unverified-route'
    case = {**CASE, 'reference': ''}
    assert build(cases={BIRTH: case}, mail=[], hints=hints)[BIRTH]['status'] == 'unverified-reference'


def test_catalogue_join_only_copies_minimal_fields_of_the_right_act(tmp_path):
    path = tmp_path / 'leads.jsonl'
    where = {'archive': 'Ejemplo', 'access': 'letter', 'series': 'Bautismos', 'url': 'https://example.org/?person=hidden'}
    path.write_text(json.dumps({'person': 'I-ab01', 'gap': 'birth-uncited', 'where': where}) + '\n' +
                    json.dumps({'person': 'I-ab01', 'gap': 'marriage-missing', 'where': where}) + '\n')
    assert P.load_hints(path) == {BIRTH: [{k: v for k, v in where.items() if k != 'url'}]}


def test_cli_no_output_on_bad_or_mismatched_case(tmp_path, capsys):
    path = tmp_path / 'gaps.json'
    path.write_text(json.dumps(GAPS))
    cases = tmp_path / 'cases.tsv'
    cases.write_text('key\tcustodian\tto\troute\treference\treviewed_through\n'
                     'birth:I-other\tEjemplo\tarchivo@example.org\tmail\tLibro X\t2026-12-13\n')
    assert P.main([str(path), '--cases', str(cases)]) == 2
    assert not capsys.readouterr().out


def test_bad_export_is_not_an_empty_verified_history(tmp_path):
    for data in ('{}', '{"subject":"un borrador","to":"archivo@example.org"}', '[null]'):
        path = tmp_path / 'sent.json'
        path.write_text(data)
        with pytest.raises(ValueError):
            P.load_history([path])


def test_cli_output_does_not_echo_contacts_names_or_free_text(tmp_path, capsys):
    gaps = tmp_path / 'gaps.json'
    gaps.write_text(json.dumps(GAPS | {'root': 'Don Zorvalo'}))
    cases = tmp_path / 'cases.tsv'
    cases.write_text('key\tcustodian\tto\troute\treference\treviewed_through\n' +
                     f'{BIRTH}\tArchivo de Ejemplo\t{ADDRESS}\tmail\tLibro X\t2026-12-13\n')
    history = tmp_path / 'sent.tsv'
    history.write_text('destino\tasunto\tid_gmail\tfecha\ttema\n' + f'{ADDRESS}\tPrivado\tm1\t12/12/2026\tacta/{BIRTH}\n')
    assert P.main([str(gaps), '--cases', str(cases), '--sent', str(history)]) == 0
    text = capsys.readouterr().out
    assert all(secret not in text for secret in (ADDRESS, 'Privado', 'Don Zorvalo'))
    assert json.loads(text)['requests'][0]['status'] == 'already-requested'


def test_explicit_checked_empty_history_supports_new_candidate():
    rows = build(cases={BIRTH: CASE}, mail=[])
    assert rows[BIRTH]['status'] == 'candidate-for-review'
    assert rows[BIRTH]['reference'] == CASE['reference']


def test_multiple_acts_in_a_single_message_are_distinct_requests():
    rows = build(mail=[sent(BIRTH), sent(BIRTH), sent(DEATH)])
    assert rows[BIRTH]['sent'] == rows[DEATH]['sent'] == [{'id': 'm1', 'date': '2026-12-12'}]


def test_missing_case_route_address_is_not_inferred_from_mail_or_catalogue():
    row = build(cases={BIRTH: {**CASE, 'to': ''}}, mail=[sent(DEATH)])[BIRTH]
    assert row['status'] == 'unverified-route'


def test_duplicate_or_partial_inputs_fail_without_a_report(tmp_path, capsys):
    gaps = tmp_path / 'gaps.json'
    gaps.write_text(json.dumps(GAPS))
    cases = tmp_path / 'cases.tsv'
    head = 'key\tcustodian\tto\troute\treference\treviewed_through\n'
    row = f'{BIRTH}\tArchivo de Ejemplo\t{ADDRESS}\tmail\tLibro X\t2026-12-13\n'
    for bad in (row + row, row + f'{DEATH}\tEjemplo'):
        cases.write_text(head + bad)
        assert P.main([str(gaps), '--cases', str(cases)]) == 2
        assert not capsys.readouterr().out


def test_a_bare_key_is_not_an_attestation_of_a_request():
    mail = [{'to': ADDRESS, 'id': 'm1', 'date': '2026-12-12', 'topic': BIRTH}]
    assert build(mail=mail)[BIRTH]['status'] == 'unverified-route'


def test_stale_history_review_does_not_read_as_current():
    assert build(cases={BIRTH: CASE}, mail=[], as_of=datetime.date(2026, 12, 14))[BIRTH]['status'] == \
        'unverified-history'


@pytest.mark.parametrize('filename,contents', [
    ('sent.tsv', 'destino\tasunto\tid_gmail\tfecha\ttema\n'
     'archivo@example.org\tActa\tm1\t2026-12-12\t\tacta/birth:I-ab01\n'),
    ('sent.tsv', 'destino\tasunto\tid_gmail\tfecha\ttema\n'
     'archivo@example.org\tActa\tm1\t2026-12-12\n'),
    ('sent.tsv', 'destino\tasunto\tid_gmail\tfecha\ttopic\ttema\n'
     'archivo@example.org\tActa\tm1\t2026-12-12\tacta/birth:I-ab01\torientacion\n'),
    ('sent.tsv', 'destino\tto\tasunto\tid_gmail\tfecha\n'
     'archivo@example.org\totro@example.org\tActa\tm1\t2026-12-12\n'),
    ('sent.csv', 'destino,asunto,id_gmail,fecha,tema\n'
     'archivo@example.org,"Acta,m1,2026-12-12,acta/birth:I-ab01\n'),
    ('sent.json', '[{"to":"archivo@example.org","id":"m1","date":"2026-12-12",'
     '"topic":"acta/birth:I-ab01","topic":"orientacion"}]'),
    ('sent.json', '[{"to":"archivo@example.org","id":"m1","date":"2026-12-12",'
     '"topic":"acta/birth:I-ab01","tema":"orientacion"}]'),
    ('sent.tsv', 'destino\tasunto\tid_gmail\tfecha\t \n'
     'archivo@example.org\tActa\tm1\t2026-12-12\t\n'),
])
def test_malformed_history_cli_fails_closed_without_echoing_mail(tmp_path, capsys, filename, contents):
    gaps = tmp_path / 'gaps.json'
    gaps.write_text(json.dumps(GAPS))
    history = tmp_path / filename
    history.write_text(contents)
    assert P.main([str(gaps), '--sent', str(history), '--as-of', '2026-12-13']) == 2
    result = capsys.readouterr()
    assert not result.out
    assert ADDRESS not in result.err


def test_valid_exact_tag_and_explicit_blank_topic_in_a_well_formed_table(tmp_path):
    history = tmp_path / 'sent.csv'
    history.write_text('destino,asunto,id_gmail,fecha,tema\n'
                       'archivo@example.org,"Orientación, previa",m0,12/12/2026,\n'
                       f'{ADDRESS},Petición,m1,12/12/2026,acta/{BIRTH}\n')
    rows = build(mail=P.load_history([history]), cases={DEATH: CASE})
    assert rows[BIRTH]['status'] == 'already-requested'
    assert rows[DEATH]['status'] == 'candidate-for-review'


def test_later_exact_not_counted_or_released_in_historical_run():
    future = sent(BIRTH, date='2026-12-14', to='archivo@example.net')
    row = build(cases={BIRTH: CASE}, mail=[future])[BIRTH]
    assert (row['status'], row['sent']) == ('unverified-history', [])
    assert build(mail=[future])[BIRTH]['status'] == 'unverified-history'
    row = build(mail=[future, sent(BIRTH)])[BIRTH]
    assert (row['status'], row['sent']) == ('already-requested', [{'id': 'm1', 'date': '2026-12-12'}])


def test_omitted_optional_topic_column_is_valid_and_does_not_claim_a_match(tmp_path):
    history = tmp_path / 'sent.tsv'
    history.write_text('destino\tasunto\tid_gmail\tfecha\n'
                       'archivo@example.org\tOrientación\tm0\t12/12/2026\n')
    rows = build(mail=P.load_history([history]), cases={BIRTH: CASE})
    assert rows[BIRTH]['status'] == 'candidate-for-review'
    assert rows[BIRTH]['sent'] == []


@pytest.mark.parametrize('date', ['2026-12-12T23:30:00-05:00', '2026-12-12 09:00', 'Sat, 12 Dec 2026 09:00:00 +0100'])
def test_a_sent_date_with_a_time_counts_as_the_day_written_in_it(tmp_path, date):
    history = tmp_path / 'sent.tsv'
    history.write_text('destino\tasunto\tid_gmail\tfecha\ttema\n'
                       f'archivo@example.org\tSolicitud\tm1\t{date}\tacta/{BIRTH}\n'
                       f'archivo@example.org\tHorario\tm2\t{date}\torientacion\n')
    rows = build(mail=P.load_history([history]), cases={BIRTH: CASE, DEATH: {**CASE, 'reviewed_through': '2026-12-13'}})
    assert (rows[BIRTH]['status'], rows[BIRTH]['sent']) == ('already-requested', [{'id': 'm1', 'date': '2026-12-12'}])
    assert rows[DEATH]['status'] == 'candidate-for-review'


def test_a_sent_date_that_is_no_date_still_refuses_the_file(tmp_path):
    history = tmp_path / 'sent.tsv'
    for date in ('', 'ayer', '2026-02-30T09:00Z', 'Mon, 1 Jan 0001 09:00:00 +0000', 'Fri, 4 Dec 0999 09:00:00 +0000'):
        history.write_text(f'destino\tasunto\tid_gmail\tfecha\narchivo@example.org\tSolicitud\tm1\t{date}\n')
        with pytest.raises(ValueError, match='malformed sent-mail file #1'):
            P.load_history([history])


def test_header_only_table_and_explicit_empty_json_are_valid(tmp_path):
    history = tmp_path / 'sent.tsv'
    history.write_text('destino\tasunto\tid_gmail\tfecha\n')
    empty = tmp_path / 'empty.json'
    empty.write_text('[]')
    assert P.load_history([history, empty]) == []


def test_jsonl_history_accepts_aliases_and_explicit_blank_topic(tmp_path):
    history = tmp_path / 'sent.jsonl'
    tagged = {'destino': ADDRESS, 'asunto': 'Acta', 'id_gmail': 'm1', 'fecha': '2026-12-12', 'tema': f'acta/{BIRTH}'}
    lines = [{**tagged, 'tema': '', 'id_gmail': 'm0'}, tagged]
    history.write_text('\n'.join(map(json.dumps, lines)))
    assert build(mail=P.load_history([history]))[BIRTH]['sent'] == [{'id': 'm1', 'date': '2026-12-12'}]


def test_cli_never_prints_missing_input_paths(tmp_path, capsys):
    gaps = tmp_path / 'gaps.json'
    missing = tmp_path / 'private-identifier.tsv'
    assert P.main([str(gaps)]) == 2
    assert str(gaps) not in capsys.readouterr().err
    gaps.write_text(json.dumps(GAPS))
    for flag in ('--cases', '--leads', '--sent'):
        assert P.main([str(gaps), flag, str(missing)]) == 2
        result = capsys.readouterr()
        assert not result.out
        assert missing.name not in result.err


@pytest.mark.parametrize('filename,row', [
    ('mail.tsv', f'{ADDRESS}\tActa\tm1\t2026-12-12\tacta/{BIRTH}"'),
    ('mail.tsv', f'{ADDRESS}\tAc"ta\tm1\t2026-12-12\torientation'),
    ('mail.tsv', f'{ADDRESS}\tActa\tm1\t2026-12-12\t"acta/{BIRTH}"""'),
    ('mail.json', json.dumps([sent(BIRTH, topic=f'acta/{BIRTH}"')])),
    ('mail.json', json.dumps([sent(BIRTH, topic='acta/')])),
    ('mail.json', json.dumps([sent(BIRTH, topic='acta/marriage:I-Z9+I-Y8')])),
    ('mail.json', json.dumps([sent(BIRTH, topic='acta/marriage:slot-4')])),
])
def test_loose_quotes_and_malformed_reserved_tags_fail_without_plan(tmp_path, capsys, filename, row):
    gaps = tmp_path / 'gaps.json'
    gaps.write_text(json.dumps(GAPS))
    history = tmp_path / filename
    history.write_text(('destino\tasunto\tid_gmail\tfecha\ttema\n' if filename.endswith('.tsv') else '') + row)
    assert P.main([str(gaps), '--sent', str(history)]) == 2
    result = capsys.readouterr()
    assert not result.out
    assert ADDRESS not in result.err


def test_valid_quoted_csv_and_stale_exact_key_keep_orientation_separate(tmp_path):
    history = tmp_path / 'sent.csv'
    history.write_bytes(('destino,asunto,id_gmail,fecha,tema\r\n'
                         f'{ADDRESS},"Preguntas, con ""comillas""\r\ny otra línea",m0,2026-12-11,orientacion "sala"\r\n'
                         f'{ADDRESS},Incidente,m1,2026-12-12,acta/birth:I-cited\r\n'
                         f'{ADDRESS},Acta,m2,2026-12-12,"acta/{BIRTH}"\r\n')
                        .replace('orientacion "sala"', '"orientacion ""sala"""').encode())
    rows = build(mail=P.load_history([history]), cases={DEATH: CASE})
    assert rows[BIRTH]['sent'] == [{'id': 'm2', 'date': '2026-12-12'}]
    assert rows[DEATH]['status'] == 'candidate-for-review'
    assert 'birth:I-cited' not in rows


@pytest.mark.parametrize('kind,expected', [
    ('index', 'index-only'), ('unit', 'unit-only'), ('', 'unverified-reference'),
    ('act', 'candidate-for-review'),
])
def test_only_a_checked_act_reference_can_be_a_candidate(kind, expected):
    case = {**CASE, 'reference_kind': kind}
    row = build(cases={BIRTH: case}, mail=[])[BIRTH]
    assert row['status'] == expected
    assert row.get('reference_kind', '') == kind


def test_legacy_cases_load_without_becoming_candidates(tmp_path):
    path = tmp_path / 'cases.tsv'
    path.write_text('key\tcustodian\tto\troute\treference\treviewed_through\n'
                    f'{BIRTH}\tArchivo de Ejemplo\t{ADDRESS}\tmail\tÍndice 24\t2026-12-13\n')
    assert build(cases=P.load_cases(path), mail=[])[BIRTH]['status'] == 'unverified-reference'
    assert build(cases=P.load_cases(path), mail=[sent(BIRTH)])[BIRTH]['status'] == 'already-requested'


def test_explicit_case_column_accepts_checked_act_and_refuses_unknown_values(tmp_path):
    path = tmp_path / 'cases.tsv'
    head = 'key\tcustodian\tto\troute\treference\treviewed_through\treference_kind\n'
    row = f'{BIRTH}\tArchivo de Ejemplo\t{ADDRESS}\tmail\tLibro X, 24v\t2026-12-13\t'
    path.write_text(head + row + 'act\n')
    assert build(cases=P.load_cases(path), mail=[])[BIRTH]['status'] == 'candidate-for-review'
    path.write_text(head + row + 'estimated\n')
    with pytest.raises(ValueError, match='reference kind'):
        P.load_cases(path)


def test_counts_only_emits_status_counts_without_local_details_and_fails_on_bad_mail(tmp_path, capsys):
    gaps = tmp_path / 'gaps.json'
    gaps.write_text(json.dumps(GAPS))
    sent_path = tmp_path / 'sent.tsv'
    header = 'destino\tasunto\tid_gmail\tfecha\ttema\n'
    sent_path.write_text(header + f'{ADDRESS}\tActa\tx1\t2026-12-13\tacta/{BIRTH}\n')
    args = [str(gaps), '--sent', str(sent_path), '--as-of', '2026-12-13', '--counts-only']
    assert P.main(args) == 0
    assert json.loads(capsys.readouterr().out) == {
        'schema_version': 1, 'as_of': '2026-12-13', 'total': 4,
        'by_status': {'already-requested': 1, 'unresolved-couple': 1, 'unverified-route': 2},
    }
    sent_path.write_text(header + f'{ADDRESS}\tActa\tx1\t2026-12-13\t\tacta/{BIRTH}\n')
    assert P.main(args) == 2
    result = capsys.readouterr()
    assert not result.out
    assert ADDRESS not in result.err


def test_reference_leads_do_not_override_mail_restrictions_or_completed_requests():
    case = {**CASE, 'reference_kind': 'index', 'route': 'blocked'}
    assert build(cases={BIRTH: case}, mail=[])[BIRTH]['status'] == 'blocked'
    assert build(cases={BIRTH: case}, mail=[sent(BIRTH)])[BIRTH]['status'] == 'already-requested'
    assert build(cases={BIRTH: {**CASE, 'reference_kind': 'index', 'reference': ''}}, mail=[])[BIRTH]['status'] == \
        'unverified-reference'


def test_non_ascii_gramps_ids_preserved_without_folding_and_delimiters_rejected(tmp_path):
    gaps = {'schema_version': 1, 'people': [
        {'person': 'Á42', 'missing': ['birth'], 'priority': 'dead-end', 'generation': 2},
    ], 'couples': [
        {'couple': ['Ñ7', 'Á42'], 'child_slot': 3, 'missing': ['marriage']},
    ]}
    leads = tmp_path / 'leads.jsonl'
    leads.write_text(json.dumps({'person': 'Á42', 'gap': 'birth-uncited',
                                 'where': {'archive': 'Archivo de Ejemplo', 'access': 'letter'}}) + '\n',
                     encoding='utf-8')
    history = tmp_path / 'sent.json'
    history.write_text(json.dumps([
        {'to': ADDRESS, 'id': 'm-nonascii-1', 'date': '2026-12-12', 'topic': 'acta/birth:Á42'},
        {'to': ADDRESS, 'id': 'm-nonascii-2', 'date': '2026-12-12', 'topic': 'acta/birth:A42'},
        {'to': ADDRESS, 'id': 'm-nonascii-3', 'date': '2026-12-12', 'topic': 'acta/marriage:Á42+Ñ7'},
    ]), encoding='utf-8')
    rows = {row['key']: row for row in P.plan(
        gaps, {}, P.load_history([history]), P.load_hints(leads), datetime.date(2026, 12, 13))}
    assert rows['birth:Á42']['status'] == 'already-requested'
    assert rows['birth:Á42']['sent'] == [{'id': 'm-nonascii-1', 'date': '2026-12-12'}]
    assert rows['birth:Á42']['catalogue_hints'] == [{'archive': 'Archivo de Ejemplo', 'access': 'letter'}]
    assert rows['marriage:Á42+Ñ7']['status'] == 'already-requested'
    assert rows['marriage:Á42+Ñ7']['sent'] == [{'id': 'm-nonascii-3', 'date': '2026-12-12'}]
    for bad in ('Á42:extra', 'Á42+extra', 'Á42/extra', 'Á42"'):
        assert not P.valid_id(bad)
        assert not P.valid_act_topic(f'acta/birth:{bad}')


def test_sent_history_accepts_opaque_message_ids_and_rejects_missing_or_non_string(tmp_path):
    msg_id = '<request-42@example.org>'
    history = tmp_path / 'sent.tsv'
    history.write_text('destino\tasunto\tid_gmail\tfecha\ttema\n'
                       f'{ADDRESS}\tSolicitud\t{msg_id}\t2026-12-12\tacta/{BIRTH}\n', encoding='utf-8')
    rows = build(cases={BIRTH: CASE}, mail=P.load_history([history]))
    assert rows[BIRTH]['status'] == 'already-requested'
    assert rows[BIRTH]['sent'] == [{'id': msg_id, 'date': '2026-12-12'}]
    for bad in (
        [{'to': ADDRESS, 'id': 'm 1', 'date': '2026-12-12', 'topic': f'acta/{BIRTH}'}],
        [{'to': ADDRESS, 'id': 'm\n1', 'date': '2026-12-12', 'topic': f'acta/{BIRTH}'}],
        [{'to': ADDRESS, 'id': 'm\x001', 'date': '2026-12-12', 'topic': f'acta/{BIRTH}'}],
        [{'to': ADDRESS, 'date': '2026-12-12', 'topic': f'acta/{BIRTH}'}],
        [{'to': ADDRESS, 'id': '', 'date': '2026-12-12', 'topic': f'acta/{BIRTH}'}],
        [{'to': ADDRESS, 'id': '   ', 'date': '2026-12-12', 'topic': f'acta/{BIRTH}'}],
        [{'to': ADDRESS, 'id': 42, 'date': '2026-12-12', 'topic': f'acta/{BIRTH}'}],
    ):
        bad_path = tmp_path / 'bad.json'
        bad_path.write_text(json.dumps(bad), encoding='utf-8')
        with pytest.raises(ValueError):
            P.load_history([bad_path])



def test_sent_history_trims_padded_message_ids_so_one_message_counts_once(tmp_path):
    tsv = tmp_path / 'sent.tsv'
    tsv.write_text('destino\tasunto\tid_gmail\tfecha\ttema\n'
                   f'{ADDRESS}\tSolicitud\tm1 \t2026-12-12\tacta/{BIRTH}\n', encoding='utf-8')
    csv_file = tmp_path / 'sent.csv'
    csv_file.write_text('destino,asunto,id_gmail,fecha,tema\n'
                        f'{ADDRESS},Solicitud, m1,2026-12-12,acta/{BIRTH}\n', encoding='utf-8')
    history = P.load_history([tsv, csv_file])
    assert [mail['id'] for mail in history] == ['m1', 'm1']
    rows = build(cases={BIRTH: CASE}, mail=history)
    assert rows[BIRTH]['status'] == 'already-requested'
    assert rows[BIRTH]['sent'] == [{'id': 'm1', 'date': '2026-12-12'}]
    assert rows[BIRTH]['related_count'] == 1


HYPOTHESIS = 'hypothesis_unconfirmed'


def overlay():
    return {**GAPS, 'relationship_status': HYPOTHESIS,
            **{key: [dict(row, relationship_status=HYPOTHESIS) for row in GAPS[key]]
               for key in ('people', 'couples')}}


@pytest.mark.parametrize('counts_only', [False, True])
def test_hypothesis_scope_survives_plan_and_counts(tmp_path, capsys, counts_only):
    gaps = tmp_path / 'gaps.json'
    gaps.write_text(json.dumps(dict(overlay(), scope='invented private text', note='do not project')))
    history = tmp_path / 'sent.json'
    history.write_text(json.dumps([sent(BIRTH, subject='invented subject')]))
    args = [str(gaps), '--as-of', '2026-12-13', '--sent', str(history)]
    assert P.main(args + (['--counts-only'] if counts_only else [])) == 0
    output = capsys.readouterr().out
    data = json.loads(output)
    assert data['relationship_status'] == HYPOTHESIS
    assert not any(x in output for x in ('invented private text', 'do not project', 'invented subject'))
    if counts_only:
        assert data['by_status']['already-requested'] == 1
        assert 'requests' not in data and BIRTH not in output
    else:
        assert all(row['relationship_status'] == HYPOTHESIS for row in data['requests'])
        assert data['requests'][0]['status'] == 'already-requested'


@pytest.mark.parametrize('changes', ['missing_root', 'missing_person', 'missing_couple', 'invalid_root', 'invalid_row'])
def test_mixed_or_invalid_scope_is_not_treated_as_confirmed(tmp_path, capsys, changes):
    data = overlay()
    if changes == 'missing_root':
        data.pop('relationship_status')
    elif changes == 'missing_person':
        data['people'][0].pop('relationship_status')
    elif changes == 'missing_couple':
        data['couples'][0].pop('relationship_status')
    elif changes == 'invalid_root':
        data['relationship_status'] = 'invented private value'
    else:
        data['couples'][0]['relationship_status'] = None
    gaps = tmp_path / 'gaps.json'
    gaps.write_text(json.dumps(data))
    assert P.main([str(gaps), '--counts-only']) == 2
    out, err = capsys.readouterr()
    assert not out and 'relationship status' in err and 'invented private value' not in err


def test_docs_hypothesis_example_is_accepted(tmp_path, capsys):
    import pathlib
    import re
    page = (pathlib.Path(__file__).resolve().parent.parent / 'docs' / 'request-plan.md').read_text(encoding='utf-8')
    section = page.split('### Separate hypothesis inventories', 1)[1].split('\n### ', 1)[0]
    example = re.search(r'```json\n(.*?)```', section, re.S).group(1)
    gaps = tmp_path / 'gaps.json'
    gaps.write_text(example, encoding='utf-8')
    assert P.main([str(gaps), '--as-of', '2026-12-13', '--counts-only']) == 0
    data = json.loads(capsys.readouterr().out)
    assert data['relationship_status'] == HYPOTHESIS and data['total'] == 2
