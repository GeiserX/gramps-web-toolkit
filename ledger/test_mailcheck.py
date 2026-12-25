"""gwt-mailcheck: was this mail already sent, and which follow-ups are due. Every address, subject and id is invented."""
import datetime
import io
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch
from contextlib import redirect_stderr, redirect_stdout

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwt_mailcheck as M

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
        self.assertEqual(self.check('archivo@example.org.invalid', 'Solicitud', path), (0, ''))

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

    def test_header_only_sent_sheet_still_needs_a_recipient_column(self):
        self.assertEqual(self.check(TO, 'x', self.write('bad.tsv', 'fecha\tasunto\n')), (2, ''))
        self.assertEqual(self.check(TO, 'x', self.write('empty.tsv', 'destino\tasunto\n')), (0, ''))

    def test_unusable_json_cannot_clear_a_send(self):
        for data in (None, 4, '', [{'from': TO, 'subject': 'test'}]):
            self.assertEqual(self.check(TO, 'test', self.sent(data))[0], 2)

    def test_null_thread_and_reply_are_empty(self):
        sent = {'to': TO, 'thread': None, 'reply': None, 'followup': '2026-12-05'}
        self.assertFalse(M.is_reply(sent, {'thread': None}))
        self.assertFalse(M.is_reply(sent, {'thread': 'None'}))
        self.assertEqual(M.due([sent], M.parse_day('2026-12-05')), [sent])
        self.assertEqual(M.replies([sent | {'id': 's'}], [{'thread': 's'}])[0][1], {'thread': 's'})

    def test_older_thread_message_is_not_a_reply_to_a_follow_up(self):
        self.assertFalse(M.is_reply({'thread': 't', 'date': '2026-12-05'},
                                    {'thread': 't', 'date': '2026-12-02'}))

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

    NOW = datetime.datetime(2026, 12, 15, 9, 30, 5, tzinfo=datetime.timezone.utc)

    def ics(self, sheet, on='2026-12-14'):
        with patch.object(M, 'utc_now', return_value=self.NOW):
            return run('due', '--sent', sheet, '--on', on, '--ics')

    def test_due_ics_writes_one_all_day_event_per_follow_up_with_crlf_lines(self):
        sheet = self.write('envios.csv', 'destino,asunto,id_gmail,seguimiento\n'
                           'a@example.org,"Padr\u00f3n, 1910; imagen",abc123,2026-12-10\n')
        code, out = self.ics(sheet)
        self.assertEqual(code, 0)
        self.assertEqual(out.split('\r\n'), [
            'BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//gwt-mailcheck//follow-ups//EN', 'BEGIN:VEVENT',
            'UID:abc123-followup@gwt-mailcheck', 'DTSTAMP:20261215T093005Z', 'DTSTART;VALUE=DATE:20261210',
            'DTEND;VALUE=DATE:20261211', 'SUMMARY:Seguimiento: a@example.org - Padr\u00f3n\\, 1910\\; imagen',
            'DESCRIPTION:Gmail id abc123', 'END:VEVENT', 'END:VCALENDAR', ''])

    def test_due_ics_without_an_id_has_a_stable_uid_and_long_lines_are_folded_in_bytes(self):
        sheet = self.write('envios.csv', 'destino,asunto,seguimiento\n'
                           'a@example.org,' + 'Padr\u00f3n de 1910 ' * 8 + ',2026-12-10\n')
        out = self.ics(sheet)[1]
        again = self.ics(sheet)[1]
        self.assertEqual(out, again)
        lines = out.split('\r\n')
        self.assertTrue(all(len(line.encode('utf-8')) <= 75 for line in lines))
        self.assertTrue(any(line.startswith('UID:') and len(line.split(':')[1].split('-')[0]) == 16 for line in lines))
        unfolded = out.replace('\r\n ', '')
        self.assertIn('SUMMARY:Seguimiento: a@example.org - ' + 'Padr\u00f3n de 1910 ' * 7 + 'Padr\u00f3n de 1910', unfolded)
        self.assertNotIn('DESCRIPTION', unfolded)

    def test_due_ics_stamps_the_time_the_file_is_made_not_the_on_day(self):
        sheet = self.write('envios.csv', 'destino,asunto,id_gmail,seguimiento\na@example.org,A,abc123,2026-01-10\n')
        out = self.ics(sheet, on='2026-02-01')[1]
        self.assertIn('\r\nDTSTAMP:20261215T093005Z\r\n', out)
        self.assertNotIn('20260201', out)
        stamp = M.utc_now()
        self.assertEqual((stamp.tzinfo, stamp.utcoffset()), (datetime.timezone.utc, datetime.timedelta(0)))

    def test_due_ics_uid_without_an_id_survives_a_new_follow_up_date_and_a_null_id_is_no_id(self):
        def uids(rows):
            sent = self.write('envios.json', json.dumps(rows))
            return [l for l in self.ics(sent, on='2026-12-31')[1].split('\r\n') if l.startswith(('UID:', 'DESC'))]

        row = {'to': 'a@example.org', 'subject': 'Padron 1910', 'date': '2026-12-01', 'followup': '2026-12-10'}
        first = uids([row])
        self.assertEqual(uids([dict(row, followup='2026-12-20')]), first)  # rescheduled: the same event
        self.assertEqual(uids([dict(row, date='01/12/2026')]), first)  # one day, two spellings
        self.assertNotEqual(uids([dict(row, date='2026-12-02')]), first)  # another mail
        nulls = uids([dict(row, id=None), dict(row, id=None, to='b@example.org')])
        self.assertEqual(len(set(nulls)), 2)
        self.assertEqual(nulls[0], first[0])  # a null id is the missing-id fallback, never UID:None
        self.assertFalse(any('None' in line for line in nulls))

    def test_a_csv_field_too_large_to_read_exits_2(self):
        sheet = self.write('envios.csv', 'destino,asunto\n' + TO + ',"' + 'x' * 140000 + '"\n')
        err = io.StringIO()
        with redirect_stderr(err):
            code = M.main(['check', '--to', TO, '--subject', 'Padron', '--sent', sheet])
        self.assertEqual(code, 2)
        self.assertIn('field larger than field limit', err.getvalue())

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
                {'id': 's2', 'to': 'f@example.org', 'subject': 'Sexta', 'date': '2026-12-04', 'reply': 'Recibida'},
                {'id': '', 'to': 'z@example.org', 'subject': 'Z', 'date': '2026-12-04'},
                {'id': 's4', 'to': 'b@example.org', 'subject': 'Otra', 'date': '2026-12-04'},
                {'id': 's5', 'to': 'd@example.org', 'subject': 'Quinta', 'date': '2026-12-04'}]
        inbox = [{'id': 'old', 'from': TO, 'subject': 'Solicitud', 'date': '2026-12-01'},
                 {'id': 'x', 'from': 'q@example.org', 'subject': 'Q', 'date': '2026-12-06', 'thread': ''},
                 {'id': 'subj', 'from': 'b@example.org', 'subject': 'Distinto', 'date': '2026-12-06'},
                 {'id': 'who', 'from': 'e@example.org', 'subject': 'Quinta', 'date': '2026-12-06'},
                 {'id': 'again', 'from': 'f@example.org', 'subject': 'Sexta', 'date': '2026-12-06'},
                 {'id': 'ok', 'from': TO, 'subject': 'Solicitud', 'date': '2026-12-05'}]
        code, rows = self.replies(sent, inbox)
        self.assertEqual((code, [(r[0], r[4]) for r in rows]), (0, [('s1', 'ok')]))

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

    @staticmethod
    def mail(mail_id, date, subject='Solicitud', **extra):
        return {'id': mail_id, 'to': TO, 'subject': subject, 'date': date, **extra}

    @staticmethod
    def answer(mail_id, date, subject='Re: Solicitud', **extra):
        return {'id': mail_id, 'from': TO, 'subject': subject, 'date': date, **extra}

    def test_a_reply_that_fits_two_requests_is_ambiguous_and_names_both(self):
        sent = [self.mail('s1', '2026-12-01'), self.mail('s2', '2026-12-04')]
        code, rows = self.replies(sent, [self.answer('r1', '2026-12-08')])
        self.assertEqual((code, rows), (0, [
            ['ambiguous', 's1', TO, 'Solicitud', '2026-12-08', 'r1', '2026-12-01'],
            ['ambiguous', 's2', TO, 'Solicitud', '2026-12-08', 'r1', '2026-12-04']]))

    def test_an_ambiguous_reply_is_explained_on_stderr_and_a_clear_one_is_not(self):
        inbox = self.write('i.json', json.dumps([self.answer('r1', '2026-12-08')]))
        both = [self.mail('s1', '2026-12-01'), self.mail('s2', '2026-12-04')]
        for sent, said in ((both, True), (both[:1], False)):
            err = io.StringIO()
            with redirect_stderr(err), redirect_stdout(io.StringIO()):
                M.main(['replies', '--sent', self.sent(sent), '--inbox', inbox])
            self.assertEqual('fit more than one request' in err.getvalue(), said)

    def test_an_addition_in_the_same_thread_is_another_request(self):
        sent = [self.mail('s1', '2026-12-01', thread='t1'), self.mail('s2', '2026-12-04', 'Otra partida', thread='t1')]
        inbox = [self.answer('r1', '2026-12-02', thread='t1'), self.answer('r2', '2026-12-08', thread='t1')]
        _, rows = self.replies(sent, inbox)
        self.assertEqual([r[0] for r in rows], ['s1', 'ambiguous', 'ambiguous'])
        self.assertEqual((rows[0][4], [(r[1], r[5]) for r in rows[1:]]), ('r1', [('s1', 'r2'), ('s2', 'r2')]))

    def test_an_answered_request_still_competes_for_the_reply(self):
        sent = [self.mail('s1', '2026-12-01', reply='Recibida'), self.mail('s2', '2026-12-04')]
        inbox = [self.answer('r1', '2026-12-08')]
        self.assertEqual([r[:2] for r in self.replies(sent, inbox)[1]], [['ambiguous', 's1'], ['ambiguous', 's2']])
        sent[1]['reply'] = 'Recibida'  # nothing left open: nothing to read
        self.assertEqual(self.replies(sent, inbox), (0, []))

    def test_a_same_day_reply_in_the_thread_or_on_the_subject_is_a_match(self):
        for extra in ({'thread': 't1'}, {}):
            with self.subTest(extra=extra):
                sent = [self.mail('s1', '2026-12-04', thread='t1')]
                _, rows = self.replies(sent, [self.answer('r1', '04/12/2026', **extra)])
                self.assertEqual([(r[0], r[4]) for r in rows], [('s1', 'r1')])

    def matched(self, sent_date, mail_date):
        """Is a mail of `mail_date` an answer to a request of `sent_date`, by thread or by subject?"""
        found = {bool(self.replies([self.mail('s1', sent_date, thread='t1')],
                                   [self.answer('r1', mail_date, **thread)])[1]) for thread in ({'thread': 't1'}, {})}
        self.assertEqual(len(found), 1, 'the thread and the subject disagree about the date')
        return found.pop()

    def test_same_day_explicit_timestamps_compare_as_instants(self):
        for sent, mail, answer in (
                ('2026-12-04T16:00:00+01:00', '2026-12-04T14:58:00Z', False),
                ('2026-12-04T16:00:00+01:00', '2026-12-04T15:01:00Z', True),
                # The calendar days at the two offsets can disagree in the opposite order to the instants.
                ('2026-12-05T00:30:00+02:00', '2026-12-04T23:00:00Z', True),
                ('2026-12-04T20:00:00-05:00', '2026-12-05T00:59:00Z', False),
                ('2026-12-04T20:00:00-05:00', '2026-12-05T01:01:00Z', True)):
            with self.subTest(sent=sent, mail=mail):
                self.assertEqual(self.matched(sent, mail), answer)

    def test_two_times_compare_at_the_precision_both_have(self):
        for sent, mail, answer in (
                ('2026-12-04T14:43:54+01:00', '2026-12-04T14:43+01:00', True),   # any second of 14:43
                ('2026-12-04T14:43:54+01:00', '2026-12-04T14:42+01:00', False),
                ('2026-12-04T14:43+01:00', '2026-12-04T14:43:05+01:00', True),
                ('2026-12-04T14:43+01:00', '2026-12-04T14:42:59+01:00', False),
                ('2026-12-04T16:00:00Z', '2026-12-04T16:00:00Z', True),          # an automatic answer
                ('2026-12-04T16:00:01Z', '2026-12-04T16:00:00Z', False),
                ('2026-12-04T16:00:00.250Z', '2026-12-04T16:00:00Z', True),
                ('2026-12-04T16:00:00.123456788Z', '2026-12-04T16:00:00.123456789Z', True),
                ('2026-12-04T16:00:00.123456789Z', '2026-12-04T16:00:00.123456788Z', False),
                ('2026-12-04T16:00:00.1234567891Z', '2026-12-04T16:00:00.1234567890Z', False),  # past nanoseconds
                ('2026-12-04T16:00:00.1234567890Z', '2026-12-04T16:00:00.1234567891Z', True),
                ('2026-12-04T16:00:00-0500', '2026-12-04T20:59:59Z', False),
                ('2026-12-04T16:00:00-0500', '2026-12-04T21:00:00Z', True),
                (' 2026-12-04T16:00:00Z ', '\t2026-12-04T15:59:59Z\n', False)):
            with self.subTest(sent=sent, mail=mail):
                self.assertEqual(self.matched(sent, mail), answer)

    def test_a_date_cell_is_read_as_its_day_and_its_instant(self):
        day = datetime.date(2026, 12, 4)
        for value, instant in (
                ('2026-12-04', ''), ('04/12/2026', ''), ('2026-12-04 16:00', ''), ('2026-12-04T16:00:00', ''),
                ('2026-12-04T16:00Z', '2026-12-04T16:00'),
                ('2026-12-04t16:00:30z', '2026-12-04T16:00:30'),
                ('2026-12-04 16:00:30 +0100', '2026-12-04T15:00:30'),
                ('2026-12-04T20:00:30-05:00', '2026-12-05T01:00:30'),
                ('2026-12-04 16:00:30.125+01:00', '2026-12-04T15:00:30.125'),
                ('2026-12-04T15:00:30.123456789Z', '2026-12-04T15:00:30.123456789'),
                ('Fri, 4 Dec 2026 16:00:30 +0100', '2026-12-04T15:00:30'),
                ('4 Dec 2026 16:00 GMT', '2026-12-04T16:00'),
                ('Fri, 04 Dec 2026 16:00:30 +0000 (UTC)', '2026-12-04T16:00:30'),
                ('Fri, 4 Dec 2026 16:00:30 -0000', '2026-12-04T16:00:30'),  # UTC, sent from an unknown zone
                ('Fri, 4 Dec 2026 16:00:30 -0500', '2026-12-04T21:00:30'),
                ('2026-12-04T16:00:30-0500', '2026-12-04T21:00:30'),
                ('Fri, 4 Dec 2026 16:00:30 +0100(CET)', '2026-12-04T15:00:30'),
                ('Fri, 4 Dec 2026 16:00:30\t+0100', '2026-12-04T15:00:30'),
                ('Fri,\r\n 4 Dec 2026 16:00:30 +0100 (a (b)) (c)', '2026-12-04T15:00:30'),
                ('Fri, 4 (d) Dec(m)2026 16:00:30 +0100', '2026-12-04T15:00:30'),
                ('Fri, 4 Dec 2026 16:00:30 +0100 (a \\) b)', '2026-12-04T15:00:30'),
                ('Fri (local), 4 Dec 2026 16:00:30 +0100', '2026-12-04T15:00:30'),
                (' \t2026-12-04T16:00:30Z \n', '2026-12-04T16:00:30'), (' 2026-12-04 ', ''),
                ('  Fri, 4 Dec 2026 16:00:30 +0100  ', '2026-12-04T15:00:30'),
                ('Fri, 4 Dec 2026 16:00:30 CET', ''), ('Fri, 4 Dec 2026 16:00:30', '')):
            with self.subTest(value=value):
                self.assertEqual(M.moment(value), (day, instant))

    def test_a_cell_that_is_no_date_has_neither_day_nor_instant(self):
        for value in (None, '', 'ayer', '2026-02-30T09:00Z', '2026-12-04T24:00Z', '2026-12-04T25:00Z',
                      '2026-12-04T15:60Z', '2026-12-04T15:00:60Z', '2026-12-04T15:00+00:60', '2026-12-04T15:00+24:00',
                      '2026-12-04T1\u0665:00Z', '0001-01-01T00:00+14:00', 'Fri, 30 Feb 2026 16:00:00 +0000',
                      'Fri, 4 Dec 2026 25:00:00 +0000', 'Fri, 4 Dec 2026 16:00:60 +0000', 'Fri, 4 Xyz 2026 16:00:00 +0000',
                      'Fri, 4 Dec 2026 16:00:00 +9900', 'Fri, 4 Dec 2026 16:00:00 +0060', 'Fri, 4 Dec 2026 16:00:00 -0060',
                      'Fri, 4 Dec 2026 16:00:00 +0100 x', 'Fri, 4 Dec 2026 16:00:00 +01000', 'x Fri, 4 Dec 2026 16:00:00 +0100',
                      'Fri, 4 Dec 2026 16:00:00 +0100 (a', 'Fri, 4 Dec 2026 16:00:00 +0100 a)',
                      'Fri, 4 Dec 2026 16:00:00 +0100 )a(', 'Fri, 4 Dec 2026 16:00:00 +0100 (a (b)',
                      'Mon, 1 Jan 0001 16:00:00 +0000', 'Fri, 4 Dec 0002 16:00:00 +0000',
                      'Fri, 4 Dec 0070 16:00:00 +0000', 'Fri, 4 Dec 0999 16:00:00 +0000', 'Fri, 4 Dec 26 16:00:00 +0000',
                      '2026-12-04T16:00Z (UTC)', '2026-12-04T16:00Z x'):
            with self.subTest(value=value):
                self.assertEqual(M.moment(value), (None, ''))
        self.assertEqual(M.moment('Wed, 1 Jan 1000 16:00:00 +0000'), (datetime.date(1000, 1, 1), '1000-01-01T16:00:00'))

    def test_a_sent_row_without_a_readable_date_can_still_be_answered(self):
        for date in (None, '', '  ', 'ayer'):
            for mail in ('2026-12-04', '2026-12-04 16:00', '2026-12-04T16:00:00Z', 'Fri, 4 Dec 2026 16:00:00 +0100'):
                with self.subTest(date=date, mail=mail):
                    self.assertTrue(self.matched(date, mail))
        undated = {'id': 's1', 'to': TO, 'subject': 'Solicitud'}
        self.assertEqual(len(self.replies([undated], [self.answer('r1', '2026-12-04T16:00:00Z')])[1]), 1)

    def test_a_mail_header_date_is_compared_with_a_sheet_timestamp(self):
        self.assertFalse(self.matched('2026-12-04T16:00:00Z', 'Fri, 4 Dec 2026 16:59:59 +0100'))
        self.assertTrue(self.matched('2026-12-04T16:00:00Z', 'Fri, 4 Dec 2026 17:00:00 +0100'))
        self.assertFalse(self.matched('2026-12-04T16:00:00Z', 'Fri, 4 Dec 2026 15:59:59 -0000'))
        self.assertTrue(self.matched('2026-12-04T16:00:00Z', 'Fri, 4 Dec 2026 16:00:00 -0000'))
        self.assertFalse(self.matched('2026-12-04T16:00:00Z', 'Fri (local), 4 Dec 2026 15:59:59 +0000'))

    def test_dates_without_two_instants_compare_by_day_with_one_day_of_margin(self):
        later, day_before, two_before = ('2026-12-04T16:00:00Z', '2026-12-04 16:00', '2026-12-04'), '03', '02'
        for sent in later:
            for mail in ('2026-12-{}T10:00:00+02:00', '2026-12-{} 10:00', '2026-12-{}'):
                plain = sent == '2026-12-04' and mail == '2026-12-{}'
                if sent.endswith('Z') and '+' in mail:
                    continue  # two instants
                with self.subTest(sent=sent, mail=mail):
                    self.assertEqual(self.matched(sent, mail.format(day_before)), not plain)
                    self.assertFalse(self.matched(sent, mail.format(two_before)))
                    self.assertTrue(self.matched(sent, mail.format('04')))
        self.assertTrue(self.matched('2026-12-04T16:00:00Z', 'sin fecha'))  # no day to compare

    def test_a_known_thread_blocks_a_request_in_another_thread_when_its_own_was_sent_later(self):
        for late, early, mail in (('2026-12-04T16:00:00Z', '2026-12-04T10:00:00Z', '2026-12-04T11:00:00Z'),
                                  ('2026-12-05', '2026-12-03', '2026-12-04')):
            for later in (self.mail('late', late, thread='t1'), self.mail('t1', late)):  # by its thread, by its id
                with self.subTest(late=late, later=later):
                    earlier, incoming = self.mail('early', early, thread='t2'), self.answer('r1', mail, thread='t1')
                    self.assertEqual(self.replies([later, earlier], [incoming])[1], [])
                    for sent, reply in (([later, earlier], incoming | {'thread': 'unknown'}),
                                        ([later, earlier | {'thread': ''}], incoming)):  # it may be the first mail of t1
                        self.assertEqual([(r[0], r[4]) for r in self.replies(sent, [reply])[1]], [('early', 'r1')])

    def test_the_sent_mail_in_a_thread_export_is_not_its_own_answer(self):
        for date in ('2026-12-04T16:00:00Z', '2026-12-04'):
            with self.subTest(date=date):
                sent = [self.mail('m1', date, thread='t1')]
                own = {'id': 'm1', 'from': 'yo@example.net', 'subject': 'Solicitud', 'date': date, 'thread': 't1'}
                self.assertEqual(self.replies(sent, [own])[1], [])
                # Folders that number their mail can give a real answer the same id.
                self.assertEqual([r[4] for r in self.replies(sent, [self.answer('m1', date, thread='t1')])[1]], ['m1'])
        nameless = {'id': '', 'from': 'otra@example.org', 'subject': 'Aviso', 'date': '2026-12-05', 'thread': 't1'}
        self.assertEqual(len(self.replies([self.mail('', '2026-12-04', thread='t1')], [nameless])[1]), 1)

    ME = 'yo@example.net'

    def copy_of(self, sent, **changes):
        """The sent mail as a thread export shows it."""
        return {k: sent.get(k, '') for k in ('id', 'subject', 'date', 'thread')} | {'from': f'Yo <{self.ME}>'} | changes

    def answered(self, sent, *inbox):
        return [(r[0], r[-1]) for r in self.replies(sent, list(inbox))[1]]

    def test_the_copy_of_a_sent_mail_answers_no_other_request_in_its_thread(self):
        for extra in ({}, {'account': self.ME}, {'from': f'Yo <{self.ME.upper()}>'}, {'account': 'trabajo'}):
            for later in ('Recordatorio', 'Solicitud'):
                with self.subTest(extra=extra, later=later):
                    sent = [self.mail('s1', '2026-12-04T16:00:00Z', thread='t', **extra),
                            self.mail('s2', '2026-12-04T16:30:00Z', later, thread='t', **extra)]
                    self.assertEqual(self.answered(sent, self.copy_of(sent[1])), [])
                    self.assertEqual(self.answered(sent[::-1], self.copy_of(sent[1])), [])
                    # An answer after the copy still counts.
                    reply = self.answer('r1', '2026-12-04T16:10:00Z', thread='t')
                    self.assertEqual(self.answered(sent, self.copy_of(sent[1]), reply), [('s1', 'r1')])

    def test_an_answer_from_a_colleague_with_the_id_of_the_sent_mail_is_kept(self):
        staff = {'from': 'staff@example.org', 'thread': 't'}
        for extra in ({}, {'account': self.ME}, {'account': 'trabajo'}):
            sent = [self.mail('1', '2026-12-04', thread='t', **extra)]
            for mail in (self.answer('1', '2026-12-05', **staff), self.answer('1', '2026-12-04', **staff),
                         self.answer('1', '2026-12-05', 'Solicitud', **staff)):
                with self.subTest(extra=extra, mail=mail):
                    self.assertEqual(self.answered(sent, mail), [('1', '1')])
        # The recorded account decides, even when all the rest is equal.
        sent = [self.mail('1', '2026-12-04', thread='t', account=self.ME)]
        self.assertEqual(self.answered(sent, self.copy_of(sent[0], **staff)), [('1', '1')])
        # An unrelated accountless sent row in another thread does not suppress a reply with the same local id.
        sent = [self.mail('s1', '2026-12-04', thread='t'),
                self.mail('1', '2026-12-05', 'Re: Solicitud', thread='u') | {'reply': '2026-12-05'}]
        self.assertEqual(self.answered(sent, self.answer('1', '2026-12-05', 'Re: Solicitud', **staff)), [('s1', '1')])
        # A sent row with no recorded thread still excludes its own outgoing copy from answering an earlier request.
        earlier = self.mail('s0', '2026-12-01', 'Otra', thread='t')
        unthreaded = self.mail('s1', '2026-12-04')
        self.assertEqual(self.answered([earlier, unthreaded], self.copy_of(unthreaded, thread='t')), [])

    def test_the_copy_of_a_mail_to_oneself_is_not_an_answer_when_the_sender_is_recorded(self):
        for date, column in (('2026-12-04', 'account'), ('2026-12-04T16:00:00Z', 'account'), ('2026-12-04', 'from')):
            with self.subTest(date=date, column=column):
                own = self.mail('s1', date, thread='t', **{column: self.ME}) | {'to': self.ME}
                self.assertEqual(self.answered([own], self.copy_of(own)), [])
                self.assertEqual(self.answered([own], self.copy_of(own, id='r1')), [('s1', 'r1')])  # another mail

    def test_without_an_account_the_dates_and_the_sender_tell_a_copy_from_an_answer(self):
        sent = self.mail('1', '2026-12-04T16:00:00Z', thread='t')
        for changes, answers in (({}, []), ({'subject': ' solicitud '}, []), ({'date': '2026-12-04'}, []), ({'date': ''}, []),
                                 ({'date': '2026-12-04T16:00:01Z'}, [('1', '1')]), ({'from': TO}, [('1', '1')]),
                                 ({'subject': 'Re: Solicitud'}, [('1', '1')])):
            with self.subTest(changes=changes):
                self.assertEqual(self.answered([sent], self.copy_of(sent, **changes)), answers)
        # Written before the sending, it is no copy: it may answer an earlier request of the thread.
        earlier = self.mail('s0', '2026-12-01T10:00:00Z', 'Otra', thread='t')
        self.assertEqual(self.answered([earlier, sent], self.copy_of(sent, date='2026-12-02T10:00:00Z')), [('s0', '1')])

    def test_spaces_around_an_id_do_not_hide_the_copy_of_a_sent_mail(self):
        for sent_id, mail_id in ((' s1 ', 's1'), ('s1', ' s1 '), (' s1', 's1\t')):
            for extra in ({}, {'account': self.ME}):
                with self.subTest(sent=sent_id, mail=mail_id, extra=extra):
                    sent = self.mail(sent_id, '2026-12-04', thread='t', **extra)
                    self.assertEqual(self.answered([sent], self.copy_of(sent, id=mail_id)), [])
        blank = self.mail(' ', '2026-12-04', thread='t', account=self.ME)  # no id on either side is no match
        self.assertEqual(len(self.answered([blank], self.copy_of(blank))), 1)

    def test_a_sheet_records_the_account_in_a_cuenta_or_account_column(self):
        inbox = self.write('i.csv', f'de,asunto,id,fecha,hilo\n{self.ME},Solicitud,s1,2026-12-04,t\n')
        for column in ('cuenta', 'account'):
            with self.subTest(column=column):
                sent = self.write('s.csv', f'destino,asunto,id_gmail,fecha,hilo,{column}\n'
                                           f'{self.ME},Solicitud,s1,2026-12-04,t,{self.ME}\n')
                self.assertEqual(run('replies', '--sent', sent, '--inbox', inbox), (0, ''))

    def test_an_answer_does_not_close_a_same_day_reminder_that_has_not_yet_been_sent(self):
        sent = [self.mail('s1', '2026-12-04T10:00:00Z', thread='t1'),
                self.mail('s2', '2026-12-04T16:00:00Z', thread='t1')]
        _, rows = self.replies(sent, [self.answer('r1', '2026-12-04T11:00:00Z', thread='t1')])
        self.assertEqual([(r[0], r[4]) for r in rows], [('s1', 'r1')])

    def test_a_reply_after_a_reminder_in_the_same_thread_answers_the_request_and_its_reminder(self):
        for first, reminder in (({'thread': 't1'}, {'thread': 't1'}), ({}, {'thread': 's1'})):
            for day in ('2026-12-14', '2026-12-15'):  # the day of the reminder, and the day after
                with self.subTest(first=first, day=day):
                    sent = [self.mail('s1', '2026-12-04', **first), self.mail('s2', '2026-12-14', 'Re: Solicitud', **reminder)]
                    _, rows = self.replies(sent, [self.answer('r1', day, thread=reminder['thread'])])
                    self.assertEqual([(r[0], r[4]) for r in rows], [('s1', 'r1'), ('s2', 'r1')])

    def test_a_single_request_with_no_id_and_no_thread_is_still_answered(self):
        _, rows = self.replies([self.mail('', '2026-12-04')], [self.answer('r1', '2026-12-05')])
        self.assertEqual([(r[0], r[4]) for r in rows], [('', 'r1')])

    def test_the_first_answer_in_the_inbox_is_the_one_listed(self):
        inbox = [self.answer('r1', '2026-12-05'), self.answer('r2', '2026-12-08')]
        self.assertEqual([r[4] for r in self.replies([self.mail('s1', '2026-12-04')], inbox)[1]], ['r1'])

    def test_a_reply_between_a_request_and_its_reminder_leaves_the_reminder_open(self):
        sent = [self.mail('s1', '2026-12-04', thread='t1'), self.mail('s2', '2026-12-14', thread='t1')]
        _, rows = self.replies(sent, [self.answer('r1', '2026-12-10', thread='t1')])
        self.assertEqual([(r[0], r[4]) for r in rows], [('s1', 'r1')])

    def test_the_topic_or_the_reference_tells_a_reminder_from_another_request(self):
        for label in ('topic', 'ref'):
            for one, two, subject, clear in (('Alfa', 'alfa', 'Recordatorio', True),  # same label, another subject
                                             ('Alfa', 'Beta', 'Solicitud', False),    # same subject, another label
                                             ('Alfa', '', 'Solicitud', True),         # a reminder with no label
                                             ('Alfa', '', 'Otra partida', False)):
                with self.subTest(label=label, one=one, two=two, subject=subject):
                    sent = [self.mail('s1', '2026-12-01', thread='t1', **{label: one}),
                            self.mail('s2', '2026-12-04', subject, thread='t1', **{label: two})]
                    _, rows = self.replies(sent, [self.answer('r1', '2026-12-08', thread='t1')])
                    self.assertEqual([r[0] for r in rows], ['s1', 's2'] if clear else ['ambiguous'] * 2)

    def test_the_thread_decides_between_requests_with_the_same_subject(self):
        sent = [self.mail('s1', '2026-12-01', thread='t1'), self.mail('s2', '2026-12-04', thread='t2')]
        _, rows = self.replies(sent, [self.answer('r1', '2026-12-08', thread='t1')])
        self.assertEqual([(r[0], r[4]) for r in rows], [('s1', 'r1')])
        del sent[1]['thread']  # its thread is not recorded: it may be a reminder in t1 or another request
        _, rows = self.replies(sent, [self.answer('r1', '2026-12-08', thread='t1')])
        self.assertEqual([r[:2] for r in rows], [['ambiguous', 's1'], ['ambiguous', 's2']])

    def test_a_reply_older_than_one_request_belongs_to_the_other(self):
        sent = [self.mail('s1', '2026-12-01'), self.mail('s2', '2026-12-04')]
        _, rows = self.replies(sent, [self.answer('r0', '2026-11-30'), self.answer('r1', '2026-12-03')])
        self.assertEqual([(r[0], r[4]) for r in rows], [('s1', 'r1')])
        _, rows = self.replies([self.mail('s1', '2026-12-04', thread='t1')], [self.answer('r0', '2026-12-03', thread='t1')])
        self.assertEqual(rows, [])  # nor in its own thread

    def test_empty_or_null_threads_link_no_requests_and_no_replies(self):
        for empty in ('', ' ', None):
            with self.subTest(empty=empty):
                sent = [self.mail(empty, '2026-12-01', thread=empty), self.mail(empty, '2026-12-04', thread=empty)]
                other = {'id': 'x', 'from': 'q@example.org', 'subject': 'Q', 'date': '2026-12-08', 'thread': empty}
                self.assertEqual(self.replies(sent, [other]), (0, []))
                _, rows = self.replies(sent, [self.answer('r1', '2026-12-08', thread=empty)])
                self.assertEqual([(r[0], r[6]) for r in rows], [('ambiguous', '2026-12-01'), ('ambiguous', '2026-12-04')])

    def render(self, text, *sets, fields=False):
        path = self.write('plantilla.txt', text)
        args = ['render', path] + [x for pair in sets for x in ('--set', pair)] + (['--fields'] if fields else [])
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
                self.assertEqual(M.main(['render', path] + sets), 0)
            self.assertTrue(filled.getvalue().startswith('Asunto: '), name)
            self.assertNotIn('{', filled.getvalue(), name)

    def test_a_quoted_display_name_with_a_comma_is_one_recipient(self):
        path = self.sent([{'id': 'm1', 'to': '"Archivo, Norte" <norte@example.org>', 'subject': 'Solicitud'}])
        self.assertEqual(M.addresses('"Archivo, Norte" <norte@example.org>; sur@example.net, "Sur; B" <b@example.net>'),
                         {'norte@example.org', 'sur@example.net', 'b@example.net'})
        code, out = self.check('"Archivo, Sur" <sur@other.example>', 'Solicitud', path)
        self.assertEqual((code, out), (0, ''))

    def test_a_record_without_a_subject_is_refused(self):
        for name, text in (('s.json', json.dumps([{'to': TO}])),
                           ('s.csv', 'destino,asunto\n%s\n' % TO)):
            with self.subTest(name=name):
                code, out = self.check(TO, 'Solicitud', self.write(name, text))
                self.assertEqual((code, out), (2, ''))

    def test_a_row_with_a_quote_in_the_subject_reads_back_as_eight_cells(self):
        code, out, _ = self.row('--subject', '"Solicitud', files=[self.sent([])])
        self.assertEqual(code, 0)
        sheet = self.write('sheet.tsv', 'fecha\tdestino\tasunto\tid_gmail\tcuenta\tseguimiento\trespuesta\tnota\n' + out)
        rows = M.read_sent(sheet)
        self.assertEqual((rows[0]['subject'], rows[0]['followup']), ('"Solicitud', '2026-12-14'))
        code, out, _ = self.row(files=[self.sent([])])
        self.assertEqual(out, '2026-12-04\t%s\tSolicitud\t\t\t2026-12-14\t\t\n' % TO)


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

    def test_domain_warning_cannot_hide_same_address_when_message_ids_are_missing(self):
        first = {'to': TO, 'subject': 'Request', 'topic': 'example'}
        second = dict(first, to='other@example.org')
        for items in ([first, second], [second, first]):
            self.assertEqual(self.chk(TO, 'New', '--topic', 'example', items=items)[0], 1)

    def test_same_topic_other_subject_is_blocked(self):
        code, out = self.chk(TO, 'Otra consulta', '--topic', 'padrones  Y quintas')
        self.assertEqual(code, 1)
        self.assertTrue(out.startswith('topic\tm1\t'))

    def test_same_topic_other_address_of_the_same_domain_only_warns(self):
        code, out, err = self.chk3('fondos@example.org', 'Otra', '--topic', 'padrones y quintas')
        self.assertEqual((code, out.split('\t')[0]), (0, 'topic?'))
        self.assertIn('does not block', err)

    def test_a_subdomain_is_another_domain(self):
        items = [dict(self.SENT[0], to='archivo@office.example.org')]
        code, out = self.chk('fondos@archive.office.example.org', 'Otra', '--topic', 'padrones y quintas', items=items)
        self.assertEqual((code, out), (0, ''))

    def test_same_topic_other_organisation_is_not_blocked(self):
        code, out = self.chk('archivo@other.example', 'Otra', '--topic', 'padrones y quintas')
        self.assertEqual((code, out), (0, ''))

    @patch.object(M, 'FREE_MAIL', {'mail.example'})
    def test_free_mail_domain_is_not_one_archive(self):
        items = [dict(self.SENT[0], to='ana@mail.example')]
        code, out = self.chk('luis@mail.example', 'Otra', '--topic', 'padrones y quintas', items=items)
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
                           'archivo@example.org\tPadrones\tTestamentos Villaejemplo\tR-1\t2026-12-05\tm9\n')
        code, out = run('check', '--to', 'fondos@example.org', '--subject', 'Y', '--sent', sheet,
                        '--topic', 'testamentos villaejemplo')
        self.assertEqual((code, out.split('\t')[0]), (0, 'topic?'))
        code, out = run('check', '--to', 'archivo@example.org', '--subject', 'Y', '--sent', sheet,
                        '--topic', 'testamentos villaejemplo')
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

if __name__ == '__main__':
    unittest.main()
