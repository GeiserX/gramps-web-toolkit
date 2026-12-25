import json

import pytest

import gwt_archive_mail as A
import gwt_ledger as L

WHEN = A.day("2026-03-15")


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


def test_duplicate_review_data_is_rejected_without_output_or_writes(tmp_path, capsys):
    ledger = tmp_path / "requests.tsv"
    L.add_request(str(ledger), row(1) | {"id": ""})
    before = ledger.read_bytes()
    evidence = tmp_path / "checks.json"
    evidence.write_text('{"checks":{},"checks":{},"notified":{}}')
    args = ["--requests", str(ledger), "request", "mail-followup", "--evidence", str(evidence),
            "--on", WHEN.isoformat(), "--since", "2026-03-01"]
    assert L.main(args) == 2
    out = capsys.readouterr()
    assert out.out == "" and "unreadable or malformed evidence" in out.err
    assert ledger.read_bytes() == before
