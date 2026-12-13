import argparse, contextlib, io, json, tempfile
import gwt_lease as L

NOW = 1_700_000_000


def mk(folder, cmd, lane='a', priority='direct', task='', minutes=5):
    return argparse.Namespace(dir=folder, cmd=cmd, lane=lane, priority=priority, task=task, minutes=minutes,
                              json=False)


def request(args, now=NOW):
    with contextlib.redirect_stdout(io.StringIO()):
        return L.cmd_request(args, now)


def check(args, now=NOW):
    with contextlib.redirect_stdout(io.StringIO()):
        return L.cmd_check(args, now)


def run(cmd, args, now=NOW):
    with contextlib.redirect_stdout(io.StringIO()):
        return getattr(L, 'cmd_' + cmd)(args, now)


def state_of(args):
    with open(L.state_path(args), encoding='utf-8') as f:
        return json.load(f)


def fill(folder, priorities, now=NOW):
    for n, prio in enumerate(priorities):
        assert request(mk(folder, 'request', lane=f'lane{n}', priority=prio), now) == 0


def test_five_seats_then_the_pool_is_full():
    folder = tempfile.mkdtemp()
    fill(folder, ['direct'] * 5)
    assert request(mk(folder, 'request', lane='late'), NOW) == 4


def test_a_waiting_lane_gets_the_seat_that_frees():
    folder = tempfile.mkdtemp()
    fill(folder, ['direct'] * 5)
    assert request(mk(folder, 'request', lane='w'), NOW) == 4
    run('release', mk(folder, 'release', lane='lane2'), NOW)
    assert check(mk(folder, 'check', lane='w'), NOW + 1) == 0


def test_a_higher_priority_request_marks_the_lowest_seat_to_yield():
    folder = tempfile.mkdtemp()
    fill(folder, ['collateral', 'sweep', 'blocked', 'sweep', 'collateral'])
    assert request(mk(folder, 'request', lane='boss'), NOW) == 4
    seats = state_of(mk(folder, 'status'))['seats']
    marked = [lane for lane, s in seats.items() if s['yield']]
    assert marked == ['lane1']  # the oldest sweep seat
    assert check(mk(folder, 'check', lane='lane1'), NOW + 1) == 5
    assert check(mk(folder, 'check', lane='lane2'), NOW + 1) == 0


def test_a_sweep_request_never_marks_a_yield():
    folder = tempfile.mkdtemp()
    fill(folder, ['sweep'] * 5)
    assert request(mk(folder, 'request', lane='more-sweep', priority='sweep'), NOW) == 4
    assert not any(s['yield'] for s in state_of(mk(folder, 'status'))['seats'].values())


def test_nothing_yields_to_an_equal_or_lower_priority():
    folder = tempfile.mkdtemp()
    fill(folder, ['direct'] * 5)
    assert request(mk(folder, 'request', lane='boss2', priority='blocked'), NOW) == 4
    assert not any(s['yield'] for s in state_of(mk(folder, 'status'))['seats'].values())


def test_a_seat_past_its_ten_minutes_frees_the_pool():
    folder = tempfile.mkdtemp()
    fill(folder, ['direct'] * 5)
    assert request(mk(folder, 'request', lane='late'), NOW + 601) == 0


def test_a_seat_still_inside_its_turn_keeps_the_pool_full():
    folder = tempfile.mkdtemp()
    fill(folder, ['direct'] * 5)
    assert request(mk(folder, 'request', lane='late'), NOW + 599) == 4


def test_a_stale_waiter_is_dropped():
    folder = tempfile.mkdtemp()
    fill(folder, ['direct'] * 5)
    request(mk(folder, 'request', lane='w'), NOW)
    assert len(state_of(mk(folder, 'status'))['waiters']) == 1
    request(mk(folder, 'request', lane='other'), NOW + 301)
    assert 'w' not in state_of(mk(folder, 'status'))['waiters']


def test_a_waiter_still_fresh_is_kept():
    folder = tempfile.mkdtemp()
    fill(folder, ['direct'] * 5)
    request(mk(folder, 'request', lane='w'), NOW)
    request(mk(folder, 'request', lane='other'), NOW + 299)
    assert 'w' in state_of(mk(folder, 'status'))['waiters']


def test_pause_refuses_requests_and_resume_clears():
    folder = tempfile.mkdtemp()
    run('pause', mk(folder, 'pause', minutes=10), NOW)
    assert request(mk(folder, 'request'), NOW + 1) == 3
    run('resume', mk(folder, 'resume'), NOW + 2)
    assert request(mk(folder, 'request'), NOW + 3) == 0


def test_a_pause_that_ended_lets_requests_through():
    folder = tempfile.mkdtemp()
    run('pause', mk(folder, 'pause', minutes=10), NOW)
    assert request(mk(folder, 'request'), NOW + 601) == 0


