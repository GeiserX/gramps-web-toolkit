from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from datetime import datetime, timezone
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from gwt_queue import main, ready_pair_report


def row(number, priority=50, state='ready', unit=None, deps=None, complete=True):
    return {'id': f'q{number}', 'priority': priority, 'state': state,
            'unit_key': f'unit-{number}' if unit is None else unit,
            'dependencies': [f'access-{number}'] if deps is None else deps, 'dependencies_complete': complete}


def cut(*rows):
    return {'schema_version': 1, 'observed_at': '2031-01-10T10:00:00Z',
            'valid_until': '2031-01-10T10:10:00Z', 'candidates': list(rows)}


class ReadyPairTest(unittest.TestCase):
    def setUp(self):
        clock = patch('gwt_queue.ready_pair_clock', return_value=datetime(2031, 1, 10, 10, 5, tzinfo=timezone.utc))
        clock.start()
        self.addCleanup(clock.stop)

    def test_pair_skips_shared_dependencies_and_counts_explicit_states(self):
        data = cut(row(7, 1000, 'unverified'), row(8, 999, 'blocked'), row(1, 90, deps=['access-a', 'venue-a']),
                   row(2, 80, deps=['venue-a', 'access-b']), row(3, 70), row(9, 998, 'closed'))
        before = deepcopy(data)
        self.assertEqual(ready_pair_report(data), {'primary': 'q1', 'backup': 'q3',
                         'counts': {'ready': 3, 'blocked': 1, 'unverified': 1, 'claimed': 0, 'closed': 1},
                         'snapshot_status': 'current', 'incomplete_ready': 0, 'incomplete_claimed': 0})
        self.assertEqual(data, before)

    def test_duplicate_unit_never_selected_as_backup_and_orders_ties_by_input(self):
        first = row(11, 70, unit='unit-shared', deps=['access-s'])
        other_id = row(2, 70, unit='unit-shared', deps=['access-s'])
        self.assertEqual(ready_pair_report(cut(first, other_id))['backup'], None)
        self.assertEqual(ready_pair_report(cut(first, other_id, row(3, 70)))['primary'], 'q11')
        self.assertEqual(ready_pair_report(cut(other_id, first, row(3, 70)))['primary'], 'q2')
        self.assertEqual(ready_pair_report(cut(first, other_id, row(3, 70)))['backup'], 'q3')

    def test_blocked_or_claimed_unit_holds_and_active_access_is_not_suggested(self):
        data = cut(row(1, 90, unit='unit-held', deps=['access-a']), row(2, 1, 'blocked', 'unit-held', ['access-a']),
                   row(3, 88, deps=['access-b','access-z']), row(4, 91, 'claimed', deps=['access-b']),
                   row(5, 8, deps=['access-a']), row(6, 7))
        report = ready_pair_report(data)
        self.assertEqual((report['primary'], report['backup']), ('q5', 'q6'))
        self.assertEqual((report['counts']['blocked'], report['counts']['claimed']), (1, 1))

    def test_no_ready_means_empty_selection(self):
        for data in (cut(), cut(row(1, state='blocked'), row(2, state='claimed'))):
            with self.subTest(data=data):
                report = ready_pair_report(data)
                self.assertIsNone(report['primary'])
                self.assertIsNone(report['backup'])

    def test_bad_or_conflicting_declarations_fail_without_echo(self):
        for bad in (None, {'schema_version': True, 'candidates': []}, {'schema_version': 2, 'candidates': []},
                    cut(row(1, True)), cut(row(1, 1001)), cut(row(1, state=['ready'])), cut(row(1, complete='true')),
                    cut(row(1, deps=[f'access-{i}' for i in range(65)])),
                    cut(row(1, deps=['unknown'])), cut(row(1, deps=['access-x','access-x'])),
                    cut(row(1), row(1)), cut(row(1, unit='unit-a'), row(2, unit='unit-a')),
                    cut(dict(row(1), id='SECRET')), cut(dict(row(1), note='SECRET'))):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, '^invalid or unreadable readiness snapshot$'):
                ready_pair_report(bad)

    def test_partial_empty_or_missing_dependency_declarations_are_ineligible_not_global_errors(self):
        partial = row(1, 100, deps=['collection-a'], complete=False)
        absent = row(2, 99)
        del absent['dependencies_complete']
        empty = row(3, 98, deps=[])
        missing = row(4, 97)
        del missing['dependencies']
        principal = row(5, 80)
        data = cut(partial, absent, empty, missing, principal)
        result = ready_pair_report(data)
        self.assertEqual((result['primary'], result['backup'], result['incomplete_ready']), ('q5', None, 4))
        data['candidates'].append(row(6, 70))
        self.assertEqual(ready_pair_report(data)['backup'], 'q6')

    def test_incomplete_claim_hides_both_recommendations(self):
        result = ready_pair_report(cut(row(1), row(2), row(3, state='claimed', complete=False)))
        self.assertIsNone(result['primary'])
        self.assertIsNone(result['backup'])
        self.assertEqual(result['incomplete_claimed'], 1)

    def test_declared_window_and_exclusive_expiry(self):
        data = cut(row(1), row(2))
        for hour, minute, second, status, selected in ((9, 59, 59, 'future', None), (10, 0, 0, 'current', 'q1'),
                                                        (10, 9, 59, 'current', 'q1'), (10, 10, 0, 'expired', None)):
            with self.subTest(status=status, hour=hour), patch('gwt_queue.ready_pair_clock',
                    return_value=datetime(2031, 1, 10, hour, minute, second, tzinfo=timezone.utc)):
                report = ready_pair_report(data)
                self.assertEqual((report['snapshot_status'], report['primary']), (status, selected))
                if not selected:
                    self.assertIsNone(report['backup'])
        for instant in ('2000-01-01T00:00:00Z', '2031-01-10T12:00:01Z', '2031-01-10T10:00:00Z',
                        '2031-02-30T10:05:00Z', '2031-01-10T10:10:00+00:00', '2031-01-10 10:10:00Z', None):
            with self.subTest(instant=instant), self.assertRaises(ValueError):
                ready_pair_report(dict(data, valid_until=instant))
        old = dict(data, observed_at='2000-01-01T00:00:00Z', valid_until='2000-01-01T00:10:00Z')
        expired = ready_pair_report(old)
        self.assertEqual((expired['snapshot_status'], expired['primary'], expired['backup']), ('expired', None, None))
        for key in ('observed_at', 'valid_until'):
            no_time = dict(data)
            del no_time[key]
            with self.assertRaises(ValueError):
                ready_pair_report(no_time)

    def test_cli_only_reads_snapshot_and_never_touches_queue(self):
        with tempfile.TemporaryDirectory() as tmp:
            snapshot, queue = (Path(tmp) / name for name in ('private-fixture.json', 'cola.tsv'))
            snapshot.write_text(json.dumps(cut(row(1, deps=['access-a']), row(2, deps=['access-b']))))
            queue.write_text('unrelated queue bytes')
            before = snapshot.read_bytes(), queue.read_bytes()
            with patch('gwt_queue.with_queue', side_effect=AssertionError('queue')), \
                 patch('socket.create_connection', side_effect=AssertionError('network')), \
                 redirect_stdout(StringIO()) as out:
                self.assertEqual(main(['--queue', str(queue), 'ready-pair', str(snapshot)]), 0)
            data = json.loads(out.getvalue())
            self.assertEqual((data['primary'], data['backup']), ('q1', 'q2'))
            self.assertNotIn('access-a', out.getvalue())
            self.assertNotIn('unit-1', out.getvalue())
            self.assertEqual((snapshot.read_bytes(), queue.read_bytes()), before)
            self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()), ['cola.tsv', 'private-fixture.json'])

    def test_parallel_preserves_priority_and_checks_all_selected_dependencies(self):
        data = cut(row(1, 100, deps=['access-a']), row(2, 95, deps=['access-b', 'venue-b']),
                   row(3, 90, deps=['venue-b']), row(10, 85, deps=['access-a']), row(9, 80, deps=['access-c']),
                   row(4, 80, deps=['access-d']), row(5, 75, deps=['access-e']),
                   row(6, 70, deps=['access-f']))
        before = deepcopy(data)
        report = ready_pair_report(data, parallel=5)
        self.assertEqual(report['suggested'], ['q1', 'q2', 'q9', 'q4', 'q5'])
        self.assertEqual(report['requested'], 5)
        self.assertNotIn('primary', report)
        self.assertNotIn('backup', report)
        self.assertEqual(data, before)
        self.assertEqual(ready_pair_report(data, parallel=1)['suggested'], ['q1'])

    def test_parallel_leaves_slots_empty_and_never_suggests_blocked_or_busy_access(self):
        data = cut(row(1, 100, unit='unit-a', deps=['access-a']),
                   row(2, 99, unit='unit-a', deps=['access-a']),
                   row(3, 98, deps=['access-b', 'access-c']), row(4, 97, 'claimed', deps=['access-c']),
                   row(5, 96, unit='unit-x', deps=['access-x']), row(6, 1, 'blocked', unit='unit-x', deps=['access-x']),
                   row(7, 95, deps=['access-y'], complete=False), row(8, 94, 'unverified'), row(9, 93))
        self.assertEqual(ready_pair_report(data, parallel=5)['suggested'], ['q1', 'q9'])
        data['candidates'].append(row(10, state='claimed', complete=False))
        self.assertEqual(ready_pair_report(data, parallel=5)['suggested'], [])
        for snapshot in (dict(cut(row(9)), valid_until='2031-01-10T10:05:00Z'),
                         dict(cut(row(9)), observed_at='2031-01-10T10:06:00Z')):
            self.assertEqual(ready_pair_report(snapshot, parallel=5)['suggested'], [])

    def test_parallel_cli_uses_only_declared_snapshot_no_network_or_queue(self):
        with tempfile.TemporaryDirectory() as tmp:
            snapshot, queue = (Path(tmp) / name for name in ('synthetic.json', 'cola.tsv'))
            snapshot.write_text(json.dumps(cut(*(row(i) for i in range(1, 8)))))
            queue.write_text('synthetic queue must not be read')
            before = snapshot.read_bytes(), queue.read_bytes()
            with patch('gwt_queue.with_queue', side_effect=AssertionError('queue')), \
                 patch('socket.create_connection', side_effect=AssertionError('network')), \
                 redirect_stdout(StringIO()) as out:
                self.assertEqual(main(['--queue', str(queue), 'ready-pair', str(snapshot), '--parallel', '5']), 0)
            self.assertEqual(json.loads(out.getvalue())['suggested'], ['q1', 'q2', 'q3', 'q4', 'q5'])
            self.assertNotIn('access-', out.getvalue())
            self.assertNotIn('unit-', out.getvalue())
            self.assertEqual((snapshot.read_bytes(), queue.read_bytes()), before)
            self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()), ['cola.tsv', 'synthetic.json'])
            for invalid in ('0', '6', 'invalid-secret'):
                with self.subTest(invalid=invalid), redirect_stderr(StringIO()) as err, \
                     redirect_stdout(StringIO()) as out, self.assertRaises(SystemExit) as exc:
                    main(['ready-pair', str(snapshot), '--parallel', invalid])
                self.assertEqual(exc.exception.code, 2)
                self.assertEqual(out.getvalue(), '')
                self.assertNotIn('invalid-secret', err.getvalue())
                self.assertNotIn(str(snapshot), err.getvalue())
        for invalid in (0, 6, True, '5'):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                ready_pair_report(cut(row(1)), parallel=invalid)

    def test_cli_rejects_duplicate_json_keys_and_unreadable_inputs_without_echo(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'private-fixture.json'
            good = json.dumps(cut(row(1))).encode()
            duplicate = good.replace(b'"schema_version": 1', b'"schema_version": 1, "schema_version": 1')
            for bad in (None, duplicate, b'{} trailing byte', b'\xff', b'[' * 2000 + b']' * 2000,
                        good + b' ' * (512 * 1024 + 1)):

                if bad is not None:
                    path.write_bytes(bad)
                with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as error:
                    self.assertEqual(main(['ready-pair', str(path)]), 2)
                self.assertEqual(out.getvalue(), '')
                self.assertEqual(error.getvalue().strip(), 'gwt-queue ready-pair: invalid or unreadable readiness snapshot')
            with redirect_stderr(StringIO()) as error, self.assertRaises(SystemExit) as exc:
                main(['ready-pair', str(path), '--unknown-secret'])
            self.assertEqual(exc.exception.code, 2)
            self.assertNotIn('--unknown-secret', error.getvalue())
            self.assertIn('ready-pair: invalid arguments', error.getvalue())
