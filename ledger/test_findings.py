"""Offline contract tests for gwt-ledger finding: every person id and name below is invented."""
import io
import os
from pathlib import Path
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

import gwt_ledger as L


class FindingTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ledger = Path(self.tmp.name) / 'buscado.tsv'
        self.findings = Path(self.tmp.name) / 'findings.tsv'
        self.states = Path(self.tmp.name) / 'findings-states.tsv'

    def cli(self, *args):
        out = io.StringIO()
        with redirect_stdout(out):
            code = L.main(['--ledger', str(self.ledger), '--findings', str(self.findings), *args])
        return code, out.getvalue()

    def add(self, person='xp-101', source='archivo-quarvan', text='acta de bautismo de 1881, folio 12',
            *extra):
        code, out = self.cli('finding', 'add', '--person', person, '--source', source,
                             '--finding', text, '--date', '2026-12-01', '--agent', 'ReaderA', *extra)
        self.assertEqual(code, 0)
        return out.strip()

    def list(self, *args):
        code, out = self.cli('finding', 'list', *args)
        self.assertEqual(code, 0)
        lines = out.splitlines()
        self.assertEqual(lines[0].split('\t'), list(L.FINDING_LIST_COLUMNS))
        return [dict(zip(L.FINDING_LIST_COLUMNS, l.split('\t'))) for l in lines[1:]]

    def test_a_finding_is_born_indicio_with_a_stable_id(self):
        fid = self.add()
        self.assertRegex(fid, r'^[0-9a-f]{16}$')
        self.assertEqual(fid, L.finding_id('xp-101', 'archivo-quarvan', 'acta de bautismo de 1881, folio 12'))
        rows = self.list()
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]['state'], rows[0]['person_key']), ('indicio', 'xp-101'))

    def test_a_repeat_add_is_refused(self):
        self.add()
        code, _ = self.cli('finding', 'add', '--person', 'xp-101', '--source', 'archivo-quarvan',
                           '--finding', 'acta de bautismo de 1881, folio 12')
        self.assertEqual(code, 2)

    def test_person_and_source_are_folded_like_slugs(self):
        fid = self.add(person='XP 101', source='Archivo Quarvan')
        code, _ = self.cli('finding', 'add', '--person', 'xp-101', '--source', 'archivo-quarvan',
                           '--finding', 'acta de bautismo de 1881, folio 12')
        self.assertEqual(code, 2)  # the folded twin is the same finding
        self.assertEqual(self.list()[0]['id'], fid)

    def test_descartado_needs_a_motivo(self):
        fid = self.add()
        with redirect_stderr(io.StringIO()):
            code, _ = self.cli('finding', 'set-estado', '--id', fid, '--estado', 'descartado')
        self.assertEqual(code, 2)
        self.assertEqual(self.list()[0]['state'], 'indicio')  # nothing appended

    def test_confirmado_needs_evidence(self):
        fid = self.add('xp-101', 'archivo-quarvan', 'acta de bautismo de 1881, folio 12', '--source-type', 'acta')
        with redirect_stderr(io.StringIO()):
            code, _ = self.cli('finding', 'set-estado', '--id', fid, '--estado', 'confirmado')
        self.assertEqual(code, 2)
        self.assertEqual(self.list()[0]['state'], 'indicio')

    def test_whitespace_is_neither_evidence_nor_a_reason(self):
        for state in ('confirmado', 'descartado'):
            with self.assertRaises(ValueError):
                L.finding_state_row('a123', state, ' \t ', '\n ', '2026-01-01', 'example')

    def test_the_last_state_row_speaks(self):
        fid = self.add('xp-101', 'archivo-quarvan', 'acta de bautismo de 1881, folio 12', '--source-type', 'acta')
        code, _ = self.cli('finding', 'set-estado', '--id', fid, '--estado', 'confirmado',
                           '--evidence', 'nota-inventada.txt', '--date', '2026-12-02')
        self.assertEqual(code, 0)
        code, _ = self.cli('finding', 'set-estado', '--id', fid, '--estado', 'descartado',
                           '--motivo', 'era otro Quarvan, homonimo sin relacion', '--date', '2026-12-03')
        self.assertEqual(code, 0)
        row = self.list()[0]
        self.assertEqual((row['state'], row['state_date']), ('descartado', '2026-12-03'))
        states = self.states.read_text(encoding='utf-8').splitlines()
        self.assertEqual(len(states), 4)  # header + indicio + confirmado + descartado: nothing rewritten

    def test_an_id_prefix_names_one_finding_only(self):
        fid = self.add('xp-101', 'archivo-quarvan', 'acta de bautismo de 1881, folio 12', '--source-type', 'acta')
        other = self.add(person='xp-102')
        with redirect_stderr(io.StringIO()):
            code, _ = self.cli('finding', 'set-estado', '--id', fid[:2], '--estado', 'confirmado',
                               '--evidence', 'x.txt')
        if fid[:2] == other[:2]:
            self.assertEqual(code, 2)  # ambiguous prefix refused
        code, _ = self.cli('finding', 'set-estado', '--id', fid[:8], '--estado', 'confirmado',
                           '--evidence', 'x.txt')
        self.assertEqual(code, 0)
        with redirect_stderr(io.StringIO()):
            code, _ = self.cli('finding', 'set-estado', '--id', 'zzzz', '--estado', 'indicio')
        self.assertEqual(code, 2)

    def test_an_ambiguous_prefix_is_refused(self):
        with patch.object(L, 'finding_id', side_effect=['aaaa1111bbbb2222', 'aaaa3333bbbb4444']):
            self.add('xp-101', 'archivo-quarvan', 'acta de bautismo de 1881, folio 12', '--source-type', 'acta')
            self.add('xp-102', 'archivo-quarvan', 'acta delmor, folio 7', '--source-type', 'acta')
        with redirect_stderr(io.StringIO()):
            code, _ = self.cli('finding', 'set-estado', '--id', 'aaaa', '--estado', 'confirmado',
                               '--evidence', 'x.txt')
        self.assertEqual(code, 2)
        code, _ = self.cli('finding', 'set-estado', '--id', 'aaaa1111', '--estado', 'confirmado',
                           '--evidence', 'x.txt')
        self.assertEqual(code, 0)

    def test_an_empty_or_tiny_id_is_refused(self):
        fid = self.add('xp-101', 'archivo-quarvan', 'acta de bautismo de 1881, folio 12', '--source-type', 'acta')
        for bad in ('', 'a', fid[:3]):
            with self.subTest(bad=bad), redirect_stderr(io.StringIO()):
                code, _ = self.cli('finding', 'set-estado', '--id', bad, '--estado', 'indicio')
            self.assertEqual(code, 2)
        code, _ = self.cli('finding', 'set-estado', '--id', fid[:4], '--estado', 'confirmado',
                           '--evidence', 'x.txt')
        self.assertEqual(code, 0)  # 4 characters is enough when the prefix names one finding
        states = self.states.read_text(encoding='utf-8').splitlines()
        self.assertEqual(len(states), 3)  # header + indicio + confirmado: the refused ids appended nothing

    def test_the_verification_queue_lists_indicios_without_evidence(self):
        queued = self.add(person='xp-101')
        seen = self.add('xp-102', 'archivo-quarvan', 'acta delmor, folio 7', '--source-type', 'acta')
        self.cli('finding', 'set-estado', '--id', seen, '--estado', 'confirmado',
                 '--evidence', 'nota-inventada.txt')
        self.add('xp-103', 'archivo-quarvan', 'arbol ajeno de los vexa', '--evidence', 'captura-inventada.png')
        rows = self.list('--estado', 'indicio', '--sin-evidencia')
        self.assertEqual([r['id'] for r in rows], [queued])

    def test_list_filters_by_person_and_estado(self):
        a = self.add(person='xp-101')
        b = self.add('xp-102', 'archivo-quarvan', 'acta delmor, folio 7', '--source-type', 'acta')
        self.cli('finding', 'set-estado', '--id', b, '--estado', 'confirmado', '--evidence', 'x.txt')
        self.assertEqual([r['id'] for r in self.list('--person', 'XP 101')], [a])
        self.assertEqual([r['id'] for r in self.list('--estado', 'confirmado')], [b])
        self.assertEqual(len(self.list()), 2)

    def test_confirmado_needs_a_primary_acta(self):
        for tipo in ('indice', 'arbol', 'texto'):
            with self.subTest(tipo=tipo):
                fid = self.add('xp-2' + tipo, 'archivo-quarvan', 'apunte ' + tipo, '--source-type', tipo)
                with redirect_stderr(io.StringIO()):
                    code, _ = self.cli('finding', 'set-estado', '--id', fid, '--estado', 'confirmado',
                                       '--evidence', 'x.txt')
                self.assertEqual(code, 2)
        fid = self.add('xp-250', 'archivo-quarvan', 'acta vexa, folio 3', '--source-type', 'acta')
        code, _ = self.cli('finding', 'set-estado', '--id', fid, '--estado', 'confirmado',
                           '--evidence', 'x.txt')
        self.assertEqual(code, 0)
        fid2 = self.add('xp-251', 'archivo-quarvan', 'anotacion suelta')  # no source_type: not known an acta
        with redirect_stderr(io.StringIO()):
            code, _ = self.cli('finding', 'set-estado', '--id', fid2, '--estado', 'confirmado',
                               '--evidence', 'x.txt')
        self.assertEqual(code, 2)
        states = self.states.read_text(encoding='utf-8').splitlines()
        self.assertEqual(len(states), 7)  # header + 5 indicios + 1 confirmado: every refusal appended nothing

    def test_a_finding_with_no_state_row_is_an_indicio(self):
        fid = self.add()
        self.states.unlink()  # a cut between the two writes: the finding has no state row at all
        self.assertEqual([r['id'] for r in self.list('--estado', 'indicio')], [fid])
        self.assertEqual([r['id'] for r in self.list('--estado', 'indicio', '--sin-evidencia')], [fid])
        self.assertEqual(self.list()[0]['state'], 'indicio')

    def test_list_shows_the_evidence_ref_of_the_last_state(self):
        queued = self.add(person='xp-101')
        seen = self.add('xp-102', 'archivo-quarvan', 'acta delmor, folio 7', '--source-type', 'acta',
                        '--evidence', 'captura-inventada.png')
        self.cli('finding', 'set-estado', '--id', seen, '--estado', 'confirmado',
                 '--evidence', 'nota-inventada.txt')
        rows = {r['id']: r for r in self.list()}
        self.assertEqual(rows[queued]['evidence'], '')
        self.assertEqual(rows[seen]['evidence'], 'nota-inventada.txt')  # the last state row speaks
        rows = {r['id']: r for r in self.list('--estado', 'confirmado')}
        self.assertEqual(rows[seen]['evidence'], 'nota-inventada.txt')

    def test_no_acta_audits_confirmations_without_a_primary_acta(self):
        good = self.add('xp-102', 'archivo-quarvan', 'acta delmor, folio 7', '--source-type', 'acta')
        self.cli('finding', 'set-estado', '--id', good, '--estado', 'confirmado',
                 '--evidence', 'nota-inventada.txt')
        loose = self.add('xp-103', 'archivo-quarvan', 'apunte de indice', '--source-type', 'indice')
        self.assertEqual([r['id'] for r in self.list('--no-acta')], [loose])
        self.assertEqual(self.list('--estado', 'confirmado', '--no-acta'), [])  # the guard keeps it empty
        with self.states.open('a', encoding='utf-8') as f:  # a states file from before the acta rule
            f.write('\t'.join([loose, 'confirmado', '2026-11-01', 'ReaderB', '', 'viejo.txt']) + '\n')
        rows = self.list('--estado', 'confirmado', '--no-acta')
        self.assertEqual([(r['id'], r['evidence']) for r in rows], [(loose, 'viejo.txt')])

    def test_source_type_is_stored(self):
        self.add('xp-101', 'archivo-quarvan', 'acta de bautismo de 1881, folio 12', '--source-type', 'acta')
        self.assertEqual(self.list()[0]['source_type'], 'acta')
        with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            self.cli('finding', 'add', '--person', 'xp-109', '--source', 's', '--finding', 't',
                     '--source-type', 'prensa')

    def test_an_add_cut_short_before_its_state_row_is_finished_by_the_retry(self):
        real = L.append_finding

        def fail_states(path, columns, row):
            if columns == L.FINDING_STATE_COLUMNS:
                raise PermissionError('invented: the states file is read-only')
            return real(path, columns, row)

        with patch.object(L, 'append_finding', side_effect=fail_states), redirect_stderr(io.StringIO()):
            code, _ = self.cli('finding', 'add', '--person', 'xp-120', '--source', 's', '--finding', 'f',
                               '--evidence', 'nota-1.txt', '--date', '2026-12-02')
        self.assertEqual(code, 2)
        fid = self.add('xp-120', 's', 'f', '--evidence', 'nota-1.txt')  # the retry writes the missing state
        rows = self.list()
        self.assertEqual([(r['id'], r['state'], r['evidence']) for r in rows], [(fid, 'indicio', 'nota-1.txt')])
        self.assertEqual(len(self.findings.read_text().splitlines()), 2)  # the finding is not written twice
        with redirect_stderr(io.StringIO()):
            self.assertEqual(self.cli('finding', 'add', '--person', 'xp-120', '--source', 's', '--finding', 'f')[0],
                             2)  # complete now: a third add is refused

    def test_add_and_set_estado_decide_under_one_lock(self):
        held, real_flock = [], L.fcntl.flock

        def flock(f, op):
            held.append(op)
            return real_flock(f, op)

        real_read = L.read_rows

        def read(path, columns=L.COLUMNS):
            reads.append(bool(held) and held[-1] == L.fcntl.LOCK_EX)
            return real_read(path, columns)

        for args in (('finding', 'add', '--person', 'xp-121', '--source', 's', '--finding', 'g'),
                     ('finding', 'set-estado', '--id', L.finding_id('xp-121', 's', 'g'), '--estado', 'indicio')):
            reads, held[:] = [], []
            with patch.object(L.fcntl, 'flock', side_effect=flock), patch.object(L, 'read_rows', side_effect=read):
                self.assertEqual(self.cli(*args)[0], 0)
            self.assertEqual(reads, [False, False, True, True], args)  # both files read again under the lock

    def test_findings_never_append_to_a_file_with_another_header(self):
        self.findings.write_text('\t'.join(L.COLUMNS) + '\n')  # a search lane named findings
        before = self.findings.read_bytes()
        with redirect_stderr(io.StringIO()):
            code, _ = self.cli('finding', 'add', '--person', 'xp-122', '--source', 's', '--finding', 'h')
        self.assertEqual(code, 2)
        self.assertEqual(self.findings.read_bytes(), before)
        self.assertFalse(self.states.exists())

    def test_lane_reads_leave_out_findings_files_but_keep_every_search_lane(self):
        lanes = Path(self.tmp.name) / 'lanes'
        lanes.mkdir()
        self.findings = lanes / 'findings.tsv'
        self.add()
        with patch.dict(os.environ, GWT_AGENT=''):
            code, _ = self.cli('--ledger-dir', str(lanes), 'add', '--person', 'xp-130', '--source', 'archivo-quarvan',
                               '--query', 'q', '--result', 'hit', '--agent', 'lane-a')
        self.assertEqual(code, 0)
        paths = L.ledger_paths(str(self.ledger), str(lanes))
        self.assertEqual([Path(p).name for p in paths], ['buscado.tsv', 'lane-a.tsv'])
        with redirect_stderr(io.StringIO()):
            self.assertIn('rows\t1\n', self.cli('--ledger-dir', str(lanes), 'stats')[1])

    def test_a_row_is_never_joined_to_a_last_line_with_no_newline(self):
        fid = self.add()
        for path in (self.findings, self.states):
            path.write_bytes(path.read_bytes().rstrip(b'\n'))
        other = self.add('xp-102', 'archivo-quarvan', 'acta de matrimonio de 1903')
        self.assertEqual([r['id'] for r in self.list()], [fid, other])
        self.assertEqual(self.cli('finding', 'set-estado', '--id', other, '--estado', 'descartado',
                                  '--motivo', 'otro folio')[0], 0)
        self.assertEqual({r['id']: r['state'] for r in self.list()}, {fid: 'indicio', other: 'descartado'})

    def test_a_source_or_finding_with_nothing_left_after_folding_is_refused(self):
        for source, text in (('---', 'acta de bautismo'), ('archivo-quarvan', '---'),
                             ('archivo-quarvan', ' '), ('archivo-quarvan', '\t\n')):
            with redirect_stderr(io.StringIO()):
                code, out = self.cli('finding', 'add', '--person', 'xp-103', '--source=' + source,
                                     '--finding=' + text)
            self.assertEqual((code, out), (2, ''), (source, text))
        self.assertFalse(self.findings.exists())

    def test_set_estado_waits_for_the_first_state_of_an_add_cut_short(self):
        real = L.append_finding

        def fail_states(path, columns, row):
            if columns == L.FINDING_STATE_COLUMNS:
                raise PermissionError('invented: the states file is read-only')
            return real(path, columns, row)

        with patch.object(L, 'append_finding', side_effect=fail_states), redirect_stderr(io.StringIO()):
            self.cli('finding', 'add', '--person', 'xp-123', '--source', 's', '--finding', 'acta',
                     '--source-type', 'acta', '--evidence', 'nota-1.txt')
        fid = L.finding_id('xp-123', 's', 'acta')
        err = io.StringIO()
        with redirect_stderr(err):
            code, _ = self.cli('finding', 'set-estado', '--id', fid, '--estado', 'confirmado', '--evidence', 'x.txt')
        self.assertEqual(code, 2)
        self.assertIn('run the same finding add again', err.getvalue())
        self.assertFalse(self.states.exists())
        self.add('xp-123', 's', 'acta', '--source-type', 'acta', '--evidence', 'nota-1.txt')
        self.assertEqual(self.cli('finding', 'set-estado', '--id', fid, '--estado', 'confirmado',
                                  '--evidence', 'x.txt')[0], 0)
        self.assertEqual([(r['state'], r['evidence']) for r in self.list()], [('confirmado', 'x.txt')])


if __name__ == '__main__':
    unittest.main()
