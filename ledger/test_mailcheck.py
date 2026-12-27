"""gwt-mailcheck: was this mail already sent, and which follow-ups are due. Every address, subject and id is invented."""
import datetime
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwt_mailcheck as M
from test_archive_required import fixture

TO = 'archivo@example.org'


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = M.main(list(argv))
    return code, out.getvalue()


class MailCheckTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.dir.cleanup()

    def write(self, name, text):
        path = os.path.join(self.dir.name, name)
        with open(path, 'w', encoding='utf-8') as stream:
            stream.write(text)
        return path

    @staticmethod
    def check(to, subject, *files):
        args = ['check', '--to', to, '--subject', subject]
        for path in files:
            args += ['--sent', path]
        return run(*args)

    def sent(self, items):
        return self.write('sent.json', json.dumps(items))

    def test_the_same_recipient_and_subject_is_a_duplicate_ignoring_re_fwd_case_and_accents(self):
        path = self.sent([{'id': 'm1', 'to': 'Archivo <ARCHIVO@example.org>', 'subject': 'Solicitud de partida',
                           'date': '2026-01-02'}])
        code, out = self.check(TO, 'RE:  fwd: solicitud de PARTIDA', path)
        self.assertEqual((code, out.split('\t')), (1, ['same', 'm1', '2026-01-02', 'Solicitud de partida\n']))
        self.assertEqual(self.check(TO, 'Solicitúd dé partida', path)[0], 1)

    def test_the_same_recipient_with_another_subject_is_listed_but_does_not_block(self):
        path = self.sent([{'id': 'm1', 'to': TO, 'subject': 'Solicitud de partida'}])
        code, out = self.check(TO, 'Otra cosa', path)
        self.assertEqual((code, out.split('\t')[0]), (0, 'recipient'))

    def test_another_recipient_is_never_a_match(self):
        path = self.sent([{'id': 'm1', 'to': TO, 'subject': 'Solicitud'}])
        self.assertEqual(self.check('otro@example.org', 'Solicitud', path), (0, ''))
        self.assertEqual(self.check('archivo@example.org.es', 'Solicitud', path), (0, ''))

    def test_a_same_mail_is_reported_first_and_decides_the_exit_even_when_listed_after_another_subject(self):
        path = self.sent([{'id': 'a', 'to': 'x@example.org, ' + TO, 'subject': 'Otra cosa'},
                          {'id': 'b', 'to': TO, 'subject': 'Solicitud'}])
        code, out = self.check(TO, 'Solicitud', path)
        self.assertEqual((code, [line.split('\t')[:2] for line in out.splitlines()]),
                         (1, [['same', 'b'], ['recipient', 'a']]))

    def test_json_lines_and_several_files_are_read_together(self):
        lines = self.write('lines.jsonl', '{"id": "a", "to": "%s", "subject": "Hola"}\n\n' % TO)
        other = self.sent([{'id': 'b', 'to': 'y@example.org', 'subject': 'Solicitud'}])
        self.assertEqual(self.check('y@example.org', 'Solicitud', lines, other)[0], 1)
        self.assertEqual(self.check(TO, 'Hola', lines, other)[0], 1)

    def test_the_sent_mail_sheet_exported_as_csv_or_tsv_is_read_by_its_spanish_headers(self):
        csv_path = self.write('envios.csv', 'fecha,destino,asunto,id_gmail,notas\n'
                              '2026-01-05,"Archivo <archivo@example.org>",Re: Solicitud,g1,x\n\n')
        code, out = self.check(TO, 'Solicitud', csv_path)
        self.assertEqual((code, out.split('\t')[:3]), (1, ['same', 'g1', '2026-01-05']))
        tsv_path = self.write('envios.tsv', 'asunto\tdestino\nOtra\tarchivo@example.org\n')
        self.assertEqual(self.check(TO, 'Otra', tsv_path)[0], 1)

    def test_an_unreadable_or_unusable_file_is_an_error_never_nothing_sent(self):
        self.assertEqual(self.check(TO, 'x', os.path.join(self.dir.name, 'missing.json'))[0], 2)
        self.assertEqual(self.check(TO, 'x', self.write('bad.json', '["not an object"]'))[0], 2)
        self.assertEqual(self.check(TO, 'x', self.write('nocols.tsv', 'fecha\tnotas\n2026-01-01\tx\n'))[0], 2)

    def test_due_lists_follow_ups_that_have_come_and_have_no_reply_oldest_first(self):
        sheet = self.write('envios.csv', 'destino,asunto,id_gmail,seguimiento,respuesta\n'
                           'a@example.org,A,1,14/12/2026,\n'
                           'b@example.org,B,2,2026-12-10,\n'
                           'c@example.org,C,3,2026-12-01,Recibida\n'
                           'd@example.org,D,4,2026-12-20,\n'
                           'e@example.org,E,5,not a date,\n')
        code, out = run('due', '--sent', sheet, '--on', '2026-12-14')
        self.assertEqual(code, 0)
        self.assertEqual([line.split('\t')[2] for line in out.splitlines()], ['2', '1'])
        self.assertEqual(run('due', '--sent', sheet, '--on', '2026-12-13')[1].count('\n'), 1)
        self.assertEqual(run('due', '--sent', sheet, '--on', 'soon')[0], 2)

    SHEET = ('destino,asunto,id_gmail,seguimiento,respuesta\n'
             'a@example.org,A1,1,2026-12-10,\n'
             'b@example.org,B,2,2026-12-08,\n'
             'a@example.org,A2,3,2026-12-12,\n'
             'c@example.org,C,4,2026-12-30,\n'
             'd@example.org,D,5,2026-12-01,Recibida\n')

    def test_due_all_lists_the_follow_ups_not_yet_due_and_still_skips_answered_ones(self):
        sheet = self.write('envios.csv', self.SHEET)
        self.assertEqual([line.split('\t')[2] for line in run('due', '--sent', sheet, '--on', '2026-12-09')[1].splitlines()], ['2'])
        out = run('due', '--sent', sheet, '--on', '2026-12-09', '--all')[1]
        self.assertEqual([line.split('\t')[2] for line in out.splitlines()], ['2', '1', '3', '4'])

    def test_due_group_puts_each_recipient_once_with_its_count_oldest_first(self):
        sheet = self.write('envios.csv', self.SHEET)
        code, out = run('due', '--sent', sheet, '--on', '2026-12-13', '--group')
        self.assertEqual(code, 0)
        self.assertEqual(out.splitlines(), [
            '# b@example.org (1)', '2026-12-08\tb@example.org\t2\tB',
            '# a@example.org (2)', '2026-12-10\ta@example.org\t1\tA1', '2026-12-12\ta@example.org\t3\tA2'])

    def test_due_ics_writes_one_all_day_event_per_follow_up_with_crlf_lines(self):
        sheet = self.write('envios.csv', 'destino,asunto,id_gmail,seguimiento\n'
                           'a@example.org,"Padr\u00f3n, 1910; imagen",abc123,2026-12-10\n')
        code, out = run('due', '--sent', sheet, '--on', '2026-12-14', '--ics')
        self.assertEqual(code, 0)
        self.assertEqual(out.split('\r\n'), [
            'BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//gwt-mailcheck//follow-ups//EN', 'BEGIN:VEVENT',
            'UID:abc123-followup@gwt-mailcheck', 'DTSTAMP:20261214T000000Z', 'DTSTART;VALUE=DATE:20261210',
            'DTEND;VALUE=DATE:20261211', 'SUMMARY:Seguimiento: a@example.org - Padr\u00f3n\\, 1910\\; imagen',
            'DESCRIPTION:Gmail id abc123', 'END:VEVENT', 'END:VCALENDAR', ''])

    def test_due_ics_without_an_id_has_a_stable_uid_and_long_lines_are_folded_in_bytes(self):
        sheet = self.write('envios.csv', 'destino,asunto,seguimiento\n'
                           'a@example.org,' + 'Padr\u00f3n de 1910 ' * 8 + ',2026-12-10\n')
        out = run('due', '--sent', sheet, '--on', '2026-12-14', '--ics')[1]
        again = run('due', '--sent', sheet, '--on', '2026-12-14', '--ics')[1]
        self.assertEqual(out, again)
        lines = out.split('\r\n')
        self.assertTrue(all(len(line.encode('utf-8')) <= 75 for line in lines))
        self.assertTrue(any(line.startswith('UID:') and len(line.split(':')[1].split('-')[0]) == 16 for line in lines))
        unfolded = out.replace('\r\n ', '')
        self.assertIn('SUMMARY:Seguimiento: a@example.org - ' + 'Padr\u00f3n de 1910 ' * 7 + 'Padr\u00f3n de 1910', unfolded)
        self.assertNotIn('DESCRIPTION', unfolded)

    def test_report_outputs_collapse_identical_copies_with_account_and_id(self):
        row = {'account': 'example@example.test', 'id': 'Sent-X', 'to': TO, 'subject': 'Fictional request',
               'thread': 'Thread-X', 'date': '2026-12-01', 'followup': '2026-12-14', 'reply': ''}
        a = self.write('first.json', json.dumps([row]))
        b = self.write('repeat.json', json.dumps([row]))
        sent_files = ('--sent', a, '--sent', b)
        due = run('due', *sent_files, '--on', '2026-12-14', '--ics')[1]
        self.assertEqual(due.count('BEGIN:VEVENT'), 1)
        self.assertIn('UID:Sent-X-followup@gwt-mailcheck', due)
        inbox = self.write('inbox.json', json.dumps([{'from': TO, 'subject': row['subject'],
                           'thread': row['thread'], 'date': '2026-12-13', 'id': 'In-X'}]))
        _, out = run('replies', *sent_files, '--inbox', inbox)
        self.assertEqual(out.splitlines(), [f"Sent-X\t{TO}\tFictional request\t2026-12-13\tIn-X"])

    def test_extra_json_key_alone_is_not_a_conflict(self):
        row = {'account': 'example@example.test', 'id': 'Sent-X', 'to': TO, 'subject': 'Fictional request',
               'thread': 'Thread-X', 'date': '2026-12-01', 'followup': '2026-12-14', 'reply': ''}
        extra = dict(row, etiqueta='ficticia', nota='otra clave que el export no declara')
        a = self.write('first.json', json.dumps([row]))
        b = self.write('extra.json', json.dumps([extra]))
        sent_files = ('--sent', a, '--sent', b)
        with redirect_stderr(io.StringIO()) as err, redirect_stdout(io.StringIO()) as out:
            code = M.main(['due', *sent_files, '--on', '2026-12-14', '--ics'])
        self.assertEqual(code, 0)
        self.assertNotIn('conflicting exports', err.getvalue())
        self.assertEqual(out.getvalue().count('BEGIN:VEVENT'), 1)
        inbox = self.write('inbox.json', json.dumps([{'from': TO, 'subject': row['subject'],
                           'thread': row['thread'], 'date': '2026-12-13', 'id': 'In-X'}]))
        _, reply = run('replies', *sent_files, '--inbox', inbox)
        self.assertEqual(reply.splitlines(), [f"Sent-X\t{TO}\tFictional request\t2026-12-13\tIn-X"])

    def test_conflicting_copies_hold_one_message_and_keep_unrelated_reminders(self):
        row = {'account': 'example@example.test', 'id': 'Sent-X', 'to': TO, 'subject': 'Fictional request',
               'thread': 'Thread-X', 'date': '2026-12-01', 'followup': '2026-12-14', 'reply': ''}
        other = dict(row, id='Sent-Y', to='other@example.test', subject='Other request', thread='Thread-Y')
        conflicting = dict(row, reply='2026-12-13', thread='Thread-Z', to='changed@example.test')
        a = self.write('first.json', json.dumps([row, other]))
        b = self.write('conflict.json', json.dumps([conflicting]))
        inbox = self.write('inbox.json', json.dumps([{'from': TO, 'subject': row['subject'],
                           'thread': row['thread'], 'date': '2026-12-13', 'id': 'In-X'}]))
        for sent_files in (('--sent', a, '--sent', b), ('--sent', b, '--sent', a)):
            for sub, extra in (('due', ('--on', '2026-12-14')), ('replies', ('--inbox', inbox))):
                with redirect_stderr(io.StringIO()) as err, redirect_stdout(io.StringIO()) as out:
                    code = M.main([sub, *sent_files, *extra])
                self.assertEqual(code, 0)
                self.assertIn("conflicting exports for account 'example@example.test', message 'Sent-X'", err.getvalue())
                self.assertNotIn('Sent-X', out.getvalue())
                if sub == 'due':
                    self.assertIn('Sent-Y', out.getvalue())
        self.assertEqual(self.check(TO, row['subject'], a, b)[0], 1)

    def test_replies_never_consolidates_two_distinct_or_unscoped_sends(self):
        row = {'account': 'example@example.test', 'id': 'Sent-X', 'to': TO, 'subject': 'Fictional request',
               'thread': 'Thread-X', 'date': '2026-12-01', 'followup': '2026-12-14', 'reply': ''}
        incoming = {'from': TO, 'subject': row['subject'], 'thread': row['thread'], 'date': '2026-12-13', 'id': 'In-X'}
        for copies in ([row, dict(row, id='Sent-Y')], [row, dict(row, account='other@example.test')],
                       [dict(row, account=''), dict(row, account='')],
                       [dict(row, id=''), dict(row, id='')]):
            with self.subTest(copies=copies):
                self.assertEqual(M.replies(copies, [incoming]), [])
                self.assertEqual(len(M.due(copies, datetime.date(2026, 12, 14))), 2)

    def test_due_group_and_ics_together_are_an_error(self):
        sheet = self.write('envios.csv', self.SHEET)
        self.assertEqual(run('due', '--sent', sheet, '--group', '--ics')[0], 2)

    def test_due_without_a_day_means_today(self):
        today = datetime.date.today()
        sheet = self.write('envios.csv', 'destino,asunto,seguimiento\n'
                           f'a@example.org,A,{today.isoformat()}\nb@example.org,B,{(today + datetime.timedelta(days=1)).isoformat()}\n')
        self.assertEqual(run('due', '--sent', sheet)[1].count('\n'), 1)

    def test_an_empty_recipient_is_an_error_never_nothing_sent(self):
        path = self.sent([{'id': 'm1', 'to': TO, 'subject': 'Solicitud'}])
        self.assertEqual(self.check('', 'Solicitud', path), (2, ''))
        self.assertEqual(self.check(' ; ', 'Solicitud', path)[0], 2)

    def test_due_says_which_follow_up_dates_it_could_not_read_and_leaves_blank_ones_alone(self):
        sheet = self.write('envios.csv', 'destino,asunto,id_gmail,seguimiento\n'
                           'a@example.org,A,1,pronto\nb@example.org,B,2,12-04\nc@example.org,C,3,\n')
        err = io.StringIO()
        with redirect_stderr(err), redirect_stdout(io.StringIO()):
            self.assertEqual(M.main(['due', '--sent', sheet, '--on', '2026-12-14']), 0)
        lines = err.getvalue().splitlines()
        self.assertEqual(len(lines), 2)
        self.assertIn("1: follow-up date 'pronto'", lines[0])
        self.assertIn("2: follow-up date '12-04'", lines[1])

    def test_a_semicolon_sheet_is_refused_not_misread(self):
        sheet = self.write('envios.csv', 'destino;asunto\narchivo@example.org;Solicitud\n')
        self.assertEqual(self.check(TO, 'Solicitud', sheet)[0], 2)

    @staticmethod
    def row(*extra, files=()):
        args = ['row', '--to', TO, '--subject', 'Solicitud', '--on', '2026-12-04', *extra]
        for path in files:
            args += ['--sent', path]
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = M.main(args)
        return code, out.getvalue(), err.getvalue()

    def test_row_prints_the_sheet_row_with_the_follow_up_ten_days_later(self):
        path = self.sent([])
        code, out, _ = self.row('--id-gmail', 'g9', '--account', 'yo@example.org', '--note', 'a\tb\nc', files=[path])
        self.assertEqual(code, 0)
        self.assertEqual(out, f'2026-12-04\t{TO}\tSolicitud\tg9\tyo@example.org\t2026-12-14\t\ta b c\n')
        self.assertEqual(self.row('--days', '30', files=[path])[1].split('\t')[5], '2027-01-03')

    def test_row_prints_nothing_and_exits_1_when_the_same_mail_was_sent(self):
        path = self.sent([{'id': 'm1', 'to': TO, 'subject': 'Re: solicitud', 'date': '2026-11-01'}])
        code, out, err = self.row(files=[path])
        self.assertEqual((code, out), (1, ''))
        self.assertIn('same\tm1', err)
        self.assertIn('no row', err)

    def test_row_lists_other_subjects_to_the_same_address_and_still_prints_the_row(self):
        path = self.sent([{'id': 'm1', 'to': TO, 'subject': 'Otra', 'date': '2026-11-01'}])
        code, out, err = self.row(files=[path])
        self.assertEqual((code, out.count('\n'), err.split('\t')[0]), (0, 1, 'recipient'))

    def test_row_gives_a_clean_error_for_a_follow_up_past_the_last_date_or_too_many_days(self):
        path = self.sent([])
        self.assertEqual(self.row('--on', '9999-12-31', files=[path])[0], 2)
        for days in ('3651', '99999999999'):
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                M.main(['row', '--to', TO, '--subject', 'x', '--sent', path, '--days', days])
        self.assertEqual(self.row('--days', '3650', files=[path])[0], 0)

    def test_row_refuses_an_empty_recipient_a_bad_day_and_zero_days(self):
        path = self.sent([])
        self.assertEqual(M.main(['row', '--to', '', '--subject', 'x', '--sent', path]), 2)
        self.assertEqual(self.row('--on', 'soon', files=[path])[0], 2)
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            M.main(['row', '--to', TO, '--subject', 'x', '--sent', path, '--days', '0'])

    def replies(self, sent_items, inbox_items):
        sent = self.write('s.json', json.dumps(sent_items))
        inbox = self.write('i.json', json.dumps(inbox_items))
        code, out = run('replies', '--sent', sent, '--inbox', inbox)
        return code, [line.split('\t') for line in out.splitlines()]

    def test_replies_matches_the_same_thread_or_the_recipient_writing_back_on_the_subject(self):
        sent = [{'id': 's1', 'to': TO, 'subject': 'Solicitud', 'date': '2026-12-04'},
                {'id': 's2', 'to': 'b@example.org', 'subject': 'Otra', 'date': '2026-12-04', 'thread': 't2'},
                {'id': 's3', 'to': 'c@example.org', 'subject': 'Tercera', 'date': '2026-12-04'}]
        inbox = [{'id': 'r1', 'from': 'Archivo <ARCHIVO@example.org>', 'subject': 'RE: solicitud', 'date': '05/12/2026'},
                 {'id': 'r2', 'from': 'otro@example.org', 'subject': 'Aviso', 'date': '2026-12-06', 'thread': 't2'},
                 {'id': 'r3', 'from': 'c@example.org', 'subject': 'Otra cosa', 'date': '2026-12-06', 'thread': 's3'}]
        code, rows = self.replies(sent, inbox)
        self.assertEqual((code, [(r[0], r[3], r[4]) for r in rows]),
                         (0, [('s1', '05/12/2026', 'r1'), ('s2', '2026-12-06', 'r2'), ('s3', '2026-12-06', 'r3')]))

    def test_replies_ignores_older_mail_answered_rows_other_subjects_other_senders_and_empty_threads(self):
        sent = [{'id': 's1', 'to': TO, 'subject': 'Solicitud', 'date': '2026-12-04'},
                {'id': 's2', 'to': TO, 'subject': 'Otra ya contestada', 'date': '2026-12-04', 'reply': 'Recibida'},
                {'id': '', 'to': 'z@example.org', 'subject': 'Z', 'date': '2026-12-04'},
                {'id': 's4', 'to': 'b@example.org', 'subject': 'Otra', 'date': '2026-12-04'},
                {'id': 's5', 'to': 'd@example.org', 'subject': 'Quinta', 'date': '2026-12-04'}]
        inbox = [{'id': 'old', 'from': TO, 'subject': 'Solicitud', 'date': '2026-12-01'},
                 {'id': 'x', 'from': 'q@example.org', 'subject': 'Q', 'date': '2026-12-06', 'thread': ''},
                 {'id': 'subj', 'from': 'b@example.org', 'subject': 'Distinto', 'date': '2026-12-06'},
                 {'id': 'who', 'from': 'e@example.org', 'subject': 'Quinta', 'date': '2026-12-06'},
                 {'id': 'answered', 'from': TO, 'subject': 'Re: Otra ya contestada', 'date': '2026-12-06'},
                 {'id': 'ok', 'from': TO, 'subject': 'Solicitud', 'date': '2026-12-05'}]
        code, rows = self.replies(sent, inbox)
        self.assertEqual((code, [(r[0], r[4]) for r in rows]), (0, [('s1', 'ok')]))

    def test_replies_treats_json_null_identifiers_as_missing(self):
        for fields in ({'thread': None}, {'id': None}, {'id': None, 'thread': None}):
            with self.subTest(fields=fields):
                sent = {'id': 's1', 'to': TO, 'subject': 'Solicitud', 'date': '2026-12-04', **fields}
                incoming = {'id': 'r1', 'from': 'unrelated@example.org', 'subject': 'Other',
                            'date': '2026-12-05', 'thread': None}
                self.assertEqual(self.replies([sent], [incoming]), (0, []))
                incoming.update({'from': TO, 'subject': 'Re: Solicitud'})
                code, rows = self.replies([sent], [incoming])
                self.assertEqual((code, [row[4] for row in rows]), (0, ['r1']))

    def test_replies_does_not_reuse_an_older_answer_for_a_later_addendum(self):
        sent = [{'id': 's1', 'to': TO, 'subject': 'Request', 'date': '2026-01-10', 'thread': 't1'},
                {'id': 's2', 'to': TO, 'subject': 'Re: Request with addition', 'date': '2026-01-20', 'thread': 't1'}]
        inbox = [{'id': 'r1', 'from': TO, 'subject': 'Re: Request', 'date': '2026-01-12', 'thread': 't1'}]
        for export in (sent, sent[::-1]):
            code, rows = self.replies(export, inbox)
            self.assertEqual((code, [(r[0], r[4]) for r in rows]), (0, [('s1', 'r1')]))

    def test_replies_does_not_fall_back_to_a_different_known_thread(self):
        other = {'id': 's1', 'to': TO, 'subject': 'Solicitud', 'date': '2026-01-10', 'thread': 't1'}
        known = {'id': 's2', 'to': TO, 'subject': 'Solicitud', 'date': '2026-01-20', 'thread': 't2'}
        inbox = {'id': 'r1', 'from': TO, 'subject': 'Re: Solicitud', 'date': '2026-01-12', 'thread': 't2'}
        for order in ([other, known], [known, other]):
            with self.subTest(order=order):
                self.assertEqual(self.replies(order, [inbox]), (0, []))
        later = dict(inbox, date='2026-01-21')
        self.assertEqual(self.replies([dict(other, subject='Otra'), known], [later])[1][0][0], 's2')
        # The new veto cannot turn an ambiguous lead into a match, even if one subject agrees.
        self.assertEqual(self.replies([other, known], [later]), (0, []))
        # A legacy row without its thread is not proven to contradict the newly observed thread.
        self.assertEqual(self.replies([dict(other, thread=None), known], [inbox])[1][0][0], 's1')
        # An inbox-export thread unknown to the sent sheet does not disable its existing subject fallback.
        self.assertEqual(self.replies([other], [later])[1][0][0], 's1')

    def test_replies_leaves_unknown_or_equal_day_order_pending_for_both_match_paths(self):
        for via_thread in (False, True):
            for sent_date, incoming_date in (('2026-01-20', '20/01/2026'), ('', '2026-01-21'),
                                            ('2026-01-20', ''), ('2026-01-20', 'invalid')):
                with self.subTest(via_thread=via_thread, sent_date=sent_date, incoming_date=incoming_date):
                    sent = [{'id': 's2', 'to': TO, 'subject': 'Added record', 'date': sent_date, 'thread': 't1'}]
                    inbox = [{'id': 'r1', 'from': TO, 'subject': 'Re: Added record', 'date': incoming_date,
                              'thread': 't1' if via_thread else ''}]
                    self.assertEqual(self.replies(sent, inbox), (0, []))

    def test_replies_does_not_attribute_one_mail_to_two_eligible_sends(self):
        sent = [{'id': 's1', 'to': TO, 'subject': 'Request', 'date': '2026-01-10', 'thread': 't1'},
                {'id': 's2', 'to': TO, 'subject': 'Added record', 'date': '2026-01-20', 'thread': 't1'}]
        inbox = [{'id': 'r1', 'from': TO, 'subject': 'Re: Request', 'date': '2026-01-21', 'thread': 't1'}]
        self.assertEqual(self.replies(sent, inbox), (0, []))
        # An older already-answered send is still a plausible owner of this inbound mail.
        sent[0]['reply'] = 'Previously reviewed'
        self.assertEqual(self.replies(sent, inbox), (0, []))

    def test_replies_defers_when_another_send_has_uncertain_order(self):
        first = {'id': 's1', 'to': TO, 'subject': 'Request', 'date': '2026-01-10', 'thread': 't1'}
        inbox = [{'id': 'r1', 'from': TO, 'subject': 'Re: Request', 'date': '2026-01-20', 'thread': 't1'}]
        for unknown in ('2026-01-20', '', 'invalid'):
            with self.subTest(unknown=unknown):
                added = {'id': 's2', 'to': TO, 'subject': 'Added record', 'date': unknown, 'thread': 't1'}
                self.assertEqual(self.replies([first, added], inbox), (0, []))

    def test_replies_reads_an_inbox_sheet_with_de_and_asunto_columns(self):
        sent = self.write('s.csv', f'destino,asunto,id_gmail,fecha\n{TO},Solicitud,s1,2026-12-04\n')
        inbox = self.write('i.csv', f'de,asunto,id,fecha\n{TO},Re: Solicitud,r1,2026-12-05\n')
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(M.main(['replies', '--sent', sent, '--inbox', inbox]), 0)
        self.assertEqual(out.getvalue().split('\t')[0::4], ['s1', 'r1\n'])

    def test_an_inbox_file_passed_as_sent_mail_is_refused_not_read_as_nothing_sent(self):
        inbox = self.write('i.csv', f'de,asunto\n{TO},hola\n')
        self.assertEqual(self.check(TO, 'hola', inbox)[0], 2)
        self.assertEqual(run('due', '--sent', inbox)[0], 2)
        self.assertEqual(self.row(files=[inbox])[0], 2)
        sent = self.write('s.csv', f'destino,asunto\n{TO},hola\n')
        code, _ = run('replies', '--sent', sent, '--inbox', sent)
        self.assertEqual(code, 2)  # a sent-mail sheet is not an inbox either

    def test_replies_does_not_match_two_mails_that_both_have_no_subject(self):
        sent = [{'id': 's1', 'to': TO, 'subject': '', 'date': '2026-12-04'}]
        inbox = [{'id': 'r1', 'from': TO, 'subject': 'Re:', 'date': '2026-12-05'},
                 {'id': 'r2', 'from': TO, 'subject': '', 'date': '2026-12-05', 'thread': 's1'}]
        code, rows = self.replies(sent, inbox)
        self.assertEqual((code, [(r[0], r[4]) for r in rows]), (0, [('s1', 'r2')]))  # only the thread matches

    def render(self, text, *sets, fields=False):
        path = self.write('plantilla.txt', text)
        args = ['render', path] + [x for pair in sets for x in ('--set', pair)]
        if fields:
            args.append('--fields')
        else:
            subject = text.splitlines()[0].removeprefix('Asunto:').strip()
            for pair in sets:
                field, _, value = pair.partition('=')
                subject = subject.replace('{' + field + '}', value.strip())
            try:
                template_fields = (*M.read_template(path), M.parse_sets(sets))
            except ValueError:
                template_fields = None  # The CLI rejects malformed input before checking its reviewed revision.
            args.extend(fixture(self.dir.name, subject=M.cell(subject), template_fields=template_fields))
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = M.main(args)
        return code, out.getvalue(), err.getvalue()

    def test_render_fills_every_field_and_keeps_the_subject_on_one_line(self):
        text = 'Asunto: Partida de {persona}\n\nHola {archivo}, busco a {persona}.\n'
        code, out, _ = self.render(text, 'persona=Ana  Zorvalo', 'archivo=Parroquia {x}')
        self.assertEqual((code, out), (0, 'Asunto: Partida de Ana Zorvalo\n\nHola Parroquia {x}, busco a Ana  Zorvalo.\n'))

    def test_render_fills_an_uppercase_field_and_keeps_it_apart_from_the_lowercase_one(self):
        text = 'Asunto: A {Persona}\n\nHola {persona} y {Persona_2}\n'
        code, out, _ = self.render(text, 'Persona=Ana', 'persona=Luis', 'Persona_2=Eva')
        self.assertEqual((code, out), (0, 'Asunto: A Ana\n\nHola Luis y Eva\n'))
        self.assertEqual(self.render(text, 'Persona=Ana', 'persona=Luis')[1:], ('', 'gwt-mailcheck: not filled: Persona_2\n'))

    def test_render_refuses_a_missing_an_unknown_or_an_empty_field_and_prints_nothing(self):
        text = 'Asunto: A {a}\n\nCuerpo {b}\n'
        self.assertEqual(self.render(text, 'a=1'), (2, '', 'gwt-mailcheck: not filled: b\n'))
        self.assertEqual(self.render(text, 'a=1', 'b=2', 'c=3')[1:], ('', 'gwt-mailcheck: the template has no place for: c\n'))
        self.assertEqual(self.render(text, 'a=1', 'b= ')[1:], ('', 'gwt-mailcheck: empty value for: b\n'))
        self.assertEqual(self.render(text, 'a')[0], 2)
        self.assertIn('is not name=value', self.render(text, 'a=1', 'b=2', '1c=3')[2])
        self.assertIn('is not name=value', self.render(text, 'a=1', 'b=2', 'sin igual')[2])

    def test_render_lists_the_fields_and_refuses_a_template_without_a_subject_line(self):
        self.assertEqual(self.render('Asunto: {z} {a}\n\n{a} {m}\n', fields=True)[:2], (0, 'a\nm\nz\n'))
        self.assertEqual(self.render('Hola\n\ncuerpo\n')[0], 2)
        self.assertEqual(self.render('Asunto: x\n')[0], 2)

    def test_the_shipped_templates_render_with_exactly_their_fields(self):
        folder = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'mail-templates')
        names = sorted(os.listdir(folder))
        self.assertEqual(names, ['parroquia-bautismo.txt', 'registro-civil-acta.txt'])
        for name in names:
            path = os.path.join(folder, name)
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(M.main(['render', path, '--fields']), 0)
            sets = [x for field in out.getvalue().split() for x in ('--set', f'{field}=Valor {field}')]
            with redirect_stdout(io.StringIO()) as filled:
                subject = M.cell(M.fill(M.read_template(path)[0], M.parse_sets(sets[1::2])))
                self.assertEqual(M.main(['render', path] + sets + fixture(self.dir.name, subject=subject,
                                                   template_fields=(*M.read_template(path), M.parse_sets(sets[1::2])))), 0)
            self.assertTrue(filled.getvalue().startswith('Asunto: '), name)
            self.assertNotIn('{', filled.getvalue(), name)


