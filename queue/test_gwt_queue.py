import datetime, io, json, os, subprocess, sys, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gwt_queue as Q

CLI = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'gwt-queue')


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = Q.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class QueueTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.dir.name, 'cola.tsv')

    def tearDown(self):
        self.dir.cleanup()

    def add(self, *extra, person='Ana Velande Almarzo', kind='sweep', source='familysearch',
            query='ana velande 1850', priority=0):
        return run('--queue', self.path, 'add', '--person', person, '--label', person, '--kind', kind,
                   '--source', source, '--query', query, '--priority', str(priority), *extra)

    def rows(self):
        if not os.path.exists(self.path):
            return []
        with open(self.path) as f:
            lines = f.read().splitlines()
        return [dict(zip(Q.COLUMNS, l.split('\t'))) for l in lines[1:]]

    def tok(self, task_id):
        return next(r['token'] for r in self.rows() if r['id'] == task_id)

    def test_add_writes_header_and_one_row(self):
        code, out, _ = self.add()
        self.assertEqual(code, 0)
        r = self.rows()[0]
        self.assertEqual(r['id'], 'q1')
        self.assertEqual(r['person_key'], 'ana-velande-almarzo')
        self.assertEqual(r['status'], 'open')
        self.assertEqual(r['tries'], '0')

    def test_ids_increase(self):
        self.add(); self.add(person='Jose Dorvay', query='jose dorvay 1880')
        self.assertEqual([r['id'] for r in self.rows()], ['q1', 'q2'])

    def test_dedupe_skips_open_duplicate(self):
        self.add()
        code, out, _ = self.add('--dedupe')
        self.assertEqual(code, 0)
        self.assertEqual(len(self.rows()), 1)
        self.assertTrue(out.startswith('q1\t'))

    def test_dedupe_skips_a_search_already_done(self):
        self.add()
        run('--queue', self.path, 'claim', '--lane', 'l1')
        run('--queue', self.path, 'done', '--id', 'q1', '--token', self.tok('q1'), '--result', 'none')
        code, out, _ = self.add('--dedupe')
        self.assertEqual(code, 0)
        self.assertEqual(len(self.rows()), 1)
        self.assertTrue(out.startswith('q1\t'))

    def park(self, task_id='q1'):
        for _ in range(5):
            run('--queue', self.path, 'claim', '--lane', 'l1')
            run('--queue', self.path, 'fail', '--id', task_id, '--token', self.tok(task_id), '--backoff-minutes', '0')
        self.assertEqual(self.rows()[0]['status'], 'failed')

    def test_dedupe_skips_a_failed_task_unless_retry_failed(self):
        self.add()
        self.park()
        self.add('--dedupe')
        self.assertEqual(len(self.rows()), 1)
        code, out, _ = self.add('--dedupe', '--retry-failed')
        self.assertEqual(code, 0)
        self.assertEqual([r['status'] for r in self.rows()], ['failed', 'open'])

    def test_dedupe_hit_on_an_open_task_refreshes_note_and_priority(self):
        self.add('--note', 'first round', priority=10)
        self.add('--dedupe', '--note', 'second round', priority=90)
        rows = self.rows()
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]['note'], rows[0]['priority']), ('second round', '90'))

    def test_dedupe_hit_on_an_open_task_refreshes_the_query(self):
        self.add('--dedupe-key', 'i7:search:fs', query='Ana Velande 1850')
        self.add('--dedupe-key', 'i7:search:fs', '--dedupe', query='Ana Velande Almarzo 1850 Villa')
        self.assertEqual(self.rows()[0]['query'], 'ana velande almarzo 1850 villa')

    def test_dedupe_hit_without_priority_keeps_the_old_one(self):
        self.add(priority=10)
        run('--queue', self.path, 'add', '--person', 'Ana Velande Almarzo', '--kind', 'sweep', '--source',
            'familysearch', '--query', 'ana velande 1850', '--dedupe')
        self.assertEqual(self.rows()[0]['priority'], '10')

    def test_dedupe_key_ignores_the_query(self):
        self.add('--dedupe-key', 'i7:search:fs', query='Ana Velande 1850')
        self.add('--dedupe-key', 'i7:search:fs', '--dedupe', query='Ana Velande Almarzo 1850 Villa')
        rows = self.rows()
        self.assertEqual(len(rows), 1)
        self.add('--dedupe-key', 'i7:verify:fs', '--dedupe', query='Ana Velande 1850')
        self.assertEqual(len(self.rows()), 2)

    def test_jsonl_adds_a_batch_under_one_write(self):
        lines = (json.dumps({'person': 'I1', 'label': 'Ana', 'query': 'ana 1850', 'priority': 90,
                             'dedupe_key': 'i1:search:'}) + '\n\n'
                 + json.dumps({'person': 'I2', 'kind': 'verify', 'priority': 5}) + '\n')
        code, out, _ = self.jsonl(lines, '--dedupe')
        self.assertEqual(code, 0)
        self.assertEqual([l.split('\t')[0] for l in out.splitlines()], ['q1', 'q2'])
        code, out, _ = self.jsonl(lines, '--dedupe')
        self.assertEqual([l.split('\t')[0] for l in out.splitlines()], ['q1', 'q2'])
        self.assertEqual(len(self.rows()), 2)

    def test_jsonl_bad_line_writes_nothing(self):
        bad = json.dumps({'person': 'I1'}) + '\n' + json.dumps({'kind': 'search'}) + '\n'
        code, _, err = self.jsonl(bad)
        self.assertEqual(code, 2)
        self.assertIn('line 2', err)
        self.assertEqual(self.rows(), [])
        code, _, err = self.jsonl(json.dumps({'person': 'I1', 'next_at': 'tomorrow'}) + '\n')
        self.assertEqual(code, 2)

    def jsonl(self, text, *extra):
        old = sys.stdin
        sys.stdin = io.StringIO(text)
        try:
            return run('--queue', self.path, 'add', '--jsonl', '-', *extra)
        finally:
            sys.stdin = old

    def test_claim_takes_highest_priority_first(self):
        self.add(priority=10)
        self.add(person='Jose Dorvay', query='jose dorvay 1880', priority=100)
        code, out, _ = run('--queue', self.path, 'claim', '--lane', 'lane-2')
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith('q2\t'))
        r = self.rows()[1]
        self.assertEqual(r['status'], 'claimed')
        self.assertEqual(r['lane'], 'lane-2')
        self.assertEqual(r['tries'], '1')

    def test_claim_empty_exits_1(self):
        code, _, _ = run('--queue', self.path, 'claim', '--lane', 'l1')
        self.assertEqual(code, 1)

    def test_claim_skips_not_yet_due(self):
        future = (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=1)
                  ).strftime('%Y-%m-%dT%H:%M:%SZ')
        self.add('--next-at', future)
        code, _, _ = run('--queue', self.path, 'claim', '--lane', 'l1')
        self.assertEqual(code, 1)

    def test_claim_filters_by_kind_and_source(self):
        self.add(kind='search', source='gaceta', query='ana gaceta')
        code, _, _ = run('--queue', self.path, 'claim', '--lane', 'l1', '--kind', 'sweep')
        self.assertEqual(code, 1)
        code, out, _ = run('--queue', self.path, 'claim', '--lane', 'l1', '--source', 'Gaceta')
        self.assertEqual(code, 0)

    def test_two_lanes_never_get_the_same_task(self):
        self.add(); self.add(person='Jose Dorvay', query='jose dorvay 1880')
        code1, out1, _ = run('--queue', self.path, 'claim', '--lane', 'l1')
        code2, out2, _ = run('--queue', self.path, 'claim', '--lane', 'l2')
        self.assertEqual((code1, code2), (0, 0))
        self.assertNotEqual(out1.split('\t')[0], out2.split('\t')[0])

    def test_done_records_result_and_evidence(self):
        self.add()
        run('--queue', self.path, 'claim', '--lane', 'l1')
        code, _, _ = run('--queue', self.path, 'done', '--id', 'q1', '--token', self.tok('q1'), '--result', 'hit',
                         '--evidence', 'hits/ana.txt')
        self.assertEqual(code, 0)
        r = self.rows()[0]
        self.assertEqual(r['status'], 'done')
        self.assertEqual(r['result'], 'hit')
        self.assertEqual(r['evidence'], 'hits/ana.txt')
        self.assertTrue(r['done_at'])

    def test_done_twice_is_an_error(self):
        self.add()
        run('--queue', self.path, 'claim', '--lane', 'l1')
        run('--queue', self.path, 'done', '--id', 'q1', '--token', self.tok('q1'), '--result', 'none')
        code, _, err = run('--queue', self.path, 'done', '--id', 'q1', '--token', self.tok('q1'), '--result', 'none')
        self.assertEqual(code, 2)

    def test_fail_reopens_with_backoff_then_parks(self):
        self.add()
        for i in range(1, 6):
            run('--queue', self.path, 'claim', '--lane', 'l1')
            code, out, _ = run('--queue', self.path, 'fail', '--id', 'q1', '--token', self.tok('q1'), '--backoff-minutes', '0')
            self.assertEqual(code, 0)
        r = self.rows()[0]
        self.assertEqual(r['status'], 'failed')  # tries reached the default max of 5
        code, _, _ = run('--queue', self.path, 'claim', '--lane', 'l2')
        self.assertEqual(code, 1)  # a failed task is never claimed again

    def test_fail_backoff_grows_with_tries(self):
        self.add()
        run('--queue', self.path, 'claim', '--lane', 'l1')
        run('--queue', self.path, 'fail', '--id', 'q1', '--token', self.tok('q1'), '--backoff-minutes', '60')
        r = self.rows()[0]
        self.assertEqual(r['status'], 'open')
        gap = (Q.parse_iso(r['next_at']) - datetime.datetime.now(datetime.timezone.utc)).total_seconds()
        self.assertGreater(gap, 3500)  # ~60 minutes * 1 try, give or take the test's own seconds

    def test_release_returns_task_without_penalty(self):
        self.add()
        run('--queue', self.path, 'claim', '--lane', 'l1')
        code, _, _ = run('--queue', self.path, 'release', '--id', 'q1', '--token', self.tok('q1'))
        self.assertEqual(code, 0)
        r = self.rows()[0]
        self.assertEqual(r['status'], 'open')
        self.assertEqual(r['next_at'], '')
        self.assertEqual(r['tries'], '0')

    def test_repeated_release_never_parks_a_task(self):
        self.add()
        for _ in range(8):  # a paused gate: claim, release, claim, release ...
            run('--queue', self.path, 'claim', '--lane', 'l1')
            run('--queue', self.path, 'release', '--id', 'q1', '--token', self.tok('q1'))
        run('--queue', self.path, 'claim', '--lane', 'l1')
        run('--queue', self.path, 'fail', '--id', 'q1', '--token', self.tok('q1'))
        r = self.rows()[0]
        self.assertEqual(r['status'], 'open')
        self.assertEqual(r['tries'], '1')

    def test_stale_claim_reopens(self):
        self.add()
        run('--queue', self.path, 'claim', '--lane', 'dead-lane')
        self.age_claim('q1')  # its lease ran out; another lane picks the task up
        code, out, _ = run('--queue', self.path, 'claim', '--lane', 'l2')
        self.assertEqual(code, 0)
        self.assertEqual(self.rows()[0]['lane'], 'l2')
        self.assertEqual(self.rows()[0]['tries'], '2')  # the dead attempt kept its try

    def test_report_lists_due_waiting_failed(self):
        self.add(priority=100)
        self.add('--next-at', (datetime.datetime.now(datetime.timezone.utc)
                               + datetime.timedelta(hours=2)).strftime('%Y-%m-%dT%H:%M:%SZ'),
                 person='Jose Dorvay', query='jose dorvay 1880')
        code, out, _ = run('--queue', self.path, 'report')
        self.assertEqual(code, 0)
        self.assertIn('due\t1\t', out)
        self.assertIn('waiting\t1\t', out)
        self.assertIn('q1\t', out)

    def test_list_filters(self):
        self.add()
        self.add(person='Jose Dorvay', query='jose dorvay 1880')
        run('--queue', self.path, 'claim', '--lane', 'l1')
        code, out, _ = run('--queue', self.path, 'list', '--status', 'open')
        self.assertEqual(len([l for l in out.splitlines() if l]), 1)
        code, out, _ = run('--queue', self.path, 'list', '--person', 'josé dorvay')
        self.assertTrue(out.startswith('q2\t'))

    def test_stats_counts_open_work(self):
        self.add(); self.add(person='Jose Dorvay', query='jose dorvay 1880')
        run('--queue', self.path, 'claim', '--lane', 'l1')
        code, out, _ = run('--queue', self.path, 'stats')
        self.assertIn('status\tclaimed\t1', out)
        self.assertIn('status\topen\t1', out)

    def test_cli_entrypoint(self):
        p = subprocess.run([CLI, '--queue', self.path, 'add', '--person', 'Ana Velande',
                            '--kind', 'search', '--source', 'fs', '--query', 'ana'],
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 0)
        p = subprocess.run([CLI, '--queue', self.path, 'claim', '--lane', 'l1'],
                           capture_output=True, text=True)
        self.assertEqual(p.returncode, 0)
        self.assertTrue(p.stdout.startswith('q1\t'))

    # --- contract fixes found in review ---

    def age_claim(self, task_id, minutes=30):
        rows = self.rows()
        for r in rows:
            if r['id'] == task_id:
                r['lease_until'] = (datetime.datetime.now(datetime.timezone.utc)
                                    - datetime.timedelta(minutes=minutes)).strftime('%Y-%m-%dT%H:%M:%SZ')
        self.write_rows(rows)

    def write_rows(self, rows, extra=''):
        with open(self.path, 'w') as f:
            f.write('\t'.join(Q.COLUMNS) + '\n')
            for r in rows:
                f.write('\t'.join(r[c] for c in Q.COLUMNS) + '\n')
            f.write(extra)

    def test_old_worker_cannot_finish_a_task_reassigned_after_its_claim_went_stale(self):
        self.add()
        run('--queue', self.path, 'claim', '--lane', 'old')
        old_token = self.tok('q1')
        self.age_claim('q1')
        code, _, _ = run('--queue', self.path, 'claim', '--lane', 'new')
        self.assertEqual(code, 0)
        new_token = self.tok('q1')
        self.assertNotEqual(old_token, new_token)
        for cmd in (('done', '--result', 'hit'), ('fail',), ('release',)):
            code, _, err = run('--queue', self.path, cmd[0], '--id', 'q1', '--token', old_token, *cmd[1:])
            self.assertEqual(code, 2, cmd)
            self.assertIn('another claim', err)
        r = self.rows()[0]
        self.assertEqual((r['status'], r['lane'], r['token']), ('claimed', 'new', new_token))
        code, _, _ = run('--queue', self.path, 'done', '--id', 'q1', '--token', new_token, '--result', 'none')
        self.assertEqual(code, 0)

    def test_wrong_or_missing_token_is_refused(self):
        self.add()
        run('--queue', self.path, 'claim', '--lane', 'l1')
        code, _, err = run('--queue', self.path, 'done', '--id', 'q1', '--token', 'nope', '--result', 'none')
        self.assertEqual(code, 2)
        self.assertEqual(self.rows()[0]['status'], 'claimed')
        with self.assertRaises(SystemExit):
            run('--queue', self.path, 'done', '--id', 'q1', '--result', 'none')

    def test_fail_on_a_done_task_does_not_reopen_it(self):
        self.add()
        run('--queue', self.path, 'claim', '--lane', 'l1')
        token = self.tok('q1')
        run('--queue', self.path, 'done', '--id', 'q1', '--token', token, '--result', 'hit')
        before = self.rows()[0]
        code, _, err = run('--queue', self.path, 'fail', '--id', 'q1', '--token', token)
        self.assertEqual(code, 2)
        self.assertIn('not claimed', err)
        self.assertEqual(self.rows()[0], before)  # still done, result and done_at intact

    def test_done_needs_a_claimed_task(self):
        self.add()  # open, never claimed
        code, _, err = run('--queue', self.path, 'done', '--id', 'q1', '--token', 'x', '--result', 'none')
        self.assertEqual(code, 2)
        self.assertIn('not claimed', err)
        self.assertEqual(self.rows()[0]['status'], 'open')
        self.park()  # a parked task cannot be completed either
        code, _, _ = run('--queue', self.path, 'done', '--id', 'q1', '--token', 'x', '--result', 'none')
        self.assertEqual(code, 2)

    def test_write_is_atomic_and_leaves_no_temp_file(self):
        self.add()
        run('--queue', self.path, 'claim', '--lane', 'l1')
        left = sorted(os.listdir(self.dir.name))
        self.assertEqual(left, ['cola.tsv', 'cola.tsv.lock'])

    def test_crash_during_write_keeps_the_old_queue(self):
        self.add()
        with open(self.path) as f:
            before = f.read()
        real = os.replace

        def boom(src, dst):
            raise OSError('simulated crash before the rename')
        Q.os.replace = boom
        try:
            with self.assertRaises(OSError):
                self.add(person='Jose Dorvay', query='jose dorvay 1880')
        finally:
            Q.os.replace = real
        with open(self.path) as f:
            self.assertEqual(f.read(), before)  # old file whole, not truncated
        self.assertEqual(sorted(os.listdir(self.dir.name)), ['cola.tsv', 'cola.tsv.lock'])  # no temp file left
        code, _, _ = self.add(person='Jose Dorvay', query='jose dorvay 1880')  # and the queue still works
        self.assertEqual(code, 0)
        self.assertEqual(len(self.rows()), 2)

    def test_renew_keeps_a_long_claim_alive(self):
        self.add()
        run('--queue', self.path, 'claim', '--lane', 'slow', '--lease-minutes', '1')
        token = self.tok('q1')
        self.age_claim('q1', minutes=1)
        code, _, _ = run('--queue', self.path, 'renew', '--id', 'q1', '--token', token, '--lease-minutes', '60')
        self.assertEqual(code, 0)
        run('--queue', self.path, 'report')
        self.assertEqual(self.rows()[0]['status'], 'claimed')
        code, _, _ = run('--queue', self.path, 'done', '--id', 'q1', '--token', token, '--result', 'hit')
        self.assertEqual(code, 0)

    def test_report_never_revokes_a_claim_inside_its_lease(self):
        self.add()
        run('--queue', self.path, 'claim', '--lane', 'l1', '--lease-minutes', '600')
        rows = self.rows()
        rows[0]['claimed_at'] = '2000-01-01T00:00:00Z'  # an old claim, but its own lease still runs
        self.write_rows(rows)
        run('--queue', self.path, 'report'); run('--queue', self.path, 'stats')
        self.assertEqual(self.rows()[0]['status'], 'claimed')

    def test_a_task_that_kills_its_lane_parks_after_max_tries(self):
        self.add()
        for i in range(5):
            code, _, _ = run('--queue', self.path, 'claim', '--lane', 'l%d' % i)
            self.assertEqual(code, 0)
            self.age_claim('q1')
        run('--queue', self.path, 'report')
        self.assertEqual(self.rows()[0]['status'], 'failed')
        code, _, _ = run('--queue', self.path, 'claim', '--lane', 'l9')
        self.assertEqual(code, 1)

    def test_fail_backoff_counts_failures_not_releases(self):
        self.add()
        for _ in range(3):
            run('--queue', self.path, 'claim', '--lane', 'l1')
            run('--queue', self.path, 'release', '--id', 'q1', '--token', self.tok('q1'))
        run('--queue', self.path, 'claim', '--lane', 'l1')
        run('--queue', self.path, 'fail', '--id', 'q1', '--token', self.tok('q1'), '--backoff-minutes', '60')
        gap = (Q.parse_iso(self.rows()[0]['next_at']) - datetime.datetime.now(datetime.timezone.utc)).total_seconds()
        self.assertLess(gap, 3700)  # one failed attempt, not four claims

    def test_release_retry_after_holds_the_task_back(self):
        self.add()
        run('--queue', self.path, 'claim', '--lane', 'l1')
        run('--queue', self.path, 'release', '--id', 'q1', '--token', self.tok('q1'), '--retry-after', '10')
        code, _, _ = run('--queue', self.path, 'claim', '--lane', 'l1')
        self.assertEqual(code, 1)
        self.assertEqual(self.rows()[0]['tries'], '0')

    def test_times_without_a_zone_read_as_utc(self):
        self.add()
        for value in ('2000-01-01', '2000-01-01T10:00:00'):
            rows = self.rows()
            rows[0]['next_at'] = value
            self.write_rows(rows)
            for cmd in ('report', 'stats'):
                code, _, _ = run('--queue', self.path, cmd)
                self.assertEqual(code, 0)
            code, _, _ = run('--queue', self.path, 'claim', '--lane', 'l1')
            self.assertEqual(code, 0, value)
            run('--queue', self.path, 'release', '--id', 'q1', '--token', self.tok('q1'))

    def test_next_at_is_stored_in_utc_and_garbage_is_refused(self):
        self.add('--next-at', '2030-01-01T10:00:00+02:00')
        self.assertEqual(self.rows()[0]['next_at'], '2030-01-01T08:00:00Z')
        with self.assertRaises(SystemExit):
            self.add('--next-at', 'tomorrow', person='Jose Dorvay')
        self.assertEqual(len(self.rows()), 1)

    def test_blank_lines_and_bad_tries_do_not_break_the_queue(self):
        self.add()
        rows = self.rows()
        rows[0]['tries'] = 'x'
        self.write_rows(rows, extra='\n\n')
        code, out, _ = run('--queue', self.path, 'stats')
        self.assertIn('rows\t1', out)
        code, _, _ = run('--queue', self.path, 'claim', '--lane', 'l1')
        self.assertEqual(code, 0)
        code, _, _ = run('--queue', self.path, 'fail', '--id', 'q1', '--token', self.tok('q1'))
        self.assertEqual(code, 0)
        with open(self.path) as f:
            self.assertNotIn('\n\n', f.read())

    def test_equal_priority_goes_in_id_order_past_q9(self):
        for i in range(11):
            self.add(person='P%d' % i, query='q%d' % i)
        got = []
        for _ in range(11):
            code, out, _ = run('--queue', self.path, 'claim', '--lane', 'l1')
            got.append(out.split('\t')[0])
        self.assertEqual(got, ['q%d' % i for i in range(1, 12)])

    def test_printed_row_matches_the_stored_row(self):
        code, out, _ = self.add('--note', 'two\tcells\nand a line')
        stored = self.rows()[0]
        self.assertEqual(out.rstrip('\n').split('\t'), [stored[c] for c in Q.COLUMNS])
        self.assertEqual(stored['note'], 'two cells and a line')

    def test_retry_failed_still_skips_done_tasks(self):
        self.add()
        run('--queue', self.path, 'claim', '--lane', 'l1')
        run('--queue', self.path, 'done', '--id', 'q1', '--token', self.tok('q1'), '--result', 'none')
        self.add('--dedupe', '--retry-failed')
        self.assertEqual(len(self.rows()), 1)

    def test_a_done_task_keeps_its_final_note_on_a_dedupe_hit(self):
        self.add('--note', 'seeded')
        run('--queue', self.path, 'claim', '--lane', 'l1')
        run('--queue', self.path, 'done', '--id', 'q1', '--token', self.tok('q1'), '--result', 'hit',
            '--note', 'found the act')
        self.add('--dedupe', '--note', 'seeded again', priority=50)
        r = self.rows()[0]
        self.assertEqual((len(self.rows()), r['note'], r['priority']), (1, 'found the act', '0'))

    def test_a_blocked_or_denied_done_task_can_be_seeded_again(self):
        for result in ('blocked', 'denied'):
            self.path = os.path.join(self.dir.name, result + '.tsv')
            self.add()
            run('--queue', self.path, 'claim', '--lane', 'l1')
            run('--queue', self.path, 'done', '--id', 'q1', '--token', self.tok('q1'), '--result', result)
            code, out, _ = self.add('--dedupe')
            self.assertTrue(out.startswith('q2\t'), result)
            self.assertEqual([r['status'] for r in self.rows()], ['done', 'open'])

    def test_dedupe_tells_apart_names_in_other_scripts(self):
        # The queue normalizes like gwt-ledger, so a query in Cyrillic keeps its words and two names differ.
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'ledger'))
        import gwt_ledger
        for text in ('Иван Петров, 1880', 'Ørsted', 'Velándé, JOSÉ «Pepe»', 'snake_case'):
            self.assertEqual(Q.normalize(text), gwt_ledger.normalize(text), text)
        self.add(person='Ivan Petrov', query='Иван Петров 1880')
        self.assertEqual(self.rows()[0]['query'], 'иван петров 1880')
        code, out, _ = self.add('--dedupe', person='Ivan Petrov', query='Мария Сидорова 1880')
        self.assertTrue(out.startswith('q2\t'))
        code, out, _ = self.add('--dedupe', person='Ivan Petrov', query='ИВАН петров, 1880')
        self.assertTrue(out.startswith('q1\t'))
        self.assertEqual(len(self.rows()), 2)

    def test_lease_minutes_must_be_at_least_one(self):
        self.add()
        for bad in ('0', '-5'):
            with self.assertRaises(SystemExit):
                run('--queue', self.path, 'claim', '--lane', 'l1', '--lease-minutes', bad)
        self.assertEqual(self.rows()[0]['status'], 'open')

    def test_jsonl_with_a_non_string_next_at_exits_2(self):
        for value in (20300101, ['2030-01-01'], {'at': 1}):
            code, _, err = self.jsonl(json.dumps({'person': 'I1', 'next_at': value}) + '\n')
            self.assertEqual(code, 2, value)
            self.assertIn('line 1', err)
        self.assertEqual(self.rows(), [])

    def test_a_blank_first_line_does_not_turn_the_header_into_a_task(self):
        self.add()
        with open(self.path) as f:
            body = f.read()
        with open(self.path, 'w') as f:
            f.write('\n' + body)
        code, out, _ = run('--queue', self.path, 'stats')
        self.assertIn('rows\t1', out)
        code, out, _ = run('--queue', self.path, 'claim', '--lane', 'l1')
        self.assertTrue(out.startswith('q1\t'))

    def test_parallel_processes_never_share_a_task_across_atomic_replaces(self):
        # every write swaps the file's inode; the lock lives on a separate file, so claims still exclude each other
        for i in range(12):
            self.add(person='P%d' % i, query='q%d' % i)
        procs = [subprocess.Popen([CLI, '--queue', self.path, 'claim', '--lane', 'l%d' % n],
                                  stdout=subprocess.PIPE, text=True) for n in range(12)]
        ids = []
        for p in procs:
            out, _ = p.communicate()
            self.assertEqual(p.returncode, 0)
            ids.append(out.split('\t')[0])
        self.assertEqual(len(set(ids)), 12)
        self.assertEqual({r['status'] for r in self.rows()}, {'claimed'})


