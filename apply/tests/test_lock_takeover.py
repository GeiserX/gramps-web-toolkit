"""Taking over an expired lock: invented runs on an in-memory server, exactly one of them may win."""

import json

import pytest
from fake_api import FakeGrampsWeb

from gwt_apply import lock as lockmod
from gwt_apply.client import Client, Retryable
from gwt_apply.lock import LOCK_HANDLE, LockHeld, TreeLock, read_lock

NOTE = f"/api/notes/{LOCK_HANDLE}"


@pytest.fixture
def clock(monkeypatch):
    now = [1_800_000_000.0]
    monkeypatch.setattr(lockmod, "_now", lambda: now[0])
    monkeypatch.setattr(lockmod.socket, "gethostname", lambda: "host-test")
    return now


def server(version="3.27.2"):
    f = FakeGrampsWeb()
    f.api_version = version
    return f


def lock(f, run, **kw):
    c = Client("https://gw.example", "u", "pw", tree="tree-test", dry_run=False, session=f)
    c.login()
    return TreeLock(c, run, retry_wait=0, **kw)


def expired(f, clock):
    """A holder that died: its note is in the tree and its lease is over."""
    lock(f, "run-dead").acquire()
    clock[0] += 901
    f.calls.clear()


def holder(f):
    return json.loads(f.store["notes"][LOCK_HANDLE]["text"]["string"])["run"]


def before_request(f, when, act):
    """Run `act` once, right before the first request for which when(n, method, path) holds."""
    real, state = f.request, {"n": 0, "armed": True}

    def request(method, url, **kw):
        if state["armed"]:
            state["n"] += 1
            if when(state["n"], method, url.removeprefix("https://gw.example")):
                state["armed"] = False
                act()
        return real(method, url, **kw)
    f.request = request
    return state


def attempt(tree_lock, **kw):
    try:
        tree_lock.acquire(**kw)
        return True
    except LockHeld:
        return False


def test_two_applies_that_saw_the_same_expired_lock_have_exactly_one_winner(clock):
    f = server()
    expired(f, clock)
    a, b = lock(f, "run-a"), lock(f, "run-b")
    # B has read the expired note twice and is about to write; A takes the lock over right there
    before_request(f, lambda n, method, path: method == "PUT", a.acquire)
    with pytest.raises(LockHeld, match="another apply took or renewed the lock first: run run-a"):
        b.acquire()
    assert holder(f) == "run-a"
    assert [m for m, p in f.calls if p == NOTE and m != "GET"] == ["PUT", "PUT"], "A's PUT, then B's refused one"
    b.release()  # what the CLI does on the way out
    assert holder(f) == "run-a"
    a.refresh()
    a.release()
    assert LOCK_HANDLE not in f.store["notes"]


def test_exactly_one_apply_wins_wherever_the_other_one_comes_in(clock):
    asked = 0
    for k in range(1, 100):
        f = server()
        expired(f, clock)
        a, b = lock(f, "run-a"), lock(f, "run-b")
        won = {}
        state = before_request(f, lambda n, method, path, k=k: n == k, lambda: won.update(a=attempt(a)))
        won["b"] = attempt(b)
        if state["armed"]:
            break  # B is done in fewer than k requests
        asked = k
        assert sorted(won.values()) == [False, True], f"A came in before request {k} of B: {won}"
        assert holder(f) == ("run-a" if won["a"] else "run-b")
        assert not [c for c in f.calls if c[0] == "DELETE"], "a takeover never deletes the note"
    assert asked >= 5  # read, version, read, PUT, readback


def test_a_takeover_updates_the_note_in_place_with_the_etag_it_read(clock):
    f = server()
    expired(f, clock)
    want = f'"{f._hash(f.store["notes"][LOCK_HANDLE])}"'
    mine = lock(f, "run-mine")
    f.calls.clear(), f.headers.clear()
    assert "took over the lock of run run-dead" in mine.acquire()
    writes = [(m, h.get("If-Match")) for (m, p), h in zip(f.calls, f.headers) if m != "GET"]
    assert writes == [("PUT", want)]
    note = f.store["notes"][LOCK_HANDLE]
    assert (note["private"], note["gramps_id"]) == (True, "GWTLOCK")
    assert read_lock(mine.c)["expires_ts"] == mine.expires == clock[0] + 900


@pytest.mark.parametrize("version", ["3.25.3", "3.23.1", None])
def test_an_older_server_refuses_an_expired_lock_without_break_lock(clock, version):
    f = server(version)
    expired(f, clock)
    before = json.dumps(f.store)
    for run in ("run-a", "run-b"):
        with pytest.raises(LockHeld, match=r"run run-dead .*has expired.*3\.26\.0 or later.*--break-lock"):
            lock(f, run).acquire()
    assert f.writes() == [] and json.dumps(f.store) == before
    mine = lock(f, "run-mine")
    assert "took over the lock of run run-dead" in mine.acquire(break_lock=True)
    assert holder(f) == "run-mine"
    mine.release()
    assert LOCK_HANDLE not in f.store["notes"]
    assert lock(f, "run-next").acquire() is None  # a free tree is taken as before


