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


def test_freeing_an_unmarked_seat_clears_unneeded_yield(tmp_path):
    fill(tmp_path, ['collateral'] * 5)
    assert request(mk(tmp_path, 'request', lane='first'), NOW + 1) == 4
    run('release', mk(tmp_path, 'release', lane='lane4'), NOW + 2)
    seats = state_of(mk(tmp_path, 'status'))['seats']
    assert len(seats) == 4
    assert all(not row['yield'] and 'yield_for' not in row for row in seats.values())
    assert check(mk(tmp_path, 'check', lane='lane0'), NOW + 3) == 0
    assert check(mk(tmp_path, 'check', lane='first'), NOW + 4) == 0


def test_pause_and_resume_drop_expired_reservations_at_their_own_clock(tmp_path):
    fill(tmp_path, ['collateral'] * 5)
    for who in ('expired', 'later'):
        offset = 10 if who == 'expired' else 100
        assert request(mk(tmp_path, 'request', lane=who), NOW + offset) == 4
    run('pause', mk(tmp_path, 'pause', minutes=10), NOW + 311)
    state = state_of(mk(tmp_path, 'status'))
    assert list(state['waiters']) == ['later']
    assert all(not s['yield'] and 'yield_for' not in s for s in state['seats'].values())
    run('resume', mk(tmp_path, 'resume'), NOW + 401)
    state = state_of(mk(tmp_path, 'status'))
    assert state['pause_until'] == 0 and not state['waiters']
    assert all(not s['yield'] for s in state['seats'].values())
    assert check(mk(tmp_path, 'check', lane='lane0'), NOW + 402) == 0


def test_invalid_saved_shapes_are_never_replaced(tmp_path, capsys):
    from pathlib import Path
    path = Path(L.state_path(mk(tmp_path, 'status')))
    for payload in ('{"seats": []}', '{"waiters": {"demo": null}}', '{"pause_until": true}',
                    '{"pause_until": 1e999}', '{"pause_until": 0, "pause_until": 1}',
                    '{"seats": {"demo": {"at": 1, "until": 2, "task": "", "yield": false, "priority": []}}}',
                    '{"seats": {"demo": {"at": 1, "until": 2, "task": "", "yield": 0, "priority": "direct"}}}'):
        path.write_text(payload, encoding='utf-8')
        before = path.read_bytes()
        for args in (['status'], ['pause', '--minutes', '5'], ['resume']):
            assert L.main(['--dir', str(tmp_path), *args]) == 2
            out, err = capsys.readouterr()
            assert not out and err == 'gwt-lease: invalid lease state\n'
            assert path.read_bytes() == before and not path.with_suffix('.json.tmp').exists()


def test_invalid_new_state_is_not_written(tmp_path):
    from pathlib import Path
    import pytest
    path = Path(L.state_path(mk(tmp_path, 'status')))
    path.write_text('{}', encoding='utf-8')
    with pytest.raises(ValueError):
        with L.locked(str(path)) as state:
            state['seats'] = []
    assert path.read_bytes() == b'{}'


def test_private_from_creation_and_legacy_modes_are_tightened(tmp_path, monkeypatch):
    import os
    import stat
    from pathlib import Path
    folder = tmp_path / 'lease-test'
    state = folder / 'leases.json'
    lock = folder / 'leases.json.lock'
    mode = lambda path: stat.S_IMODE(path.stat().st_mode)
    open_fd = L.os.open
    make_temp = L.tempfile.mkstemp
    replace = L.os.replace
    seen = []

    def inspect_open(path, flags, mode=0o777, **kwargs):
        created = str(path) == str(lock) and not lock.exists()
        fd = open_fd(path, flags, mode, **kwargs)
        if created:
            assert stat.S_IMODE(os.fstat(fd).st_mode) == 0o600
        return fd

    def inspect_creation(*args, **kwargs):
        fd, source = make_temp(*args, **kwargs)
        assert stat.S_IMODE(os.fstat(fd).st_mode) == 0o600
        assert mode(lock) == 0o600
        return fd, source

    def inspect_replacement(source, dest):
        assert mode(Path(source)) == 0o600
        seen.append(Path(source))
        if state.exists():
            assert mode(state) == 0o600
        replace(source, dest)

    monkeypatch.setattr(L.os, 'open', inspect_open)
    monkeypatch.setattr(L.tempfile, 'mkstemp', inspect_creation)
    monkeypatch.setattr(L.os, 'replace', inspect_replacement)
    mask = os.umask(0)
    try:
        assert request(mk(folder, 'request', task='ejemplo inventado')) == 0
        assert mode(folder) == 0o700 and mode(state) == 0o600
        state.chmod(0o644)
        lock.chmod(0o644)
        assert check(mk(folder, 'check'), NOW + 1) == 0
        assert mode(state) == 0o600
        assert state_of(mk(folder, 'status'))['seats']['a']['task'] == 'ejemplo inventado'
        assert len(seen) == 2 and not any(src.exists() for src in seen)
    finally:
        os.umask(mask)


def test_write_failure_preserves_bytes_cleans_temporary_and_hides_path(tmp_path, monkeypatch, capsys):
    import errno
    path = tmp_path / 'leases.json'
    path.write_bytes(b'{"seats": {}, "waiters": {}, "pause_until": 0}\n')
    before = path.read_bytes()

    def fail_replace(src, dest):
        raise OSError(errno.EACCES, 'synthetic failure', str(dest))

    monkeypatch.setattr(L.os, 'replace', fail_replace)
    assert L.main(['--dir', str(tmp_path), 'status', '--json']) == 2
    out, err = capsys.readouterr()
    assert not out and err == 'gwt-lease: cannot access lease state\n'
    assert str(tmp_path) not in err and path.read_bytes() == before
    assert not list(tmp_path.glob('.leases-*.tmp'))


