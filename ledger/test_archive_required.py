"""Offline archive flow regression tests. No mailbox, tree or network fixture."""
import datetime as dt
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import gwt_archive_mail as A
import gwt_ledger as L

FAKE_MESSAGE_REVISION = '9' * 64


def fixture(tmp, subject='Consulta de Villazul', stage='draft', history=(), *, fresh=None, relations=None,
            template_fields=None):
    root = Path(tmp)
    root.mkdir(exist_ok=True)
    now = fresh or dt.datetime.now(dt.timezone.utc)
    scope = 'vil-7/orientation/1801'
    draft = dict(account='agent@example.net', to='office@example.invalid', institution='Archivo Villazul',
                 locality='Villazul', subject=subject, pieces=[dict(scope=scope, reference='Libro 7, año 1801',
                                                                kind='index', action='orientation', act_topic='')])
    route = dict(institution=draft['institution'], locality=draft['locality'], to=draft['to'],
                 date=now.date().isoformat(), official_url='https://example.invalid/directory', disposition='verified-direct')
    mailbox = dict(account=draft['account'], date=route['date'], scope=scope, complete=True)
    bridge = dict(request_id='rq-1', person_key='p1', req_topic='req/' + scope, act_topic='', action='orientation')
    render_inputs = template_fields or ('Consulta de Villazul', 'Texto de prueba {scope}.\n', {'scope': 'L7'})
    evidence = dict(schema_version=1, stage=stage, checked_at=now.strftime('%Y-%m-%dT%H:%M:%SZ'), intent=draft,
                    history_sha256=A.history_fingerprint(list(history)), bridges={scope: bridge},
                    preflight={scope: dict(route=route, mailbox_review=mailbox)}, message_scopes=relations or {},
                    message_revision=FAKE_MESSAGE_REVISION if stage == 'pre-send' else A.draft_revision(*render_inputs))
    ledger = root / 'requests.tsv'
    ledger.unlink(missing_ok=True)
    L.add_request(str(ledger), dict(person_key='p1', archive=draft['institution'], channel='email', status='planned', date=route['date']))
    flags = []
    for name, payload in [('intent', draft), ('review', evidence), ('sent', list(history))]:
        path = root / (name + '.json')
        path.write_text(json.dumps(payload), encoding='utf-8')
        flags.extend(['--' + name, str(path)])
    return flags + ['--requests', str(ledger)]


class ArchiveDraftGateTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.template = self.root / 'letter.txt'
        self.template.write_text('Asunto: Consulta de Villazul\n\nTexto de prueba {scope}.\n', encoding='utf-8')
        self.cli = Path(__file__).with_name('gwt_mailcheck.py')

    def cli_call(self, *args):
        return subprocess.run([sys.executable, str(self.cli), *args], check=False, text=True, capture_output=True)

    def render(self, *args):
        return self.cli_call('render', str(self.template), '--set', 'scope=L7', *args)

    def test_first_use_without_sources_does_not_print_a_draft(self):
        result = self.render()
        self.assertEqual(result.stdout, '')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('unverified-history', result.stderr)

    def test_bad_template_field_never_echoes_private_input(self):
        marker = 'texto reservado del formulario ficticio'
        for field in (marker, 'nombre inválido=' + marker):
            with self.subTest(field=field):
                got = self.cli_call('render', str(self.template), '--set', field)
                self.assertEqual(got.returncode, 2)
                self.assertEqual(got.stdout, '')
                self.assertIn('is not name=value', got.stderr)
                self.assertNotIn(marker, got.stderr)

    def test_first_clean_use_reads_both_sources_before_rendering_and_writes_neither(self):
        args = fixture(self.root)
        snapshots = {p: p.read_bytes() for p in self.root.iterdir()}
        result = self.render(*args)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Texto de prueba L7.', result.stdout)
        self.assertIn('candidate-for-review', result.stderr)
        self.assertEqual({p: p.read_bytes() for p in self.root.iterdir()}, snapshots)
        for missing in ('sent.json', 'requests.tsv'):
            with self.subTest(missing=missing):
                path = self.root / missing
                path.unlink()
                result = self.render(*args)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(result.stdout, '')
                self.assertIn('unverified-history', result.stderr)
                path.write_bytes(snapshots[path])

    def test_no_stale_review_or_changed_case_account_action_or_bridge(self):
        for field, replacement in [('account', 'other@example.net'), ('subject', 'Tema cambiado'),
                                   ('scope', 'other-case'), ('action', 'order'), ('act_topic', 'acta/birth:I1234')]:
            with self.subTest(field=field):
                args = fixture(self.root)
                path = self.root / 'intent.json'
                data = json.loads(path.read_text())
                target = data if field in data else data['pieces'][0]
                target[field] = replacement
                path.write_text(json.dumps(data))
                got = self.render(*args)
                self.assertNotEqual(got.returncode, 0)
                self.assertEqual(got.stdout, '')
                self.assertIn('unverified-history', got.stderr)
        for field, value in [('req_topic', 'req/other'), ('act_topic', 'acta/birth:I1234'), ('request_id', 'rq-899')]:
            with self.subTest(bridge=field):
                args = fixture(self.root)
                path = self.root / 'review.json'
                data = json.loads(path.read_text())
                next(iter(data['bridges'].values()))[field] = value
                path.write_text(json.dumps(data))
                got = self.render(*args)
                self.assertNotEqual(got.returncode, 0)
                self.assertEqual(got.stdout, '')
                self.assertIn('unverified-history', got.stderr)
        stale = dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=6)
        self.assertEqual(self.render(*fixture(self.root, fresh=stale)).stdout, '')

    def test_same_subject_cannot_render_a_different_piece_in_the_body(self):
        args = fixture(self.root)
        self.assertEqual(self.render(*args).returncode, 0)
        got = self.cli_call('render', str(self.template), '--set', 'scope=Libro 19, año 1835', *args)
        self.assertEqual(got.stdout, '')
        self.assertNotEqual(got.returncode, 0)
        self.assertIn('unverified-message', got.stderr)
        self.template.write_text('Asunto: Consulta de Villazul\n\nOtra pieza {scope}.\n', encoding='utf-8')
        got = self.render(*args)
        self.assertEqual(got.stdout, '')
        self.assertNotEqual(got.returncode, 0)
        self.assertIn('unverified-message', got.stderr)

    def test_refuses_a_different_subject_and_a_ledger_send_recorded_after_review(self):
        original = self.template.read_text()
        self.template.write_text(original.replace('Consulta de Villazul', 'Otro asunto'))
        # A valid review of the exact inputs still cannot contradict the reviewed subject.
        mismatched = fixture(self.root, template_fields=('Otro asunto', 'Texto de prueba {scope}.\n', {'scope': 'L7'}))
        got = self.render(*mismatched)
        self.assertEqual(got.stdout, '')
        self.assertIn('unverified-history', got.stderr)
        self.template.write_text(original)
        args = fixture(self.root)
        today = dt.datetime.now(dt.timezone.utc).date().isoformat()
        L.add_request(str(self.root / 'requests.tsv'), dict(id='rq-1', status='sent', thread='t-ledger', sent=today, date=today))
        got = self.render(*args)
        self.assertEqual(got.stdout, '')
        self.assertIn('already-requested', got.stderr)
        self.assertIn('t-ledger', got.stderr)

    def test_multi_piece_needs_a_distinct_ledger_read_per_piece(self):
        args = fixture(self.root)
        intent_path, review_path = self.root / 'intent.json', self.root / 'review.json'
        intent, review = (json.loads(p.read_text()) for p in (intent_path, review_path))
        first, = intent['pieces']
        second_scope = 'vil-7/order/1803'
        intent['pieces'].append(dict(scope=second_scope, reference='L7 f.8', kind='act', action='order',
                                     act_topic='acta/birth:I1000'))
        review['intent'] = intent
        review['bridges'][second_scope] = dict(request_id='rq-2', person_key='p2', req_topic='req/' + second_scope,
                                               act_topic='acta/birth:I1000', action='order')
        first_preflight = review['preflight'][first['scope']]
        review['preflight'][second_scope] = dict(first_preflight, mailbox_review=dict(first_preflight['mailbox_review'],
                                                                                    scope=second_scope))
        intent_path.write_text(json.dumps(intent))
        review_path.write_text(json.dumps(review))
        self.assertEqual(self.render(*args).stdout, '')
        L.add_request(str(self.root / 'requests.tsv'), dict(person_key='p2', archive=intent['institution'], channel='email',
                      status='planned', date=dt.datetime.now(dt.timezone.utc).date().isoformat()))
        got = self.render(*args)
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertIn('"pieces_checked": 2', got.stderr)

    def test_presend_requires_own_check_and_blocks_new_duplicate_even_with_new_subject_and_address(self):
        args = fixture(self.root)
        self.assertEqual(self.render(*args).returncode, 0)
        got = self.cli_call('pre-send', *args, '--message-revision', FAKE_MESSAGE_REVISION)
        self.assertEqual(json.loads(got.stdout)['status'], 'unverified-history')
        args = fixture(self.root, stage='pre-send')
        for revision in ('', '9' * 63, '8' * 64):
            refused = self.cli_call('pre-send', *args, '--message-revision', revision)
            self.assertNotEqual(refused.returncode, 0)
            self.assertEqual(json.loads(refused.stdout)['status'], 'unverified-message')
        got = self.cli_call('pre-send', *args, '--message-revision', FAKE_MESSAGE_REVISION)
        self.assertEqual(got.returncode, 0, got.stderr)
        self.assertFalse(json.loads(got.stdout)['send_authorized'])
        prior = dict(id='m-72', thread='t-12', to='alternate@example.org', account='agent@example.net',
                     subject='Pregunta anterior', date=dt.datetime.now(dt.timezone.utc).date().isoformat(),
                     topic='req/vil-7/orientation/1801')
        # A changed export without re-review never counts as a clean check.
        (self.root / 'sent.json').write_text(json.dumps([prior]))
        got = self.cli_call('pre-send', *args, '--message-revision', FAKE_MESSAGE_REVISION)
        self.assertEqual(json.loads(got.stdout)['status'], 'unverified-history')
        # The new, reviewed export includes an exact topic that the earlier stage could not see.
        args = fixture(self.root, stage='pre-send', history=[prior])
        got = self.cli_call('pre-send', *args, '--message-revision', FAKE_MESSAGE_REVISION)
        self.assertNotEqual(got.returncode, 0)
        self.assertEqual(json.loads(got.stdout), dict(status='already-requested', thread='t-12'))


    def test_shared_thread_subject_and_reference_do_not_carry_one_pieces_status_to_another(self):
        date = dt.datetime.now(dt.timezone.utc).date().isoformat()
        base = dict(thread='t-mixed', to='office@example.invalid', account='agent@example.net',
                    subject='Consulta de Villazul', ref='Libro 7, año 1801', date=date)
        # The exact reviewed links for this one outgoing mail cover two pieces, neither of them A.
        prior = dict(base, id='m-multiple')
        relations = {'m-multiple': ['vil-7/quote/B', 'vil-7/order/C']}
        got = self.render(*fixture(self.root, history=[prior], relations=relations))
        self.assertEqual(got.returncode, 0, got.stderr)
        # In a shared thread, one unattributed outgoing row is still ambiguous, not evidence for A.
        ambiguous = dict(base, id='m-ambiguous')
        got = self.render(*fixture(self.root, history=[prior, ambiguous], relations=relations))
        self.assertEqual(got.stdout, '')
        self.assertIn('ambiguous-history', got.stderr)
        # Either piece of a reviewed multi-piece mail blocks the exact scope. No mail row is copied.
        for order in (['vil-7/orientation/1801', 'vil-7/order/C'], ['vil-7/order/C', 'vil-7/orientation/1801']):
            got = self.render(*fixture(self.root, history=[prior], relations={'m-multiple': order}))
            self.assertEqual(got.stdout, '')
            self.assertIn('already-requested', got.stderr)
            self.assertIn('t-mixed', got.stderr)