def test_a_shorter_pause_never_shortens_a_longer_one():
    folder = tempfile.mkdtemp()
    run('pause', mk(folder, 'pause', minutes=10), NOW)
    run('pause', mk(folder, 'pause', minutes=5), NOW + 1)
    assert state_of(mk(folder, 'status'))['pause_until'] == NOW + 600


def test_check_without_a_seat_or_a_wait_says_wait():
    assert check(mk(tempfile.mkdtemp(), 'check', lane='nobody'), NOW) == 4


def test_release_without_a_seat_is_a_noop():
    assert run('release', mk(tempfile.mkdtemp(), 'release', lane='nobody'), NOW) == 0


def test_a_bad_priority_is_refused():
    try:
        L.main(['--dir', tempfile.mkdtemp(), 'request', '--lane', 'a', '--priority', 'urgente'])
        raised = False
    except SystemExit as e:
        raised = e.code == 2
    assert raised


def test_status_lists_seats_and_waiters():
    folder = tempfile.mkdtemp()
    fill(folder, ['direct', 'blocked', 'direct', 'blocked', 'direct'])
    request(mk(folder, 'request', lane='w'), NOW)
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        assert L.cmd_status(mk(folder, 'status'), NOW + 5) == 0
    text = out.getvalue()
    assert 'seats 5/5' in text and 'waiters 1' in text and 'lane0 direct' in text


def test_a_seat_at_the_exact_end_of_its_turn_frees_the_pool():
    folder = tempfile.mkdtemp()
    fill(folder, ['direct'] * 5)
    assert request(mk(folder, 'request', lane='late'), NOW + 600) == 0


def test_a_waiter_exactly_five_minutes_old_is_dead():
    folder = tempfile.mkdtemp()
    fill(folder, ['direct'] * 5)
    request(mk(folder, 'request', lane='w'), NOW)
    request(mk(folder, 'request', lane='other'), NOW + 300)
    assert 'w' not in state_of(mk(folder, 'status'))['waiters']


def test_a_pause_ending_exactly_now_lets_requests_through():
    folder = tempfile.mkdtemp()
    run('pause', mk(folder, 'pause', minutes=10), NOW)
    assert request(mk(folder, 'request'), NOW + 600) == 0


def test_a_collateral_request_marks_a_sweep_seat_to_yield():
    folder = tempfile.mkdtemp()
    fill(folder, ['sweep'] * 5)
    assert request(mk(folder, 'request', lane='c', priority='collateral'), NOW) == 4
    assert any(s['yield'] for s in state_of(mk(folder, 'status'))['seats'].values())


def test_an_equal_priority_never_marks_a_yield():
    folder = tempfile.mkdtemp()
    fill(folder, ['direct'] * 5)
    assert request(mk(folder, 'request', lane='twin', priority='direct'), NOW) == 4
    assert not any(s['yield'] for s in state_of(mk(folder, 'status'))['seats'].values())


def test_a_sweep_never_takes_a_free_seat_ahead_of_a_waiting_direct():
    folder = tempfile.mkdtemp()
    fill(folder, ['collateral'] * 5)
    assert request(mk(folder, 'request', lane='boss'), NOW) == 4
    # the first seat runs out at NOW + 600 (fill starts at NOW); the direct keeps asking every 150 s
    for step in (150, 300, 450, 590):
        assert check(mk(folder, 'check', lane='boss'), NOW + step) == 4
    later = NOW + 601
    assert request(mk(folder, 'request', lane='sweeper', priority='sweep'), later) == 4
    assert check(mk(folder, 'check', lane='boss'), later + 1) == 0


def test_the_older_waiter_of_the_same_rank_is_served_first():
    folder = tempfile.mkdtemp()
    fill(folder, ['direct'] * 5)
    assert request(mk(folder, 'request', lane='first'), NOW) == 4
    assert request(mk(folder, 'request', lane='second'), NOW + 10) == 4
    run('release', mk(folder, 'release', lane='lane2'), NOW + 20)
    assert request(mk(folder, 'request', lane='second'), NOW + 21) == 4
    assert check(mk(folder, 'check', lane='first'), NOW + 22) == 0


def test_a_retrying_waiter_keeps_its_place_in_line():
    folder = tempfile.mkdtemp()
    fill(folder, ['direct'] * 5)
    assert request(mk(folder, 'request', lane='first'), NOW) == 4
    assert request(mk(folder, 'request', lane='second'), NOW + 10) == 4
    assert request(mk(folder, 'request', lane='first'), NOW + 100) == 4  # asks again: still the oldest
    run('release', mk(folder, 'release', lane='lane2'), NOW + 110)
    assert request(mk(folder, 'request', lane='second'), NOW + 111) == 4
    assert check(mk(folder, 'check', lane='first'), NOW + 112) == 0