def _person(h, gid, first, sur, fam=None, events=()):
    return {'handle': h, 'gramps_id': gid, 'primary_name': {'first_name': first, 'surname_list': [{'surname': sur}]},
            'parent_family_list': [fam] if fam else [], 'event_ref_list': [{'ref': e} for e in events]}


class SeedTest(unittest.TestCase):
    def dump(self):
        ev = [{'handle': 'b1', 'type': 'Birth', 'date': {'dateval': [1, 1, 1850, False]}, 'place': 'pl1'},
              {'handle': 'd1', 'type': 'Death', 'date': {'dateval': [1, 1, 1900, False]}},
              {'handle': 'b2', 'type': 'Birth', 'date': {'dateval': [1, 1, 2000, False]}}]
        people = [_person('r', 'I0', 'Root', 'Zed', 'f0'),
                  _person('a', 'I1', 'Ann', 'Alfa', 'f1', ['b1', 'd1']),   # has parents: not a frontier
                  _person('b', 'I2', 'Bob', 'Beta', None, ['b1']),          # frontier, gen 1, born 1850
                  _person('c', 'I3', 'Cy', 'Gama', None, ['b2']),           # frontier, maybe alive: skipped
                  _person('g', 'I4', 'Gus', 'Delta', None, ['d1'])]         # frontier gen 2, dead
        fams = [{'handle': 'f0', 'father_handle': 'b', 'mother_handle': 'c'},
                {'handle': 'f1', 'father_handle': 'g'}]
        # Ann is Root's... keep the line: root -> f0 -> Bob and Cy; Ann is a stranger with parents
        return {'objects': {'people': people, 'families': fams, 'events': ev,
                            'places': [{'handle': 'pl1', 'name': {'value': 'Conan'}}]}}

    def test_frontier_lists_dead_parentless_ancestors_nearest_first(self):
        tasks = Q.frontier(self.dump(), 'I0', this_year=2026)
        self.assertEqual([t['person'] for t in tasks], ['I2'])
        self.assertEqual(tasks[0]['priority'], 95)
        self.assertEqual(tasks[0]['source'], 'Conan')
        self.assertIn('gen 1', tasks[0]['note'])

    def test_seed_omits_private_people_families_events_and_places(self):
        for group, index in [('people', 2), ('families', 0), ('events', 0)]:
            with self.subTest(group=group):
                d = self.dump()
                d['objects'][group][index]['private'] = True
                self.assertEqual(Q.frontier(d, 'I0', this_year=2026), [])
        d = self.dump()
        d['objects']['places'][0]['private'] = True
        task, = Q.frontier(d, 'I0', this_year=2026)
        self.assertEqual(task['source'], '')
        self.assertNotIn('Conan', task['query'])
        d['objects']['people'][2]['event_ref_list'][0]['private'] = True
        self.assertEqual(Q.frontier(d, 'I0', this_year=2026), [])
        d['objects']['people'][2]['private'] = True
        self.assertEqual([r['person'] for r in Q.frontier(d, 'I0', dead_from_gen=1)], ['I3'])

    def test_seed_follows_other_public_parent_families_without_exposing_hidden_links(self):
        d = self.dump()
        d['objects']['people'][0]['parent_family_list'].append('f1')
        d['objects']['people'][2]['parent_family_list'] = ['hidden']
        d['objects']['families'].append({'handle': 'hidden', 'private': True, 'father_handle': 'a'})
        self.assertEqual([t['person'] for t in Q.frontier(d, 'I0', this_year=2026)], ['I4'])

    def test_empty_public_family_is_a_gap_but_private_name_is_withheld(self):
        d = self.dump()
        p = d['objects']['people'][2]
        p['parent_family_list'] = ['empty']
        d['objects']['families'].append({'handle': 'empty'})
        self.assertEqual([t['person'] for t in Q.frontier(d, 'I0', this_year=2026)], ['I2'])
        p['primary_name']['private'] = True
        self.assertEqual(Q.frontier(d, 'I0', this_year=2026), [])

    def test_seed_requires_an_old_upper_bound_on_birth(self):
        d = self.dump()
        birth = d['objects']['events'][0]
        birth['type'] = {'string': 'Birth'}
        for modifier in (2, 3, 4, 5, 6, 7):
            with self.subTest(modifier=modifier):
                birth['date'] = {'modifier': modifier, 'dateval': [0, 0, 1920, False, 0, 0, 1930, False]}
                self.assertEqual(Q.frontier(d, 'I0', this_year=2026), [])
        birth['date'] = {'year': 1920}
        self.assertEqual([t['person'] for t in Q.frontier(d, 'I0', this_year=2026)], ['I2'])

    def test_dead_from_gen_is_opt_in(self):
        d = self.dump()
        d['objects']['events'] = [e for e in d['objects']['events'] if e['handle'] != 'b1']
        self.assertEqual(Q.frontier(d, 'I0', this_year=2026), [])
        self.assertEqual([t['person'] for t in Q.frontier(d, 'I0', this_year=2026, dead_from_gen=1)], ['I2', 'I3'])

    def test_unknown_root_is_an_error(self):
        with self.assertRaises(ValueError):
            Q.frontier(self.dump(), 'I9')

    def test_seed_command_is_idempotent(self):
        with tempfile.TemporaryDirectory() as d:
            dump, q = os.path.join(d, 'd.json'), os.path.join(d, 'cola.tsv')
            json.dump(self.dump(), open(dump, 'w'))
            code, out, _ = run('--queue', q, 'seed', dump, '--root', 'I0')
            self.assertEqual(code, 0)
            run('--queue', q, 'seed', dump, '--root', 'I0')
            self.assertEqual(len(open(q).read().strip().splitlines()), 2)  # header + 1 row


class SeedBooksTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.log = os.path.join(self.dir.name, 'libros.tsv')
        self.q = os.path.join(self.dir.name, 'cola.tsv')

    def tearDown(self):
        self.dir.cleanup()

    def write_log(self, text):
        with open(self.log, 'w', encoding='utf-8') as f:
            f.write('book\timage\tdate\tnote\tseen\tacts\tpriest\n')
            f.write(text)

    def test_least_recorded_book_claims_first(self):
        self.write_log(
            'libro-a\t10\t1905-03\tbautizos\t\tbautizo de ana\tcura uno\n'
            'libro-a\t11\t1905-04\tbautizos\t\t\t\n'
            'libro-a\t12\t1905-05\tbautizos\t\t\t\n'
            'libro-b\t3\t1910-01\t\t\t\t\n'
            'libro-b\t4\t1910-02\t\t\t\t\n')
        tasks = Q.book_tasks(self.log)
        self.assertEqual([tk['person'] for tk in tasks], ['libro-a', 'libro-b'])
        self.assertEqual(tasks[0]['priority'], 67)   # 2 of 3 views still without acts
        self.assertEqual(tasks[1]['priority'], 100)  # nothing recorded
        self.assertEqual(tasks[0]['kind'], 'sweep')
        self.assertEqual(tasks[0]['dedupe_key'], Q.book_key('libro-a', [11, 12]))
        self.assertIn('1/3 views with acts', tasks[0]['note'])
        self.assertIn('images 10..12', tasks[0]['note'])

    def test_a_fully_recorded_book_gets_no_task(self):
        self.write_log('libro-a\t10\t1905-03\t\t\tbautizo de ana\t\n')
        self.assertEqual(Q.book_tasks(self.log), [])

    def test_the_latest_row_of_an_image_wins(self):
        self.write_log(
            'libro-a\t10\t1905-03\t\t\t\t\n'
            'libro-a\t10\t1905-03\t\t\tbautizo de ana\t\n')
        self.assertEqual(Q.book_tasks(self.log), [])

    def test_a_line_without_book_or_a_bad_image_is_an_error(self):
        self.write_log('\t10\t1905-03\t\t\t\t\n')
        with self.assertRaises(ValueError):
            Q.book_tasks(self.log)
        self.write_log('libro-a\tdiez\t1905-03\t\t\t\t\n')
        with self.assertRaises(ValueError):
            Q.book_tasks(self.log)

    def test_a_missing_log_is_an_error(self):
        with self.assertRaises(ValueError):
            Q.book_tasks(os.path.join(self.dir.name, 'none.tsv'))

    def test_seed_books_command_queues_and_is_idempotent(self):
        self.write_log('libro-b\t3\t1910-01\t\t\t\t\nlibro-b\t4\t1910-02\t\t\t\t\n')
        code, out, _ = run('--queue', self.q, 'seed-books', '--log', self.log)
        self.assertEqual(code, 0)
        self.assertEqual(out, 'seed-books: open=1, claimed=0, done=0, failed=0, parked=0\n')
        run('--queue', self.q, 'seed-books', '--log', self.log)
        self.assertEqual(len(open(self.q).read().strip().splitlines()), 2)  # header + 1 row
        row = open(self.q).read().splitlines()[1].split('\t')
        self.assertEqual(row[1], 'libro-b')
        self.assertEqual(row[3], 'sweep')
        self.assertEqual(row[6], '100')

    def seed(self):
        self.assertEqual(run('--queue', self.q, 'seed-books', '--log', self.log)[0], 0)

    def claim(self):
        code, output, _ = run('--queue', self.q, 'claim', '--lane', 'ficticio')
        self.assertEqual(code, 0)
        fields = dict(zip(Q.COLUMNS, output.rstrip('\n').split('\t')))
        return fields['id'], fields['token']

    def test_seed_reopens_only_a_changed_pending_set_after_completion(self):
        self.write_log('tomo-tiza\t1\t1820\t\t\t\n')
        self.seed()
        tid, token = self.claim()
        code, _, _ = run('--queue', self.q, 'done', '--id', tid, '--token', token,
                         '--result', 'hit', '--evidence', 'imagen ficticia 1')
        self.assertEqual(code, 0)
        self.seed()
        self.assertEqual(len(Q.read_file(self.q)), 1)
        self.write_log('tomo-tiza\t1\t1820\t\t\tacto inventado\n'
                       'tomo-tiza\t2\t1820\t\t\t\n')
        self.seed()
        self.seed()
        rows = Q.read_file(self.q)
        self.assertEqual([(row['id'], row['status']) for row in rows], [(tid, 'done'), ('q2', 'open')])

    def test_seed_preserves_claim_and_does_not_merge_books_with_colons(self):
        self.write_log('tomo:tiza\t1\t1820\t\t\t\n')
        self.seed()
        self.claim()
        claimed = Q.read_file(self.q)[0]
        self.write_log('tomo:tiza\t2\t1820\t\t\t\n'
                       'tomo:miga\t2\t1820\t\t\t\n')
        self.seed()
        rows = Q.read_file(self.q)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0], claimed)
        self.assertEqual(rows[1]['person_label'], 'book tomo:miga')

    def test_seed_refreshes_legacy_open_row_under_same_id(self):
        run('--queue', self.q, 'add', '--person', 'tomo:tiza', '--dedupe-key', 'book:tomo:tiza')
        self.write_log('tomo:tiza\t2\t1820\t\t\t\n')
        self.seed()
        rows = Q.read_file(self.q)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['id'], 'q1')
        self.assertEqual(rows[0]['dedupe_key'], Q.book_key('tomo:tiza', [2]))

    def test_a_completed_1_8_key_still_covers_the_same_pending_set(self):
        run('--queue', self.q, 'add', '--person', 'libro-a', '--dedupe-key', 'book:libro-a:11-12')
        tid, token = self.claim()
        self.assertEqual(run('--queue', self.q, 'done', '--id', tid, '--token', token,
                             '--result', 'none', '--evidence', 'imagen ficticia')[0], 0)
        self.write_log('libro-a\t10\t1905\t\t\tacto inventado\t\n'
                       'libro-a\t11\t1905\t\t\t\t\n'
                       'libro-a\t12\t1905\t\t\t\t\n')
        self.seed()
        self.assertEqual(len(Q.read_file(self.q)), 1)
        self.write_log('libro-a\t11\t1905\t\t\t\t\n'
                       'libro-a\t12\t1905\t\t\t\t\n'
                       'libro-a\t13\t1905\t\t\t\t\n')
        self.seed()
        rows = Q.read_file(self.q)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1]['dedupe_key'], Q.book_key('libro-a', [11, 12, 13]))

    def test_a_live_1_8_key_blocks_a_duplicate_task(self):
        run('--queue', self.q, 'add', '--person', 'libro-a', '--dedupe-key', 'book:libro-a:11')
        self.write_log('libro-a\t11\t1905\t\t\t\t\n'
                       'libro-a\t12\t1905\t\t\t\t\n')
        self.seed()
        rows = Q.read_file(self.q)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['dedupe_key'], Q.book_key('libro-a', [11, 12]))

    def test_a_book_named_like_a_1_8_key_reads_as_itself(self):
        self.assertEqual(Q.legacy_book({'dedupe_key': 'book:tomo:12', 'person_label': 'book tomo:12'},
                                       {'tomo:12', 'tomo'}), 'tomo:12')
        self.assertEqual(Q.legacy_book('book:tomo:12', {'tomo:12'}), 'tomo:12')
        self.assertEqual(Q.legacy_book('book:tomo:12', {'tomo'}), 'tomo')
        self.assertEqual(Q.legacy_book('book:tomo:nota', {'tomo'}), 'tomo:nota')
        self.assertEqual(Q.legacy_book('book:tomo:h0123456789abcdef', {'tomo'}), 'tomo')
        self.assertEqual(Q._pending_sig([1, 2, 3, 7, 9, 10]), '1-3,7,9-10')

    def test_seed_does_not_rewrite_live_set_when_completed_set_reappears(self):
        old_log = 'tomo-tiza\t1\t1820\t\t\t\n'
        self.write_log(old_log)
        self.seed()
        tid, token = self.claim()
        self.assertEqual(run('--queue', self.q, 'done', '--id', tid, '--token', token,
                             '--result', 'hit', '--evidence', 'imagen ficticia 1')[0], 0)
        self.write_log('tomo-tiza\t1\t1820\t\t\tacto inventado\n'
                       'tomo-tiza\t2\t1820\t\t\t\n')
        self.seed()
        original = Q.read_file(self.q)
        self.write_log(old_log)
        self.seed()
        parked = dict(original[1], status='parked')
        self.assertEqual(Q.read_file(self.q), [original[0], parked])
        self.assertEqual(run('--queue', self.q, 'claim', '--lane', 'ficticio')[0], 1)
        self.seed()
        self.assertEqual(Q.read_file(self.q), [original[0], parked])
        self.assertNotEqual(original[0]['dedupe_key'], original[1]['dedupe_key'])
        # If the other task was already assigned, that lane keeps its reservation.
        Q.write_rows(self.q, original)
        self.claim()
        claimed = Q.read_file(self.q)
        self.seed()
        self.assertEqual(Q.read_file(self.q), claimed)

    def test_seed_books_only_prints_counts_and_preserves_claimed_fields(self):
        self.write_log('tomo-privado-inventado\t1\t1820\t\t\t\n')
        self.seed()
        self.claim()
        rows = Q.read_file(self.q)
        rows[0].update(source='fuente-ficticia-privada', evidence='evidencia-ficticia-privada',
                       note='nota-ficticia-privada', query='consulta-ficticia-privada')
        Q.write_rows(self.q, rows)
        with open(self.q, 'rb') as f:
            before = f.read()
        code, out, err = run('--queue', self.q, 'seed-books', '--log', self.log)
        self.assertEqual((code, out, err), (0, 'seed-books: open=0, claimed=1, done=0, failed=0, parked=0\n', ''))
        self.assertTrue(rows[0]['token'])
        with open(self.q, 'rb') as f:
            self.assertEqual(f.read(), before)
        self.write_log('tomo-privado-inventado\t2\t1820\t\t\t\n')
        self.assertEqual(run('--queue', self.q, 'seed-books', '--log', self.log), (code, out, err))
        with open(self.q, 'rb') as f:
            self.assertEqual(f.read(), before)

    def test_seed_parks_only_open_books_explicitly_seen_with_no_pending_images(self):
        self.write_log('tiza\t1\t1820\t\t\t\n'
                       'miga\t1\t1820\t\t\t\n'
                       'yeso\t1\t1820\t\t\t\n')
        self.seed()
        self.claim()  # miga sorts first and must keep its reservation
        before = {row['person_key']: row for row in Q.read_file(self.q)}
        self.write_log('tiza\t1\t1820\t\t\tacto ficticio\n'
                       'miga\t1\t1820\t\t\tacto ficticio\n')
        self.seed()
        after = {row['person_key']: row for row in Q.read_file(self.q)}
        self.assertEqual(after, dict(before, tiza=dict(before['tiza'], status='parked')))
        code, output, _ = run('--queue', self.q, 'claim', '--lane', 'otra-lane')
        self.assertEqual(code, 0)
        self.assertEqual(output.split('\t')[0], before['yeso']['id'])
        self.assertEqual(run('--queue', self.q, 'claim', '--lane', 'otra-lane')[0], 1)

    def test_seed_reopens_system_parked_exact_row_not_a_real_failure(self):
        pending = 'tiza\t1\t1820\t\t\t\n'
        self.write_log(pending)
        self.seed()
        original = Q.read_file(self.q)
        self.write_log('tiza\t1\t1820\t\t\tacto ficticio\n')
        self.seed()
        self.assertEqual(Q.read_file(self.q), [dict(original[0], status='parked')])
        self.write_log(pending)
        self.seed()
        self.assertEqual(Q.read_file(self.q), original)
        self.seed()
        self.assertEqual(Q.read_file(self.q), original)
        Q.write_rows(self.q, [dict(original[0], status='failed', tries='5')])
        self.seed()
        self.assertEqual(Q.read_file(self.q), [dict(original[0], status='failed', tries='5')])
        mixed = [dict(original[0], status='failed', tries='5'), dict(original[0], id='q2', status='parked')]
        Q.write_rows(self.q, mixed)
        self.seed()
        self.assertEqual(Q.read_file(self.q), mixed)

    def test_seed_books_errors_omit_input_cell_and_path(self):
        for log, expected in ((self.log, 'line 2: image is not a number'),
                              (os.path.join(self.dir.name, 'ruta-ficticia-privada'), 'cannot read the books log')):
            self.write_log('tiza\tcelda-ficticia-privada\t1820\t\t\t\n')
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err), self.assertRaises(SystemExit) as cm:
                Q.main(['--queue', self.q, 'seed-books', '--log', log])
            self.assertEqual(cm.exception.code, 2)
            self.assertFalse(out.getvalue())
            self.assertTrue(err.getvalue().endswith(f'seed-books: {expected}\n'))
            self.assertNotIn('celda-ficticia-privada', err.getvalue())
            self.assertNotIn(self.dir.name, err.getvalue())
            self.assertFalse(os.path.exists(self.q))

    def test_failed_set_parks_other_open_set_and_does_not_retry(self):
        initial = 'tiza\t1\t1820\t\t\t\n'
        other = 'tiza\t2\t1820\t\t\t\n'
        self.write_log(initial)
        self.seed()
        for attempt in range(5):
            tid, token = self.claim()
            code = run('--queue', self.q, 'fail', '--id', tid, '--token', token,
                       '--backoff-minutes', '0')[0]
            self.assertEqual(code, 0)
        failed = Q.read_file(self.q)[0]
        self.assertEqual((failed['status'], failed['tries']), ('failed', '5'))
        self.write_log(other)
        self.seed()
        changing = Q.read_file(self.q)[1]
        self.write_log(initial)
        self.seed()
        self.assertEqual(Q.read_file(self.q), [failed, dict(changing, status='parked')])
        self.assertEqual(run('--queue', self.q, 'claim', '--lane', 'ficticio')[0], 1)
        self.write_log(other)
        self.seed()
        self.assertEqual(Q.read_file(self.q), [failed, changing])

    def test_book_log_requires_canonical_header_before_any_write(self):
        self.write_log('tiza\t1\t1820\t\t\t\n')
        self.seed()
        with open(self.q, 'rb') as f:
            before = f.read()
        with open(self.log, 'w', encoding='utf-8') as f:
            f.write('book\timage\tdate\tnote\tacts\tseen\tpriest\n'
                    'tiza\t1\t1820\t\t\tvalor-ficticio-seen\t\n')
        self.assert_seed_error('invalid books log header')
        with open(self.q, 'rb') as f:
            self.assertEqual(f.read(), before)

    def assert_seed_error(self, expected):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err), self.assertRaises(SystemExit) as cm:
            Q.main(['--queue', self.q, 'seed-books', '--log', self.log])
        self.assertEqual(cm.exception.code, 2)
        self.assertEqual(out.getvalue(), '')
        self.assertTrue(err.getvalue().endswith(f'seed-books: {expected}\n'))
        self.assertNotIn(self.dir.name, err.getvalue())
        self.assertNotIn('valor-ficticio-seen', err.getvalue())
        self.assertNotIn('Traceback', err.getvalue())

    def test_queue_errors_hide_paths_and_do_not_print_success_counts(self):
        from unittest.mock import patch
        self.write_log('tiza\t1\t1820\t\t\t\n')
        self.seed()
        with open(self.q, 'rb') as f:
            before = f.read()
        self.write_log('tiza\t2\t1820\t\t\t\n')
        with patch.object(Q, 'write_rows', side_effect=OSError(13, 'synthetic', self.q)):
            self.assert_seed_error('cannot access queue state')
        with open(self.q, 'rb') as f:
            self.assertEqual(f.read(), before)
        with open(self.q, 'wb') as f:
            f.write(bytes([255]))
        self.assert_seed_error('cannot access queue state')
        with open(self.q, 'rb') as f:
            self.assertEqual(f.read(), bytes([255]))

    def test_seed_rejects_source_as_destination_and_non_queue_headers(self):
        self.write_log('tiza\t1\t1820\t\tvalor-ficticio-seen\t\t\n')
        with open(self.log, 'rb') as f:
            before = f.read()
        dest = self.q
        alias = dest + '.alias'
        os.symlink(self.log, alias)
        with open(dest, 'wb') as f:
            f.write(before)
        for test_path in (self.log, alias, dest):
            self.q = test_path
            self.assert_seed_error('cannot access queue state')
            with open(self.log, 'rb') as f:
                self.assertEqual(f.read(), before)
            with open(test_path, 'rb') as f:
                self.assertEqual(f.read(), before)
        self.assertTrue(os.path.islink(alias))
        self.q = dest
        foreign = ('\t'.join(('not-a-queue', *Q.COLUMNS[1:])) + '\n').encode('utf-8')
        with open(dest, 'wb') as f:
            f.write(foreign)
        self.assert_seed_error('cannot access queue state')
        with open(dest, 'rb') as f:
            self.assertEqual(f.read(), foreign)
        Q.write_rows(dest, [])
        with self.assertRaisesRegex(ValueError, 'overlapping'):
            Q.check_seed_files(dest, dest)

    def test_seed_reconciles_live_rows_across_formats_and_refuses_two_claims(self):
        run('--queue', self.q, 'add', '--person', 'tiza', '--dedupe-key', 'book:tiza')
        self.claim()
        run('--queue', self.q, 'add', '--person', 'tiza', '--dedupe-key', Q.book_key('tiza', [1]))
        initial = Q.read_file(self.q)
        self.write_log('tiza\t2\t1820\t\t\t\n')
        self.seed()
        self.assertEqual(Q.read_file(self.q), [initial[0], dict(initial[1], status='parked')])
        self.assertEqual(run('--queue', self.q, 'claim', '--lane', 'second')[0], 1)
        Q.write_rows(self.q, initial)
        self.claim()
        with open(self.q, 'rb') as f:
            before = f.read()
        self.assert_seed_error('cannot access queue state')
        with open(self.q, 'rb') as f:
            self.assertEqual(f.read(), before)

    def test_seed_parser_redacts_after_abbreviated_global_options(self):
        private = os.path.join(self.dir.name, 'valor-ficticio-abreviado')
        for argv in (['--que', self.q, 'seed-books', '--log', self.log, private],
                     ['--max-t', '3', '--q', self.q, 'seed-books', '--log', self.log, private]):
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err), self.assertRaises(SystemExit) as cm:
                Q.main(argv)
            self.assertEqual(cm.exception.code, 2)
            self.assertEqual(out.getvalue(), '')
            self.assertTrue(err.getvalue().endswith('seed-books: invalid arguments\n'))
            self.assertNotIn(private, err.getvalue())
            self.assertFalse(os.path.exists(self.q))

    def test_seed_parser_does_not_echo_extra_argument(self):
        out, err = io.StringIO(), io.StringIO()
        private = os.path.join(self.dir.name, 'valor-ficticio-seen')
        with redirect_stdout(out), redirect_stderr(err), self.assertRaises(SystemExit) as cm:
            Q.main(['--queue', self.q, 'seed-books', '--log', self.log, private])
        self.assertEqual(cm.exception.code, 2)
        self.assertEqual(out.getvalue(), '')
        self.assertTrue(err.getvalue().endswith('seed-books: invalid arguments\n'))
        self.assertNotIn(private, err.getvalue())
        self.assertFalse(os.path.exists(self.q))

    def test_seed_refuses_wrong_row_width_without_rewriting(self):
        self.write_log('tiza\t1\t1820\t\t\t\n')
        self.seed()
        with open(self.q, 'rb') as f:
            canonical = f.read()
        for append in (b'q9\tshort\n', b'\t'.join([b'x'] * (len(Q.COLUMNS) + 1)) + b'\n'):
            with open(self.q, 'wb') as f:
                f.write(canonical + append)
            self.assert_seed_error('cannot access queue state')
            with open(self.q, 'rb') as f:
                self.assertEqual(f.read(), canonical + append)

    def test_seed_does_not_rewrite_unchanged_queue_or_use_named_temp(self):
        original_log = self.log
        self.log = f'{self.q}.tmp.{os.getpid()}'
        self.write_log('tiza\t1\t1820\t\t\t\n')
        with open(self.log, 'rb') as f:
            source = f.read()
        self.seed()
        with open(self.log, 'rb') as f:
            self.assertEqual(f.read(), source)
        inode = os.stat(self.q).st_ino
        self.seed()
        self.assertEqual(os.stat(self.q).st_ino, inode)
        self.log = original_log

    def test_seed_write_refuses_fields_that_do_not_round_trip(self):
        self.write_log('tiza\t1\t1820\t\t\t\n')
        self.seed()
        rows = Q.read_file(self.q)
        with open(self.q, 'rb') as f:
            before = f.read()
        rows[0]['note'] = 'nota ficticia\tcolumna no autorizada'
        with self.assertRaises(ValueError):
            Q.write_rows(self.q, rows, strict=True)
        with open(self.q, 'rb') as f:
            self.assertEqual(f.read(), before)

    def test_seed_reconciles_target_expiry_before_claim_but_not_other_books(self):
        self.write_log('miga\t1\t1820\t\t\t\ntiza\t1\t1820\t\t\t\n')
        self.seed()
        self.claim()
        self.claim()
        rows = Q.read_file(self.q)
        for row in rows:
            row.update(lease_until='2000-01-01T00:00:00Z', claimed_at='1999-12-31T22:00:00Z')
        Q.write_rows(self.q, rows)
        self.write_log('tiza\t2\t1820\t\t\t\n')
        self.seed()
        outside, seeded = Q.read_file(self.q)
        self.assertEqual(outside, rows[0])
        self.assertEqual((seeded['id'], seeded['status'], seeded['tries'], seeded['dedupe_key']),
                         (rows[1]['id'], 'open', '1', Q.book_key('tiza', [2])))
        self.assertFalse(seeded['token'])
        code, output, _ = run('--queue', self.q, 'claim', '--lane', 'ficticio')
        self.assertEqual(code, 0)
        claimed_key = output.split('\t')[-1].strip()
        if claimed_key == Q.book_key('miga', [1]):
            code, output, _ = run('--queue', self.q, 'claim', '--lane', 'ficticio')
            self.assertEqual(code, 0)
            claimed_key = output.split('\t')[-1].strip()
        self.assertEqual(claimed_key, Q.book_key('tiza', [2]))

    def test_seed_refuses_duplicate_ids_including_history_without_rewrite(self):
        self.write_log('tiza\t1\t1820\t\t\t\n')
        self.seed()
        active = Q.read_file(self.q)[0]
        for status in ('parked', 'done', 'failed'):
            hidden = dict(active, status=status, dedupe_key=Q.book_key('miga', [1]))
            Q.write_rows(self.q, [hidden, active])
            with open(self.q, 'rb') as f:
                before = f.read()
            self.assert_seed_error('cannot access queue state')
            with open(self.q, 'rb') as f:
                self.assertEqual(f.read(), before)

    def test_seed_refuses_noncanonical_task_ids_without_normalizing(self):
        self.write_log('tiza\t1\t1820\t\t\t\n')
        self.seed()
        active = Q.read_file(self.q)[0]
        historical = dict(active, status='parked', dedupe_key=Q.book_key('miga', [1]))
        for invalid in (' q1', 'q1 ', 'q01', 'Q1', 'q١'):
            raw = [historical, dict(active, id=invalid)]
            before = ('\t'.join(Q.COLUMNS) + '\n' + ''.join(
                '\t'.join(row[c] for c in Q.COLUMNS) + '\n' for row in raw)).encode('utf-8')
            with open(self.q, 'wb') as f:
                f.write(before)
            self.assert_seed_error('cannot access queue state')
            with open(self.q, 'rb') as f:
                self.assertEqual(f.read(), before)

    def test_queue_write_preserves_existing_mode_and_new_queue_umask(self):
        import stat
        initial_umask = os.umask(0o027)
        try:
            self.assertEqual(run('--queue', self.q, 'add', '--person', 'tiza')[0], 0)
            self.assertEqual(stat.S_IMODE(os.stat(self.q).st_mode), 0o640)
            os.chmod(self.q, 0o660)
            self.assertEqual(run('--queue', self.q, 'add', '--person', 'miga')[0], 0)
            self.assertEqual(stat.S_IMODE(os.stat(self.q).st_mode), 0o660)
            self.write_log('tiza\t1\t1820\t\t\t\n')
            self.seed()
            self.assertEqual(stat.S_IMODE(os.stat(self.q).st_mode), 0o660)
        finally:
            os.umask(initial_umask)

    def test_seed_books_with_every_book_recorded_queues_nothing(self):
        self.write_log('libro-a\t10\t1905-03\t\t\tbautizo de ana\t\n')
        code, out, _ = run('--queue', self.q, 'seed-books', '--log', self.log)
        self.assertEqual(code, 1)
        self.assertIn('nothing to queue', out)
        self.assertFalse(os.path.exists(self.q))

    def test_seed_books_with_a_missing_log_is_refused(self):
        with self.assertRaises(SystemExit) as cm:
            run('--queue', self.q, 'seed-books', '--log', os.path.join(self.dir.name, 'none.tsv'))
        self.assertEqual(cm.exception.code, 2)

    def test_seed_books_queues_newly_outstanding_images_and_keeps_live_exclusivity(self):
        # 1. Seed image 1, claim and complete with hit
        self.write_log('libro-b\t1\t1910-01\t\t\t\t\n')
        self.assertEqual(run('--queue', self.q, 'seed-books', '--log', self.log)[0], 0)
        code, claimed, _ = run('--queue', self.q, 'claim', '--lane', 'L1')
        self.assertEqual(code, 0)
        tid, tok = claimed.strip().split('\t')[0], claimed.strip().split('\t')[16]
        self.assertEqual(run('--queue', self.q, 'done', '--id', tid, '--token', tok, '--result', 'hit', '--evidence', 'img1')[0], 0)
        # 2. Record image 1 and append newly outstanding image 2 -> new claimable task is queued
        self.write_log('libro-b\t1\t1910-01\t\t\tbautizo uno\t\nlibro-b\t2\t1910-02\t\t\t\t\n')
        self.assertEqual(run('--queue', self.q, 'seed-books', '--log', self.log)[0], 0)
        rows = Q.read_file(self.q)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1]['status'], 'open')
        # 3. Repeating on unchanged log deduplicates
        self.assertEqual(run('--queue', self.q, 'seed-books', '--log', self.log)[0], 0)
        self.assertEqual(len(Q.read_file(self.q)), 2)
        # 4. Appending image 3 while image 2 task is open updates it in place (still one live task)
        self.write_log('libro-b\t1\t1910-01\t\t\tbautizo uno\t\nlibro-b\t2\t1910-02\t\t\t\t\nlibro-b\t3\t1910-03\t\t\t\t\n')
        self.assertEqual(run('--queue', self.q, 'seed-books', '--log', self.log)[0], 0)
        rows = Q.read_file(self.q)
        self.assertEqual(len(rows), 2)
        self.assertIn('images 1..3', rows[1]['note'])
        # 5. Claim it, then append image 4 -> exclusive ownership preserved (no second live task)
        self.assertEqual(run('--queue', self.q, 'claim', '--lane', 'L2')[0], 0)
        self.write_log('libro-b\t1\t1910-01\t\t\tbautizo uno\t\nlibro-b\t2\t1910-02\t\t\t\t\nlibro-b\t3\t1910-03\t\t\t\t\nlibro-b\t4\t1910-04\t\t\t\t\n')
        self.assertEqual(run('--queue', self.q, 'seed-books', '--log', self.log)[0], 0)
        rows = Q.read_file(self.q)
        self.assertEqual(len([r for r in rows if r['status'] in ('open', 'claimed')]), 1)

    def test_add_dedupe_does_not_silently_match_parked_row(self):
        self.write_log('tiza\t1\t1820\t\t\t\n')
        self.seed()
        self.write_log('tiza\t1\t1820\t\t\tacta uno\n')
        self.seed()
        key = Q.book_key('tiza', [1])
        self.assertEqual(Q.read_file(self.q)[0]['status'], 'parked')
        code, out, _ = run('--queue', self.q, 'add', '--person', 'tiza', '--dedupe-key', key, '--dedupe')
        self.assertEqual(code, 0)
        self.assertIn('\topen\t', out)
        self.assertEqual(run('--queue', self.q, 'claim', '--lane', 'L1')[0], 0)

    def test_legacy_claim_stays_attached_to_original_book_when_colon_name_collides(self):
        run('--queue', self.q, 'add', '--person', 'tiza', '--label', 'book tiza', '--dedupe-key', 'book:tiza:12')
        self.claim()
        self.write_log('tiza\t12\t1820\t\t\t\ntiza:12\t1\t1820\t\t\t\n')
        self.seed()
        rows = Q.read_file(self.q)
        by_person = {r['person_key']: r for r in rows}
        self.assertEqual(len(rows), 2)
        self.assertEqual(by_person['tiza']['status'], 'claimed')
        self.assertEqual(by_person['tiza-12']['status'], 'open')
        # Ambiguous legacy row that identifies neither book refuses the cut without changing the queue
        Q.write_rows(self.q, [dict(rows[0], person_key='other', person_label='')])
        with open(self.q, 'rb') as f:
            before = f.read()
        self.assert_seed_error('cannot access queue state')
        with open(self.q, 'rb') as f:
            self.assertEqual(f.read(), before)

    def test_legacy_terminal_match_is_scoped_to_resolved_book(self):
        run('--queue', self.q, 'add', '--person', 'tiza:12', '--label', 'book tiza:12', '--dedupe-key', 'book:tiza:12')
        code, claimed, _ = run('--queue', self.q, 'claim', '--lane', 'L1')
        self.assertEqual(code, 0)
        tid, tok = claimed.strip().split('\t')[0], claimed.strip().split('\t')[16]
        self.assertEqual(run('--queue', self.q, 'done', '--id', tid, '--token', tok, '--result', 'hit')[0], 0)
        self.write_log('tiza\t12\t1820\t\t\t\ntiza:12\t1\t1820\t\t\t\n')
        self.seed()
        rows = Q.read_file(self.q)
        tiza_open = [r for r in rows if r['person_key'] == 'tiza' and r['status'] == 'open']
        self.assertEqual(len(tiza_open), 1)
        # A genuine 1.8 completion for tiza, image 12 still blocks a duplicate
        run('--queue', self.q, 'add', '--person', 'tiza', '--label', 'book tiza', '--dedupe-key', 'book:tiza:12')
        rows = Q.read_file(self.q)
        rows[-1].update(status='done', result='hit')
        Q.write_rows(self.q, rows)
        self.seed()
        self.assertFalse([r for r in Q.read_file(self.q) if r['person_key'] == 'tiza' and r['status'] == 'open'])

    def test_add_with_seed_books_as_value_keeps_its_own_parser_diagnostic(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err), self.assertRaises(SystemExit) as cm:
            Q.main(['--queue', self.q, 'add', '--person', 'seed-books', '--priority', 'bad'])
        self.assertEqual(cm.exception.code, 2)
        self.assertIn('--priority', err.getvalue())
        self.assertNotIn('seed-books: invalid arguments', err.getvalue())

    def test_seed_books_scans_log_inside_queue_lock(self):
        from unittest.mock import patch
        self.write_log('tiza\t1\t1820\t\t\tacta uno\n')
        seen_locked = []
        orig_scan = Q.scan_book_tasks

        def check_lock(path, kind):
            with open(self.q + '.lock', 'a', encoding='utf-8') as probe:
                try:
                    import fcntl
                    fcntl.flock(probe, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    fcntl.flock(probe, fcntl.LOCK_UN)
                    seen_locked.append(False)
                except BlockingIOError:
                    seen_locked.append(True)
            return orig_scan(path, kind)

        with patch.object(Q, 'scan_book_tasks', side_effect=check_lock):
            code, _, _ = run('--queue', self.q, 'seed-books', '--log', self.log)
        self.assertEqual(code, 1)
        self.assertEqual(seen_locked, [True])

    def test_seed_books_post_replace_sync_error_does_not_return_exit_2(self):
        from unittest.mock import patch
        self.write_log('tiza\t1\t1820\t\t\t\n')
        orig_fsync = os.fsync
        calls = [0]

        def fail_dir_fsync(fd):
            calls[0] += 1
            if calls[0] == 2:
                raise OSError(5, 'synthetic dir fsync failure')
            return orig_fsync(fd)

        out, err = io.StringIO(), io.StringIO()
        with patch.object(os, 'fsync', side_effect=fail_dir_fsync), redirect_stdout(out), redirect_stderr(err):
            code = Q.main(['--queue', self.q, 'seed-books', '--log', self.log])
        self.assertEqual(code, 3)
        self.assertIn('queue updated', err.getvalue())
        self.assertTrue(os.path.exists(self.q))
        self.assertEqual(len(Q.read_file(self.q)), 1)


class FrontierPrivacyRegressions(unittest.TestCase):
    def _dump(self, parent_events, parent_refs):
        return {
            'objects': {
                'people': [
                    {'handle': 'p-root', 'gramps_id': 'I0001',
                     'primary_name': {'first_name': 'Alex', 'surname_list': [{'surname': 'Vega'}]},
                     'parent_family_list': ['f1'], 'event_ref_list': []},
                    {'handle': 'p-anc', 'gramps_id': 'I0002',
                     'primary_name': {'first_name': 'Nora', 'surname_list': [{'surname': 'Vega'}]},
                     'parent_family_list': [], 'event_ref_list': parent_refs},
                ],
                'families': [
                    {'handle': 'f1', 'father_handle': 'p-anc', 'mother_handle': None},
                ],
                'events': parent_events,
                'places': [],
            }
        }

    def test_witness_death_event_does_not_mark_living_ancestor_dead(self):
        events = [
            {'handle': 'e-birth', 'type': 'Birth', 'date': {'dateval': [1, 1, 1960, False]}},
            {'handle': 'e-death', 'type': 'Death', 'date': {'dateval': [1, 1, 1990, False]}},
        ]
        refs = [
            {'ref': 'e-birth', 'role': {'string': 'Primary'}},
            {'ref': 'e-death', 'role': {'string': 'Witness'}},
        ]
        self.assertEqual(Q.frontier(self._dump(events, refs), 'I0001', this_year=2026), [])
        # Primary death still marks the ancestor dead
        refs[1] = {'ref': 'e-death', 'role': {'string': 'Primary'}}
        self.assertEqual(len(Q.frontier(self._dump(events, refs), 'I0001', this_year=2026)), 1)

    def test_non_gregorian_birth_uses_sortval_or_stays_unknown(self):
        # Islamic year 1400 with sortval for 1979-11-21 (sdn 2444199) -> living in 2026
        islamic_living = {'handle': 'e-b1', 'type': 'Birth',
                          'date': {'calendar': 4, 'dateval': [1, 1, 1400, False], 'sortval': 2444199}}
        self.assertEqual(Q.frontier(self._dump([islamic_living], [{'ref': 'e-b1'}]), 'I0001', this_year=2026), [])
        # Non-Gregorian without sortval -> unknown bound, not treated as dead
        no_sortval = {'handle': 'e-b2', 'type': 'Birth',
                      'date': {'calendar': 4, 'dateval': [1, 1, 1400, False]}}
        self.assertEqual(Q.frontier(self._dump([no_sortval], [{'ref': 'e-b2'}]), 'I0001', this_year=2026), [])
        # Hebrew 5600 with sortval for 1839-09-09 (sdn 2392992) -> over 100 years ago, queued
        hebrew_old = {'handle': 'e-b3', 'type': 'Birth',
                      'date': {'calendar': 2, 'dateval': [1, 1, 5600, False], 'sortval': 2392992}}
        self.assertEqual(len(Q.frontier(self._dump([hebrew_old], [{'ref': 'e-b3'}]), 'I0001', this_year=2026)), 1)

    def test_selected_birth_ref_index_governs_living_cutoff(self):
        events = [
            {'handle': 'e-old', 'type': 'Birth', 'date': {'dateval': [1, 1, 1800, False]}},
            {'handle': 'e-new', 'type': 'Birth', 'date': {'dateval': [1, 1, 1990, False]}},
        ]
        refs = [{'ref': 'e-old', 'role': 'Primary'}, {'ref': 'e-new', 'role': 'Primary'}]
        dump = self._dump(events, refs)
        dump['objects']['people'][1]['birth_ref_index'] = 1
        self.assertEqual(Q.frontier(dump, 'I0001', this_year=2026), [])

    def test_undated_birth_falls_back_to_dated_baptism(self):
        events = [
            {'handle': 'e-birth', 'type': 'Birth', 'date': {}},
            {'handle': 'e-bap', 'type': 'Baptism', 'date': {'dateval': [1, 1, 1850, False]}},
        ]
        refs = [{'ref': 'e-birth', 'role': 'Primary'}, {'ref': 'e-bap', 'role': 'Primary'}]
        tasks = Q.frontier(self._dump(events, refs), 'I0001', this_year=2026)
        self.assertEqual(len(tasks), 1)
        self.assertIn('1850', tasks[0]['query'])
        self.assertNotIn('nacimiento', tasks[0]['note'])


if __name__ == '__main__':
    unittest.main()
