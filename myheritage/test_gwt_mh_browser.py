"""gwt_mh_browser without a browser: the pauses that protect the account, the paywall, the saved login, the captures.
Invented pages and ids, a fake Chrome, a fake clock. Run: cd myheritage && python3 -m pytest -q"""
import json, os, stat, struct, tempfile, types, unittest
from unittest import mock

from test_gwt_mh import FakePage, fake_playwright, offline_session, record_env
import gwt_mh as mh
import gwt_mh_browser as b


def png(width, height, tail=b''):
    return b'\x89PNG\r\n\x1a\n' + struct.pack('>I4sII', 13, b'IHDR', width, height) + b'\x08\x02\0\0\0' + bytes(4) + tail


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name


class Rest(Case):
    """docs/myheritage.md: rest 2-4 min every N page loads; 0 never rests."""

    def pauses(self, loads, every, logs=None):
        S, _ = offline_session(self.dir, FakePage())
        S.rest_every, S.log = every, (logs if logs is not None else []).append
        with mock.patch.object(b.time, 'sleep') as sleep:
            for n in range(loads):
                S._slot('page %d' % n)
        return [c.args[0] for c in sleep.call_args_list if c.args[0]]      # the jitter is 0 here

    def test_every_nth_load_rests_two_to_four_minutes(self):
        logs = []
        rests = self.pauses(7, 3, logs)
        self.assertEqual(len(rests), 2, 'loads 3 and 6 of 7')
        for seconds in rests:
            self.assertTrue(120 <= seconds <= 240, seconds)
        self.assertEqual([i for i, line in enumerate(logs) if line.startswith('rest ')], [2, 6], 'the rest comes before the load')

    def test_the_count_goes_on_in_the_next_run(self):
        self.assertEqual(self.pauses(2, 3), [])
        self.assertEqual(len(self.pauses(1, 3)), 1, 'short runs must not add up to a session that never rests')

    def test_zero_never_rests(self):
        self.assertEqual(self.pauses(5, 0), [])

    def test_a_damaged_count_starts_again(self):
        self.pauses(1, 3)
        with open(os.path.join(self.dir, 'g', 'mh-loads.json'), 'w') as f:
            f.write('{')
        self.assertEqual([len(self.pauses(2, 3)), len(self.pauses(1, 3))], [0, 1])

    def test_every_load_waits_a_random_time_after_its_slot(self):
        S, _ = offline_session(self.dir, FakePage())
        S.jitter = 8.0
        with mock.patch.object(b.time, 'sleep') as sleep, mock.patch.object(b.random, 'uniform', return_value=5.5) as pick:
            S._slot('a page')
        pick.assert_called_once_with(0, 8.0)
        sleep.assert_called_once_with(5.5)

    def test_a_session_rests_by_default(self):
        S = b.Session('', 'ana', os.path.join(self.dir, 'c'), os.path.join(self.dir, 'g'), 'lane')
        self.assertEqual((S.rest_every, S.jitter), (45, 8.0))


class PaywallPage(Case):
    def test_a_paywall_is_raised_recorded_and_never_cached(self):
        page = mh.HOST + '/paywall?itemId=9000002'
        S, _ = offline_session(self.dir, FakePage(), dict(record_env('Suscríbete'), final_url=page))
        url = mh.normalize_url(mh.record_url('40001', '9000002'))
        for _ in range(3):      # the first one changes the plan, which is part of the cache key; the third would hit it
            with self.assertRaises(b.Paywall) as stop:
                S.capture(url)
        self.assertEqual(stop.exception.exit_code, 5)
        self.assertEqual(stop.exception.envelope['final_url'], page)
        self.assertEqual(S.loaded, [url] * 3, 'a paywall answer must not be served from the cache')
        self.assertTrue([o for o in S.plan.observations() if o['signal'] == 'records' and o['value'] is False],
                        S.plan.observations())
        S.gate.wait('another-lane')      # a paywall is an answer, not a wall: the account goes on

    def test_a_page_that_opens_says_whether_it_came_from_the_cache(self):
        S, _ = offline_session(self.dir, FakePage(), record_env())
        url = mh.normalize_url(mh.record_url('40001', '9000002'))
        self.assertEqual([S.capture(url)['from_cache'], S.capture(url)['from_cache']], [False, True])
        self.assertEqual(S.loaded, [url])


