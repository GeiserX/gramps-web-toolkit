"""Overlapping sent exports in the follow-up and reply reports."""
import datetime
import json

import pytest

import gwt_mailcheck as M


SENT = dict(account='box-a', id='m1', to='desk@example.test', subject='Register Q',
            date='2026-12-01', followup='2026-12-10')
ANSWER = {'from': SENT['to'], 'subject': 'Re: Register Q', 'date': '2026-12-06', 'id': 'a1'}
ON = datetime.date(2026, 12, 15)


def test_duplicate_exports_have_one_reminder_and_one_answer(tmp_path, capsys):
    sheet, export, inbox = (tmp_path / name for name in ('sent.tsv', 'sent.json', 'inbox.json'))
    sheet.write_text('cuenta\tid_gmail\tdestino\tasunto\tfecha\tseguimiento\trespuesta\n'
                     'box-a\tm1\tdesk@example.test\tRegister Q\t01/12/2026\t10/12/2026\t\n')
    export.write_text(json.dumps([dict(SENT, label='first'), dict(SENT, label='extra', reply=None)]))
    inbox.write_text(json.dumps([ANSWER]))
    for a, b in ((sheet, export), (export, sheet)):
        files = ['--sent', str(a), '--sent', str(b)]
        for args, expected in [(['due', '--all'], '\tm1\tRegister Q'),
                               (['due', '--all', '--group'], '# desk@example.test (1)'),
                               (['due', '--all', '--ics'], 'UID:m1-b6793483f13059fe-followup@gwt-mailcheck'),
                               (['replies', '--inbox', str(inbox)], 'm1\tdesk@example.test\tRegister Q\t2026-12-06\ta1')]:
            assert M.main([*args, *files]) == 0
            out, err = capsys.readouterr()
            assert not err
            assert out.count(expected) == 1
            if '--ics' in args:
                assert out.count('BEGIN:VEVENT') == 1


def test_one_recorded_reply_closes_every_copy_in_either_order(capsys):
    open_row = dict(SENT, reply=' ')
    closed = dict(SENT, reply='2026-12-06', note='extra')
    for rows in ([open_row, closed], [closed, open_row]):
        assert M.due(rows, ON) == []
        assert M.replies(rows, [ANSWER]) == []
    assert not capsys.readouterr().err
    assert open_row['reply'] == ' '


def test_complementary_copies_keep_the_sender_thread_and_chronology(capsys):
    sparse = dict(SENT, date='', thread='t1')
    dated = dict(SENT, date='2026-12-01T12:00:00Z', followup='', **{'from': 'box@example.test'})
    own = dict(ANSWER, id='m1', thread='t1', **{'from': 'box@example.test'})
    early = dict(ANSWER, date='2026-12-01T11:59:59Z')
    reply = dict(ANSWER, thread='t1', subject='Different', **{'from': 'other@example.test'})
    for rows in ([sparse, dated], [dated, sparse]):
        [merged] = M.due(rows, ON)
        assert merged['date'] == dated['date']
        assert merged['followup'] == SENT['followup']
        assert M.replies(rows, [early, own, reply]) == [(merged, reply)]
    assert not capsys.readouterr().err


@pytest.mark.parametrize('day', ['2026-12-01', '01/12/2026'])
@pytest.mark.parametrize('stamp', ['2026-12-01T15:30:00Z', 'Tue, 1 Dec 2026 16:30:00 +0100'])
def test_same_day_copies_keep_the_sent_time_in_either_order(day, stamp, capsys):
    sheet, export = dict(SENT, date=day), dict(SENT, date=stamp)
    early = dict(ANSWER, date='2026-12-01T15:29:59Z')
    for copies in ([sheet, export], [export, sheet]):
        assert M.due(copies, ON) == [export]
        assert M.replies(copies, [early]) == []
    assert not capsys.readouterr().err


def test_equivalent_timestamps_and_local_dates_merge(capsys):
    header = dict(SENT, date='Tue, 1 Dec 2026 16:30:00 +0100')
    iso = dict(SENT, date='2026-12-01T15:30:00Z')
    assert M.due([header, iso], ON) == [header]
    local = dict(SENT, date='2026-12-01T00:30:00+02:00')
    assert M.due([SENT, local], ON) == [local]
    assert not capsys.readouterr().err


@pytest.mark.parametrize('other', ['02/12/2026', '2026-12-02T15:30:00Z', 'Tue, 1 Dec 2026 15:31:00 +0000'])
def test_sent_dates_with_different_days_or_times_conflict(other, capsys):
    stamp = dict(SENT, date='2026-12-01T15:30:00Z')
    for copies in ([stamp, dict(SENT, date=other)], [dict(SENT, date=other), stamp]):
        assert M.due(copies, ON) == []
        assert 'conflicting exports' in capsys.readouterr().err


def test_conflicts_are_reported_once_and_never_clear_another_request(tmp_path, capsys):
    other = dict(SENT, id='m2', thread='t1')
    conflict = dict(SENT, thread='t2', to='other@example.test', reply='2026-12-06')
    original = dict(SENT, thread='t1')
    for copies in ([original, conflict], [conflict, original]):
        rows = [*copies, original, other]
        assert M.due(rows, ON) == [other]
        assert M.replies(copies, [ANSWER]) == []
        clear, unclear = M.attribute(rows, [ANSWER])
        assert clear == []
        assert unclear == [(ANSWER, [other])]
        err = capsys.readouterr().err
        assert err.count("conflicting exports for account 'box-a', message 'm1'") == 3
    path = tmp_path / 'conflicts.json'
    path.write_text(json.dumps(copies))
    for cmd in ('check', 'row'):
        assert M.main([cmd, '--sent', str(path), '--to', SENT['to'], '--subject', SENT['subject']]) == 1


