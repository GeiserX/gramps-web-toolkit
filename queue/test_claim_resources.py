import contextlib
import datetime as dt
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import gwt_queue as queue


class ClaimResourcesTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.path = self.root / 'queue.tsv'

    def run_cli(self, *args):
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
            code = queue.main(['--queue', str(self.path), *args])
        return code, out.getvalue(), err.getvalue()

    def seed(self, count):
        with (self.root / 'seed.jsonl').open('w', encoding='utf-8') as stream:
            for i in range(count):
                stream.write(json.dumps({'person': f'Fixture{i + 1}'}) + '\n')
        self.assertEqual(self.run_cli('add', '--jsonl', str(self.root / 'seed.jsonl'))[0], 0)

    def request(self, task, *keys, unit=None, **extra):
        path = self.root / (task + '.json')
        data = {'id': task, 'unit_key': unit or f'unit-{task}', 'resource_keys': keys, 'complete': True,
                'request_id': hashlib.sha256(task.encode()).hexdigest()[:32], **extra}
        path.write_text(json.dumps(data), encoding='utf-8')
        return path

    @staticmethod
    def args(path, lane='lane-a'):
        return ['claim', '--lane', lane, '--lease-minutes', '5', '--reserve-file', str(path)]

    @staticmethod
    def command(queue_path, *args):
        return [sys.executable, str(Path(queue.__file__).resolve()), '--queue', str(queue_path), *args]

    def test_joint_claim_is_exact_and_rejected_reservation_changes_no_rows(self):
        self.seed(3)
        first = self.request('q2', 'account-a', 'desk-a')
        other = self.request('q3', 'account-a', 'desk-b')
        same_unit = self.request('q1', 'account-b', unit='unit-q2')
        rc, out, err = self.run_cli(*self.args(first))
        self.assertEqual((rc, err, out.split('\t')[0]), (0, '', 'q2'))
        self.assertNotIn('account-a', out)
        self.assertNotIn('unit-q2', out)
        token = out.split('\t')[16]
        row = queue.read_seed_queue(self.path)[1]
        self.assertEqual((row['status'], row['tries'], row['token']), ('claimed', '1', token))
        checkpoint = self.path.read_bytes()
        self.assertEqual(self.run_cli(*self.args(other)), (1, '', ''))
        self.assertEqual(self.run_cli(*self.args(same_unit)), (1, '', ''))
        self.assertEqual(self.path.read_bytes(), checkpoint)
        self.assertEqual(self.run_cli('release', '--id', 'q2', '--token', token)[0], 0)
        self.assertEqual(queue.read_seed_queue(self.path)[1]['tries'], '0')
        self.assertEqual(self.run_cli(*self.args(other))[0], 0)

    def test_no_legacy_mixing_or_partial_resource_declaration(self):
        self.seed(3)
        path = self.request('q2', 'account-a', complete=False)
        self.assertEqual(self.run_cli(*self.args(path))[0], 2)
        path = self.request('q2', 'account-a', 'account-a')
        self.assertEqual(self.run_cli(*self.args(path))[0], 2)
        plain = path.read_text(encoding='utf-8')
        path.write_text(plain[:-1] + ', \"complete\": true}', encoding='utf-8')
        self.assertEqual(self.run_cli(*self.args(path))[0], 2)
        path = self.request('q2', 'account-a')
        _, line, _ = self.run_cli('claim', '--lane', 'plain')
        checkpoint = self.path.read_bytes()
        rc, out, err = self.run_cli(*self.args(path))
        self.assertEqual((rc, out), (2, ''))
        self.assertNotIn(str(path), err)
        self.assertEqual(self.path.read_bytes(), checkpoint)
        self.assertEqual(self.run_cli('release', '--id', 'q1', '--token', line.split('\t')[16])[0], 0)
        self.assertEqual(self.run_cli(*self.args(path))[0], 0)
        checkpoint = self.path.read_bytes()
        self.assertEqual(self.run_cli('claim', '--lane', 'plain')[0], 2)
        self.assertEqual(self.path.read_bytes(), checkpoint)

    def test_receipt_not_reported_when_replace_fails(self):
        self.seed(2)
        source = self.request('q2', 'account-z')
        orig = self.path.read_bytes()
        with patch.object(queue.os, 'replace', side_effect=OSError('simulated write error')):
            rc, out, err = self.run_cli(*self.args(source))
        self.assertEqual((rc, out), (2, ''))
        self.assertNotIn('simulated write error', err)
        self.assertEqual(self.path.read_bytes(), orig)
        self.assertEqual(self.run_cli(*self.args(source))[0], 0)

    def test_directory_sync_fault_recovers_exact_row_before_granting(self):
        self.seed(2)
        source = self.request('q2', 'account-private-marker')
        sync = queue.sync_queue_directory
        synced = []

        def fail_once(path):
            synced.append(path)
            if len(synced) == 1:
                raise OSError('injected post-replace failure')
            sync(path)

        with patch.object(queue, 'sync_queue_directory', side_effect=fail_once):
            rc, out, err = self.run_cli(*self.args(source))
        self.assertEqual((rc, err, len(synced)), (0, '', 2))
        row = queue.read_seed_queue(self.path)[1]
        self.assertEqual((row['token'], row['tries']), (out.split('\t')[16], '1'))
        self.assertNotIn('account-private-marker', out)

    def test_persistent_post_replace_fault_requires_explicit_matching_reconciliation(self):
        self.seed(2)
        source = self.request('q2', 'account-a')
        command = self.args(source)
        retry = 'gwt-queue: reservation outcome uncertain; reconcile before retry or use\n'
        with patch.object(queue, 'sync_queue_directory', side_effect=OSError('private detail')):
            self.assertEqual(self.run_cli(*command), (3, '', retry))
            self.assertEqual(self.run_cli(*command, '--reconcile-reservation'), (3, '', retry))
        row = queue.read_seed_queue(self.path)[1]
        self.assertEqual((row['status'], row['tries']), ('claimed', '1'))
        checkpoint = self.path.read_bytes(), self.path.stat().st_ino
        self.assertEqual(self.run_cli(*command), (3, '', retry))
        self.assertEqual(self.run_cli(*self.args(source, 'wrong-lane'), '--reconcile-reservation')[0:2], (2, ''))
        self.request('q2', 'account-b')  # same nonce, different declared resources
        self.assertEqual(self.run_cli(*command, '--reconcile-reservation')[0:2], (2, ''))
        self.request('q2', 'account-a')
        rc, out, err = self.run_cli(*command, '--reconcile-reservation')
        self.assertEqual((rc, err, out.split('\t')[16]), (0, '', row['token']))
        self.assertEqual((self.path.read_bytes(), self.path.stat().st_ino), checkpoint)

    def test_reconciliation_of_absent_reservation_never_claims_or_emits_identifier(self):
        self.seed(2)
        source = self.request('q2', 'account-a')
        before = self.path.read_bytes()
        self.assertEqual(self.run_cli(*self.args(source), '--reconcile-reservation'), (1, '', ''))
        self.assertEqual(self.path.read_bytes(), before)
        self.path.unlink()
        self.assertEqual(self.run_cli(*self.args(source), '--reconcile-reservation')[0:2], (3, ''))
        self.assertFalse(self.path.exists())

    def test_post_replace_readback_must_match_expected_state(self):
        self.seed(1)
        source = self.request('q1', 'account-a')
        read, sync = queue.read_seed_queue, queue.sync_queue_directory
        reads, syncs = [], []

        def altered_after_replace(path):
            rows = read(path)
            reads.append(True)
            if len(reads) > 1:
                rows[0]['note'] = 'invented differing readback'
            return rows

        def maybe_sync(path):
            syncs.append(True)
            if len(syncs) == 1:
                raise OSError('simulated post-replace failure')
            sync(path)

        with patch.object(queue, 'read_seed_queue', side_effect=altered_after_replace), \
                patch.object(queue, 'sync_queue_directory', side_effect=maybe_sync):
            self.assertEqual(self.run_cli(*self.args(source))[0:2], (3, ''))
        self.assertEqual((len(reads), len(syncs)), (2, 1))
        self.assertEqual(self.run_cli(*self.args(source), '--reconcile-reservation')[0], 0)

    def test_invalid_reservation_cli_does_not_reveal_argument_values(self):
        self.seed(2)
        source = self.request('q2', 'account-a')
        private_marker = 'invented-private-label'
        cases = [
            [*self.args(source), '--typo', private_marker],
            ['claim', '--lane', 'lane-a', '--reserve-f', str(source), '--typo', private_marker],
            ['claim', '--lane=lane-a', f'--reserve-f={source}', private_marker],
            ['claim', '--lane', 'lane-a', '--r', private_marker],
            ['--typo', private_marker, *self.args(source)],
            ['claim', '--lane', 'lane-a', '--lease-minutes', private_marker],
        ]
        before = self.path.read_bytes()
        for supplied in cases:
            with self.subTest(supplied=supplied):
                with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
                    with self.assertRaises(SystemExit) as error:
                        queue.main(['--queue', str(self.path), *supplied])
                self.assertEqual(error.exception.code, 2)
                self.assertEqual(out.getvalue(), '')
                self.assertIn('invalid reservation arguments', err.getvalue())
                self.assertNotIn(private_marker, err.getvalue())
                self.assertNotIn(str(self.path), err.getvalue())
                self.assertNotIn(str(source), err.getvalue())
                self.assertEqual(self.path.read_bytes(), before)

    def test_expired_owner_cannot_finish_or_renew_before_or_after_recovery(self):
        self.seed(2)
        src = self.request('q1', 'account-a')
        _, out, _ = self.run_cli(*self.args(src))
        token = out.split('\t')[16]
        rows = queue.read_seed_queue(self.path)
        rows[0]['lease_until'] = queue.utc_iso(dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=5))
        queue.write_rows(self.path, rows, strict=True)
        for args in (('done', '--result', 'hit'), ('renew', '--lease-minutes', '5'), ('release',)):
            self.assertEqual(self.run_cli(args[0], '--id', 'q1', '--token', token, *args[1:])[0], 2)
        other = self.request('q2', 'account-a')
        self.assertEqual(self.run_cli(*self.args(other))[0], 0)
        current = queue.read_seed_queue(self.path)
        self.assertEqual([(r['status'], r['tries']) for r in current], [('open', '1'), ('claimed', '1')])
        self.assertNotEqual(current[1]['token'], token)
        self.assertEqual(self.run_cli('done', '--id', 'q1', '--token', token, '--result', 'hit')[0], 2)
        keep = current[1]['token']
        self.assertEqual(self.run_cli('renew', '--id', 'q2', '--token', keep, '--lease-minutes', '11')[0], 2)
        self.assertEqual(self.run_cli('renew', '--id', 'q2', '--token', keep, '--lease-minutes', '5')[0], 0)
        self.assertEqual(self.run_cli('done', '--id', 'q2', '--token', keep, '--result', 'hit')[0], 0)

    def test_killed_worker_keeps_both_until_recovery(self):
        self.seed(2)
        one = self.request('q1', 'account-same')
        two = self.request('q2', 'account-same')
        worker = "import runpy,time; runpy.run_path(__import__('sys').argv.pop(1))['main'](); time.sleep(30)"
        command = self.command(self.path, *self.args(one))
        command[1:1] = ['-u', '-c', worker]
        with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as process:
            try:
                line = process.stdout.readline()
                self.assertTrue(line.startswith('q1\t'))
            finally:
                process.kill()
                process.communicate(timeout=5)
        token = line.split('\t')[16]
        self.assertEqual(self.run_cli(*self.args(two)), (1, '', ''))
        rows = queue.read_seed_queue(self.path)
        self.assertEqual((rows[0]['status'], rows[1]['status']), ('claimed', 'open'))
        rows[0]['lease_until'] = '2000-01-01T00:00:00Z'  # age only the synthetic lease
        queue.write_rows(self.path, rows, strict=True)
        self.assertEqual(self.run_cli(*self.args(two))[0], 0)
        self.assertEqual(self.run_cli('release', '--id', 'q1', '--token', token)[0], 2)

    def test_overlapping_active_declarations_are_not_silently_reconciled(self):
        self.seed(3)
        one = self.request('q1', 'account-a')
        two = self.request('q2', 'account-b')
        self.assertEqual(self.run_cli(*self.args(one))[0], 0)
        self.assertEqual(self.run_cli(*self.args(two))[0], 0)
        rows = queue.read_seed_queue(self.path)
        rows[1]['token'] = rows[0]['token']
        queue.write_rows(self.path, rows, strict=True)
        before = self.path.read_bytes()
        three = self.request('q3', 'account-c')
        self.assertEqual(self.run_cli(*self.args(three))[0:2], (2, ''))
        self.assertEqual(self.path.read_bytes(), before)

    def test_invalid_paired_expiry_never_reopens_or_mixes_claims(self):
        self.seed(2)
        one = self.request('q1', 'account-a')
        self.assertEqual(self.run_cli(*self.args(one))[0], 0)
        rows = queue.read_seed_queue(self.path)
        rows[0]['claimed_at'] = '2000-01-01T00:00:00Z'
        rows[0]['lease_until'] = 'invalid-time'
        queue.write_rows(self.path, rows, strict=True)
        before = self.path.read_bytes()
        two = self.request('q2', 'account-a')
        self.assertEqual(self.run_cli(*self.args(two))[0:2], (2, ''))
        self.assertEqual(self.run_cli('claim', '--lane', 'plain')[0:2], (2, ''))
        self.assertEqual(self.run_cli('renew', '--id', 'q1', '--token', rows[0]['token'],
                                      '--lease-minutes', '3')[0:2], (2, ''))
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(self.run_cli('stats')[0], 0)
        self.assertEqual(self.path.read_bytes(), before)

    def test_48_processes_share_12_resources_without_overlap(self):
        self.seed(48)
        children = []
        for i in range(48):
            path = self.request(f'q{i + 1}', f'account-{i % 12}')
            cmd = self.command(self.path, *self.args(path, f'lane-{i}'))
            children.append(subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True))
        try:
            results = [p.communicate(timeout=30) for p in children]
        finally:
            for p in children:
                if p.poll() is None:
                    p.kill()
                    p.communicate()
        self.assertEqual(sorted(p.returncode for p in children), [0] * 12 + [1] * 36)
        self.assertTrue(all(not err for _, err in results))
        live = [r for r in queue.read_seed_queue(self.path) if r['status'] == 'claimed']
        self.assertEqual(len(live), 12)
        self.assertEqual(len({r['id'] for r in live}), 12)
        self.assertEqual(len({r['token'] for r in live}), 12)
        keys = [str(i) for i in range(12)]
        expected = {hashlib.sha256(f'resource:account-{i}'.encode()).hexdigest() for i in keys}
        actual = [key for r in live for key in queue._held_resources(r['token'])[1] if key in expected]
        self.assertCountEqual(actual, expected)
        self.assertEqual(sum(int(r['tries']) for r in queue.read_seed_queue(self.path)), 12)
