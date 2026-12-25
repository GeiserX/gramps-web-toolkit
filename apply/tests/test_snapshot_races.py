"""What a person changes while gwt-apply works: after the snapshot, after the run, and between a write and its answer.
Every name and id here is invented."""

from __future__ import annotations

import copy
import json
import os
import stat
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime

import pytest
import requests

from fake_api import FakeGrampsWeb, Resp
from gwt_apply import client as client_mod
from gwt_apply import revert, snapshot
from gwt_apply.cli import _plan_on_snapshot, _write_json, main
from gwt_apply.client import NAMESPACE, ApiError, Client
from gwt_apply.dates import parse_date
from gwt_apply.ops import Applier, stable_handle, validate

R = "ruling-0001"
DELETE_NOTE = {"op": "delete", "key": "d", "ruling": R, "object": {"note": "N0001"}, "expect_unreferenced": True}
MERGE_REPO = {"op": "merge_repository", "key": "mr", "ruling": R, "winner": "R0001", "loser": "R0002"}
RENAME = {"op": "update_person", "key": "u", "ruling": R, "person": "I0001", "set": {"first_name": "Zoe"}}


@pytest.fixture(autouse=True)
def state_home(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    for k in ("GWT_URL", "GWT_USERNAME", "GWT_PASSWORD", "GWT_TREE"):
        monkeypatch.delenv(k, raising=False)


@pytest.fixture
def fake():
    f = FakeGrampsWeb()
    for i in (1, 2):
        f.add("people", {"handle": f"p{i}", "gender": 0, "primary_name": {
            "first_name": f"Test{i}", "surname_list": [{"surname": f"Example{i}", "primary": True}]}})
    f.add("places", {"handle": "pl1", "name": {"value": "Springfield"}})
    f.add("notes", {"handle": "n1", "type": "Research", "text": {"string": "as it was"}})
    for i in (1, 2):
        f.add("repositories", {"handle": f"r{i}", "name": "Archive"})
    f.add("sources", {"handle": "s1", "title": "Book", "reporef_list": []})
    return f


def client(fake, **kw):
    return Client("https://gw.example", "u", "pw", tree="tree-test", dry_run=kw.pop("dry_run", False), session=fake, **kw)


def snap(fake):
    return {"tree": "tree-test", "objects": {c: copy.deepcopy(list(fake.store[ns].values())) for c, ns in NAMESPACE.items()}}


def on_snapshot(fake, taken, **kw):
    c = client(fake, **kw)
    c.use_snapshot(taken)
    return c


def run(c, *ops, **kw):
    assert validate(list(ops)) == []
    return Applier(c, retries=kw.pop("retries", 2), retry_wait=0, **kw).run(list(ops))


def entries(path):
    return [json.loads(x) for x in path.read_text().splitlines()]


def change(fake, ns, handle, **fields):
    fake.store[ns][handle].update(fields, change=fake.tick())


# --- an object the list only names by its Gramps ID ------------------------------------------------------------

ASSOCIATE = {"op": "add_association", "key": "a", "ruling": R, "person": "I0001", "target": "I0002", "relation": "Godparent"}
RESIDENCE = {"op": "add_event", "key": "e", "ruling": R, "person": "I0001", "type": "Residence", "date": "1900", "place": "P0001"}


@pytest.mark.parametrize("op,ns,handle,gid", [(ASSOCIATE, "people", "p2", "Person I0002"), (RESIDENCE, "places", "pl1", "Place P0001")])
def test_a_named_object_deleted_after_the_snapshot_refuses_the_list(fake, op, ns, handle, gid):
    taken = snap(fake)
    assert _plan_on_snapshot([op], taken, client(fake)) == []
    del fake.store[ns][handle]
    assert _plan_on_snapshot([op], taken, client(fake))[:-1] == [f"{gid} was deleted after the snapshot"]


def test_a_named_object_with_another_gramps_id_refuses_the_list(fake):
    taken = snap(fake)
    change(fake, "people", "p2", gramps_id="I0777")
    assert _plan_on_snapshot([ASSOCIATE], taken, client(fake))[:-1] == ["Person I0002 has another Gramps ID since the snapshot"]


def test_an_object_the_list_writes_and_names_is_reported_once(fake):
    taken = snap(fake)
    del fake.store["people"]["p1"]
    problems = _plan_on_snapshot([RENAME], taken, client(fake))
    assert len(problems) == 2, problems  # the object, and the line that says to take a new snapshot


def test_an_id_that_was_free_in_the_snapshot_and_is_not_now_refuses_the_list(fake):
    op = {"op": "add_place", "key": "np", "ruling": R, "name": "Shelbyville", "type": "City", "gramps_id": "P0500"}
    taken = snap(fake)
    assert _plan_on_snapshot([op], taken, client(fake)) == []
    fake.add("places", {"handle": "other", "gramps_id": "P0500", "name": {"value": "Elsewhere"}})
    assert "Place P0500 was made after the snapshot" in _plan_on_snapshot([op], taken, client(fake))


def test_a_named_object_that_only_changed_is_no_reason_to_stop(fake):
    taken = snap(fake)
    change(fake, "people", "p2", gender=1)
    assert _plan_on_snapshot([ASSOCIATE], taken, client(fake)) == []


# --- delete and merge look at the live object ------------------------------------------------------------------

def test_delete_keeps_a_note_edited_after_the_snapshot(fake):
    taken = snap(fake)
    change(fake, "notes", "n1", text={"string": "a person's new text"})
    res = run(on_snapshot(fake, taken), DELETE_NOTE)[0]
    assert res.status == "conflict" and "changed since the snapshot" in res.actions[-1], res.actions
    assert fake.store["notes"]["n1"]["text"]["string"] == "a person's new text"


def test_a_live_delete_starts_over_from_the_edit_and_logs_what_it_deleted(fake, tmp_path):
    c = client(fake, log_path=str(tmp_path / "log.jsonl"))
    fake.edit_after_read = ("n1", lambda o: change(fake, "notes", "n1", text={"string": "edited meanwhile"}))
    assert run(c, DELETE_NOTE)[0].status == "done"
    assert "n1" not in fake.store["notes"]
    gone = [e for e in entries(tmp_path / "log.jsonl") if e.get("method") == "DELETE"]
    assert [e["object"]["text"]["string"] for e in gone] == ["edited meanwhile"]
    assert not {"backlinks", "_read", "_snap"} & set(gone[0]["object"])


def test_delete_place_keeps_a_place_edited_after_the_snapshot(fake):
    taken = snap(fake)
    change(fake, "places", "pl1", code="62701")
    res = run(on_snapshot(fake, taken), {"op": "delete_place", "key": "dp", "ruling": R, "place": "P0001", "reason": "twin",
                                       "expect_unreferenced": True})[0]
    assert res.status == "conflict" and "changed since the snapshot" in res.actions[-1], res.actions
    assert fake.store["places"]["pl1"]["code"] == "62701"


def test_merge_repository_moves_a_source_that_cites_the_loser_since_the_snapshot(fake):
    taken = snap(fake)
    change(fake, "sources", "s1", reporef_list=[{"ref": "r2", "call_number": "B 7"}])
    res = run(on_snapshot(fake, taken), MERGE_REPO)[0]
    assert res.status == "done", res.actions
    assert "r2" not in fake.store["repositories"]
    assert [(x["ref"], x["call_number"]) for x in fake.store["sources"]["s1"]["reporef_list"]] == [("r1", "B 7")]


def test_merge_repository_leaves_a_loser_cited_while_it_ran(fake):
    fake.store["sources"]["s1"]["reporef_list"] = [{"ref": "r2"}]
    fake.add("sources", {"handle": "s2", "title": "Late", "reporef_list": []})
    real = fake.request

    def cite_during_the_move(method, url, **kw):
        if method == "PUT" and url.endswith("/sources/s1"):
            change(fake, "sources", "s2", reporef_list=[{"ref": "r2"}])
        return real(method, url, **kw)
    fake.request = cite_during_the_move
    res = run(client(fake), MERGE_REPO)[0]
    assert res.status == "conflict" and "still referenced by source s2" in res.actions[-1], res.actions
    assert "r2" in fake.store["repositories"]


@pytest.mark.parametrize("edit,why", [(lambda f: change(f, "repositories", "r2", name="Renamed"), "changed since the snapshot"),
                                      (lambda f: f.store["repositories"].pop("r2"), "was deleted since it was read")])
def test_merge_repository_writes_nothing_when_the_loser_is_not_as_read(fake, edit, why):
    taken = snap(fake)
    edit(fake)
    res = run(on_snapshot(fake, taken), MERGE_REPO)[0]
    assert res.status == "conflict" and why in res.actions[-1], res.actions
    assert fake.writes() == []


def test_a_note_deleted_since_the_snapshot_is_absent_not_deleted_again(fake):
    taken = snap(fake)
    del fake.store["notes"]["n1"]
    res = run(on_snapshot(fake, taken), {**DELETE_NOTE, "expect": "absent"})[0]
    assert res.status == "skip", res.actions
    assert fake.writes() == []


def test_a_delete_without_an_answer_is_looked_up_on_the_server_not_in_the_snapshot(fake):
    c = on_snapshot(fake, snap(fake))
    fake.drop_after = ("DELETE", "/api/notes/n1")
    with pytest.raises(client_mod.Retryable):
        c.remove("Note", "n1")
    assert c.get("Note", "n1") is None


def test_a_held_association_refused_by_the_server_is_a_conflict(fake):
    real, state = fake.request, {"edited": False}

    def edit_before_put(method, url, **kw):
        if method == "PUT" and not state["edited"]:
            state["edited"] = True
            change(fake, "people", "p1", gender=1)
        return real(method, url, **kw)
    fake.request = edit_before_put
    res = run(client(fake), ASSOCIATE)[0]
    assert res.status == "conflict" and res.actions[-1].startswith("conflict: the one write"), res.actions
    assert fake.store["people"]["p1"]["gender"] == 1


# --- one's own birth -------------------------------------------------------------------------------------------

BIRTH = {"op": "add_event", "key": "b", "ruling": R, "person": "I0001", "type": "Birth", "date": "1890"}


@pytest.mark.parametrize("role,status,events", [("Witness", "done", 2), ("Primary", "skip", 1), (None, "skip", 1)])
def test_a_witness_of_a_birth_has_no_birth_of_their_own(fake, role, status, events):
    fake.add("events", {"handle": "ev", "type": "Birth", "date": parse_date("1890")})
    fake.store["people"]["p1"]["event_ref_list"] = [{"ref": "ev", **({"role": role} if role else {})}]
    assert run(client(fake), BIRTH)[0].status == status
    assert len(fake.store["events"]) == events
    assert fake.store["people"]["p1"]["birth_ref_index"] == (1 if role == "Witness" else -1 if status == "skip" else 0)


def test_a_family_event_is_the_familys_in_either_own_role(fake):
    fake.add("events", {"handle": "ev", "type": "Marriage", "date": parse_date("1890")})
    fake.add("families", {"handle": "f1", "father_handle": "p1", "mother_handle": "p2",
                          "event_ref_list": [{"ref": "ev", "role": "Primary"}]})
    op = {"op": "add_event", "key": "m", "ruling": R, "family": "F0001", "type": "Marriage", "date": "1890"}
    assert run(client(fake), op)[0].status == "skip"
    assert len(fake.store["events"]) == 1


# --- revert keeps what a person added to an object the run made ------------------------------------------------

def reverted(fake, tmp_path, edit):
    log = tmp_path / "run.jsonl"
    pre = {(c, o["handle"]): o for c, rows in snap(fake)["objects"].items() for o in rows}
    op = {k: v for k, v in RESIDENCE.items() if k != "place"}
    assert run(client(fake, log_path=str(log)), op)[0].status == "done"
    h = stable_handle("e")
    edit(h)
    c = client(fake)
    steps = revert.plan(revert.read_log(str(log)), pre, c.get_live,
                        lambda cls, x: (c.get_live(cls, x, backlinks=True) or {}).get("backlinks"))
    return h, c, pre, steps


@pytest.mark.parametrize("fields", [{"citation_list": ["c9"]}, {"media_list": [{"ref": "m9"}]}, {"note_list": ["n1"]},
                                    {"private": True}, {"gramps_id": "E0999"}])
def test_revert_keeps_an_event_a_person_added_to(fake, tmp_path, fields):
    h, _, _, steps = reverted(fake, tmp_path, lambda h: change(fake, "events", h, **fields))
    step = next(s for s in steps if s["handle"] == h)
    assert (step["action"], step["why"], step.get("changed")) == ("skip", "changed since the run; not deleted", True)


def test_revert_deletes_an_event_nobody_touched_unless_it_changes_after_the_plan(fake, tmp_path):
    h, c, pre, steps = reverted(fake, tmp_path, lambda h: None)
    todo = [s for s in steps if s["action"] in ("restore", "recreate", "delete")]
    assert h in [s["handle"] for s in todo if s["action"] == "delete"]
    change(fake, "events", h, citation_list=["c9"])
    revert.execute(c, todo, pre, retry_wait=0)
    assert h in fake.store["events"]


# --- the log says when a write begins, and when it must not be tried again -------------------------------------

def test_a_write_is_announced_before_it_is_sent_and_a_login_or_backup_is_not(fake, tmp_path):
    c = client(fake, log_path=str(tmp_path / "log.jsonl"))
    c.login()
    c._request("POST", "/backups/", json={})
    assert not [e for e in entries(tmp_path / "log.jsonl") if e.get("event") == "write-begins"]
    seen, real = [], fake.request

    def look(method, url, **kw):
        if method in ("PUT", "POST") and "/token/" not in url:
            seen.append([e.get("event") for e in entries(tmp_path / "log.jsonl")].count("write-begins"))
        return real(method, url, **kw)
    fake.request = look
    for h in ("p1", "p2"):
        c.update({**c.get("Person", h), "_class": "Person", "gender": 1})
    assert seen == [1, 1]  # on disk before the first write leaves, and said once


def test_the_lock_note_is_no_write_to_the_tree(fake, tmp_path):
    from gwt_apply.lock import TreeLock
    c = client(fake, log_path=str(tmp_path / "log.jsonl"))
    c.login()
    lock = TreeLock(c, "test", retry_wait=0)
    lock.acquire()
    lock.release()
    from gwt_apply.lock import LOCK_HANDLE
    c._no_retry(f"/notes/{LOCK_HANDLE}", "another run holds it")
    assert not [e for e in entries(tmp_path / "log.jsonl") if e.get("event") in ("write-begins", "no-retry")]


def lost_put(fake, after):
    """The first PUT of a person gets no answer, and `after()` runs before anything else is read."""
    real, state = fake.request, {"lost": False}

    def request(method, url, **kw):
        if method == "PUT" and "/people/" in url and not state["lost"]:
            state["lost"] = True
            after()
            raise requests.ConnectionError("no answer")
        return real(method, url, **kw)
    fake.request = request


def no_retry(tmp_path):
    return [e["why"] for e in entries(tmp_path / "log.jsonl") if e.get("event") == "no-retry"]


def test_a_lost_write_on_an_object_someone_else_changed_is_marked_no_retry(fake, tmp_path):
    lost_put(fake, lambda: change(fake, "people", "p1", gender=1))
    assert run(client(fake, log_path=str(tmp_path / "log.jsonl")), RENAME)[0].status == "error"
    assert no_retry(tmp_path) == ["the write has no answer and the object holds someone else's change"]


def test_a_lost_write_whose_object_cannot_be_read_is_marked_no_retry(fake, tmp_path):
    def down():
        real = fake.request
        fake.request = lambda method, url, **kw: Resp(503, "busy") if method == "GET" else real(method, url, **kw)
    lost_put(fake, down)
    run(client(fake, log_path=str(tmp_path / "log.jsonl")), RENAME, retries=1)
    assert no_retry(tmp_path)[0] == "the write has no answer and the object could not be read after it"


def person_with(c, **fields):
    return {**c.get("Person", "p1"), "_class": "Person", **fields}


def test_a_write_the_server_took_and_that_cannot_be_read_back_is_marked_no_retry(fake, tmp_path):
    c, real, state = client(fake, log_path=str(tmp_path / "log.jsonl")), fake.request, {"put": False}

    def request(method, url, **kw):
        if state["put"] and method == "GET":
            return Resp(503, "busy")
        state["put"] = state["put"] or method == "PUT"
        return real(method, url, **kw)
    body = person_with(c, gender=1)
    fake.request = request
    with pytest.raises(ApiError):
        c.update(body)
    assert no_retry(tmp_path)[0] == "the write went through and could not be read back"


@pytest.mark.parametrize("now,why", [(2, ["the write went through and the object reads back as something else"]), (0, [])])
def test_a_write_that_reads_back_changed_is_marked_unless_the_read_is_just_old(fake, tmp_path, now, why):
    c, real = client(fake, log_path=str(tmp_path / "log.jsonl")), fake.request

    def request(method, url, **kw):
        r = real(method, url, **kw)
        if method == "PUT":
            fake.store["people"]["p1"]["gender"] = now  # 2: someone else's value; 0: what it was before the write
        return r
    body = person_with(c, gender=1)
    fake.request = request
    with pytest.raises(ApiError):
        c.update(body)
    assert no_retry(tmp_path) == why


def test_a_write_on_an_object_deleted_before_it_is_marked_no_retry(fake, tmp_path):
    c = client(fake, log_path=str(tmp_path / "log.jsonl"))
    body = person_with(c, gender=1)
    del fake.store["people"]["p1"]
    with pytest.raises(client_mod.Stale):
        c.update(body)
    assert no_retry(tmp_path) == ["the object was deleted before the write"]


def test_a_write_on_an_object_changed_since_the_snapshot_is_marked_no_retry(fake, tmp_path):
    c = on_snapshot(fake, snap(fake), log_path=str(tmp_path / "log.jsonl"))
    body = person_with(c, gender=1)
    change(fake, "people", "p1", gender=2)
    with pytest.raises(client_mod.Stale):
        c.update(body)
    assert no_retry(tmp_path) == ["the object changed since the snapshot"]


def test_a_lost_write_that_never_arrived_may_be_tried_again(fake, tmp_path):
    lost_put(fake, lambda: None)
    assert run(client(fake, log_path=str(tmp_path / "log.jsonl")), RENAME)[0].status == "done"
    assert no_retry(tmp_path) == []


# --- redirects and Retry-After ---------------------------------------------------------------------------------

@pytest.mark.parametrize("url,target,ok", [
    ("https://gw.example/api/x", "https://gw.example/y", True), ("http://gw.example/x", "https://gw.example/x", True),
    ("http://gw.example:80/x", "https://gw.example:443/x", True), ("https://gw.example/x", "http://gw.example/x", False),
    ("https://gw.example/x", "https://evil.example/x", False), ("https://gw.example/x", "https://gw.example:8443/x", False),
    ("http://gw.example:5000/x", "https://gw.example/x", False), ("https://gw.example/x", "https://gw.example:bad/x", False)])
def test_a_write_follows_a_redirect_on_its_own_server_only(url, target, ok):
    assert client_mod._same_server(url, target) is ok


class Redirects:
    """Answers `method` on `path` with a redirect; everything else goes to the fake."""

    def __init__(self, fake, method, path, location, status=307):
        self.fake, self.at, self.location, self.status, self.sent = fake, (method, path), location, status, []

    def request(self, method, url, **kw):
        if method != "GET":
            self.sent.append((method, url, kw.get("allow_redirects", True)))
            self.params = kw.get("params")
        if method == self.at[0] and url.startswith("https://gw.example") and url.endswith(self.at[1]):
            return Resp(self.status, "", {"Location": self.location} if self.location else {})
        return self.fake.request(method, url, **{k: v for k, v in kw.items() if k != "allow_redirects"})


def test_a_login_is_never_sent_to_another_host(fake):
    s = Redirects(fake, "POST", "/api/token/", "https://evil.example/api/token/?a=secret")
    c = client(s)
    with pytest.raises(ApiError, match=r"redirect to https://evil\.example \(HTTP 307\).*set GWT_URL"):
        c.login()
    assert s.sent == [("POST", "https://gw.example/api/token/", False)] and fake.calls == []


@pytest.mark.parametrize("location,status", [("https://evil.example/api/people/p1", 308), (None, 302),
                                             ("https://gw.example/api/other", 302)])
def test_a_refused_write_is_an_error_that_leaves_no_doubt(fake, tmp_path, location, status):
    s = Redirects(fake, "PUT", "/people/p1", location, status)
    c = client(s, log_path=str(tmp_path / "log.jsonl"))
    res = run(c, RENAME)[0]
    assert res.status == "error" and "redirect" in res.actions[-1], res.actions
    assert len([x for x in s.sent if x[0] == "PUT"]) == 1 and not c.unconfirmed
    assert fake.store["people"]["p1"]["primary_name"]["first_name"] == "Test1"


def test_a_write_follows_a_308_on_its_own_server_with_its_body(fake):
    s = Redirects(fake, "PUT", "/people/p1", "https://gw.example/api/people/p1?moved=1", 308)
    assert run(client(s), RENAME)[0].status == "done"
    assert fake.store["people"]["p1"]["primary_name"]["first_name"] == "Zoe"


def test_the_address_of_a_redirect_replaces_the_parameters(fake):
    s = Redirects(fake, "PUT", "/people/p1", "https://gw.example/api/people/p1?a=1", 308)
    client(s)._send("PUT", "https://gw.example/api/people/p1", params={"a": 1}, json=dict(fake.store["people"]["p1"]))
    assert len(s.sent) == 2 and s.params is None


def test_a_refused_merge_leaves_the_loser_in_place(fake):
    c = client(Redirects(fake, "POST", "/people/p1/merge/p2", "https://evil.example/", 307))
    with pytest.raises(ApiError, match="redirect"):
        c.merge("Person", "p1", "p2")
    assert ("Person", "p2") not in c.deleted and not c.unanswered_merges


def test_a_redirect_loop_ends(fake):
    s = Redirects(fake, "POST", "/api/token/", "https://gw.example/api/token/")
    with pytest.raises(ApiError, match="redirect"):
        client(s).login()
    assert len(s.sent) == client_mod.REDIRECTS + 1


def test_retry_after_reads_seconds_dates_and_nonsense():
    soon = format_datetime(datetime.now(timezone.utc) + timedelta(seconds=100), usegmt=True)
    assert client_mod._retry_after("7", 5) == 7
    assert 90 < client_mod._retry_after(soon, 5) <= 100
    assert client_mod._retry_after("Wed, 21 Oct 2015 07:28:00 GMT", 5) == 0  # past
    assert client_mod._retry_after("-3", 5) == 0
    assert client_mod._retry_after("999999", 5) == client_mod.RETRY_AFTER_MAX
    assert [client_mod._retry_after(v, 5) for v in (None, "", "later", "nan", "inf")] == [5] * 5


def test_a_login_told_to_wait_until_a_date_waits_and_goes_on(fake, monkeypatch):
    waits, real, answers = [], fake.request, [Resp(429, "slow down", {"Retry-After": "Wed, 21 Oct 2015 07:28:00 GMT"})]
    monkeypatch.setattr(client_mod.time, "sleep", waits.append)
    fake.request = lambda method, url, **kw: answers.pop() if answers else real(method, url, **kw)
    c = client(fake)
    c.login()
    assert c.token and waits[0] == 0


# --- private files and input that does not read ----------------------------------------------------------------

def mode(path):
    return stat.S_IMODE(os.stat(path).st_mode)


def test_the_snapshot_and_the_json_result_are_the_owners_only(fake, tmp_path, monkeypatch):
    old = os.umask(0o022)
    try:
        c = client(fake)
        c.login()
        snapshot.save(c, str(tmp_path / "s.json.gz"))
        _write_json(str(tmp_path / "new.json"), [], [], "")
        (tmp_path / "old.json").write_text("left by an earlier version")
        os.chmod(tmp_path / "old.json", 0o644)
        _write_json(str(tmp_path / "old.json"), [], [], "")
        asked = []
        monkeypatch.setattr(os, "fchmod", lambda *a: asked.append(a))
        _write_json("/dev/null", [], [], "")
        assert asked == []  # not a regular file: its mode is not ours to change
        _write_json(str(tmp_path / "born.json"), [], [], "")  # closed from the start, not only after the chmod
    finally:
        os.umask(old)
    assert [mode(tmp_path / n) for n in ("s.json.gz", "new.json", "old.json", "born.json")] == [0o600] * 4
    assert snapshot.load(str(tmp_path / "s.json.gz"))["tree"] == "tree-test"
    with pytest.raises(FileExistsError):
        snapshot.save(c, str(tmp_path / "s.json.gz"))


@pytest.mark.parametrize("text", ['{"ops": 5}', '{"ops": null}', "5", '"text"', "{not json", '[{"op": ["delete"], "key": "a"}]'])
def test_a_list_that_is_no_list_exits_2_without_a_traceback(tmp_path, capsys, text):
    lst = tmp_path / "changes.json"
    lst.write_text(text)
    assert main([str(lst)]) == 2
    assert capsys.readouterr().err.strip()


@pytest.mark.parametrize("args", [["LIST"], ["--revert", "LOG", "--pre", "PRE"]])
def test_a_config_that_is_not_utf8_exits_2(tmp_path, capsys, args):
    conf = tmp_path / "gw.env"
    conf.write_bytes(b"GWT_URL=https://gw.example/\xff\n")
    (tmp_path / "LIST").write_text(json.dumps([RENAME]))
    (tmp_path / "LOG").write_text(json.dumps({"event": "start", "tree": "tree-test", "dry_run": False}) + "\n")
    (tmp_path / "PRE").write_text(json.dumps({"format": snapshot.FORMAT, "tree": "tree-test", "objects": {}}))
    assert main([str(tmp_path / a) if a.isupper() else a for a in args] + ["--config", str(conf)]) == 2
    assert capsys.readouterr().err.startswith("--config: ")