class TopicTest(unittest.TestCase):
    setUp, tearDown, write, sent = (MailCheckTest.setUp, MailCheckTest.tearDown, MailCheckTest.write,
                                    MailCheckTest.sent)
    row = staticmethod(MailCheckTest.row)

    SENT = [{'id': 'm1', 'to': 'archivo@example.org', 'subject': 'Padrones 1870-1900', 'date': '2026-12-04',
             'topic': 'Padrones y quintas', 'ref': 'EXP-12'}]

    def chk(self, to, subject, *extra, items=None):
        return run('check', '--to', to, '--subject', subject, '--sent', self.sent(items or self.SENT), *extra)

    def chk3(self, to, subject, *extra, items=None):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = M.main(['check', '--to', to, '--subject', subject,
                           '--sent', self.sent(items or self.SENT), *extra])
        return code, out.getvalue(), err.getvalue()

    def test_same_topic_other_subject_is_blocked(self):
        code, out = self.chk(TO, 'Otra consulta', '--topic', 'padrones  Y quintas')
        self.assertEqual(code, 1)
        self.assertTrue(out.startswith('topic\tm1\t'))

    def test_same_topic_other_address_of_the_same_domain_only_warns(self):
        code, out, err = self.chk3('fondos@example.org', 'Otra', '--topic', 'padrones y quintas')
        self.assertEqual((code, out.split('\t')[0]), (0, 'topic?'))
        self.assertIn('does not block', err)

    def test_a_subdomain_is_another_domain(self):
        items = [dict(self.SENT[0], to='archivo@dip.es')]
        code, out = self.chk('fondos@archivo.dip.es', 'Otra', '--topic', 'padrones y quintas', items=items)
        self.assertEqual((code, out), (0, ''))

    def test_same_topic_other_organisation_is_not_blocked(self):
        code, out = self.chk('archivo@other.org', 'Otra', '--topic', 'padrones y quintas')
        self.assertEqual((code, out), (0, ''))

    def test_free_mail_domain_is_not_one_archive(self):
        items = [dict(self.SENT[0], to='ana@gmail.com')]
        code, out = self.chk('luis@gmail.com', 'Otra', '--topic', 'padrones y quintas', items=items)
        self.assertEqual((code, out), (0, ''))

    def test_other_topic_to_the_same_address_stays_a_recipient_line(self):
        code, out = self.chk(TO, 'Otra', '--topic', 'testamentos')
        self.assertEqual((code, out.split('\t')[0]), (0, 'recipient'))

    def test_same_reference_is_blocked(self):
        code, out = self.chk('fondos@example.org', 'Otra', '--ref', 'exp-12')
        self.assertEqual((code, out.split('\t')[0]), (1, 'ref'))

    def test_without_topic_or_ref_nothing_changes(self):
        code, out = self.chk('fondos@example.org', 'Otra')
        self.assertEqual((code, out), (0, ''))

    def test_same_mail_stays_first_and_topic_never_hides_it(self):
        code, out = self.chk(TO, 'padrones 1870-1900', '--topic', 'padrones y quintas')
        self.assertEqual((code, out.split('\t')[0]), (1, 'same'))

    def test_a_sheet_with_tema_and_referencia_columns_is_read(self):
        sheet = self.write('e.tsv', 'destino\tasunto\ttema\treferencia\tfecha\tid\n'
                           'archivo@example.org\tPadrones\tTestamentos Beniel\tR-1\t2026-12-05\tm9\n')
        code, out = run('check', '--to', 'fondos@example.org', '--subject', 'Y', '--sent', sheet,
                        '--topic', 'testamentos beniel')
        self.assertEqual((code, out.split('\t')[0]), (0, 'topic?'))
        code, out = run('check', '--to', 'archivo@example.org', '--subject', 'Y', '--sent', sheet,
                        '--topic', 'testamentos beniel')
        self.assertEqual((code, out.split('\t')[0]), (1, 'topic'))

    def test_row_refuses_a_repeated_topic_and_adds_the_columns_otherwise(self):
        path = self.sent(self.SENT)
        code, out, err = self.row('--topic', 'padrones y quintas', files=[path])
        self.assertEqual((code, out), (1, ''))
        self.assertIn('no row', err)
        code, out, _ = self.row('--topic', 'testamentos', '--ref', 'R-7', files=[self.sent([])])
        self.assertEqual(code, 0)
        self.assertTrue(out.endswith('\ttestamentos\tR-7\n'))

    def test_a_different_reference_is_not_the_same_reference(self):
        code, out = self.chk('fondos@example.org', 'Otra', '--ref', 'EXP-99')
        self.assertEqual((code, out), (0, ''))
        code, out = self.chk('fondos@example.org', 'Otra', '--ref', 'EXP-99', '--topic', 'padrones y quintas')
        self.assertEqual((code, out.split('\t')[0]), (0, 'topic?'))