def test_two_direct_waiters_do_not_mark_the_same_seat_twice():
    folder = tempfile.mkdtemp()
    fill(folder, ['collateral'] * 5)
    request(mk(folder, 'request', lane='d1'), NOW)
    request(mk(folder, 'request', lane='d2'), NOW + 1)
    seats = state_of(mk(folder, 'status'))['seats']
    assert len([lane for lane, s in seats.items() if s['yield']]) == 2


def test_waiter_polling_during_pause_stays_alive_and_keeps_since():
    folder = tempfile.mkdtemp()
    fill(folder, ['direct'] * 5)
    assert request(mk(folder, 'request', lane='w'), NOW) == 4
    run('pause', mk(folder, 'pause', minutes=10), NOW + 10)
    for step in (150, 300, 450):
        assert check(mk(folder, 'check', lane='w'), NOW + step) == 3
    w = state_of(mk(folder, 'status'))['waiters']['w']
    assert w['since'] == NOW
    assert w['at'] == NOW + 450


def test_repeated_waiter_polls_reuse_single_yield_reservation():
    folder = tempfile.mkdtemp()
    fill(folder, ['collateral'] * 5)
    assert request(mk(folder, 'request', lane='boss'), NOW) == 4
    for step in (50, 100, 150, 200):
        assert check(mk(folder, 'check', lane='boss'), NOW + step) == 4
    seats = state_of(mk(folder, 'status'))['seats']
    assert len([lane for lane, s in seats.items() if s['yield']]) == 1


def test_status_reports_waiting_time_from_since():
    folder = tempfile.mkdtemp()
    fill(folder, ['direct'] * 5)
    assert request(mk(folder, 'request', lane='w'), NOW) == 4
    assert check(mk(folder, 'check', lane='w'), NOW + 150) == 4
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        assert L.cmd_status(argparse.Namespace(dir=folder, json=True), NOW + 155) == 0
    data = json.loads(out.getvalue())
    assert data['waiters'][0]['waiting'] == 155


def test_empty_priority_is_refused_by_parser():
    try:
        L.main(['--dir', tempfile.mkdtemp(), 'request', '--lane', 'a', '--priority', ''])
        raised = False
    except SystemExit as e:
        raised = e.code == 2
    assert raised


def test_decision_time_is_sampled_after_acquiring_lock(monkeypatch):
    folder = tempfile.mkdtemp()
    fill(folder, ['direct'] * 5, now=NOW)
    clock = [NOW + 599]
    orig_locked = L.locked

    @contextlib.contextmanager
    def slow_locked(path):
        with orig_locked(path) as state:
            clock[0] = NOW + 601
            yield state

    monkeypatch.setattr(L, 'locked', slow_locked)
    monkeypatch.setattr(L.time, 'time', lambda: clock[0])
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = L.main(['--dir', folder, 'check', '--lane', 'lane0'])
    assert code == 4
    assert 'none' in out.getvalue()


def test_corrupt_state_file_is_not_reset_or_overwritten():
    folder = tempfile.mkdtemp()
    path = L.state_path(mk(folder, 'status'))
    with open(path, 'w', encoding='utf-8') as f:
        f.write('{broken json')
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        code = L.main(['--dir', folder, 'request', '--lane', 'a', '--priority', 'direct'])
    assert code == 2
    assert open(path, encoding='utf-8').read() == '{broken json'


def test_yield_reservation_cleared_when_waiter_releases_or_expires():
    folder = tempfile.mkdtemp()
    fill(folder, ['collateral'] * 5)
    assert request(mk(folder, 'request', lane='d1'), NOW) == 4
    assert request(mk(folder, 'request', lane='d2'), NOW + 1) == 4
    assert len([s for s in state_of(mk(folder, 'status'))['seats'].values() if s['yield']]) == 2
    run('release', mk(folder, 'release', lane='d1'), NOW + 2)
    seats = state_of(mk(folder, 'status'))['seats']
    assert len([s for s in seats.values() if s['yield']]) == 1
    assert check(mk(folder, 'check', lane='lane0'), NOW + 3) == 0
    assert check(mk(folder, 'check', lane='lane1'), NOW + 3) == 5
    # d2 expires after STALE_WAITER; lane1 no longer yields
    assert check(mk(folder, 'check', lane='lane1'), NOW + 305) == 0


def test_waiting_lane_re_requesting_lower_priority_does_not_outrank_itself():
    folder = tempfile.mkdtemp()
    fill(folder, ['direct'] * 5)
    assert request(mk(folder, 'request', lane='w', priority='direct'), NOW) == 4
    run('release', mk(folder, 'release', lane='lane0'), NOW + 5)
    assert request(mk(folder, 'request', lane='w', priority='sweep'), NOW + 10) == 0
