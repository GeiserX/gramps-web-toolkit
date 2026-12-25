import json
from copy import deepcopy

import pytest

import gwt_archive_mail as A
import gwt_ledger as L
import gwt_mailcheck as M


WHEN = A.day('2026-03-15')
INTENT = dict(to='office@example.org', account='researcher@example.net', institution='Parroquia Zorvalo',
              locality='Villazul', scope='archive-4/book-7/folio-5', reference='L7 f.5r-5v',
              subject='Solicitud de copia L7', kind='index', review_days=14)
EVIDENCE = {'route': {k: INTENT[k] for k in ('to', 'institution', 'locality')},
            'mailbox_review': {k: INTENT[k] for k in ('account', 'scope')}}
EVIDENCE['route'].update(official_url='https://example.org/official/directory', date=WHEN.isoformat(),
                         disposition='verified-direct')
EVIDENCE['mailbox_review'].update(date=WHEN.isoformat(), complete=True)
PRIOR = dict(id='message-8', to=INTENT['to'], account=INTENT['account'], subject='Solicitud L6',
             date='2026-03-12', ref='L6 f.5r-5v')


def check(rows=(), **intent):
    return A.preflight(dict(INTENT, **intent), EVIDENCE, rows, WHEN)


def test_different_book_at_same_office_never_confirms_custody_or_authorizes_send():
    result = check([PRIOR])
    assert result['status'] == 'candidate-for-review'
    assert result['reference_kind'] == 'index'
    assert result['send_authorized'] is False
    assert result['related_count'] == 1
    assert result['review_on'] == '2026-03-29'


@pytest.mark.parametrize('intent', [dict(to='secretaria@example.org'), dict(locality='Otro municipio'),
                                   dict(institution='Archivo regional')])
def test_cannot_substitute_same_domain_or_different_institution(intent):
    assert check(**intent)['status'] == 'unverified-route'


@pytest.mark.parametrize('group,key,value,status', [
    ('route', 'disposition', 'excluded', 'unverified-route'),
    ('route', 'date', '2026-03-14', 'unverified-route'),
    ('mailbox_review', 'complete', 'true', 'unverified-history'),
    ('mailbox_review', 'scope', 'another/f.5', 'unverified-history'),
    ('mailbox_review', 'account', 'second@example.net', 'unverified-history'),
    ('mailbox_review', 'date', '2026-03-14', 'unverified-history'),
])
def test_review_binding(group, key, value, status):
    evidence = deepcopy(EVIDENCE)
    evidence[group][key] = value
    assert A.preflight(INTENT, evidence, [], WHEN)['status'] == status


@pytest.mark.parametrize('row,status', [
    (dict(ref=INTENT['reference']), 'already-requested'),
    (dict(topic='req/' + INTENT['scope'], to='other@example.com'), 'already-requested'),
    (dict(subject=INTENT['subject']), 'ambiguous-history'),
    (dict(account='different@example.net'), 'unverified-history'),
    (dict(date='2026-03-16'), 'unverified-history'),
])
def test_sent_history(row, status):
    assert check([dict(PRIOR, **row)])['status'] == status


def test_conflicting_exports_of_same_id_stop():
    assert check([PRIOR, dict(PRIOR, subject='different')])['status'] == 'unverified-history'
    assert check([PRIOR, PRIOR])['related_count'] == 1


def test_cli_malformed_history_never_prints_pass(tmp_path, capsys):
    evidence = tmp_path / 'review.json'; evidence.write_text(json.dumps(EVIDENCE))
    sent = tmp_path / 'sent.tsv'; sent.write_text('to\tsubject\tid\tdate\narchive@example.org\tx\tinvalid\n')
    flags = [arg for k, v in INTENT.items() for arg in ('--' + k.replace('_', '-'), str(v))]
    args = ['preflight', *flags, '--as-of', WHEN.isoformat(), '--evidence', str(evidence), '--sent', str(sent)]
    assert M.main(args) == 2
    assert capsys.readouterr().out == ''
    sent.write_text(json.dumps([PRIOR]))
    assert M.main(args) == 0
    assert json.loads(capsys.readouterr().out)['status'] == 'candidate-for-review'


def row(i, sent='2026-03-01', due='2026-03-15', status='sent'):
    return {'id': f'rq-{i}', 'sent': sent, 'next_date': due, 'status': status, 'thread': f'thread-{i}',
            'archive': 'Parroquia Zorvalo', 'channel': 'email', 'person_label': 'Private', 'note': 'private text',
            'date': sent}