class LargestImage(Case):
    def largest(self, *images):
        S, _ = offline_session(self.dir, FakePage())
        S.images = list(images)
        return S.largest_image()

    def test_a_blurred_preview_is_never_the_image(self):
        blurred = ('https://cdn.example/filters:blur(20)/page.jpg', png(4000, 3000))
        clear = ('https://cdn.example/page.jpg', png(400, 300))
        self.assertEqual(self.largest(blurred, clear), clear)
        self.assertIsNone(self.largest(blurred))

    def test_the_most_pixels_win_and_unreadable_bytes_do_not_count(self):
        small, big = ('https://cdn.example/s.png', png(10, 10)), ('https://cdn.example/b.png', png(20, 20))
        for order in ((small, big), (big, small)):
            self.assertEqual(self.largest(('https://cdn.example/x', b'not an image'), *order), big)
        self.assertIsNone(self.largest(('https://cdn.example/x', b'not an image')))


class SavedLogin(Case):
    def open(self, state):
        calls = []
        with fake_playwright(calls):
            with b.Session('http://cdp.invalid', 'ana', os.path.join(self.dir, 'c'), os.path.join(self.dir, 'g'), 'l',
                           storage_state=state, log=lambda m: None, lock_dir=os.path.join(self.dir, 'locks')):
                pass
        return calls

    def test_the_login_is_read_and_its_new_cookies_kept_for_the_owner_only(self):
        state = os.path.join(self.dir, 'ana.json')
        with open(state, 'w') as f:
            f.write('{"cookies": []}')
        os.chmod(state, 0o644)
        calls = self.open(state)
        self.assertEqual([kw.get('storage_state') for name, kw in (c for c in calls if c[0] == 'new_context')], [state])
        self.assertLess(calls.index(('storage_state', state)), calls.index(('close', 'ours')), 'saved before the context closes')
        with open(state) as f:
            self.assertEqual(json.load(f), {'cookies': ['refreshed']})
        self.assertEqual(stat.S_IMODE(os.stat(state).st_mode), 0o600)

    def test_without_a_login_file_none_is_read_or_written(self):
        calls = self.open(None)
        self.assertEqual([kw.get('storage_state') for name, kw in (c for c in calls if c[0] == 'new_context')], [None])
        self.assertFalse([c for c in calls if c[0] == 'storage_state'])


class Responses(Case):
    def test_only_the_search_answers_and_the_images_are_kept(self):
        def answer(url, method='GET', kind='xhr', ok=True, ctype='', body=b''):
            return types.SimpleNamespace(url=url, ok=ok, headers={'content-type': ctype}, body=lambda: body, json=lambda: {'a': 1},
                                         request=types.SimpleNamespace(method=method, resource_type=kind))
        search, image = mh.HOST + b.GRAPHQL, 'https://cdn.example/page.jpg'
        S, _ = offline_session(self.dir, FakePage())
        S._graphql = []
        for resp in (answer(search + '?token=x', 'POST'), answer(search, 'GET'), answer(mh.HOST + '/other', 'POST'),
                     answer(image, kind='image', ctype='image/jpeg', body=b'jpg'),
                     answer(image, kind='image', ctype='text/html', body=b'a wall'),
                     answer(image, kind='image', ctype='image/jpeg', body=b'gone', ok=False),
                     answer(image, kind='xhr', ctype='image/jpeg', body=b'script'),
                     types.SimpleNamespace()):       # a response that went away
            S._on_response(resp)
        self.assertEqual(S._graphql, [{'url': search, 'body': {'a': 1}}], 'the query string holds a token')
        self.assertEqual(S.images, [(image, b'jpg')])


if __name__ == '__main__':
    unittest.main()
