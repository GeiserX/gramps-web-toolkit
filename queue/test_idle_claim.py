from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
import tempfile
import unittest

import gwt_queue as queue


class IdleClaimTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'cola.tsv'

    def run_cli(self, *args):
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()) as err:
            code = queue.main(['--queue', str(self.path), *args])
        return code, out.getvalue(), err.getvalue()

    def expired_claim(self):
        self.assertEqual(self.run_cli('add', '--person', 'synthetic', '--source', 'source-a')[0], 0)
        self.assertEqual(self.run_cli('claim', '--lane', 'worker-a')[0], 0)
        rows = queue.read_file(self.path)
        token = rows[0]['token']
        rows[0]['lease_until'] = '2000-01-01T10:00:00Z'
        queue.write_rows(self.path, rows)
        return token

    def test_missing_or_source_filtered_queue_is_not_created_or_replaced(self):
        self.assertEqual(self.run_cli('claim', '--lane', 'worker-a'), (1, '', ''))
        self.assertFalse(self.path.exists())
        self.assertEqual(self.run_cli('add', '--person', 'synthetic', '--source', 'source-a')[0], 0)
        before = self.path.read_bytes(), self.path.stat().st_ino
        self.assertEqual(self.run_cli('claim', '--lane', 'worker-a', '--source', 'source-b'), (1, '', ''))
        self.assertEqual((self.path.read_bytes(), self.path.stat().st_ino), before)

    def test_expiry_is_persisted_even_when_no_task_matches_filter_and_old_token_cannot_commit(self):
        old_token = self.expired_claim()
        self.assertEqual(self.run_cli('claim', '--lane', 'worker-b', '--source', 'source-b'), (1, '', ''))
        recovered = queue.read_file(self.path)[0]
        self.assertEqual((recovered['status'], recovered['token'], recovered['tries']), ('open', '', '1'))
        self.assertEqual(self.run_cli('claim', '--lane', 'worker-b', '--source', 'source-a')[0], 0)
        active = queue.read_file(self.path)[0]
        self.assertEqual((active['status'], active['lane'], active['tries']), ('claimed', 'worker-b', '2'))
        self.assertNotEqual(active['token'], old_token)
        before = self.path.read_bytes()
        self.assertEqual(self.run_cli('done', '--id', 'q1', '--token', old_token, '--result', 'hit')[0], 2)
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(self.run_cli('done', '--id', 'q1', '--token', active['token'], '--result', 'hit')[0], 0)

    def test_idle_claim_saves_expired_rows_that_park_at_try_limit(self):
        self.expired_claim()
        self.assertEqual(self.run_cli('--max-tries', '1', 'claim', '--lane', 'worker-b'), (1, '', ''))
        row = queue.read_file(self.path)[0]
        self.assertEqual((row['status'], row['token'], row['tries']), ('failed', '', '1'))
