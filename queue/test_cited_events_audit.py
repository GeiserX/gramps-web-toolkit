import contextlib
import datetime as dt
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import gwt_queue as queue
import gwt_queue_audit as audit


NOW = dt.datetime(2031, 2, 3, 10, 15, tzinfo=dt.timezone.utc)


class CitedEventAuditTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        self.path = self.root / 'private-queue.tsv'
        self.cut = self.root / 'private-cut.json'
        rows = [dict.fromkeys(queue.COLUMNS, '') for _ in range(9)]
        for index, row in enumerate(rows, 1):
            row.update(id=f'q{index}', status='open', kind='search', person_label='invented homonym',
                       source='private-invented-archive', query='invented private note')
        rows[4]['kind'] = 'verify'
        rows[5]['status'] = 'claimed'
        queue.write_rows(self.path, rows, strict=True)
        self.data = {'version': 1, 'observed_at': '2031-02-03T10:10:00Z', 'valid_until': '2031-02-03T10:20:00Z',
                     'queue_sha256': hashlib.sha256(self.path.read_bytes()).hexdigest(), 'assignments': [
                         self.assignment(1, 'invented-marriage'), self.assignment(2, 'another-marriage'),
                         self.assignment(3, 'different-birth', kind='birth'), self.assignment(5, 'invented-marriage'),
                         self.assignment(6, 'invented-marriage'), self.assignment(7, 'invented-marriage', goal='verify-original'),
                         self.assignment(8, 'index-event'), self.assignment(9, 'disputed-event')], 'citations': [
                             self.event('invented-marriage'), self.event('index-event', 'index-only'),
                             self.event('disputed-event'), self.event('disputed-event', 'disputed')]}
        self.write_cut()

    @staticmethod
    def assignment(index, key, kind='marriage', goal='locate-original'):
        return {'id': f'q{index}', 'event_id': key, 'event_type': kind, 'goal': goal}

    @staticmethod
    def event(key, phase='original-read'):
        return {'event_id': key, 'event_type': 'marriage', 'phase': phase,
                'original_sha256': hashlib.sha256(key.encode()).hexdigest() if phase == 'original-read' else None}

    def write_cut(self):
        self.cut.write_text(json.dumps(self.data), encoding='utf-8')

    def cli(self, *extra, now=NOW):
        with (contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err,
              patch.object(queue, 'ready_pair_clock', return_value=now)):
            try:
                status = audit.main(['cited-events', '--queue', str(self.path), '--cut', str(self.cut), *extra])
            except SystemExit as failure:
                status = failure.code
        return status, out.getvalue(), err.getvalue()

    def test_one_exact_citation_flags_only_the_task_seeking_that_original(self):
        before = self.path.read_bytes(), self.path.stat().st_ino, self.cut.read_bytes()
        code, output, err = self.cli()
        self.assertEqual((code, err), (1, ''))
        got = json.loads(output)
        self.assertEqual(got, {'state': 'current', 'review_only': True, 'task_ids': ['q1'], 'counts': {
            'open_searches': 7, 'unmapped': 1, 'different_goal': 1, 'without_match': 4, 'possibly_already_cited': 1}})
        for private in ('invented-marriage', 'invented homonym', 'private-invented-archive', str(self.path),
                        self.data['citations'][0]['original_sha256']):
            self.assertNotIn(private, output + err)
        self.assertEqual((self.path.read_bytes(), self.path.stat().st_ino, self.cut.read_bytes()), before)
        self.assertFalse(Path(str(self.path) + '.lock').exists())

    def test_silence_without_match_is_not_proof_of_absence(self):
        self.data['citations'] = []
        self.write_cut()
        code, output, err = self.cli()
        self.assertEqual((code, err), (0, ''))
        self.assertEqual(json.loads(output)['task_ids'], [])
        self.assertEqual(json.loads(output)['counts']['without_match'], 5)

    def test_cut_cannot_be_reused_on_different_or_changed_queue(self):
        changed = self.path.read_bytes().replace(b'invented homonym', b'invented changed row', 1)
        self.path.write_bytes(changed)
        code, output, err = self.cli()
        self.assertEqual((code, err), (1, ''))
        self.assertEqual(json.loads(output), {'state': 'queue-changed', 'review_only': True,
                                              'task_ids': [], 'counts': None})
        self.assertEqual(self.path.read_bytes(), changed)

    def test_future_or_expired_cuts_emit_no_suggestions(self):
        for when in (NOW - dt.timedelta(minutes=6), NOW + dt.timedelta(minutes=5)):
            with self.subTest(now=when):
                code, output, err = self.cli(now=when)
                self.assertEqual((code, err), (1, ''))
                self.assertEqual(json.loads(output), {'state': 'expired-or-future', 'review_only': True,
                                                      'task_ids': [], 'counts': None})

    def test_ambiguous_assignments_and_absent_original_digest_fail_closed(self):
        self.data['assignments'].append(self.assignment(1, 'different-event'))
        self.write_cut()
        expected = (2, '', 'gwt-queue-audit cited-events: invalid or unreadable input\n')
        self.assertEqual(self.cli(), expected)
        self.data['assignments'].pop()
        self.data['citations'][0]['original_sha256'] = None
        self.write_cut()
        self.assertEqual(self.cli(), expected)

    def test_conflicting_event_types_in_either_input_invalidate_cut(self):
        expected = (2, '', 'gwt-queue-audit cited-events: invalid or unreadable input\n')
        conflict = {**self.event('invented-marriage', 'disputed'), 'event_type': 'birth'}
        self.data['citations'].append(conflict)
        self.write_cut()
        self.assertEqual(self.cli(), expected)
        self.data['citations'].pop()
        self.data['assignments'][2] = self.assignment(3, 'invented-marriage', kind='birth')
        self.write_cut()
        self.assertEqual(self.cli(), expected)
        self.data['assignments'][2] = self.assignment(3, 'different-birth', kind='birth')
        self.data['citations'][0]['event_type'] = 'birth'
        self.write_cut()
        self.assertEqual(self.cli(), expected)

    def test_distinct_event_ids_can_have_different_types_and_exact_matches(self):
        self.data['citations'].append({**self.event('different-birth'), 'event_type': 'birth'})
        self.write_cut()
        code, output, err = self.cli()
        self.assertEqual((code, err), (1, ''))
        self.assertEqual(json.loads(output)['task_ids'], ['q1', 'q3'])

    def test_private_text_never_echoed_by_parser_or_invalid_json(self):
        self.assertEqual(self.cli('--path=private-value-example'),
                         (2, '', 'gwt-queue-audit cited-events: invalid arguments\n'))
        raw = self.cut.read_text(encoding='utf-8')
        self.cut.write_text(raw[:-1] + ', "version": "private-value-example"}', encoding='utf-8')
        self.assertEqual(self.cli(), (2, '', 'gwt-queue-audit cited-events: invalid or unreadable input\n'))

    def test_even_pinned_queue_with_duplicate_ids_is_rejected(self):
        old = self.path.read_bytes()
        corrupt = old + old.splitlines(keepends=True)[1]
        self.path.write_bytes(corrupt)
        self.data['queue_sha256'] = hashlib.sha256(corrupt).hexdigest()
        self.write_cut()
        self.assertEqual(self.cli(), (2, '', 'gwt-queue-audit cited-events: invalid or unreadable input\n'))
