"""--reloop: an op that failed only on a readback that differs is read again, never written again."""
import copy
import json

import pytest

from fake_api import FakeGrampsWeb, Resp
from gwt_apply.cli import main

R = "ruling-0001"
OP = {"op": "update_person", "key": "u-anna", "ruling": R, "person": "I0001", "set": {"first_name": "Anna Maria"}}


@pytest.fixture
def fake():
    f = FakeGrampsWeb()
    f.add("people", {"handle": "anna", "gender": 0, "primary_name": {"first_name": "Anna", "surname_list": [{"surname": "Example", "primary": True}]}})
    return f


@pytest.fixture(autouse=True)
def quiet(monkeypatch, fake, tmp_path):
    import gwt_apply.client as clientmod
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(clientmod.requests, "Session", lambda: fake)
    monkeypatch.setattr(clientmod.time, "sleep", lambda s: None)
    for k, v in {"GWT_URL": "https://gw.example", "GWT_USERNAME": "u", "GWT_PASSWORD": "pw", "GWT_TREE": "tree-test"}.items():
        monkeypatch.setenv(k, v)


def stale_after_put(fake, reads):
    """The first `reads` GETs of the person after its PUT answer with the object as it was before."""
    real, state = fake.request, {"before": None, "stale": 0, "puts": 0}

    def request(method, url, **kw):
        if method == "PUT" and url.endswith("/api/people/anna"):
            state["puts"] += 1
            state["before"] = copy.deepcopy(fake.store["people"]["anna"])
            out = real(method, url, **kw)
            state["stale"] = reads
            return out
        if method == "GET" and url.endswith("/api/people/anna") and state["stale"] > 0:
            state["stale"] -= 1
            return Resp(200, copy.deepcopy(state["before"]))
        return real(method, url, **kw)
    fake.request = request
    return state


def change_list(tmp_path):
    p = tmp_path / "changes.jsonl"
    p.write_text(json.dumps(OP) + "\n")
    return str(p)


def test_without_reloop_a_readback_that_differs_stays_an_error(fake, tmp_path, capsys):
    state = stale_after_put(fake, 4)
    assert main([change_list(tmp_path), "--apply", "--retry-wait", "0"]) == 1
    out = capsys.readouterr().out
    assert "0 done, 0 skip, 0 conflict, 1 error" in out
    assert "VERIFY" not in out and state["puts"] == 1


def test_a_second_read_that_matches_makes_the_op_done_without_a_second_put(fake, tmp_path, capsys):
    state = stale_after_put(fake, 4)
    code = main([change_list(tmp_path), "--apply", "--retry-wait", "0", "--reloop", "3", "--reloop-wait", "0"])
    out = capsys.readouterr().out
    assert code == 0, out
    assert "reloop 1 of 3: u-anna is in the tree" in out
    assert "1 done, 0 skip, 0 conflict, 0 error" in out
    assert out.strip().splitlines()[-1] == "VERIFY: 1 of 1 op(s) in the tree"
    assert state["puts"] == 1


def test_a_read_that_never_matches_is_a_conflict_and_is_never_written_again(fake, tmp_path, capsys):
    state = stale_after_put(fake, 1000)
    code = main([change_list(tmp_path), "--apply", "--retry-wait", "0", "--reloop", "2", "--reloop-wait", "0"])
    out = capsys.readouterr().out
    assert code == 1
    assert "reloop 2 of 2: u-anna still differs" in out
    assert "0 done, 0 skip, 1 conflict, 0 error" in out
    assert "VERIFY: 0 of 1 op(s) in the tree" in out
    assert state["puts"] == 1


def test_each_read_is_logged_with_its_key_and_attempt(fake, tmp_path, capsys):
    stale_after_put(fake, 1000)
    log = tmp_path / "run.jsonl"
    main([change_list(tmp_path), "--apply", "--retry-wait", "0", "--reloop", "2", "--reloop-wait", "0", "--log", str(log)])
    rows = [json.loads(p.read_text().splitlines()[i]) for p in tmp_path.glob("run.*.jsonl") for i in range(len(p.read_text().splitlines()))]
    loops = [r for r in rows if r.get("event") == "reloop"]
    assert [(r["key"], r["attempt"], r["of"], r["state"]) for r in loops] == [("u-anna", 1, 2, "differs"), ("u-anna", 2, 2, "differs")]


def test_reloop_needs_apply(fake, tmp_path, capsys):
    with pytest.raises(SystemExit):
        main([change_list(tmp_path), "--reloop", "2"])
    assert "--reloop goes with --apply" in capsys.readouterr().err


def test_an_op_that_failed_for_another_reason_is_not_read_again(fake, tmp_path, capsys):
    real = fake.request

    def request(method, url, **kw):
        if method == "PUT" and url.endswith("/api/people/anna"):
            return Resp(500, {})
        return real(method, url, **kw)
    fake.request = request
    code = main([change_list(tmp_path), "--apply", "--retry-wait", "0", "--retries", "1", "--reloop", "2", "--reloop-wait", "0"])
    out = capsys.readouterr().out
    assert code == 1
    assert "reloop 1 of 2" not in out