def test_legacy_waiter_keeps_fifo_on_retry_and_while_paused(tmp_path):
    for pause in (False, True):
        folder = tmp_path / str(pause)
        fill(folder, ['direct'] * 5)
        path = folder / 'leases.json'
        state = state_of(mk(folder, 'status'))
        state['waiters'] = {lane: {'priority': 'direct', 'task': '', 'at': NOW + n}
                            for n, lane in enumerate(('first', 'second'), 1)}
        path.write_text(json.dumps(state), encoding='utf-8')
        if pause:
            run('pause', mk(folder, 'pause'), NOW + 3)
            assert check(mk(folder, 'check', lane='first'), NOW + 5) == 3
            run('resume', mk(folder, 'resume'), NOW + 6)
        else:
            assert request(mk(folder, 'request', lane='first'), NOW + 5) == 4
        assert state_of(mk(folder, 'status'))['waiters']['first']['since'] == NOW + 1
        run('release', mk(folder, 'release', lane='lane0'), NOW + 7)
        assert check(mk(folder, 'check', lane='second'), NOW + 8) == 4
        assert check(mk(folder, 'check', lane='first'), NOW + 9) == 0


def test_legacy_waiter_claims_first_free_seat_on_its_first_retry(tmp_path):
    fill(tmp_path, ['direct'] * 4)
    path = tmp_path / 'leases.json'
    state = state_of(mk(tmp_path, 'status'))
    state['waiters'] = {
        'first': {'priority': 'direct', 'task': '', 'at': NOW + 1},
        'second': {'priority': 'direct', 'task': '', 'at': NOW + 2, 'since': NOW + 2},
    }
    path.write_text(json.dumps(state), encoding='utf-8')
    assert request(mk(tmp_path, 'request', lane='first'), NOW + 3) == 0
    assert 'second' in state_of(mk(tmp_path, 'status'))['waiters']


def test_overly_nested_state_has_no_traceback_or_rewrite(tmp_path, capsys):
    import sys
    path = tmp_path / 'leases.json'
    depth = sys.getrecursionlimit() + 50
    original = b'{"extension":' + b'[' * depth + b'0' + b']' * depth + b'}'
    path.write_bytes(original)
    assert L.main(['--dir', str(tmp_path), 'status', '--json']) == 2
    out, err = capsys.readouterr()
    assert not out and err == 'gwt-lease: invalid lease state\n'
    assert path.read_bytes() == original
    assert not list(tmp_path.glob('.leases-*.tmp'))


def test_legacy_waiter_with_since_after_at_loads_and_allows_commands(tmp_path):
    fill(tmp_path, ['sweep'] * 5)
    path = tmp_path / 'leases.json'
    state = state_of(mk(tmp_path, 'status'))
    state['waiters'] = {
        'retro': {'priority': 'direct', 'task': 'clock step', 'at': NOW + 9, 'since': NOW + 10},
    }
    path.write_text(json.dumps(state), encoding='utf-8')
    assert run('release', mk(tmp_path, 'release', lane='lane0'), NOW + 12) == 0
    saved = state_of(mk(tmp_path, 'status'))
    assert saved['waiters']['retro']['since'] == NOW + 10  # kept, so it never jumps an older waiter
    assert request(mk(tmp_path, 'request', lane='retro', priority='direct'), NOW + 5) == 0


def _two_waiters(folder):
    fill(folder, ['direct'] * 5)
    assert request(mk(folder, 'request', lane='first'), NOW + 100) == 4
    assert request(mk(folder, 'request', lane='second'), NOW + 110) == 4


def _first_is_served_first(folder, now):
    run('release', mk(folder, 'release', lane='lane0'), now)
    assert check(mk(folder, 'check', lane='second'), now + 1) == 4
    assert check(mk(folder, 'check', lane='first'), now + 2) == 0


def test_backward_clock_step_never_moves_a_retrying_waiter_ahead(tmp_path):
    _two_waiters(tmp_path)
    assert request(mk(tmp_path, 'request', lane='second'), NOW + 50) == 4  # the clock stepped back 60 s
    assert state_of(mk(tmp_path, 'status'))['waiters']['second']['since'] == NOW + 110
    _first_is_served_first(tmp_path, NOW + 51)


def test_backward_clock_step_while_paused_keeps_fifo(tmp_path):
    _two_waiters(tmp_path)
    run('pause', mk(tmp_path, 'pause'), NOW + 111)
    assert check(mk(tmp_path, 'check', lane='second'), NOW + 50) == 3
    run('resume', mk(tmp_path, 'resume'), NOW + 51)
    _first_is_served_first(tmp_path, NOW + 52)


def test_new_waiter_after_backward_clock_step_queues_behind_older_waiters(tmp_path):
    fill(tmp_path, ['direct'] * 5)
    assert request(mk(tmp_path, 'request', lane='first'), NOW + 100) == 4
    assert request(mk(tmp_path, 'request', lane='second'), NOW + 50) == 4  # arrives later, on a clock 50 s behind
    _first_is_served_first(tmp_path, NOW + 51)


def test_saved_since_after_at_is_not_clamped_ahead_of_older_waiters(tmp_path):
    fill(tmp_path, ['direct'] * 5)
    path = tmp_path / 'leases.json'
    state = state_of(mk(tmp_path, 'status'))
    state['waiters'] = {
        'first': {'priority': 'direct', 'task': '', 'at': NOW + 20, 'since': NOW + 20},
        'second': {'priority': 'direct', 'task': '', 'at': NOW + 15, 'since': NOW + 30},
    }
    path.write_text(json.dumps(state), encoding='utf-8')
    _first_is_served_first(tmp_path, NOW + 31)