class MailCheckExplanationTest(unittest.TestCase):
    setUp = MailCheckTest.setUp
    tearDown = MailCheckTest.tearDown
    sent = MailCheckTest.sent
    write = MailCheckTest.write
    def explained(self, items, ref='EXP-17', to=TO):
        path = self.sent(items)
        code, stdout = run('check', '--to', to, '--subject', 'Solicitud',
                           '--ref', ref, '--sent', path, '--explain')
        return code, json.loads(stdout)

    def test_subject_and_literal_reference_get_separate_reasons_without_unblocking(self):
        a = dict(id='test001', to=TO, subject='RE: Solicitud', ref='EXP-17')
        b = dict(id='test002', to=TO, subject='Solicitud', ref='EXP-71')
        code, report = self.explained([a, b])
        self.assertEqual(code, 1)
        self.assertTrue(report['blocks_new_send'])
        self.assertEqual([(m['id'], m['kind'], m['reasons']) for m in report['matches']], [
            ('test001', 'same', ['exact-reference', 'same-address', 'same-normalized-subject']),
            ('test002', 'same', ['same-address', 'same-normalized-subject'])])
        self.assertEqual(report['followup'], dict(candidate_sent_id='test001', existing_thread_only=True,
                                                  requires_live_reference_and_thread_verification=True,
                                                  requires_authorization=True, sends_automatically=False))
        path = self.sent([a, b])
        self.assertEqual(run('row', '--to', TO, '--subject', 'Solicitud', '--ref', 'EXP-17', '--sent', path), (1, ''))
        _, legacy = run('check', '--to', TO, '--subject', 'Solicitud', '--ref', 'EXP-17', '--sent', path)
        self.assertEqual([line.split('\t')[:2] for line in legacy.splitlines()], [['same', 'test001'], ['same', 'test002']])

    def test_normalized_or_domain_only_reference_blocks_but_cannot_suggest_a_thread(self):
        base = dict(id='test001', to=TO, subject='Un asunto diferente')
        for variant, reason in [(dict(ref='Exp 17'), 'normalized-reference'),
                                (dict(ref='EXP-17', to='dep@example.org'), 'same-domain-exact-reference')]:
            with self.subTest(variant=variant):
                code, report = self.explained([dict(base, **variant)])
                self.assertEqual(code, 1)
                self.assertIsNone(report['followup']['candidate_sent_id'])
                self.assertIn(reason, report['matches'][0]['reasons'])
        # A domain-only duplicate blocks a new send, but is not a second eligible same-address hint.
        _, mixed = self.explained([dict(base, ref='EXP-17'),
                                    dict(base, id='test002', to='dep@example.org', ref='EXP-17')])
        self.assertEqual(mixed['followup']['candidate_sent_id'], 'test001')

    def test_conflicting_mailboxes_in_two_csv_exports_suppress_the_hint(self):
        header = 'id_gmail,destino,asunto,referencia,cuenta_origen\n'
        a = self.write('a.csv', header + f'test001,{TO},Solicitud,EXP-17,a@example.org\n')
        b = self.write('b.csv', header + f'test001,{TO},Solicitud,EXP-17,b@example.org\n')
        code, payload = run('check', '--to', TO, '--subject', 'Solicitud', '--ref', 'EXP-17',
                            '--sent', a, '--sent', b, '--explain')
        self.assertEqual(code, 1)
        self.assertIsNone(json.loads(payload)['followup']['candidate_sent_id'])

    def test_ambiguity_recipient_expansion_missing_id_or_id_conflict_hold_the_followup_hint(self):
        a = dict(id='test001', to=TO, subject='Solicitud', ref='EXP-17')
        for items in ([a, dict(a, id='test002')], [dict(a, id='')], [dict(a, to=[TO, 'extra@example.org'])],
                      [a, dict(a, ref='EXP-19')], [a, dict(a, account='another@example.org')]):
            with self.subTest(items=items):
                code, report = self.explained(items)
                self.assertEqual(code, 1)
                self.assertIsNone(report['followup']['candidate_sent_id'])
        code, repeated = self.explained([a, a])
        self.assertEqual(code, 1)
        self.assertEqual(repeated['followup']['candidate_sent_id'], 'test001')

    def test_null_nontext_and_blank_ids_remain_duplicates_but_never_become_followup_hints(self):
        base = dict(to=TO, subject='Solicitud', ref='EXP-17')
        for malformed in (None, False, {}, [], 42, '   '):
            with self.subTest(malformed=malformed):
                mail = dict(base, id=malformed)
                code, report = self.explained([mail])
                self.assertEqual(code, 1)
                self.assertTrue(report['blocks_new_send'])
                self.assertEqual(report['matches'][0]['kind'], 'same')
                self.assertIn('exact-reference', report['matches'][0]['reasons'])
                self.assertEqual(report['matches'][0]['id'], str(malformed))  # retain historical rendering
                self.assertIsNone(report['followup']['candidate_sent_id'])
        code, report = self.explained([dict(base, id=None), dict(base, id='None')])
        self.assertEqual(code, 1)
        self.assertIsNone(report['followup']['candidate_sent_id'])

    def test_explanation_nonmatches_do_not_authorize_or_send(self):
        code, report = self.explained([dict(id='a', to='different@example.net', subject='Solicitud', ref='EXP-17')])
        self.assertEqual(code, 0)
        self.assertFalse(report['blocks_new_send'])
        self.assertEqual(report['matches'], [])
        self.assertIsNone(report['followup']['candidate_sent_id'])
        self.assertFalse(report['followup']['sends_automatically'])


if __name__ == '__main__':
    unittest.main()