@pytest.mark.parametrize("etag", [None, 'W/"abc"'])
def test_a_new_server_without_a_strong_etag_is_treated_like_an_older_one(clock, etag):
    f = server()
    expired(f, clock)
    real = f.request

    def request(method, url, **kw):
        r = real(method, url, **kw)
        r.headers = {"ETag": etag} if etag else {}
        return r
    f.request = request
    with pytest.raises(LockHeld, match="a strong ETag"):
        lock(f, "run-a").acquire()
    assert f.writes() == [] and holder(f) == "run-dead"
    lock(f, "run-a").acquire(break_lock=True)
    assert holder(f) == "run-a"


def test_break_lock_takes_a_live_lock_and_two_of_them_have_one_winner(clock):
    f = server()
    lock(f, "run-live").acquire()
    a, b = lock(f, "run-a"), lock(f, "run-b")
    assert not attempt(a)
    before_request(f, lambda n, method, path: method == "PUT", lambda: a.acquire(break_lock=True))
    with pytest.raises(LockHeld, match="run-a"):
        b.acquire(break_lock=True)
    assert holder(f) == "run-a"


def test_a_holder_that_renews_during_the_takeover_keeps_its_lock(clock):
    f = server()
    slow, b = lock(f, "run-slow"), lock(f, "run-b")
    slow.acquire()
    clock[0] += 901
    before_request(f, lambda n, method, path: method == "PUT", slow.refresh)
    with pytest.raises(LockHeld, match="took or renewed the lock first: run run-slow"):
        b.acquire()
    assert holder(f) == "run-slow"


def test_a_refresh_that_loses_to_a_takeover_says_the_lock_is_lost(clock):
    f = server()
    slow, b = lock(f, "run-slow"), lock(f, "run-b")
    slow.acquire()
    clock[0] += 901
    ended = slow.expires
    before_request(f, lambda n, method, path: method == "PUT", b.acquire)
    with pytest.raises(LockHeld, match="lost the lock"):
        slow.refresh()
    assert holder(f) == "run-b"
    assert slow.expires == ended, "a lease that was not renewed never counts as renewed"


def test_a_late_release_never_deletes_the_lock_of_the_run_that_took_over(clock):
    f = server()
    slow, b = lock(f, "run-slow"), lock(f, "run-b")
    slow.acquire()
    clock[0] += 901
    won = []
    # B comes in after `slow` has read its own expired note, right before any write or delete
    f.calls.clear()
    before_request(f, lambda n, method, path: n > 1, lambda: won.append(attempt(b)))
    slow.release()
    assert won == [True] and holder(f) == "run-b"
    assert not [c for c in f.calls if c[0] == "DELETE"]


def test_near_expiry_release_expires_with_fenced_put_and_never_deletes_successor(clock):
    # Without a race: in the second half of its lease (400s left <= 450s), release uses a fenced PUT, not DELETE
    f = server()
    slow, b = lock(f, "run-slow"), lock(f, "run-b")
    slow.acquire()
    clock[0] += 500  # 400s left, inside the half-TTL (450s) margin
    f.calls.clear()
    slow.release()
    assert [m for m, p in f.calls if p == NOTE and m != "GET"] == ["PUT"]
    assert read_lock(slow.c)["expires_ts"] <= clock[0]
    assert b.acquire() is not None and holder(f) == "run-b"

    # With a race between the pre-write read and the release PUT: B takes over after expiry; A's PUT gets 412 Stale
    f2 = server()
    slow2, b2 = lock(f2, "run-slow"), lock(f2, "run-b")
    slow2.acquire()
    clock[0] += 890
    f2.calls.clear()

    def expire_and_takeover():
        clock[0] += 15  # slow2's lease expires during the stall
        assert attempt(b2) is True

    before_request(f2, lambda n, method, path: method == "PUT", expire_and_takeover)
    slow2.release()  # Stale is caught cleanly; never raises and never deletes B's lock
    assert holder(f2) == "run-b"
    assert not [c for c in f2.calls if c[0] == "DELETE"]