def reviewed(i, outcome, answer='', on='2026-03-15'):
    return dict(thread=f'thread-{i}', outcome=outcome, first_date=answer, reviewed=on)


def test_followup_cohort_censors_unknown_and_suppresses_duplicate_notice():
    requests = [row(1), row(2), row(3), row(4), row(5, sent='2026-03-14'), row(6), row(7), row(8),
                row(9, status='closed')]
    evidence = dict(checks={'rq-1': reviewed(1, 'substantive', '2026-03-04'), 'rq-2': reviewed(2, 'no-reply'),
                            'rq-3': reviewed(3, 'automatic', '2026-03-01'),
                            'rq-4': reviewed(4, 'bounce', '2026-03-02'),
                            'rq-7': reviewed(7, 'no-reply', on='2026-03-14'),
                            'rq-8': reviewed(8, 'procedural', '2026-03-05'),
                            'rq-9': reviewed(9, 'no-reply')}, notified={'rq-3': ['2026-03-15']})
    result = A.followup_report(requests, evidence, A.day('2026-03-01'), WHEN, 14)
    g, = result['groups']
    assert (g['sent'], g['answered_within_window'], g['no_answer_within_window'], g['unchecked'],
            g['awaiting_window'], g['delivery_failed'], g['observed_rate'], g['days_to_reply']) == (
                9, 1, 4, 2, 1, 1, 0.2, [3])
    assert result['notices'] == [{'request': 'rq-2', 'review_on': '2026-03-15', 'kind': 'no-substantive-reply'}]
    assert all(text not in json.dumps(result) for text in ('private text', 'Private', 'thread-'))


def test_wrong_thread_no_notification_and_no_partial_result():
    with pytest.raises(A.InvalidEvidence, match='match the recorded thread'):
        A.followup_report([row(1)], dict(checks={'rq-1': reviewed(2, 'no-reply')}, notified={}), WHEN, WHEN, 14)


def test_followup_cli_reads_existing_ledger_without_changing_it(tmp_path, capsys):
    ledger = tmp_path / 'requests.tsv'
    L.add_request(str(ledger), row(1) | {'id': ''})
    before = ledger.read_bytes()
    evidence = tmp_path / 'evidence.json'; evidence.write_text(json.dumps(dict(checks={}, notified={})))
    assert L.main(['--requests', str(ledger), 'request', 'mail-followup', '--evidence', str(evidence),
                   '--on', WHEN.isoformat(), '--since', '2026-03-01']) == 0
    result = json.loads(capsys.readouterr().out)
    assert result['notices'] == [] and result['groups'][0]['observed_rate'] is None
    assert ledger.read_bytes() == before


def test_ledger_keeps_first_send_on_update_and_refuses_truncated_rows(tmp_path):
    target = tmp_path / 'requests.tsv'
    rid = L.add_request(str(target), row(1) | {'id': ''})
    L.add_request(str(target), {'id': rid, 'sent': '2026-03-05', 'next_date': '2026-03-19', 'date': '2026-03-05'})
    read = lambda: A.load_requests(target, L.REQUEST_COLUMNS, L.STATUSES, WHEN)
    r, = read()
    assert r['sent'] == '2026-03-01' and r['next_date'] == '2026-03-19'
    with target.open('a') as stream:
        stream.write('rq-2\ttruncated\n')
    with pytest.raises(A.InvalidEvidence, match='malformed request ledger row'):
        read()


def test_ledger_refuses_rewritten_identity_or_earlier_send(tmp_path):
    target = tmp_path / 'requests.tsv'
    for update in ({'archive': 'Another archive'}, {'sent': '2026-02-28'}):
        L.add_request(str(target), row(1) | {'id': ''})
        L.add_request(str(target), {'id': 'rq-1', 'date': '2026-03-05', **update})
        with pytest.raises(A.InvalidEvidence):
            A.load_requests(target, L.REQUEST_COLUMNS, L.STATUSES, WHEN)
        target.unlink()


@pytest.mark.parametrize('url', ['http://example.org', 'https://user@example.org', 'https://example.org/has space'])
def test_unsafe_directory_evidence_is_not_accepted(url):
    evidence = deepcopy(EVIDENCE)
    evidence['route']['official_url'] = url
    with pytest.raises(A.InvalidEvidence):
        A.preflight(INTENT, evidence, [], WHEN)


