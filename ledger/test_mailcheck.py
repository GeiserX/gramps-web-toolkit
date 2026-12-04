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


if __name__ == '__main__':
    unittest.main()
