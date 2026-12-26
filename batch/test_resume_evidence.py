from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import test_gwt_batch as fixtures

B, Q = fixtures.B, fixtures.Q


class Resume(unittest.TestCase):
    base = 'https://example.invalid'
    setUp = fixtures.BatchTest.setUp
    tearDown = fixtures.BatchTest.tearDown
    queue = fixtures.BatchTest.queue
    templates = fixtures.BatchTest.templates
    run_ = fixtures.BatchTest.run_

    def preview(self, labels):
        self.queue(*[('a', label, len(labels) - i) for i, label in enumerate(labels)])
        self.templates(('a', self.base + '/{query}'))
        raw = Path(self.d.name, 'raw')
        raw.mkdir()
        return raw, {f'q{i}': self.base + '/' + label for i, label in enumerate(labels, 1)}

    def test_only_retry_invalid_or_errored_pages(self):
        raw, urls = self.preview(['verified', 'empty', '404', 'error', 'block', 'deny', 'legacy', 'unknown', 'captcha', 'oldurl', 'orphan'])
        body = b'<html><title>Zorvalo</title></html>'
        seen = [('q1', 'ok', 'ok'), ('q2', 'ok', 'ok'), ('q3', 'ok', 'ok'), ('q4', 'network timeout', 'error'),
                ('q5', 'http 403', 'blocked'), ('q6', 'skipped (robots)', 'denied'), ('q7', 'ok', 'ok'),
                ('q8', 'new version status', 'unknown'), ('q9', 'ok', 'ok'), ('q10', 'ok', 'ok'),
                ('q5', 'timeout', 'error'), ('q1', 'new version status', 'unknown')]
        (raw / 'outcomes.tsv').write_text('id\tsource\tstatus\tresult\turl\n' + ''.join(
            f'{i}\ta\t{st}\t{res}\t{urls[i] if i != "q10" else self.base + "/different"}\n' for i, st, res in seen))
        for task, data in (('q1', body), ('q2', b''), ('q3', b'<title>404</title>'), ('q4', body),
                           ('q7', body), ('q9', b'<title>Captcha</title>'), ('q10', body), ('q11', body)):
            (raw / (task + '.html')).write_bytes(data)
        (raw / 'q1.html.resume').write_text(B._page_digest(urls['q1'], body) + '\n')
        (raw / 'q9.html.resume').write_text(B._page_digest(urls['q9'], b'<title>Captcha</title>') + '\n')
        with patch.object(B.Polite, 'fetch', return_value=('ok', body)) as fetch:
            code, _, err = self.run_('--fetch', '--out', str(raw), '--resume')
        self.assertEqual(code, 0)
        self.assertIn('3 task(s) already finished', err)
        self.assertIn('6 prior outcome(s) need manual review', err)
        self.assertEqual([c.args[0] for c in fetch.call_args_list], [urls[i] for i in ('q2', 'q3')])
        self.assertEqual((raw / 'q2.html.resume').read_text(), B._page_digest(urls['q2'], body) + '\n')

    def test_new_success_needs_exact_bytes_and_current_url(self):
        raw, urls = self.preview(['original', 'swapped', 'legacy'])
        body = b'<html><title>Zorvalo</title></html>'
        with patch.object(B.Polite, 'fetch', return_value=('ok', body)):
            self.assertEqual(self.run_('--fetch', '--out', str(raw))[0], 0)
        (raw / 'q2.html').write_bytes(b'<title>Quirell</title>')
        (raw / 'q3.html.resume').unlink()
        self.assertEqual(B._resume_ids(str(raw), urls), ({'q1'}, {'q2', 'q3'}))
        self.assertEqual(B._resume_ids(str(raw), {**urls, 'q1': self.base + '/other'}), (set(), {'q1', 'q2', 'q3'}))

    def test_invalid_log_refuses_to_fetch(self):
        raw, _ = self.preview(['original'])
        for malformed in (b'id\tsource\tstatus\tresult\n', b'\xff\xfe', b'id\tsource\tstatus\tresult\turl\n"unterminated'):
            with self.subTest(malformed=malformed), patch.object(B.Polite, 'fetch') as fetch:
                (raw / 'outcomes.tsv').write_bytes(malformed)
                code, out, err = self.run_('--fetch', '--out', str(raw), '--resume')
                self.assertEqual((code, out), (2, ''))
                self.assertIn('verify prior outcomes', err)
                fetch.assert_not_called()

    def test_block_or_denial_in_status_or_result_does_not_retry(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            urls = {task: 'https://example.invalid/' + task for task in ('a', 'b', 'c')}
            (root / 'outcomes.tsv').write_text('id\tsource\tstatus\tresult\turl\n'
                f'a\tlane\thttp 429\tunknown\t{urls["a"]}\n'
                f'b\tlane\tunknown\tdenied\t{urls["b"]}\n'
                f'c\tlane\tunknown\tunknown\t{urls["c"]}\n')
            self.assertEqual(B._resume_ids(d, urls), ({'a', 'b'}, {'c'}))

    def test_duplicate_id_fails_before_output_or_fetch(self):
        raw, _ = self.preview(['first', 'second'])
        rows = Q.read_file(self.q)
        rows[1]['id'] = rows[0]['id']
        Q.write_rows(self.q, rows)
        with patch.object(B.Polite, 'fetch') as fetch:
            code, out, err = self.run_('--fetch', '--out', str(raw), '--resume')
        self.assertEqual((code, out), (2, ''))
        self.assertIn('duplicate task id', err)
        self.assertEqual(list(raw.iterdir()), [])
        fetch.assert_not_called()

    def test_a_local_block_beats_a_latest_error_state(self):
        raw, urls = self.preview(['blocked', 'forbidden', 'limited', 'ordinary'])
        (raw / 'outcomes.tsv').write_text('id\tsource\tstatus\tresult\turl\n' + ''.join(
            f'{task}\ta\tnetwork timeout\terror\t{url}\n' for task, url in urls.items()))
        bodies = [b'<title>Captcha</title>', b'<title>HTTP Error 403 Forbidden</title>',
                  b'<title>Error 429</title>', b'<title>An ordinary page</title>']
        for task, data in zip(urls, bodies):
            (raw / (task + '.html')).write_bytes(data)
        with patch.object(B.Polite, 'fetch', return_value=('ok', b'<title>Return</title>')) as fetch:
            code, _, err = self.run_('--fetch', '--out', str(raw), '--resume')
        self.assertEqual(code, 0)
        self.assertIn('4 prior outcome(s) need manual review', err)
        fetch.assert_not_called()
        for task, data in zip(urls, bodies):
            self.assertEqual((raw / (task + '.html')).read_bytes(), data)

    def test_an_error_log_does_not_authorize_replacing_a_plausible_page(self):
        raw, urls = self.preview(['noreceipt', 'prior', 'invalid', 'missing'])
        body = b'<html><title>Quirell register</title></html>'
        (raw / 'outcomes.tsv').write_text('id\tsource\tstatus\tresult\turl\n' + ''.join(
            f'{task}\ta\tnetwork timeout\terror\t{url}\n' for task, url in urls.items()))
        for task in ('q1', 'q2'):
            (raw / (task + '.html')).write_bytes(body)
        (raw / 'q2.html.resume').write_text(B._page_digest(urls['q2'], body) + '\n')
        (raw / 'q3.html').write_bytes(b'')
        self.assertEqual(B._page_state(str(raw / 'q2.html'), urls['q2']), 'verified')
        self.assertEqual(B._resume_ids(str(raw), urls), (set(), {'q1', 'q2'}))
        with patch.object(B.Polite, 'fetch', return_value=('ok', b'<title>Replacement</title>')) as fetch:
            code, _, err = self.run_('--fetch', '--out', str(raw), '--resume')
        self.assertEqual(code, 0)
        self.assertIn('2 prior outcome(s) need manual review', err)
        self.assertEqual([call.args[0] for call in fetch.call_args_list], [urls['q3'], urls['q4']])
        for task in ('q1', 'q2'):
            self.assertEqual((raw / (task + '.html')).read_bytes(), body)

    def test_forbidden_title_is_never_fetched_or_counted_as_finished(self):
        raw, urls = self.preview(['denial', 'matchingreceipt', 'ordinary'])
        (raw / 'outcomes.tsv').write_text('id\tsource\tstatus\tresult\turl\n'
            f'q1\ta\tnetwork timeout\terror\t{urls["q1"]}\n'
            f'q2\ta\tok\tok\t{urls["q2"]}\n'
            f'q3\ta\tok\tok\t{urls["q3"]}\n')
        denied = b'<html><title>Forbidden</title></html>'
        ordinary = b'<html><title>Forbidden marriages in Zorvalo</title></html>'
        for task, data in zip(urls, (denied, denied, ordinary)):
            (raw / (task + '.html')).write_bytes(data)
            (raw / (task + '.html.resume')).write_text(B._page_digest(urls[task], data) + '\n')
        with patch.object(B.Polite, 'fetch', return_value=('ok', b'<title>Replacement</title>')) as fetch:
            code, _, err = self.run_('--fetch', '--out', str(raw), '--resume')
        self.assertEqual(code, 0)
        self.assertIn('2 prior outcome(s) need manual review', err)
        self.assertIn('1 task(s) already finished', err)
        fetch.assert_not_called()
        self.assertEqual((raw / 'q1.html').read_bytes(), denied)
        self.assertEqual((raw / 'q2.html').read_bytes(), denied)

    def test_truncated_error_without_url_does_not_certify_an_old_page(self):
        raw, urls = self.preview(['truncated', 'empty-url'])
        body = b'<title>Invented register</title>'
        for task, url in urls.items():
            page = raw / (task + '.html')
            page.write_bytes(body)
            (raw / (page.name + '.resume')).write_text(B._page_digest(url, body) + '\n')
        old = 'id\tsource\tstatus\tresult\turl\n' + ''.join(
            f'{task}\ta\tok\tok\t{url}\n' for task, url in urls.items())
        for task, suffix in [('q1', ''), ('q2', '\t')]:
            with self.subTest(suffix=suffix):
                (raw / 'outcomes.tsv').write_text(old + f'{task}\ta\ttimeout\terror' + suffix)
                self.assertEqual(B._resume_ids(str(raw), urls), (set(urls) - {task}, {task}))

    def test_nonregular_receipt_destinations_are_left_for_review(self):
        raw, urls = self.preview(['link', 'directory', 'regular'])
        body = b'<title>Invented register</title>'
        marker = raw / 'marker.txt'
        marker.write_text('fixture')
        link = raw / 'q1.html.resume'
        link.symlink_to(marker.name)
        directory = raw / 'q2.html.resume'
        directory.mkdir()
        ordinary = raw / 'q3.html.resume'
        ordinary.write_text('previous receipt')
        with patch.object(B.Polite, 'fetch', return_value=('ok', body)):
            code, _, err = self.run_('--fetch', '--out', str(raw), '--resume')
        self.assertEqual(code, 0)
        self.assertIn('receipt not saved for q1', err)
        self.assertIn('receipt not saved for q2', err)
        self.assertEqual(marker.read_text(), 'fixture')
        self.assertTrue(link.is_symlink())
        self.assertTrue(directory.is_dir())
        self.assertEqual(ordinary.read_text(), B._page_digest(urls['q3'], body) + '\n')
        self.assertFalse((raw / 'q1.html').exists())
        self.assertFalse((raw / 'q2.html').exists())
        self.assertFalse(list(raw.glob('.resume-*')))
        self.assertEqual(B._resume_ids(str(raw), urls), ({'q3'}, {'q1', 'q2'}))

    def test_receipt_io_failure_preserves_the_prior_page_and_stays_pending(self):
        raw, urls = self.preview(['writefailed'])
        body = b'<title>Invented register</title>'
        page = raw / 'q1.html'
        receipt = raw / 'q1.html.resume'
        saved = B._page_digest(urls['q1'], body) + '\n'
        for fetched in (body, b'<title>Different invented register</title>'):
            with self.subTest(fetched=fetched):
                page.write_bytes(body)
                receipt.write_text(saved)
                with patch.object(B.Polite, 'fetch', return_value=('ok', fetched)), \
                        patch.object(B, '_save_receipt', side_effect=OSError('invented I/O failure')):
                    code, _, err = self.run_('--fetch', '--out', str(raw))
                self.assertEqual(code, 0)
                self.assertIn('receipt not saved for q1', err)
                self.assertEqual(page.read_bytes(), body)
                self.assertEqual(receipt.read_text(), saved)
                self.assertEqual(B._page_state(str(page), urls['q1']), 'verified')
                self.assertEqual(B._resume_ids(str(raw), urls), (set(), {'q1'}))