def test_mailbox_local_part_must_match_official_spelling():
    assert check(to='OFFICE@example.org')['status'] == 'unverified-route'
    assert check(to='office@EXAMPLE.ORG')['status'] == 'candidate-for-review'


def test_same_mailbox_rows_without_distinguishing_metadata_are_ambiguous():
    opaque_prior = {k: v for k, v in PRIOR.items() if k not in ('subject', 'ref')}
    assert check([opaque_prior])['status'] == 'ambiguous-history'
    assert check([dict(opaque_prior, subject='Other subject')])['status'] == 'ambiguous-history'
    assert check([dict(opaque_prior, topic='req/')])['status'] == 'ambiguous-history'
    assert check([dict(opaque_prior, topic='req/archive-4/book-6/folio-5')])['status'] == 'candidate-for-review'


def test_historical_followup_ignores_later_closed_update(tmp_path, capsys):
    target = tmp_path / 'requests.tsv'
    rid = L.add_request(str(target), row(1) | {'id': ''})
    evidence = tmp_path / 'checked.json'
    evidence.write_text(json.dumps({'checks': {rid: reviewed(1, 'no-reply')}, 'notified': {}}))
    args = ['--requests', str(target), 'request', 'mail-followup', '--evidence', str(evidence),
            '--since', '2026-03-01', '--on', '2026-03-15']
    assert L.main(args) == 0
    before = json.loads(capsys.readouterr().out)
    L.add_request(str(target), {'id': rid, 'status': 'closed', 'date': '2026-03-20'})
    assert L.main(args) == 0
    assert json.loads(capsys.readouterr().out) == before
    assert len(before['notices']) == 1


def test_undated_history_update_is_a_blocker_not_a_missing_notice(tmp_path):
    target = tmp_path / 'requests.tsv'
    rid = L.add_request(str(target), row(1) | {'id': ''})
    L.add_request(str(target), {'id': rid, 'status': 'closed'})
    with pytest.raises(A.InvalidEvidence, match='no recorded change date'):
        A.load_requests(target, L.REQUEST_COLUMNS, L.STATUSES, WHEN)


@pytest.mark.parametrize('ref', ['--', 'sin referencia', 'f. 5', 'folio 5', 'libro 6', 'L6 fecha 1750',
                                 'L6 f.5 y cualquier cosas'])
def test_arbitrary_or_incomplete_same_mailbox_ref_does_not_distinguish(ref):
    assert check([dict(PRIOR, ref=ref)])['status'] == 'ambiguous-history'


@pytest.mark.parametrize('ref', ['L6 f.5r-5v', 'Libro 440 f. 37', 'Libro 444 ff. 2–2v'])
def test_complete_book_and_leaf_can_distinguish_a_reviewed_request(ref):
    assert check([dict(PRIOR, ref=ref)])['status'] == 'candidate-for-review'


@pytest.mark.parametrize('ref', ['Libro 07 folio 5', 'Libro 7 ff. 4–6', 'L7 f. 5v'])
def test_complete_but_overlapping_locator_cannot_clear_the_duplicate_check(ref):
    assert check([dict(PRIOR, ref=ref)])['status'] == 'ambiguous-history'


def test_two_complete_nonoverlapping_folios_can_be_distinct_in_same_book():
    assert check([dict(PRIOR, ref='L7 f. 6')])['status'] == 'candidate-for-review'
    assert check([dict(PRIOR, ref='L7 f.4–2')])['status'] == 'ambiguous-history'
    assert check([dict(PRIOR, ref='L7 f.4')], reference='Fichero otra nomenclatura')['status'] == 'ambiguous-history'


@pytest.mark.parametrize('reference, prior', [
    ('L7A f.5r-5v', 'Libro 007A folio 5'),
    ('Libro A7 f.5', 'Libro A007 f.5'),
    ('Libro 7-A f.5', 'L7A f.5'),
    ('L7 f.5', 'L6A f.5'),
    ('L7A f.5', 'L6 f.5'),
    ('L7 f.5', 'L0 f.5'),
])
def test_composite_or_nonpositive_book_numbers_are_not_comparable(reference, prior):
    history = dict(PRIOR, ref=prior)
    assert check([history], reference=reference)['status'] == 'ambiguous-history'
    history['topic'] = 'req/archive-4/book-6/folio-5'
    assert check([history], reference=reference)['status'] == 'candidate-for-review'
    history['topic'] = 'req/' + INTENT['scope']
    assert check([history], reference=reference)['status'] == 'already-requested'