def test_distinct_sends_and_uncertain_identities_stay_separate(capsys):
    for pair in ([SENT, dict(SENT, account='box-b')], [SENT, dict(SENT, id='m2')]):
        assert M.due(pair, ON) == pair
    for field in ('account', 'id'):
        for value in (None, '', ' ', ' padded', 1, ['x']):
            row = dict(SENT, **{field: value})
            assert M.due([row, row.copy()], ON) == [row, row]
    assert not capsys.readouterr().err


def test_calendar_uid_survives_a_reply_in_another_account(capsys):
    other = dict(SENT, account='box-b')
    M.print_ics(M.due([SENT, other], ON), datetime.datetime(2026, 12, 15))
    first, second = [line for line in capsys.readouterr().out.splitlines() if line.startswith('UID:')]
    assert first != second
    other['reply'] = '2026-12-14'
    M.print_ics(M.due([SENT, other], ON), datetime.datetime(2026, 12, 16))
    assert [line for line in capsys.readouterr().out.splitlines() if line.startswith('UID:')] == [first]


def test_calendar_uids_distinguish_accounts_and_unscoped_rows(capsys):
    rows = [SENT, dict(SENT, account='box-b', subject='Register B'),
            dict(SENT, account=''), dict(SENT, account=''), dict(SENT, id=None), dict(SENT, id=None)]

    def uids(items):
        M.print_ics(M.due(items, ON), datetime.datetime(2026, 12, 15))
        lines = capsys.readouterr().out.replace('\r\n ', '').splitlines()
        return [line for line in lines if line.startswith('UID:')]

    keys = uids(rows)
    assert len(set(keys)) == len(rows)
    assert uids(rows[::-1])[-2:] == keys[:2][::-1]


def test_equivalent_timestamps_merge_in_either_order_while_different_instants_conflict():
    a = {'account': 'box-a', 'id': 'm1', 'to': 'desk@example.test', 'subject': 'Req',
         'date': '2026-12-01T15:30:00Z', 'followup': '2026-12-10', 'reply': ''}
    b = {**a, 'date': '2026-12-01T15:30:00.000Z'}
    c = {**a, 'date': '2026-12-01T16:30:00+01:00'}
    d = {**a, 'date': '2026-12-01T15:30:01Z'}
    m_ab = M.merge_copies([a, b])
    m_ba = M.merge_copies([b, a])
    assert m_ab is not None and m_ab['date'] == '2026-12-01T15:30:00.000Z'
    assert m_ba is not None and m_ba['date'] == '2026-12-01T15:30:00.000Z'
    assert M.merge_copies([a, c]) is not None
    assert M.merge_copies([a, d]) is None


def test_three_copy_date_reconciliation_is_independent_of_copy_order(capsys):
    import itertools
    a = dict(SENT, date='2026-12-05T00:30:00+01:00')
    b = dict(SENT, date='2026-12-04T23:30:00Z')
    c = dict(SENT, date='2026-12-04')
    bad = dict(SENT, date='2026-12-03')
    early_reply = dict(ANSWER, date='2026-12-03')
    chosen_dates, reply_matches = set(), set()
    for order in itertools.permutations((a, b, c)):
        rows = M.due(list(order), ON)
        assert len(rows) == 1
        assert M.moment(rows[0]['date'])[1] == '2026-12-04T23:30:00'
        chosen_dates.add(rows[0]['date'])
        reply_matches.add(len(M.replies(list(order), [early_reply])))
    assert len(chosen_dates) == 1
    assert len(reply_matches) == 1
    assert not capsys.readouterr().err
    for order in itertools.permutations((a, b, bad)):
        assert M.due(list(order), ON) == []
        assert 'conflicting exports' in capsys.readouterr().err


def test_unrecognized_date_text_conflicts_with_zoned_timestamp_without_crashing(capsys):
    valid = dict(SENT, date='2026-12-04T23:30:00Z')
    malformed = dict(SENT, date='2026-12-04X23:30:00')
    for copies in ([valid, malformed], [malformed, valid]):
        assert M.due(copies, ON) == []
        assert 'conflicting exports' in capsys.readouterr().err
        assert M.replies(copies, [ANSWER]) == []
        assert 'conflicting exports' in capsys.readouterr().err


def test_duplicate_minute_precision_timestamps_reconcile(capsys):
    a = dict(SENT, date='2026-12-04T23:30Z')
    b = dict(SENT, date='2026-12-04T23:30Z')
    c = dict(SENT, date='2026-12-05T00:30+01:00')
    diff = dict(SENT, date='2026-12-04T23:31Z')
    assert len(M.due([a, b], ON)) == 1
    assert len(M.replies([a, b], [ANSWER])) == 1
    assert len(M.due([a, c], ON)) == 1
    assert not capsys.readouterr().err
    assert M.due([a, diff], ON) == []
    assert 'conflicting exports' in capsys.readouterr().err