@pytest.mark.parametrize("second_etag", [None, 'W/"weak"'])
def test_second_get_without_strong_etag_refuses_takeover_without_writing(clock, second_etag):
    f = server()
    expired(f, clock)
    real, note_gets = f.request, [0]

    def drop_second_etag(method, url, **kw):
        r = real(method, url, **kw)
        if method == "GET" and url.endswith(NOTE):
            note_gets[0] += 1
            if note_gets[0] >= 2:
                r.headers = {"ETag": second_etag} if second_etag else {}
        return r

    f.request = drop_second_etag
    a = lock(f, "run-a")
    with pytest.raises(LockHeld, match="a strong ETag"):
        a.acquire()
    assert a.expires == 0.0
    assert f.writes() == [] and holder(f) == "run-dead"
    # With --break-lock it falls through to delete + create and succeeds
    note_gets[0] = 0
    assert "took over the lock of run run-dead" in lock(f, "run-b").acquire(break_lock=True)
    assert holder(f) == "run-b"


def test_semantic_preimage_check_still_detects_concurrent_takeover_even_if_second_get_drops_etag(clock):
    f = server()
    expired(f, clock)
    a, b = lock(f, "run-a"), lock(f, "run-b")
    real, note_gets = f.request, [0]

    def swap_and_drop_etag(method, url, **kw):
        if method == "GET" and url.endswith(NOTE):
            note_gets[0] += 1
            if note_gets[0] == 2:
                f.request = real
                a.acquire()
                r = real(method, url, **kw)
                r.headers = {}
                return r
        return real(method, url, **kw)

    f.request = swap_and_drop_etag
    with pytest.raises(LockHeld, match="another apply took or renewed the lock first: run run-a"):
        b.acquire()
    assert holder(f) == "run-a"


def test_release_contains_cleanup_errors_and_legacy_server_deletes_without_put(clock, tmp_path, monkeypatch):
    import signal
    import gwt_apply.client as clientmod
    from gwt_apply.cli import main

    # 1. Legacy server (< 3.26.0): late release still deletes via GET + DELETE even when PUT fails
    f_old = server("3.25.3")
    slow_old = lock(f_old, "run-slow")
    slow_old.acquire()
    clock[0] += 901
    real_old = f_old.request

    def fail_puts(method, url, **kw):
        if method == "PUT":
            from fake_api import Resp
            return Resp(403, {"error": "put forbidden"})
        return real_old(method, url, **kw)

    f_old.request = fail_puts
    slow_old.release()
    assert LOCK_HANDLE not in f_old.store["notes"]

    # 2. Modern server (3.27.2): a failed release PUT never masks the CLI result or skips signal restoration
    f_new = server("3.27.2")
    f_new.add("people", {"handle": "p1", "gramps_id": "I0001", "gender": 0,
                         "primary_name": {"first_name": "Anna", "surname_list": [{"surname": "Example"}]}})
    real_new = f_new.request

    def fail_lock_put(method, url, **kw):
        if method == "PUT" and url.endswith(NOTE):
            from fake_api import Resp
            return Resp(403, {"error": "put forbidden"})
        if method == "PUT" and url.endswith("/api/people/p1"):
            r = real_new(method, url, **kw)
            # advance clock after the op finishes so release() enters the near-expiry PUT path
            clock[0] += 890
            return r
        return real_new(method, url, **kw)

    f_new.request = fail_lock_put
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(clientmod.requests, "Session", lambda: f_new)
    for k, v in {"GWT_URL": "https://gw.example", "GWT_USERNAME": "u", "GWT_PASSWORD": "pw", "GWT_TREE": "tree-test"}.items():
        monkeypatch.setenv(k, v)
    orig_term = signal.getsignal(signal.SIGTERM)
    p = tmp_path / "changes.jsonl"
    p.write_text(json.dumps({"op": "add_note", "key": "n", "ruling": "R-1", "text": "x", "attach": [{"person": "I0001"}]}) + "\n")
    assert main([str(p), "--apply"]) == 0
    assert signal.getsignal(signal.SIGTERM) is orig_term


def test_a_takeover_whose_answer_was_lost_is_ours(clock):
    f = server()
    expired(f, clock)
    f.drop_after = ("PUT", NOTE)
    assert "took over the lock of run run-dead" in lock(f, "run-mine").acquire()
    assert holder(f) == "run-mine"
    assert f.calls.count(("PUT", NOTE)) == 1


def test_a_busy_server_is_tried_again_and_gives_up_with_its_own_error(clock):
    f = server()
    expired(f, clock)
    f.busy = 2
    lock(f, "run-mine").acquire()
    assert holder(f) == "run-mine"
    clock[0] += 901
    f.busy = 99
    with pytest.raises(Retryable, match="HTTP 500"):
        lock(f, "run-next", retries=2).acquire()
    assert holder(f) == "run-mine"


def test_a_lock_deleted_during_the_takeover_leaves_a_free_tree(clock):
    f = server()
    expired(f, clock)
    mine = lock(f, "run-mine")
    f.calls.clear()
    state = before_request(f, lambda n, method, path: n > 1 and path == NOTE, lambda: f.store["notes"].pop(LOCK_HANDLE))
    mine.acquire()
    assert not state["armed"] and f.calls[0] == ("GET", NOTE), "the note went after it was read as expired"
    assert holder(f) == "run-mine"


