import io, json, os, re, subprocess, sys, tempfile, unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gwt_gate as G


class Clock:
    """Fake time: sleeping moves it forward, and every sleep is recorded."""
    def __init__(self, t=1_000_000.0):
        self.t, self.slept = t, []

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.slept.append(s)
        self.t += s


class GateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.clock = Clock()

    def tearDown(self):
        self.tmp.cleanup()

    def gate(self, **kw):
        return G.Gate(self.tmp.name, clock=self.clock, sleep=self.clock.sleep, **kw)

    def calls(self):
        return [line.split(' ', 1)[1].strip() for line in self.gate().last_calls(100)]

    def test_lanes_share_one_pace(self):
        g = self.gate(start=10)
        g.wait('a')
        g.wait('b')  # in another process this would be the same: the state is on disk
        self.assertEqual(self.clock.t, 1_000_010.0)
        self.assertEqual(self.calls(), ['call a gap=10', 'call b gap=10'])

    def test_a_hit_pauses_everyone_and_triples_the_gap(self):
        g = self.gate(start=10, pause=1200)
        g.wait('a')
        g.hit('a', 'HTTP 429')
        with self.assertRaises(G.Paused):
            g.wait('b')
        self.assertEqual({k: g.status()[k] for k in ('gap_s', 'paused_for_s')}, {'gap_s': 30, 'paused_for_s': 1200})
        self.clock.t += 1200 - 60  # one minute left: short enough to wait for
        g.wait('b')
        self.assertEqual(g.status()['paused_for_s'], 0)
        for _ in range(3):
            g.hit('a', 'again')
        self.assertEqual(g.status()['gap_s'], 60)  # never above the ceiling

    def paused_for(self, g):
        return g.status()['paused_for_s']

    def test_a_retry_after_longer_than_the_pause_lengthens_it(self):
        g = self.gate(start=10, pause=1200)
        g.hit('a', 'HTTP 429', retry_after='7200')
        self.assertEqual(self.paused_for(g), 7200)
        self.assertIn('HIT a HTTP 429 -> pause 120 min (Retry-After), gap=30s', self.calls())

    def test_a_retry_after_shorter_or_unreadable_never_shortens_the_pause(self):
        for value in ('30', '0', 'soon', '-5', '', None, 60):
            g = self.gate(start=10, pause=1200)
            g.hit('a', 'HTTP 429', retry_after=value)
            self.assertEqual(self.paused_for(g), 1200, repr(value))
            self.clock.t += 5000

    def test_a_retry_after_is_capped_at_a_day(self):
        g = self.gate(start=10, pause=1200)
        g.hit('a', 'HTTP 429', retry_after='99999999')
        self.assertEqual(self.paused_for(g), 24 * 3600)

    def test_a_retry_after_date_is_measured_against_the_servers_own_clock(self):
        g = self.gate(start=10, pause=1200)
        # the site's clock says 10:00:00 and asks for 12:00:00: two hours, whatever this machine thinks
        g.hit('a', 'HTTP 429', retry_after='Wed, 09 Dec 2026 12:00:00 GMT', server_date='Wed, 09 Dec 2026 10:00:00 GMT')
        self.assertEqual(self.paused_for(g), 7200)

    def test_a_retry_after_the_parser_rejects_is_ignored_whatever_delay_it_carries(self):
        g = self.gate(start=10, pause=1200)
        stub = G.gwt_retry_after.ParsedRetryAfter(ok=False, delay_seconds=5000.0)
        with mock.patch.object(G.gwt_retry_after, 'parse_retry_after', return_value=stub):
            g.hit('a', 'HTTP 429', retry_after='whatever')
        self.assertEqual(self.paused_for(g), 1200)

    def test_a_later_hit_never_shortens_the_pause_already_running(self):
        g = self.gate(start=10, pause=1200)
        g.hit('a', 'HTTP 429', retry_after='7200')
        self.clock.t += 60
        g.hit('a', 'HTTP 429')
        self.assertEqual(self.paused_for(g), 7200 - 60)

    def test_a_hit_never_shortens_a_block(self):
        g = self.gate(start=10, pause=1200)
        g.block(24, 'HTTP 403')
        g.hit('a', 'HTTP 429')
        self.assertEqual(self.paused_for(g), 24 * 3600)
        with self.assertRaises(G.Paused) as cm:
            g.wait('b')
        self.assertEqual(cm.exception.why, 'HTTP 403')
        self.assertIn('pause 1440 min', self.calls()[-1])

    def test_a_hit_with_a_retry_after_still_triples_the_gap(self):
        g = self.gate(start=10, pause=1200)
        g.hit('a', 'HTTP 429', retry_after='7200')
        self.assertEqual(g.status()['gap_s'], 30)

    def test_the_gap_shrinks_after_a_quiet_spell_down_to_the_floor(self):
        g = self.gate(start=10.0, floor=8.0, step_after=3600)
        g.wait('a')
        self.clock.t += 3600
        g.wait('a')
        self.assertEqual(g.status()['gap_s'], 8.0)
        self.clock.t += 7200
        g.wait('a')
        self.assertEqual(g.status()['gap_s'], 8.0)
        self.assertIn('pace gap=8.0s (60 min without a hit)', self.calls())

    def test_after_share_priority_calls_in_a_row_the_next_slot_is_open_to_any_lane(self):
        g = self.gate(start=10, priority={'urgent'}, share=2)
        g.wait('urgent'); g.wait('urgent')
        t = self.clock.t
        g.wait('other')  # the claim still holds, but two priority calls in a row used up the share
        self.assertEqual(self.clock.t, t + 10)
        g.wait('urgent')
        t = self.clock.t
        g.wait('other')  # one priority call since: the claim holds it back again
        self.assertEqual(self.clock.t, t + 15)

    def test_a_waiting_non_priority_lane_holds_back_during_the_claim(self):
        g = self.gate(start=10, priority={'urgent'}, share=3)
        g.wait('urgent')
        t = self.clock.t
        g.wait('other')
        self.assertEqual(self.clock.t, t + 15)  # 1.5 gaps of claim, not the plain 10 s gap

    def test_block_stops_everyone_with_its_reason(self):
        g = self.gate()
        g.block(6, 'account suspended')
        with self.assertRaises(G.Paused) as cm:
            g.wait('a')
        self.assertIn('account suspended', str(cm.exception))
        self.assertEqual(round(cm.exception.left), 6 * 3600)

    def test_wait_reports_the_text_of_the_hit(self):
        g = self.gate()
        g.hit('lane-a', 'HTTP 429 /search')
        with self.assertRaises(G.Paused) as cm:
            g.wait('lane-b')
        self.assertEqual(cm.exception.why, 'HTTP 429 /search')
        self.assertEqual(g.status()['why'], 'HTTP 429 /search')
        self.assertTrue(g.status()['last_hit'].endswith(' lane-a HTTP 429 /search'))

    def test_a_reason_ends_with_its_pause(self):
        g = self.gate(start=10)
        g.block(1, 'old block')
        self.clock.t += 7200
        g.wait('a')
        self.assertEqual(g.status()['why'], '')
        self.assertEqual(G.json.load(open(os.path.join(self.tmp.name, 'state.json')))['why'], '')
        g.hit('a', 'HTTP 429 new')
        with self.assertRaises(G.Paused) as cm:
            g.wait('b')
        self.assertEqual(cm.exception.why, 'HTTP 429 new')

    def test_dead_pauses_without_touching_the_gap(self):
        g = self.gate(start=10, pause=1200)
        g.dead('a', 'HTTP 401 session dead')
        self.assertEqual(g.status()['gap_s'], 10)
        self.assertEqual(g.status()['paused_for_s'], 1200)
        self.assertEqual(g.status()['why'], 'HTTP 401 session dead')

    def test_dead_does_not_shorten_a_block(self):
        g = self.gate(pause=1200)
        g.block(6, 'account suspended')
        g.dead('a', 'HTTP 401')
        self.assertEqual(g.status()['paused_for_s'], 6 * 3600)
        self.assertEqual(g.status()['why'], 'account suspended')
        self.assertIn('DEAD a HTTP 401 -> pause kept (account suspended), gap=15.0s', self.calls())
        g.clear('relogged')
        self.assertIn('CLEAR relogged (was: account suspended)', self.calls())

    def test_status_drops_a_reason_once_its_pause_has_run_out(self):
        g = self.gate(start=10)
        g.block(1, 'old')
        self.clock.t += 7200  # no wait in between
        self.assertEqual(g.status()['why'], '')

    def test_denied_neither_pauses_nor_moves_the_gap(self):
        g = self.gate(start=10)
        g.wait('a')
        before = dict(G.json.load(open(os.path.join(self.tmp.name, 'state.json'))))
        g.denied('a', 'HTTP 403 /record/1')
        after = G.json.load(open(os.path.join(self.tmp.name, 'state.json')))
        self.assertEqual(after['pause_until'], before['pause_until'])
        self.assertEqual(after['gap'], 10)
        self.assertIn('DENIED a HTTP 403 /record/1', self.calls())

    def test_clear_ends_a_pause_and_logs_why(self):
        g = self.gate(start=10)
        g.block(24, 'ip blocked')
        g.clear('unblocked by support')
        self.assertEqual(g.status()['paused_for_s'], 0)
        self.assertEqual(g.status()['why'], '')
        self.assertEqual(G.json.load(open(os.path.join(self.tmp.name, 'state.json')))['why'], '')
        self.assertIn('CLEAR unblocked by support (was: ip blocked)', self.calls())
        g.wait('a')  # no exit 3, no long sleep
        self.assertLessEqual(sum(self.clock.slept), 10)

    def test_the_gap_is_rounded_in_the_log(self):
        g = self.gate(start=8.2)
        g.hit('a', 'x')
        self.assertIn('HIT a x -> pause 20 min, gap=24.6s', self.calls())
        self.clock.t += 1200  # wait out the pause
        g.wait('a')
        self.assertIn('call a gap=24.6', self.calls())

    def test_an_existing_state_file_is_kept(self):
        with open(os.path.join(self.tmp.name, 'state.json'), 'w') as f:
            json.dump({'gap': 22.5, 'last': 0.0, 'pause_until': self.clock.t + 3000, 'last_hit': self.clock.t,
                       'last_step': self.clock.t, 'why': 'from before'}, f)
        with self.assertRaises(G.Paused):
            self.gate().wait('a')
        self.assertEqual(self.gate().status()['gap_s'], 22.5)

    def test_reread_token(self):
        path = os.path.join(self.tmp.name, 'tok')
        self.assertIsNone(G.reread_token(path, 'old'))  # no file: dead
        with open(path, 'w') as f:
            f.write('old\n')
        self.assertIsNone(G.reread_token(path, 'old'))  # unchanged: dead
        with open(path, 'w') as f:
            f.write('new\n')
        self.assertEqual(G.reread_token(path, 'old'), 'new')  # refreshed: retry once with it


class CliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        self.tmp.cleanup()

    def cli(self, *argv, env=None):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, env or {}), redirect_stdout(out), redirect_stderr(err):
            code = G.main(['--dir', self.tmp.name, *argv])
        return code, out.getvalue(), err.getvalue()

    def test_wait_exits_3_while_paused_and_dead_exits_4(self):
        self.assertEqual(self.cli('wait', 'a')[0], 0)
        code, _, err = self.cli('dead', 'a', 'records')
        self.assertEqual(code, 4)
        code, _, err = self.cli('wait', 'b')
        self.assertEqual(code, 3)
        self.assertIn('paused for 20 more minutes', err)
        code, out, _ = self.cli('status')
        self.assertEqual(json.loads(out.splitlines()[0])['gap_s'], 15.0)  # a 401 says nothing about the rate
        self.assertIn('DEAD a HTTP 401 session dead records', out)

    def test_settings_from_the_environment_and_flags(self):
        self.cli('hit', 'a', 'x', env={'GWT_GATE_PAUSE': '600', 'GWT_GATE_START': '2'})
        code, out, _ = self.cli('status')
        self.assertEqual(json.loads(out.splitlines()[0])['paused_for_s'], 600)
        self.assertEqual(json.loads(out.splitlines()[0])['gap_s'], 6.0)
        self.assertEqual(self.cli('wait', 'a')[0], 3)
        self.cli('--pause', '900', 'hit', 'a', 'y', env={'GWT_GATE_PAUSE': '600'})  # a flag beats the environment
        self.assertEqual(json.loads(self.cli('status')[1].splitlines()[0])['paused_for_s'], 900)

    def test_status_denied_and_clear(self):
        self.cli('hit', 'a', 'HTTP 429 /search')
        code, out, _ = self.cli('status')
        st = json.loads(out.splitlines()[0])
        self.assertEqual(st['why'], 'HTTP 429 /search')
        self.assertTrue(st['last_hit'].endswith('a HTTP 429 /search'))
        code, _, err = self.cli('wait', 'b')
        self.assertIn('HTTP 429 /search', err)
        self.assertEqual(self.cli('denied', 'b', '/record/1')[0], 0)
        self.assertEqual(json.loads(self.cli('status')[1].splitlines()[0])['gap_s'], st['gap_s'])
        self.assertEqual(self.cli('clear', 'false', 'alarm')[0], 0)
        self.assertEqual(self.cli('wait', 'b')[0], 0)
        out = self.cli('status')[1]
        self.assertIn('DENIED b HTTP 403 /record/1', out)
        self.assertIn('CLEAR false alarm (was: HTTP 429 /search)', out)

    def test_two_processes_share_the_state(self):
        exe = [sys.executable, '-I', os.path.join(HERE, 'gwt-gate'), '--dir', self.tmp.name]
        subprocess.run(exe + ['hit', 'a', 'HTTP 403'], check=True)
        r = subprocess.run(exe + ['wait', 'b'], capture_output=True, text=True)
        self.assertEqual(r.returncode, 3, r.stderr)


NOTE = ("import sys\n"
        "with open(sys.argv[1], 'a') as f:\n"
        "    f.write('\\x1f'.join(sys.argv[2:]) + '\\n')\n")
FIXTURES = os.path.join(HERE, '..', 'myheritage', 'fixtures')


class HumanAuthProfileTest(unittest.TestCase):
    """Captchas park the gate for a person, a 401 parks one account, a site's limits cap the pace."""
    gate, calls, tearDown = GateTest.gate, GateTest.calls, GateTest.tearDown

    def setUp(self):
        GateTest.setUp(self)
        self.out = os.path.join(self.tmp.name, 'notices.txt')
        self.script = os.path.join(self.tmp.name, 'note.py')
        with open(self.script, 'w') as f:
            f.write(NOTE)
        self.notify = f'{sys.executable} -I {self.script} {self.out} {{site}} {{lane}} {{url}} {{what}}'
        self.sleeps = 0

    def notices(self):
        try:
            with open(self.out) as f:
                return [line.rstrip('\n').split('\x1f') for line in f]
        except OSError:
            return []

    def capped_sleep(self, s):  # a wait-clear that never stops fails the test instead of hanging it
        self.sleeps += 1
        if self.sleeps > 200:
            raise RuntimeError('wait-clear never stopped')
        self.clock.sleep(s)

    def test_human_parks_every_lane_and_notifies_once_per_parking(self):
        g = self.gate(start=10, notify=self.notify)
        self.assertTrue(g.human('lane-a', 'hCaptcha', 'https://example.org/search?q=1'))
        self.assertFalse(g.human('lane-b', 'hCaptcha again'))  # same parking: no second notice
        self.assertEqual(self.notices(), [[os.path.basename(self.tmp.name), 'lane-a',
                                           'https://example.org/search?q=1', 'hCaptcha']])
        for lane in ('lane-a', 'lane-c'):
            with self.assertRaises(G.Paused) as cm:
                g.wait(lane)
            self.assertEqual(cm.exception.left, G.PARKED)
        self.assertIn('until it is cleared', str(cm.exception))
        self.assertIn('hCaptcha', cm.exception.why)
        self.assertEqual(g.status()['gap_s'], 30)  # a captcha is a rate answer too
        self.assertEqual(g.status()['human']['lane'], 'lane-a')
        self.clock.t += 10 * 86400  # no timer ends the parking
        with self.assertRaises(G.Paused):
            g.wait('lane-a')
        g.clear('solved it by hand')
        self.assertIn('CLEAR solved it by hand (was: a person: hCaptcha)', self.calls())
        g.wait('lane-a')
        self.assertTrue(g.human('lane-a', 'second captcha'))  # a new parking notifies again
        self.assertEqual(len(self.notices()), 2)

    def test_notify_fills_each_word_alone_and_never_runs_a_shell(self):
        g = self.gate(notify=self.notify)
        marker = os.path.join(self.tmp.name, 'pwned')
        what = f'two words; touch {marker} $(touch {marker}) `touch {marker}`'
        g.human('a', what, 'https://example.org/a b')
        self.assertEqual(self.notices()[0][2:], ['https://example.org/a b', what])
        self.assertFalse(os.path.exists(marker))

    def test_a_failing_notify_command_is_logged_not_raised(self):
        g = self.gate(notify='/nonexistent/notify {what}')
        g.human('a', 'captcha')
        self.assertTrue(any(c.startswith('NOTIFY a exit=FileNotFoundError') for c in self.calls()))

    def test_wait_clear_stops_at_once_when_the_probe_cannot_run(self):
        g = G.Gate(self.tmp.name, clock=self.clock, sleep=self.capped_sleep)
        g.human('a', 'captcha')
        with self.assertRaises(OSError):
            g.wait_clear('/nonexistent/probe --check', every=60, timeout=3600)
        self.assertEqual(self.sleeps, 0)  # never two hours of retries on a probe that does not exist
        self.assertTrue(any(c.startswith('WAIT-CLEAR the probe cannot run') for c in self.calls()))

    def test_wait_clear_releases_when_the_probe_passes(self):
        flag = os.path.join(self.tmp.name, 'solved')
        g = G.Gate(self.tmp.name, clock=self.clock, notify=self.notify,
                   sleep=lambda s: (self.capped_sleep(s), self.sleeps == 3 and open(flag, 'w').close()))
        g.human('a', 'captcha')
        probe = f'{sys.executable} -I -c "import os,sys; sys.exit(0 if os.path.exists(sys.argv[1]) else 1)" {flag}'
        self.assertTrue(g.wait_clear(probe, every=60, timeout=3600))
        self.assertEqual(self.sleeps, 3)
        self.assertEqual(len(self.notices()), 1)  # passed before the timeout: no reminder
        g.wait('a')
        self.assertTrue(any(c.startswith('CLEAR probe passed') for c in self.calls()))

    def test_a_passing_probe_ends_the_parking_but_not_a_block(self):
        g = G.Gate(self.tmp.name, clock=self.clock, sleep=self.capped_sleep)
        g.block(24, 'account suspended')
        g.human('a', 'captcha')
        ok = f'{sys.executable} -I -c "raise SystemExit(0)"'
        self.assertTrue(g.wait_clear(ok, every=60, timeout=3600))
        self.assertNotIn('human', g.status())
        with self.assertRaises(G.Paused) as cm:
            g.wait('a')
        self.assertEqual(cm.exception.why, 'account suspended')  # the block still runs
        g.clear('lifted')  # by hand, clear ends both
        g.wait('a')

    def test_wait_clear_reminds_once_after_the_timeout_then_gives_up_parked(self):
        g = G.Gate(self.tmp.name, clock=self.clock, sleep=self.capped_sleep, notify=self.notify)
        g.human('a', 'captcha', 'https://example.org/')
        fail = f'{sys.executable} -I -c "raise SystemExit(1)"'
        self.assertFalse(g.wait_clear(fail, every=600, timeout=1800))
        n = self.notices()
        self.assertEqual([x[3] for x in n], ['captcha', 'still waiting: captcha'])  # first notice + one reminder
        self.assertEqual(round(self.clock.t - 1_000_000), 3600)
        with self.assertRaises(G.Paused):
            g.wait('a')

    def test_a_probe_that_times_out_counts_as_a_failed_probe(self):
        g = G.Gate(self.tmp.name, clock=self.clock, sleep=self.capped_sleep)
        g.human('a', 'captcha')
        answers = iter([subprocess.TimeoutExpired('probe', 60), subprocess.CompletedProcess('probe', 0)])

        def run(*args, **kwargs):
            a = next(answers)
            if isinstance(a, Exception):
                raise a
            return a
        with mock.patch.object(G.subprocess, 'run', run):
            self.assertTrue(g.wait_clear('probe --check', every=60, timeout=3600))
        self.assertEqual(self.sleeps, 1)  # a hung probe is retried, never a traceback

    def test_wait_clear_stops_at_once_when_someone_cleared_by_hand(self):
        g = G.Gate(self.tmp.name, clock=self.clock, sleep=self.capped_sleep)
        self.assertTrue(g.wait_clear(f'{sys.executable} -I -c "raise SystemExit(1)"'))
        self.assertEqual(self.sleeps, 0)

    def test_auth_expired_parks_one_account_and_keeps_the_gap(self):
        session = os.path.join(self.tmp.name, 'session.txt')
        with open(session, 'w') as f:
            f.write('old')
        g = self.gate(start=10, pause=1200)
        g.auth_expired('a', 'acct-1', session, 'HTTP 401')
        st = g.status()
        self.assertEqual((st['gap_s'], st['paused_for_s'], st['auth_expired']), (10, 0, ['acct-1']))
        with self.assertRaises(G.Paused) as cm:
            g.wait('a', account='acct-1')
        self.assertIn('acct-1', str(cm.exception))
        g.wait('b', account='acct-2')  # another account goes on
        g.wait('c')                    # and so does a lane that names no account
        self.assertEqual(sum(self.clock.slept), 10)  # one plain gap, no pause
        os.utime(session, ns=(0, os.stat(session).st_mtime_ns + 10 ** 9))  # someone signed in again
        g.wait('a', account='acct-1')
        self.assertIn(f'AUTH acct-1 session renewed ({session})', self.calls())
        self.assertNotIn('auth_expired', g.status())

    def test_a_relative_session_path_holds_from_any_directory(self):
        os.makedirs(os.path.join(self.tmp.name, 'one', 'sub'))
        with open(os.path.join(self.tmp.name, 'one', 'sub', 'tok'), 'w') as f:
            f.write('old')
        here = os.getcwd()
        try:
            os.chdir(os.path.join(self.tmp.name, 'one'))
            self.gate().auth_expired('a', 'acct-1', 'sub/tok', 'HTTP 401')
            os.chdir('sub')  # a lane started elsewhere: 'sub/tok' no longer exists from here
            with self.assertRaises(G.Paused):
                self.gate().wait('b', account='acct-1')
        finally:
            os.chdir(here)

    def test_invalid_auth_ceiling_cannot_disable_the_timeout(self):
        before = set(os.listdir(self.tmp.name))
        for value in ('nan', 'inf', '-1'):
            with redirect_stderr(io.StringIO()):
                self.assertEqual(G.main(['--dir', self.tmp.name, '--auth-ceiling', value, 'wait', 'a']), 2)
        self.assertEqual(set(os.listdir(self.tmp.name)), before)

    def test_legacy_parking_starts_the_ceiling_on_first_wait(self):
        g = self.gate(auth_ceiling=10)
        g.auth_expired('a', 'account', os.path.join(self.tmp.name, 'missing'), 'expired')
        g._locked(lambda state: state['auth']['account'].pop('at'))
        with self.assertRaises(G.Paused):
            g.wait('a', account='account')
        self.clock.t += 11
        with self.assertRaises(G.AuthDead):
            g.wait('a', account='account')

    def test_a_second_report_of_the_same_dead_session_keeps_the_first_time(self):
        session = os.path.join(self.tmp.name, 'session.txt')
        with open(session, 'w') as f:
            f.write('old')
        g = self.gate(auth_ceiling=10)
        g.auth_expired('a', 'acct-1', session, 'HTTP 401')
        self.clock.t += 9
        g.auth_expired('b', 'acct-1', session, 'HTTP 401')  # another lane meets the same dead session
        self.clock.t += 2
        with self.assertRaises(G.AuthDead):  # 11 s dead, not 2
            g.wait('a', account='acct-1')
        os.utime(session, ns=(0, os.stat(session).st_mtime_ns + 10 ** 9))  # renewed, then dead again
        g.auth_expired('a', 'acct-1', session, 'HTTP 401')
        with self.assertRaises(G.Paused):  # a new session starts a new period
            g.wait('a', account='acct-1')

    def test_auth_parking_expires_at_the_ceiling(self):
        session = os.path.join(self.tmp.name, 'session.txt')
        with open(session, 'w') as f:
            f.write('old')
        g = self.gate(start=10)
        g.auth_expired('a', 'acct-1', session, 'HTTP 401')
        self.clock.t += 7201  # past the default auth ceiling (2 h) without a new sign-in
        with self.assertRaises(G.AuthDead) as cm:
            g.wait('a', account='acct-1')
        self.assertIn('acct-1', str(cm.exception))
        self.assertIn('still dead', str(cm.exception))
        self.assertIn('auth_expired', g.status(), 'the parking stays: every run exits 4 until the file changes')
        with self.assertRaises(G.AuthDead):
            g.wait('a', account='acct-1')
        os.utime(session, ns=(0, os.stat(session).st_mtime_ns + 10 ** 9))  # a late sign-in still resumes
        g.wait('a', account='acct-1')
        self.assertNotIn('auth_expired', g.status())

    def test_auth_parking_before_the_ceiling_stays_parked(self):  # the negative control
        session = os.path.join(self.tmp.name, 'session.txt')
        with open(session, 'w') as f:
            f.write('old')
        g = self.gate(start=10)
        g.auth_expired('a', 'acct-1', session, 'HTTP 401')
        self.clock.t += 7199
        with self.assertRaises(G.Paused):
            g.wait('a', account='acct-1')

    def test_clear_releases_an_expired_account(self):
        session = os.path.join(self.tmp.name, 'never-rewritten.txt')
        g = self.gate()
        g.auth_expired('a', 'acct-1', session, 'HTTP 401')
        g.clear('signed in through the browser')
        g.wait('a', account='acct-1')
        self.assertNotIn('auth_expired', g.status())
        self.assertIn('CLEAR signed in through the browser (was: session of acct-1)', self.calls())

    def test_hit_triples_the_gap_where_auth_expired_does_not(self):  # the positive control
        g = self.gate(start=10)
        g.hit('a', 'HTTP 429')
        self.assertEqual(g.status()['gap_s'], 30)

    def test_a_per_hour_cap_refuses_the_next_request_in_the_hour(self):
        g = self.gate(start=1, floor=1, per_hour=3, max_wait=120)
        for _ in range(3):
            g.wait('a')
        with self.assertRaises(G.Paused) as cm:
            g.wait('a')
        self.assertIn('3 requests an hour', cm.exception.why)
        self.assertAlmostEqual(cm.exception.left, 3600 - 2, delta=1)
        self.clock.t += 3600
        g.wait('a')
        self.assertEqual(g.status()['limits'], {'per_hour': 3, 'burst': None, 'cooldown_s': 0})

    def test_a_burst_spaces_calls_by_the_cooldown(self):
        g = self.gate(start=1, floor=1, burst=1, cooldown=5)
        g.wait('a')
        t = self.clock.t
        g.wait('b')
        self.assertEqual(self.clock.t, t + 5)  # the Crawl-delay, not the 1 s gap
        g2 = self.gate(start=1, floor=1, burst=2, cooldown=60)
        self.clock.t += 120
        t = self.clock.t
        g2.wait('a'); g2.wait('a'); g2.wait('a')
        self.assertEqual(self.clock.t, t + 60)  # two in a row, the third waits out the window

    def test_a_burst_alone_keeps_only_its_cooldown_of_history(self):
        g = self.gate(start=1, floor=1, burst=1, cooldown=1)
        for _ in range(50):
            g.wait('a')
        self.assertLessEqual(len(g._locked(dict)['recent']), 1)  # not an hour of call times rewritten on every call

    def test_eta(self):
        g = self.gate(start=10)
        self.assertEqual(g.eta(0), 0)
        self.assertEqual(g.eta(4), 30)
        self.assertEqual(self.gate(start=10, burst=1, cooldown=120).eta(4), 360)
        g.hit('a', 'x')
        self.assertEqual(g.eta(1), 1200)
        g.human('a', 'captcha')
        self.assertIsNone(g.eta(1))

    def test_eta_counts_a_spent_per_hour_cap(self):
        g = self.gate(start=1, floor=1, per_hour=3, max_wait=120)
        for _ in range(3):
            g.wait('a')
        self.assertAlmostEqual(g.eta(1), 3600 - 2, delta=1)  # the next call waits out the hour, not the gap
        self.assertEqual(len(g._locked(dict)['recent']), 3)  # eta reads the history, it never saves a pruned one

    def test_challenge_names_the_vendor(self):
        def page(name):
            with open(os.path.join(FIXTURES, name), 'rb') as f:
                return f.read()
        self.assertEqual(G.challenge(page('imperva.html')), 'imperva')
        self.assertEqual(G.challenge(page('imperva_es.html').decode()), 'hcaptcha')
        self.assertEqual(G.challenge('', 'https://validate.perfdrive.com/?ssa=1'), 'perfdrive')
        self.assertEqual(G.challenge('<script>window._cf_chl_opt={cvId: "3"};</script>'), 'cloudflare')
        # Cloudflare puts this script on ordinary pages too, so on its own it is no wall
        self.assertIsNone(G.challenge('<ul><li>Record 1, 1890</li></ul>'
                                      '<script src="/cdn-cgi/challenge-platform/scripts/jsd/main.js"></script>'))
        self.assertEqual(G.challenge('<title>Just a moment...</title>'), 'cloudflare')
        self.assertEqual(G.challenge('<div class="g-recaptcha" data-sitekey="x"></div>'), 'recaptcha')
        self.assertIsNone(G.challenge('<p>Fill in the captcha field of our contact form.</p>'))
        self.assertIsNone(G.challenge(b''))

    def test_challenge_names_the_anubis_page(self):
        # the page AD41 answers with in place of a manifest or image (from #327's fixture)
        self.assertEqual(G.challenge(b'<title>Access verification</title><script id="anubis_challenge">{}</script>'),
                         'anubis')
        self.assertEqual(G.challenge('<script src="/.within.website/x/cmd/anubis/static/js/main.mjs"></script>'),
                         'anubis')
        self.assertEqual(G.challenge('', 'https://archive.example.invalid/.within.website/x/cmd/anubis/api/pass-challenge'),
                         'anubis')
        # an Anubis wall that embeds a captcha widget keeps its own name
        self.assertEqual(G.challenge('<script id="anubis_challenge"></script><div class="h-captcha"></div>'
                                     '<script src="https://www.google.com/recaptcha/api.js"></script>'), 'anubis')
        # a register entry or a museum page that names the god is not a wall
        self.assertIsNone(G.challenge('<p>Statuette of Anubis, the jackal god</p>'))
        # a page whose text names the script id, with no challenge script, is not a wall either
        self.assertIsNone(G.challenge('<p>Configure anubis_challenge here</p>'))

    def test_the_shipped_profiles_load_and_cite_a_source(self):
        rows = G.load_profiles()
        self.assertGreater(len(rows), 0)
        for host, r in rows.items():
            self.assertRegex(r['notes'], r'https://\S+', host)
            self.assertTrue(r['per_hour'] or r['burst'], host)

    def test_a_bad_profiles_file_is_refused(self):
        bad = os.path.join(self.tmp.name, 'p.tsv')
        for text in ('host\tper_hour\n', 'host\tper_hour\tburst\tcooldown_s\tfresh_profile\tnotes\nx\t\t2\t\tno\tn\n',
                     'host\tper_hour\tburst\tcooldown_s\tfresh_profile\tnotes\nx\tmany\t\t\tno\tn\n',
                     'host\tper_hour\tburst\tcooldown_s\tfresh_profile\tnotes\nx\t-3\t\t\tno\tn\n',
                     'host\tper_hour\tburst\tcooldown_s\tfresh_profile\tnotes\nx\t\t1\n'):  # a short row
            with open(bad, 'w') as f:
                f.write(text)
            with self.assertRaises(ValueError):
                G.load_profiles(bad)
        with mock.patch.object(G, 'default_profiles', return_value=bad):  # no path given: the error names the file
            with self.assertRaisesRegex(ValueError, '^' + re.escape(bad) + ':'):
                G.load_profiles()