def test_cli_on_an_older_server_stops_before_writing_and_break_lock_goes_on(clock, tmp_path, monkeypatch, capsys):
    import gwt_apply.client as clientmod
    from gwt_apply.cli import main
    f = server("3.25.3")
    f.add("people", {"handle": "p1", "gramps_id": "I0001", "gender": 0,
                     "primary_name": {"first_name": "Anna", "surname_list": [{"surname": "Example"}]}})
    expired(f, clock)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(clientmod.requests, "Session", lambda: f)
    for k, v in {"GWT_URL": "https://gw.example", "GWT_USERNAME": "u", "GWT_PASSWORD": "pw", "GWT_TREE": "tree-test"}.items():
        monkeypatch.setenv(k, v)
    p = tmp_path / "changes.jsonl"
    p.write_text(json.dumps({"op": "add_note", "key": "n", "ruling": "R-1", "text": "x", "attach": [{"person": "I0001"}]}) + "\n")
    report = tmp_path / "out.json"
    assert main([str(p), "--apply", "--json", str(report)]) == 1
    assert "then run one apply with --break-lock" in capsys.readouterr().err
    assert json.loads(report.read_text())[0]["reason"] == "not run: the tree lock was refused"
    assert f.writes() == [] and holder(f) == "run-dead"
    assert main([str(p), "--apply", "--break-lock"]) == 0
    assert "took over the lock of run run-dead" in capsys.readouterr().out
    assert LOCK_HANDLE not in f.store["notes"] and len(f.store["notes"]) == 1


def test_failed_ownership_check_still_releases_lock_and_records_pre_write_refusal(clock, tmp_path, monkeypatch):
    import gwt_apply.client as clientmod
    from fake_api import Resp
    from gwt_apply.cli import main

    f = server("3.27.2")
    f.add("people", {"handle": "p1", "gramps_id": "I0001", "gender": 0,
                     "primary_name": {"first_name": "Anna", "surname_list": [{"surname": "Example"}]}})
    real, state = f.request, {"posted": False, "failed": False}

    def fail_check_mine_once(method, url, **kw):
        if method == "GET" and url.endswith(NOTE) and state["posted"] and not state["failed"]:
            state["failed"] = True
            return Resp(503, {"error": "temporary"})
        r = real(method, url, **kw)
        if method == "POST" and url.endswith("/api/objects/"):
            state["posted"] = True
        return r

    f.request = fail_check_mine_once
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(clientmod.requests, "Session", lambda: f)
    for k, v in {"GWT_URL": "https://gw.example", "GWT_USERNAME": "u", "GWT_PASSWORD": "pw", "GWT_TREE": "tree-test"}.items():
        monkeypatch.setenv(k, v)
    p = tmp_path / "changes.jsonl"
    p.write_text(json.dumps({"op": "add_note", "key": "n", "ruling": "R-1", "text": "x", "attach": [{"person": "I0001"}]}) + "\n")
    report = tmp_path / "out.json"
    assert main([str(p), "--apply", "--retries", "1", "--retry-wait", "0", "--json", str(report)]) == 1
    assert LOCK_HANDLE not in f.store["notes"], "cleanup must still release the lock created before _check_mine() failed"
    assert json.loads(report.read_text())[0]["reason"].startswith("not run: GET ") and "HTTP 503" in json.loads(report.read_text())[0]["reason"]


def test_api_error_during_takeover_keeps_pre_write_refusal_reason(clock, tmp_path, monkeypatch):
    import gwt_apply.client as clientmod
    from fake_api import Resp
    from gwt_apply.cli import main

    f = server("3.27.2")
    f.add("people", {"handle": "p1", "gramps_id": "I0001", "gender": 0,
                     "primary_name": {"first_name": "Anna", "surname_list": [{"surname": "Example"}]}})
    expired(f, clock)
    real = f.request
    f.request = lambda m, u, **kw: Resp(403, {"error": "forbidden"}) if m == "PUT" and u.endswith(NOTE) else real(m, u, **kw)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(clientmod.requests, "Session", lambda: f)
    for k, v in {"GWT_URL": "https://gw.example", "GWT_USERNAME": "u", "GWT_PASSWORD": "pw", "GWT_TREE": "tree-test"}.items():
        monkeypatch.setenv(k, v)
    p = tmp_path / "changes.jsonl"
    p.write_text(json.dumps({"op": "add_note", "key": "n", "ruling": "R-1", "text": "x", "attach": [{"person": "I0001"}]}) + "\n")
    report = tmp_path / "out.json"
    assert main([str(p), "--apply", "--retries", "1", "--retry-wait", "0", "--json", str(report)]) == 1
    assert json.loads(report.read_text())[0]["reason"] == "not run: the tree lock was refused"
    assert holder(f) == "run-dead"