class CliHumanProfileTest(unittest.TestCase):
    setUp, tearDown, cli = CliTest.setUp, CliTest.tearDown, CliTest.cli

    def test_profile_flags_and_errors(self):
        prof = os.path.join(self.tmp.name, 'p.tsv')
        with open(prof, 'w') as f:
            f.write('# invented\nhost\tper_hour\tburst\tcooldown_s\tfresh_profile\tnotes\n'
                    'records.example.org\t2\t1\t5\tyes\tinvented https://example.org/robots.txt\n')
        code, out, _ = self.cli('--profiles', prof, '--profile', 'https://records.example.org/search', 'status')
        self.assertEqual(json.loads(out.splitlines()[0])['limits'], {'per_hour': 2, 'burst': 1, 'cooldown_s': 5.0})
        code, out, _ = self.cli('--profiles', prof, '--profile', 'records.example.org', '--per-hour', '9', 'status')
        self.assertEqual(json.loads(out.splitlines()[0])['limits']['per_hour'], 9)  # a flag beats the profile
        code, _, err = self.cli('--profiles', prof, '--profile', 'other.example.org', 'status')
        self.assertEqual(code, 2)
        self.assertIn('no profile for other.example.org', err)
        self.assertEqual(self.cli('--profile', 'www.loc.gov', 'status')[0], 0)  # the shipped file
        self.assertEqual(self.cli('--profile', 'https://WWW.loc.gov:443/search/?q=x', 'status')[0], 0)  # port dropped
        for flags in (('--per-hour', '0'), ('--burst', '-1', '--cooldown', '5'), ('--cooldown', '-5')):
            code, _, err = self.cli(*flags, 'wait', 'a')
            self.assertEqual(code, 2, flags)  # never a traceback, never a silent "no limit"
            self.assertIn('must be', err)

    def test_challenge_on_a_file_it_cannot_read_exits_2_not_1(self):
        code, out, err = self.cli('challenge', os.path.join(self.tmp.name, 'missing.html'))
        self.assertEqual((code, out), (2, ''))  # 1 means "no wall": a missing page must never read as that
        self.assertIn('missing.html', err)

    def test_a_notice_that_fails_is_said_on_stderr_with_exit_1(self):
        code, _, err = self.cli('--notify', '/nonexistent/notify {url}', 'human', 'a', 'captcha', '--url', 'https://x.example/')
        self.assertEqual(code, 1)
        self.assertIn('the notice failed', err)
        self.assertEqual(self.cli('wait', 'a')[0], 3)  # still parked: the parking itself worked

    def test_a_bad_notify_or_probe_template_exits_2_before_anything_happens(self):
        code, _, err = self.cli('--notify', 'curl -d {"text":"{what}"} https://hooks.example.invalid',
                                'human', 'a', 'captcha')
        self.assertEqual(code, 2)
        self.assertIn('{{', err)  # tells how to write a literal brace
        self.assertEqual(self.cli('wait', 'a')[0], 0)  # nothing was parked
        self.assertEqual(self.cli('--notify', "echo 'unclosed", 'human', 'a', 'captcha')[0], 2)
        self.assertEqual(self.cli('wait-clear', '--probe', "echo 'unclosed")[0], 2)
        self.cli('human', 'a', 'captcha')
        code, _, err = self.cli('wait-clear', '--probe', '/nonexistent/probe')
        self.assertEqual(code, 2)
        self.assertIn('/nonexistent/probe', err)

    def test_auth_expired_and_eta(self):
        session = os.path.join(self.tmp.name, 'tok')
        open(session, 'w').close()
        self.assertEqual(self.cli('auth-expired', 'a', '--account', 'x', '--session', session)[0], 4)
        self.assertEqual(self.cli('wait', 'a', '--account', 'x')[0], 3)
        self.assertEqual(self.cli('wait', 'b')[0], 0)
        code, out, _ = self.cli('eta', '3')
        self.assertEqual(json.loads(out), {'requests': 3, 'eta_s': 45, 'parked': False})

    def test_smoke_a_fake_reader_meets_a_captcha(self):
        """A fake reader saves an answer, finds the wall, parks the gate; a person solves it; work resumes."""
        out = os.path.join(self.tmp.name, 'notices.txt')
        script = os.path.join(self.tmp.name, 'note.py')
        with open(script, 'w') as f:
            f.write(NOTE)
        page = os.path.join(FIXTURES, 'imperva.html')
        exe = [sys.executable, '-I', os.path.join(HERE, 'gwt-gate'), '--dir', self.tmp.name,
               '--notify', f'{sys.executable} -I {script} {out} {{site}} {{what}}']
        run = lambda *a: subprocess.run(exe + list(a), capture_output=True, text=True)
        self.assertEqual(run('wait', 'reader').returncode, 0)
        r = run('challenge', page)
        self.assertEqual((r.returncode, r.stdout.strip()), (0, 'imperva'))
        self.assertEqual(run('human', 'reader', r.stdout.strip(), '--url', 'https://example.org/').returncode, 0)
        r = run('wait', 'other')
        self.assertEqual(r.returncode, 3)
        self.assertIn('until it is cleared', r.stderr)
        self.assertEqual(run('wait-clear', '--probe', f'{sys.executable} -I -c pass').returncode, 0)
        self.assertNotIn('human', json.loads(run('status').stdout.splitlines()[0]))
        self.assertIn('CLEAR probe passed', run('status').stdout)
        with open(out) as f:
            self.assertEqual(f.read().count('\n'), 1)
        self.assertEqual(run('challenge', os.path.join(FIXTURES, 'catalog.html')).returncode, 1)


class FailClosedStateTest(unittest.TestCase):
    """A state.json that cannot be trusted may hide a running pause: no call is allowed until someone runs clear."""
    setUp, tearDown, cli = CliTest.setUp, CliTest.tearDown, CliTest.cli

    def path(self, name):
        return os.path.join(self.tmp.name, name)

    def write(self, name, data):
        with open(self.path(name), 'wb') as f:
            f.write(data)

    def read(self, name):
        with open(self.path(name), 'rb') as f:
            return f.read()

    def assert_closed(self, *said):
        code, out, err = self.cli('wait', 'b')
        self.assertEqual((code, out), (2, ''))
        for text in ('no call is allowed', 'calls.log', 'clear "<reason>"', *said):
            self.assertIn(text, err)
        with self.assertRaises(G.StateError):
            G.Gate(self.tmp.name).wait('b')
        if os.path.exists(self.path('calls.log')):
            self.assertNotIn(b' call b ', self.read('calls.log'))

    def test_a_truncated_or_corrupt_state_never_ends_a_block(self):
        self.cli('block', '2', 'account suspended')
        whole = self.read('state.json')
        for data in (b'', whole[:len(whole) // 2], b'not json', b'\xff\xfe\x00'):
            with self.subTest(data=data):
                self.write('state.json', data)
                self.assert_closed('cannot read')
                self.assertEqual(self.read('state.json'), data)  # left as it was, to look at
        self.write('state.json', whole)  # the file comes back from a copy: the block still runs
        self.assertEqual(self.cli('wait', 'b')[0], 3)

    def test_a_truncated_state_never_ends_a_parking_for_a_person(self):
        self.cli('human', 'a', 'captcha')
        self.write('state.json', self.read('state.json')[:-1])
        self.assert_closed()

    def test_valid_json_that_is_not_a_state_the_gate_saved_is_refused(self):
        self.cli('block', '2', 'account suspended')
        whole = json.loads(self.read('state.json'))
        cases = [None, [], {}, 7]
        for key in ('gap', 'last', 'pause_until', 'last_hit', 'last_step'):
            cases += [{k: v for k, v in whole.items() if k != key}, {**whole, key: 'x'}, {**whole, key: True},
                      {**whole, key: None}, {**whole, key: float('nan')}]
        for state in cases:
            with self.subTest(state=state):
                self.write('state.json', json.dumps(state).encode())
                self.assert_closed('has no valid')

    @unittest.skipIf(os.geteuid() == 0, 'root reads every file')
    def test_a_state_it_may_not_read_is_refused_and_clear_recovers(self):
        self.cli('block', '2', 'account suspended')
        os.chmod(self.path('state.json'), 0)
        self.assert_closed('PermissionError')
        self.assertEqual(self.cli('clear', 'the block is over')[0], 0)
        self.assertEqual(self.cli('wait', 'b')[0], 0)

    def test_a_deleted_state_is_refused_when_the_dir_shows_earlier_use(self):
        for left in ('calls.log', 'state.json.tmp', 'state.json.bad'):
            with self.subTest(left=left), tempfile.TemporaryDirectory() as root:
                open(os.path.join(root, left), 'w').close()
                with self.assertRaises(G.StateError) as cm:
                    G.Gate(root).wait('b')
                self.assertIn(left, str(cm.exception))
        self.cli('block', '2', 'account suspended')
        os.remove(self.path('state.json'))
        self.assert_closed('is missing')

    def test_the_first_use_starts_fresh_even_beside_a_lone_lock_file(self):
        self.assertEqual(self.cli('wait', 'a')[0], 0)
        with tempfile.TemporaryDirectory() as root:
            open(os.path.join(root, 'lock'), 'w').close()  # another process is about to save the first state
            G.Gate(root).wait('a')
            self.assertEqual(sorted(os.listdir(root)), ['calls.log', 'lock', 'state.json'])

    def test_every_verb_but_clear_refuses_and_changes_nothing(self):
        self.cli('hit', 'a', 'HTTP 429')
        self.write('state.json', b'{')
        log = self.read('calls.log')
        for argv in (('hit', 'a', 'x'), ('denied', 'a', 'x'), ('dead', 'a', 'x'), ('block', '1', 'x'), ('status',),
                     ('human', 'a', 'x'), ('eta', '3'), ('wait-clear', '--probe', 'true'),
                     ('auth-expired', 'a', '--account', 'x', '--session', self.path('tok'))):
            with self.subTest(argv=argv):
                code, out, err = self.cli(*argv)
                self.assertEqual((code, out), (2, ''))
                self.assertIn('no call is allowed', err)
        self.assertEqual((self.read('state.json'), self.read('calls.log')), (b'{', log))
        self.assertEqual(self.cli('challenge', self.path('calls.log'))[0], 1)  # needs no state

    def test_clear_recovers_keeps_the_damaged_file_and_says_so_in_the_log(self):
        self.cli('block', '2', 'account suspended')
        self.write('state.json', b'{"gap": 1')
        self.assertEqual(self.cli('clear', 'read the log')[0], 0)
        self.assertEqual(self.read('state.json.bad'), b'{"gap": 1')
        self.assertIn(b'CLEAR read the log (was: state.json missing or unreadable)', self.read('calls.log'))
        self.assertEqual(self.cli('wait', 'b')[0], 0)
        os.remove(self.path('state.json'))
        self.assertEqual(self.cli('wait', 'b')[0], 2)
        self.assertEqual(self.cli('clear', 'read the log')[0], 0)  # nothing to keep this time
        self.assertEqual(self.cli('wait', 'b')[0], 0)

    def test_a_passing_probe_never_recovers_a_state(self):
        self.cli('human', 'a', 'captcha')
        self.write('state.json', b'')
        with self.assertRaises(G.StateError):
            G.Gate(self.tmp.name).clear('probe passed', human_only=True)
        self.assertEqual(self.read('state.json'), b'')

    def test_a_caller_that_handles_a_parking_stops_on_a_bad_state_too(self):
        self.write('state.json', b'')
        with self.assertRaises(G.Paused) as cm:
            G.Gate(self.tmp.name).wait('a')
        self.assertEqual(cm.exception.left, G.PARKED)

    def test_the_command_in_the_message_runs_as_written(self):
        with tempfile.TemporaryDirectory(prefix='gate dir ') as root:
            with open(os.path.join(root, 'state.json'), 'w'):
                pass
            with self.assertRaises(G.StateError) as cm:
                G.Gate(root).wait('a')
            argv = G.shlex.split(re.search(r'run: gwt-gate (.*? clear "<reason>")', str(cm.exception)).group(1))
            self.assertEqual(G.main(argv), 0)
            G.Gate(root).wait('a')
        with tempfile.TemporaryDirectory() as parent:
            old = os.getcwd()
            os.chdir(parent)
            try:
                os.mkdir('-gate')
                open(os.path.join('-gate', 'state.json'), 'w').close()
                with self.assertRaises(G.StateError) as cm:
                    G.Gate('-gate').wait('a')
                argv = G.shlex.split(re.search(r'run: gwt-gate (.*? clear "<reason>")', str(cm.exception)).group(1))
                self.assertEqual(G.main(argv), 0)
                G.Gate('-gate').wait('a')
            finally:
                os.chdir(old)

    def test_malformed_human_values_are_refused_and_clear_recovers(self):
        self.cli('block', '2', 'account suspended')
        whole = json.loads(self.read('state.json'))
        whole['why'] = ''
        bad_humans = [True, [], {}, {'lane': 'a', 'what': 'captcha'},
                      {'lane': 'a', 'what': 'captcha', 'url': '', 'at': 123}]
        for bad in bad_humans:
            with self.subTest(human=bad):
                self.write('state.json', json.dumps({**whole, 'human': bad}).encode())
                self.assert_closed('human')
        self.write('state.json', json.dumps({**whole, 'human': True}).encode())
        self.assertEqual(self.cli('clear', 'recovered')[0], 0)
        self.assertEqual(self.cli('wait', 'b')[0], 0)

    def test_human_retries_unsent_notice_after_folder_sync_error(self):
        out = os.path.join(self.tmp.name, 'notices.txt')
        script = os.path.join(self.tmp.name, 'note.py')
        with open(script, 'w') as f:
            f.write(NOTE)
        notify_cmd = f'{sys.executable} -I {script} {out} {{site}} {{lane}} {{url}} {{what}}'
        g = G.Gate(self.tmp.name, notify=notify_cmd)
        with mock.patch.object(G, '_sync_dir', side_effect=OSError(G.errno.EIO, 'sync boom')):
            with self.assertRaises(G.DurabilityError):
                g.human('lane-a', 'hCaptcha', 'https://example.org/c')
        self.assertFalse(os.path.exists(out))
        self.assertFalse(g.human('lane-b', 'hCaptcha again'))
        self.assertEqual(len(open(out).read().splitlines()), 1)
        # a state saved before `notified` existed defaults to already notified
        state = json.loads(self.read('state.json'))
        state['human'].pop('notified', None)
        self.write('state.json', json.dumps(state).encode())
        self.assertFalse(g.human('lane-c', 'hCaptcha again'))
        self.assertEqual(len(open(out).read().splitlines()), 1)
        self.assertIn('no new notice', self.read('calls.log').decode().splitlines()[-1])

    def test_folder_sync_failure_reports_visible_update_distinctly(self):
        self.cli('human', 'a', 'captcha')
        with mock.patch.object(G, '_sync_dir', side_effect=OSError(G.errno.EIO, 'sync boom')):
            code, _out, err = self.cli('wait-clear', '--probe', 'true')
        self.assertEqual(code, 1)
        self.assertIn('state.json was updated and is visible', err)
        self.assertNotIn('the probe cannot run', err)

    def test_a_save_syncs_the_file_before_the_rename_and_the_folder_after(self):
        done, sync, replace = [], os.fsync, os.replace
        g = G.Gate(self.tmp.name)

        def fsync(fd):
            st = os.fstat(fd)
            tmp = self.path('state.json.tmp')
            if os.path.exists(tmp) and st.st_ino == os.stat(tmp).st_ino:
                json.loads(self.read('state.json.tmp'))  # the whole state is in the file, not in a buffer
                done.append('file')
            elif st.st_ino == os.stat(self.tmp.name).st_ino:
                done.append('folder')
            sync(fd)
        with mock.patch.object(G.os, 'fsync', fsync), \
                mock.patch.object(G.os, 'replace', lambda a, b: (done.append('rename'), replace(a, b))):
            g.block(2, 'account suspended')
        self.assertEqual(done, ['file', 'rename', 'folder'])

    def test_a_file_that_cannot_be_synced_never_replaces_the_state(self):
        g = G.Gate(self.tmp.name)
        g.block(2, 'account suspended')
        before = self.read('state.json')
        with mock.patch.object(G.os, 'fsync', side_effect=OSError(5, 'I/O error')), self.assertRaises(OSError):
            g.clear('x')
        self.assertEqual(self.read('state.json'), before)

    def test_only_a_file_system_without_folder_sync_is_let_be(self):
        for code, raises in ((G.errno.EINVAL, False), (G.errno.ENOTSUP, False), (G.errno.EIO, True)):
            with self.subTest(code=code), mock.patch.object(G.os, 'fsync', side_effect=OSError(code, 'x')):
                if raises:
                    self.assertRaises(OSError, G._sync_dir, self.tmp.name)
                else:
                    G._sync_dir(self.tmp.name)



class OneNoticeTest(unittest.TestCase):
    """Lanes that meet the same captcha together tell the person once, and each says what really happened."""
    calls, notices = GateTest.calls, HumanAuthProfileTest.notices

    def setUp(self):
        HumanAuthProfileTest.setUp(self)
        self.g = G.Gate(self.tmp.name, notify=self.notify)

    tearDown = GateTest.tearDown

    def lane(self, name, notify=None):
        return subprocess.Popen([sys.executable, os.path.join(HERE, 'gwt_gate.py'), '--dir', self.tmp.name, '--notify',
                                 notify or self.notify, 'human', name, 'captcha'], stderr=subprocess.PIPE, text=True)

    def unsent(self):
        """A parking whose notice never went out, as a lane that died in between leaves it."""
        with mock.patch.object(self.g, '_tell'):
            self.assertTrue(self.g.human('lane-a', 'captcha'))
        return self.g.status()['human']['id']

    def held(self):
        lk = open(os.path.join(self.tmp.name, 'notify.lock'), 'w')
        self.addCleanup(lk.close)
        G.fcntl.flock(lk, G.fcntl.LOCK_EX)
        return lk

    def test_ten_lanes_at_once_send_one_notice(self):
        slow = os.path.join(self.tmp.name, 'slow.py')
        with open(slow, 'w') as f:  # slow enough for every lane to arrive while the first notice is on its way
            f.write('import sys, time\ntime.sleep(1.5)\nopen(sys.argv[1], "a").write(sys.argv[2] + "\\n")\n')
        procs = [self.lane(f'lane-{n}', f'{sys.executable} -I {slow} {self.out} {{lane}}') for n in range(10)]
        errs = [p.communicate(timeout=60)[1] for p in procs]
        self.assertEqual([p.returncode for p in procs], [0] * 10, errs)
        self.assertEqual(len(self.notices()), 1)
        self.assertEqual(sum('no new notice' in e for e in errs), 9)

    def test_a_second_lane_does_not_wait_for_a_notice_on_its_way(self):
        self.unsent()
        self.held()
        p = self.lane('lane-b')
        try:
            _, err = p.communicate(timeout=20)
        except subprocess.TimeoutExpired:
            p.kill()
            p.communicate()
            self.fail('the second lane waited for the notice of the first')
        self.assertEqual((p.returncode, self.notices()), (0, []))
        self.assertIn('no new notice', err)

    def test_the_first_lane_says_the_notice_went_out_when_another_lane_sent_it(self):
        parking = self.unsent()
        self.assertFalse(self.g.human('lane-b', 'captcha'))
        self.g.notice = None
        self.g._tell(parking, wait=True)
        self.assertEqual((self.g.notice, len(self.notices())), (0, 1))

    def test_a_parking_that_ended_gets_no_notice(self):
        self.unsent()
        self.g._tell('0' * 32, wait=True)  # the parking it was for ended and another began
        self.assertEqual(self.notices(), [])

    def test_a_parking_cleared_while_the_notice_is_sent_stays_cleared(self):
        def solved(*a):
            self.g.clear('solved')
            return 0
        with mock.patch.object(self.g, 'notify', side_effect=solved):
            self.assertTrue(self.g.human('lane-a', 'captcha'))
        self.assertIsNone(self.g.status().get('human'))

    def test_a_parking_that_begins_in_the_second_the_last_one_ended_gets_its_own_notice(self):
        told = []

        def solved_and_parked_again(lane, *a):
            told.append(lane)
            if len(told) == 1:
                self.g.clear('solved')
                with mock.patch.object(self.g, '_tell'):
                    self.g.human('lane-b', 'captcha')
            return 0
        with mock.patch.object(self.g, 'clock', return_value=1.8e9), \
                mock.patch.object(self.g, 'notify', side_effect=solved_and_parked_again):
            self.g.human('lane-a', 'captcha')
            self.assertIs(self.g.status()['human']['notified'], False)
            self.g.human('lane-c', 'captcha')
            self.assertIs(self.g.status()['human']['notified'], True)
        self.assertEqual(told, ['lane-a', 'lane-b'])

    def test_a_parking_an_older_version_saved_still_gets_its_notice(self):
        self.unsent()
        self.g._locked(lambda s: s['human'].pop('id'))
        self.g.human('lane-b', 'captcha')
        self.assertEqual(len(self.notices()), 1)
        self.assertIs(self.g.status()['human']['notified'], True)

    def test_a_retried_notice_reports_its_own_outcome(self):
        self.unsent()
        p = self.lane('lane-b', '/nonexistent/notify {what}')
        self.assertIn('nobody was told', p.communicate(timeout=30)[1])
        self.assertEqual(p.returncode, 1)
        p = self.lane('lane-c')
        self.assertIn('its first notice had not gone out, this one did', p.communicate(timeout=30)[1])
        self.assertEqual((p.returncode, len(self.notices())), (0, 1))

    def test_a_lane_with_no_command_leaves_the_notice_to_a_lane_that_has_one(self):
        parking = self.unsent()
        silent = G.Gate(self.tmp.name)
        self.assertFalse(silent.human('lane-b', 'captcha'))
        silent._tell(parking, wait=True)
        self.assertIs(self.g.status()['human']['notified'], False)
        self.g._tell(parking, wait=True)  # the lane that began the parking, second to the lock
        self.assertEqual((self.g.notice, len(self.notices())), (0, 1))
        self.assertIs(self.g.status()['human']['notified'], True)

    def test_a_lane_with_no_command_never_takes_the_turn_of_one_that_has_one(self):
        self.unsent()
        silent = G.Gate(self.tmp.name)
        with mock.patch.object(silent, '_tell') as tell:
            silent.human('lane-b', 'captcha')
        tell.assert_not_called()


if __name__ == '__main__':
    unittest.main()
