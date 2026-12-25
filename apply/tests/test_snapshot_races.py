"""What a person changes while gwt-apply works: after the snapshot, after the run, and between a write and its answer.
Every name and id here is invented."""

from __future__ import annotations

import copy
import hashlib
import json
import os
import stat
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime

import pytest
import requests

from fake_api import FakeGrampsWeb, Resp
from gwt_apply import client as client_mod
from gwt_apply import attempts, revert, snapshot
from gwt_apply import ops as ops_mod
from gwt_apply.cli import _plan_on_snapshot, _write_json, main
from gwt_apply.client import NAMESPACE, ApiError, Client
from gwt_apply.dates import parse_date
from gwt_apply.lock import LOCK_HANDLE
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


@pytest.mark.parametrize("ops,handle,old", [([ASSOCIATE, {**RENAME, "set": {"first_name": "Test1"}}], "p1", "I0001"),
                                            ([RENAME], "p1", "I0001"), ([ASSOCIATE], "p2", "I0002")])
def test_another_gramps_id_in_the_same_second_refuses_the_list_once(fake, ops, handle, old):
    taken = snap(fake)
    fake.store["people"][handle]["gramps_id"] = "I0777"  # `change` counts seconds: it can stay the same
    problems = _plan_on_snapshot(ops, taken, client(fake))
    assert problems[:-1] == [f"Person {old} has another Gramps ID since the snapshot"]


def test_an_object_read_by_its_handle_with_another_gramps_id_refuses_the_list(fake):
    taken, planner = snap(fake), client(fake, dry_run=True)
    planner.use_snapshot(taken)
    planner.get("Note", "n1")
    fake.store["notes"]["n1"]["gramps_id"] = "N0777"
    assert snapshot.check(client(fake), taken, planner) == ["Note N0001 has another Gramps ID since the snapshot"]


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


def test_an_object_made_since_under_the_planned_handle_and_id_is_reported_once(fake):
    op = {"op": "add_place", "key": "np", "ruling": R, "name": "Shelbyville", "type": "City", "gramps_id": "P0500"}
    taken = snap(fake)
    fake.add("places", {"handle": stable_handle("np"), "gramps_id": "P0500", "name": {"value": "Shelbyville"}})
    assert _plan_on_snapshot([op], taken, client(fake))[:-1].count("Place P0500 was made after the snapshot") == 1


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


@pytest.mark.parametrize("dry_run", [False, True])
@pytest.mark.parametrize("role,status", [("Witness", "conflict"), ("Primary", "skip"), (None, "skip")])
def test_an_event_already_made_under_the_key_must_be_the_persons_own(fake, role, status, dry_run):
    op = {"op": "add_event", "key": "b", "ruling": R, "person": "I0001", "type": "Birth", "date": "1890"}
    assert run(client(fake), op)[0].status == "done"
    ref = fake.store["people"]["p1"]["event_ref_list"][0]
    ref.pop("role", None)
    if role:
        ref["role"] = role
    before = copy.deepcopy(fake.store["people"]["p1"])
    res = run(client(fake, dry_run=dry_run), op)[0]
    assert res.status == status, res.actions
    if status == "conflict":
        assert "already lists this Birth in the role 'Witness', not 'Primary'" in res.actions[-1]
    assert fake.store["people"]["p1"] == before


def test_an_event_listed_as_a_witness_and_as_ones_own_is_there(fake):
    op = {"op": "add_event", "key": "b", "ruling": R, "person": "I0001", "type": "Birth", "date": "1890"}
    run(client(fake), op)
    refs = fake.store["people"]["p1"]["event_ref_list"]
    refs.insert(0, {**refs[0], "role": "Witness"})
    assert run(client(fake), op)[0].status == "skip"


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
                                    {"private": True}, {"gramps_id": "E0999"}, {"description": "theirs"}, {"place": "pl1"}])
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


@pytest.mark.parametrize("fields", [{}, {"gramps_id": "E0999"}])
def test_revert_leaves_an_event_whose_first_gramps_id_nobody_knows_to_a_person(fake, tmp_path, fields):
    fake.drop_after = ("POST", "/api/objects/")  # made, but the answer with its Gramps ID never came
    h, c, pre, steps = reverted(fake, tmp_path, lambda h: change(fake, "events", h, **fields))
    step = next(s for s in steps if s["handle"] == h)
    assert step["action"] == "manual" and "the log does not say with which Gramps ID" in step["why"]
    assert fake.store["events"][h]["gramps_id"] in step["why"]
    revert.execute(c, steps, pre, retry_wait=0)
    assert h in fake.store["events"]


def test_revert_deletes_a_tag_whose_answer_was_lost_as_it_has_no_gramps_id(fake):
    fake.add("tags", {"handle": "t1", "name": "x", "color": "#000000", "priority": 0})
    fake.store["tags"]["t1"].pop("gramps_id", None)
    body = {"_class": "Tag", "handle": "t1", "name": "x", "color": "#000000", "priority": 0}
    log = [{"method": "POST", "path": "/objects/", "status": None, "body": [body]}]
    assert [s["action"] for s in revert.plan(log, {}, client(fake).get_live)] == ["delete"]


@pytest.mark.parametrize("fields", [{"private": True}, {"gramps_id": "E0999"}, {"citation_list": ["c9"]}, {"place": "pl1"},
                                    {"date": parse_date("1901")}, {"a_field_of_a_later_gramps": "theirs"}, {}])
def test_revert_looks_again_before_it_repeats_a_delete(fake, tmp_path, fields):
    h, c, pre, steps = reverted(fake, tmp_path, lambda h: None)
    sent = busy_delete(fake, f"/events/{h}", lambda: fields and change(fake, "events", h, **fields))
    assert revert.execute(c, steps, pre, retry_wait=0) == []
    step = next(s for s in steps if s["handle"] == h)
    if fields:
        assert (step["action"], step.get("changed"), h in fake.store["events"], len(sent)) == ("skip", True, True, 1)
    else:
        assert (step["action"], h in fake.store["events"], len(sent)) == ("delete", False, 2)


def test_revert_looks_again_at_what_points_at_an_object_before_it_repeats_a_delete(fake, tmp_path):
    h, c, pre, steps = reverted(fake, tmp_path, lambda h: None)
    sent = busy_delete(fake, f"/events/{h}", lambda: change(fake, "people", "p2", event_ref_list=[{"ref": h, "role": "Witness"}]))
    revert.execute(c, steps, pre, retry_wait=0)
    assert h in fake.store["events"] and len(sent) == 1


# --- a delete without an answer is sent again for the same object only ------------------------------------------

def busy_delete(fake, path, then=lambda: None):
    """The first DELETE of `path` is answered 503 and does nothing; `then()` runs before anything else is read."""
    real, sent = fake.request, []

    def request(method, url, **kw):
        if method == "DELETE" and url.endswith(path):
            sent.append(url)
            if len(sent) == 1:
                then()
                return Resp(503, "busy")
        return real(method, url, **kw)
    fake.request = request
    return sent


DELETE_PLACE = {"op": "delete_place", "key": "dp", "ruling": R, "place": "P0001", "reason": "a duplicate",
                "expect_unreferenced": True}
DELETES = [(DELETE_NOTE, "notes", "n1", {"text": {"string": "a person's new text"}}),
           (DELETE_PLACE, "places", "pl1", {"code": "theirs"}), (MERGE_REPO, "repositories", "r2", {"type": "Library"})]


@pytest.mark.parametrize("live", [True, False])
@pytest.mark.parametrize("op,ns,handle,fields", DELETES)
def test_a_delete_is_not_repeated_on_an_object_a_person_edited_meanwhile(fake, tmp_path, op, ns, handle, fields, live):
    c = client(fake, log_path=str(tmp_path / "log.jsonl"))
    if not live:
        c.use_snapshot(snap(fake))
    sent = busy_delete(fake, f"/{ns}/{handle}", lambda: change(fake, ns, handle, **fields))
    res = run(c, op, retries=4)[0]
    assert res.status == "conflict" and "after an earlier try to delete it" in res.actions[-1], res.actions
    assert len(sent) == 1 and fields.items() <= fake.store[ns][handle].items()
    assert no_retry(tmp_path) == ["someone changed the object after an earlier try to delete it"]
    assert [k for k in c.diverged] == [({"notes": "Note", "places": "Place", "repositories": "Repository"}[ns], handle)]


@pytest.mark.parametrize("op,ns,handle,fields", DELETES)
def test_a_delete_is_repeated_on_an_object_nobody_touched(fake, tmp_path, op, ns, handle, fields):
    c = client(fake, log_path=str(tmp_path / "log.jsonl"))
    sent = busy_delete(fake, f"/{ns}/{handle}")
    assert run(c, op)[0].status == "done"
    assert len(sent) == 2 and handle not in fake.store[ns] and not c.doomed and no_retry(tmp_path) == []
    kept = [e["object"] for e in entries(tmp_path / "log.jsonl") if e.get("event") == "delete-preimage"]
    assert [o["handle"] for o in kept] == [handle, handle] and not {"backlinks", "_read", "_snap"} & set(kept[0])


def test_unlink_child_keeps_a_mark_a_person_edited_after_its_delete_got_no_answer(fake, tmp_path):
    fake.add("notes", {"handle": "m1", "type": "Link", "text": {"string": "as it was"}})
    c = client(fake, log_path=str(tmp_path / "log.jsonl"))
    a = Applier(c, retries=2, retry_wait=0)
    busy_delete(fake, "/notes/m1", lambda: change(fake, "notes", "m1", text={"string": "theirs"}))
    with pytest.raises(client_mod.Retryable):
        a._drop_mark("m1")
    with pytest.raises(ops_mod.Conflict, match="after an earlier try to delete it"):
        a._drop_mark("m1")
    assert fake.store["notes"]["m1"]["text"]["string"] == "theirs"
    kept = [e["object"]["text"]["string"] for e in entries(tmp_path / "log.jsonl") if e.get("event") == "delete-preimage"]
    assert kept == ["as it was"]


# --- what an earlier run of the list left in doubt --------------------------------------------------------------

def killed_run(fake, tmp_path, op, method, edit):
    """Run `op` until its first `method` request, which kills the run; `edit()` is what a person does then. What the
    next run reads from the log."""
    log, real = tmp_path / "first.jsonl", fake.request

    def request(m, url, **kw):
        if m == method and "/token/" not in url:
            raise KeyboardInterrupt
        return real(m, url, **kw)
    fake.request = request
    with pytest.raises(KeyboardInterrupt):
        run(client(fake, log_path=str(log)), op)
    fake.request = real
    edit()
    c = client(fake, log_path=str(tmp_path / "log.jsonl"))
    c.tried, c.doomed, c.meant = attempts.unsettled(entries(log))
    return c


def rename_by_hand(fake):
    fake.store["people"]["p1"]["primary_name"]["first_name"] = "Theirs"
    fake.store["people"]["p1"]["change"] = fake.tick()


def test_a_write_a_killed_run_began_is_not_sent_over_a_persons_edit(fake, tmp_path):
    c = killed_run(fake, tmp_path, RENAME, "PUT", lambda: rename_by_hand(fake))
    res = run(c, RENAME, retries=4)[0]
    assert res.status == "error" and "their change was kept" in res.actions[-1], res.actions
    assert fake.store["people"]["p1"]["primary_name"]["first_name"] == "Theirs"
    assert no_retry(tmp_path) == ["someone changed the object after an earlier try to write or delete it"]
    assert c.diverged == {("Person", "p1")}


def test_a_write_a_killed_run_began_is_sent_when_nobody_touched_the_object(fake, tmp_path):
    # the server edits a person's family lists with every family write: that is nobody's edit
    c = killed_run(fake, tmp_path, RENAME, "PUT", lambda: change(fake, "people", "p1", family_list=["f9"]))
    assert c.tried and run(c, RENAME)[0].status == "done"
    assert not c.tried and fake.store["people"]["p1"]["primary_name"]["first_name"] == "Zoe"


@pytest.mark.parametrize("edited", [True, False])
def test_a_delete_a_killed_run_began_is_not_sent_for_an_edited_object(fake, tmp_path, edited):
    c = killed_run(fake, tmp_path, DELETE_NOTE, "DELETE",
                   lambda: edited and change(fake, "notes", "n1", text={"string": "theirs"}))
    assert run(c, DELETE_NOTE)[0].status == ("conflict" if edited else "done")
    assert ("n1" in fake.store["notes"]) is edited


def test_a_busy_answer_and_an_edit_before_the_next_look_keep_the_edit(fake, tmp_path):
    """503, nothing written, and the op starts over: the person's edit falls between the two tries."""
    c, real, n = client(fake, log_path=str(tmp_path / "log.jsonl")), fake.request, {"puts": 0, "gets": 0}

    def request(method, url, **kw):
        if method == "PUT":
            n["puts"] += 1
            if n["puts"] == 1:
                return Resp(503, "busy")
        elif method == "GET" and n["puts"] == 1 and url.endswith("/people/p1"):
            n["gets"] += 1
            if n["gets"] == 2:  # the first read after the 503 found it unchanged
                rename_by_hand(fake)
        return real(method, url, **kw)
    fake.request = request
    assert run(c, RENAME, retries=4)[0].status == "error"
    assert n["puts"] == 1 and fake.store["people"]["p1"]["primary_name"]["first_name"] == "Theirs"


def test_a_refused_write_is_forgotten(fake):
    c = client(fake)
    real = fake.request
    fake.request = lambda method, url, **kw: Resp(400, "no") if method == "PUT" else real(method, url, **kw)
    assert run(c, RENAME)[0].status == "error"
    assert not c.tried


PUT = {"event": "update-preimage", "path": "/people/p1", "before": {"gender": 0}, "intended": {"gender": 1}, "key": "u"}
DEL = {"event": "delete-preimage", "path": "/notes/n1", "object": {"type": "Research"}, "key": "d"}


@pytest.mark.parametrize("first,then,left", [
    (PUT, [], 1), (DEL, [], 1), (PUT, [{"event": "op", "key": "u", "status": "done"}], 1),
    (PUT, [{"event": "op", "key": "u", "status": "skip"}], 1), (DEL, [{"event": "op", "key": "d", "status": "skip"}], 1),
    (PUT, [{"event": "settled", "path": "/people/p1", "after": {"gender": 1}}], 0),
    (PUT, [{"event": "settled", "path": "/people/p1", "after": None}], 0),
    (DEL, [{"event": "settled", "path": "/notes/n1", "after": None}], 0),
    (DEL, [{"event": "settled", "path": "/notes/n1", "after": {"type": "Research"}}], 1),
    (PUT, [{"event": "update-refused", "path": "/people/p1"}], 0), (DEL, [{"event": "update-refused", "path": "/notes/n1"}], 1),
    (PUT, [{"event": "no-retry", "path": "/people/p1"}], 0), (DEL, [{"event": "no-retry", "path": "/notes/n1"}], 0),
    (PUT, [{"event": "update-readback", "path": "/people/p1", "state": "verified"}], 0),
    (PUT, [{"event": "update-readback", "path": "/people/p1", "state": "mismatch"}], 1),
    (PUT, [{"method": "PUT", "path": "/people/p1", "status": 200, "busy": False}], 1),
    (PUT, [{"method": "PUT", "path": "/people/p1", "status": 400, "busy": False}], 0),
    (PUT, [{"method": "PUT", "path": "/people/p1", "status": 400, "busy": True, "error": "cut off before it says why"}], 1),
    (PUT, [{"method": "PUT", "path": "/people/p1", "status": 400, "error": "a log that does not say"}], 1),
    (PUT, [{"method": "PUT", "path": "/people/p1", "status": None, "error": "timeout"}], 1),
    (PUT, [{"method": "PUT", "path": "/people/p1", "status": 503, "busy": True}], 1),
    (DEL, [{"method": "DELETE", "path": "/notes/n1", "status": 503, "busy": True}], 1),
    (DEL, [{"method": "DELETE", "path": "/notes/n1", "status": 200, "busy": False}], 0),
    (DEL, [{"method": "DELETE", "path": "/notes/n1", "status": 200, "busy": True}], 1),
    (DEL, [{"method": "DELETE", "path": "/notes/n1", "status": 404, "busy": False}], 0),
    (DEL, [{"method": "PUT", "path": "/notes/n1", "status": 400, "busy": False}], 1),
    (DEL, [{"event": "update-readback", "path": "/notes/n1", "state": "verified", "after": {"type": "To Do"}}], 1),
    ({**PUT, "dry_run": True}, [], 0), ({**PUT, "path": "/people/"}, [], 0), ({**PUT, "path": "/backups/x"}, [], 0),
    ({**PUT, "path": f"/notes/{LOCK_HANDLE}"}, [], 0), ({**PUT, "key": None, "keys": ["a", "b"]}, [], 1)])
def test_what_a_log_leaves_in_doubt(first, then, left):
    tried, doomed, _ = attempts.unsettled([first, *then])
    assert len(tried) + len(doomed) == left


def test_the_last_write_and_the_first_delete_of_an_object_count():
    tried, doomed, _ = attempts.unsettled([PUT, {**PUT, "intended": {"gender": 2}}, DEL, {**DEL, "object": {"type": "To Do"}}])
    assert tried[("Person", "p1")] == ([{"gender": 0}, {"gender": 2}], {"u"})
    assert doomed[("Note", "n1")] == ([{"type": "Research"}], {"d"})
    tried, _, _ = attempts.unsettled([{**PUT, "key": None, "keys": ["a", "b"]}])
    assert tried[("Person", "p1")][1] == {"a", "b"}  # a held write is every op's it was for


def test_a_write_of_an_op_ahead_of_the_delete_is_what_the_delete_may_find():
    sent = {"event": "update-preimage", "path": "/notes/n1", "before": {"type": "Research"}, "intended": {"type": "To Do"}, "key": "u"}
    _, doomed, _ = attempts.unsettled([DEL, sent])
    assert doomed[("Note", "n1")] == ([{"type": "Research"}, {"type": "To Do"}], {"d"})  # it may have landed
    landed = {"event": "update-readback", "path": "/notes/n1", "state": "verified", "after": {"type": "To Do"}, "key": "u"}
    seen = {"event": "settled", "path": "/notes/n1", "after": {"type": "To Do"}, "key": "u"}
    for sure in (landed, seen):
        _, doomed, _ = attempts.unsettled([DEL, sent, sure, {"event": "op", "key": "u", "status": "done"}])
        assert doomed[("Note", "n1")] == ([{"type": "To Do"}], {"d"})
    busy = {"method": "PUT", "path": "/notes/n1", "status": 503, "busy": True}
    for no in ({**busy, "status": 400, "busy": False}, {"event": "update-refused", "path": "/notes/n1"}):
        assert attempts.unsettled([DEL, sent, no])[1][("Note", "n1")][0] == [{"type": "Research"}]
        both = attempts.unsettled([DEL, sent, busy, sent, no])[1][("Note", "n1")][0]
        assert both == [{"type": "Research"}, {"type": "To Do"}]  # the first of the two may still have landed


NAMED = {"event": "named", "key": "d", "cls": "Note", "ref": "N0001", "handle": "n1"}
BEGINS = {"event": "write-begins", "path": "/notes/n1"}
PLANNED = {"event": "planned", "meant": [["d", "Note", "N0001", "n1"]]}
MEANT = {("d", "Note", "N0001"): "n1"}


@pytest.mark.parametrize("log,meant", [
    ([NAMED], {}), ([NAMED, BEGINS], MEANT), ([BEGINS, NAMED], MEANT), ([{**NAMED, "dry_run": True}, BEGINS], {}),
    ([PLANNED], {}), ([PLANNED, BEGINS], MEANT), ([PLANNED, {**NAMED, "handle": "n2"}, BEGINS], MEANT),
    ([PLANNED, BEGINS, {"event": "no-retry", "path": "/notes/n1", "cls": "Note", "ref": "N0001", "key": "x"}], {}),
    ([NAMED, {"event": "start"}, BEGINS], {}), ([BEGINS, {"event": "start"}, NAMED], {}),
    ([NAMED, BEGINS, {"event": "start"}, {**NAMED, "handle": "n2"}, BEGINS], MEANT),
    ([NAMED, BEGINS, {"event": "op", "key": "d", "status": "done"}], MEANT),
    ([NAMED, BEGINS, {"event": "no-retry", "path": "/notes/n1", "why": "edited"}], MEANT),
    ([NAMED, BEGINS, {"event": "no-retry", "path": "/notes/n1", "cls": "Note", "ref": "N0001", "key": "x"}], {}),
    ([NAMED, BEGINS, {"event": "no-retry", "path": "/people/n1", "cls": "Person", "ref": "N0001"}], MEANT)])
def test_what_a_log_says_a_reference_meant(log, meant):
    assert attempts.unsettled(log)[2] == meant


def cli(tmp_path, monkeypatch, fake, *extra):
    monkeypatch.setattr("gwt_apply.client.requests.Session", lambda: fake)
    conf, lst = tmp_path / "gw.env", tmp_path / "list.jsonl"
    conf.write_text("GWT_URL=https://gw.example\nGWT_USERNAME=u\nGWT_PASSWORD=pw\nGWT_TREE=tree-test\n")
    lst.write_text(json.dumps(RENAME) + "\n")
    return main([str(lst), "--config", str(conf), "--retry-wait", "0", *extra])


def write_log(tmp_path, name, mtime, start=(), torn=True, **put):
    c = Client("https://gw.example", "u", "pw", tree="tree-test", dry_run=False, session=None)
    p1 = {"handle": "p1", "gramps_id": "I0001", "gender": 0}
    lines = [{"event": "start", "dry_run": False, "tree": "tree-test", **dict(start),
              "list_sha256": dict(start).get("list_sha256") or hashlib.sha256((json.dumps(RENAME) + "\n").encode()).hexdigest()},
             5, {"event": "update-preimage", "path": "/people/p1", "key": "u", "before": p1, "intended": p1, **put}]
    p = tmp_path / f"apply.{name}.jsonl"
    p.write_text("".join(json.dumps(x) + "\n" for x in lines) + ('{"event": "op", "ke' if torn else ""))
    os.utime(p, ns=(mtime, mtime))


@pytest.mark.parametrize("start,guard,code", [({}, True, 1), ({}, False, 0), ({"tree": "other"}, True, 0),
                                              ({"dry_run": True}, True, 0), ({"list_sha256": "0" * 64}, True, 0)])
def test_retry_guard_reads_the_logs_of_this_list(fake, tmp_path, monkeypatch, start, guard, code):
    write_log(tmp_path, "1", 10**18, start)
    args = ["--apply", "--log", str(tmp_path / "apply.jsonl"), *(["--retry-guard"] if guard else [])]
    assert cli(tmp_path, monkeypatch, fake, *args) == code
    assert fake.store["people"]["p1"]["primary_name"]["first_name"] == ("Test1" if code else "Zoe")


def test_retry_guard_reads_the_logs_in_the_order_they_were_written(fake, tmp_path, monkeypatch):
    write_log(tmp_path, "b", 10**18)
    write_log(tmp_path, "a", 2 * 10**18, before=copy.deepcopy(fake.store["people"]["p1"]))
    assert cli(tmp_path, monkeypatch, fake, "--apply", "--retry-guard", "--log", str(tmp_path / "apply.jsonl")) == 0


@pytest.mark.parametrize("extra", [["--retry-guard"], ["--retry-guard", "--apply"], ["--retry-guard", "--log", "x.jsonl"]])
def test_retry_guard_goes_with_apply_and_log(fake, tmp_path, monkeypatch, extra, capsys):
    with pytest.raises(SystemExit) as exc:
        cli(tmp_path, monkeypatch, fake, *extra)
    assert exc.value.code == 2 and "--retry-guard goes with" in capsys.readouterr().err


def test_retry_guard_is_not_for_a_revert(tmp_path, capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--revert", "x.jsonl", "--pre", "y.json", "--retry-guard", "--apply", "--log", "z.jsonl"])
    assert exc.value.code == 2 and "--retry-guard is for a list apply" in capsys.readouterr().err


# --- a list run twice with --retry-guard ------------------------------------------------------------------------

def guarded(tmp_path, monkeypatch, fake, *ops, log="apply.jsonl", retries="1", planned=False):
    """One `gwt-apply --apply --retry-guard` of the list, the way gwt-run calls it: `planned` on a snapshot of the tree as
    it is now, until a write has begun."""
    monkeypatch.setattr("gwt_apply.client.requests.Session", lambda: fake)
    conf, lst = tmp_path / "gw.env", tmp_path / "list.jsonl"
    conf.write_text("GWT_URL=https://gw.example\nGWT_USERNAME=u\nGWT_PASSWORD=pw\nGWT_TREE=tree-test\n")
    lst.write_text("".join(json.dumps(op) + "\n" for op in ops))
    pre = tmp_path / "pre.json"
    pre.write_text(json.dumps({"format": snapshot.FORMAT, "taken": "2026-12-25T00:00:00+00:00", **snap(fake)}))
    return main([str(lst), "--config", str(conf), "--retry-wait", "0", "--retries", retries, "--apply", "--retry-guard",
                 "--log", str(tmp_path / log), *(["--snapshot", str(pre)] if planned else [])])


def answered_once(fake, method, path, answer, lands=False, then=lambda: None):
    """The first `method` on `path` gets `answer`; the server does it only when it `lands`. `then()` is what a person
    does right after it."""
    real, sent = fake.request, []

    def request(m, url, **kw):
        if m == method and url.endswith(path):
            sent.append(url)
            if len(sent) == 1:
                if lands:
                    real(m, url, **kw)
                then()
                return answer
        return real(m, url, **kw)
    fake.request = request
    return sent


def told(tmp_path):
    return [(e["path"], e["why"]) for p in sorted(tmp_path.glob("apply*.jsonl"), key=lambda p: p.stat().st_mtime_ns)
            for e in entries(p) if e.get("event") == "no-retry"]


BUSY = Resp(503, "busy")
CUT_OFF = Resp(400, "X" * 510 + " database is locked")  # says it is busy after the part of the text the log keeps
TO_DO = {"op": "update_note", "key": "un", "ruling": R, "note": "N0001", "set": {"type": "To Do"}}


@pytest.mark.parametrize("op,path,ns,obj", [
    (DELETE_NOTE, "/notes/n1", "notes", {"handle": "n2", "gramps_id": "N0001", "type": "Research", "text": {"string": "theirs"}}),
    (DELETE_PLACE, "/places/pl1", "places", {"handle": "pl2", "gramps_id": "P0001", "name": {"value": "Theirs"}})])
def test_a_delete_that_landed_never_takes_the_next_object_with_that_id(fake, tmp_path, monkeypatch, capsys, op, path, ns, obj):
    answered_once(fake, "DELETE", path, BUSY, lands=True)
    assert guarded(tmp_path, monkeypatch, fake, op) == 1
    fake.add(ns, dict(obj))
    assert guarded(tmp_path, monkeypatch, fake, op) == 1
    assert obj["handle"] in fake.store[ns]
    assert f"names another {'Note' if ns == 'notes' else 'Place'} than in an earlier try" in capsys.readouterr().out
    assert told(tmp_path) == [(path, f"{obj['gramps_id']} named this object in an earlier try and names /{ns}/{obj['handle']} now")]


@pytest.mark.parametrize("op,path,why", [
    (RENAME, "/people/p1", "I0001 named this object in an earlier try and names /people/p2 now"),
    (ASSOCIATE, "/people/p2", "I0002 named this object in an earlier try and names /people/p1 now")])
def test_a_write_never_goes_to_the_next_person_with_that_id(fake, tmp_path, monkeypatch, op, path, why):
    answered_once(fake, "PUT", "/people/p1", BUSY)
    assert guarded(tmp_path, monkeypatch, fake, op) == 1
    for h, gid in (("p1", "I0002"), ("p2", "I0001")):
        change(fake, "people", h, gramps_id=gid)
    before = copy.deepcopy(fake.store["people"])
    assert guarded(tmp_path, monkeypatch, fake, op) == 1
    assert fake.store["people"] == before
    assert told(tmp_path) == [(path, why)]


def test_an_op_that_landed_is_not_done_again_on_the_next_person_with_that_id(fake, tmp_path, monkeypatch):
    other = {**RENAME, "key": "u2", "person": "I0002"}
    answered_once(fake, "PUT", "/people/p2", BUSY)
    assert guarded(tmp_path, monkeypatch, fake, RENAME, other) == 1
    change(fake, "people", "p1", gramps_id="I0777")
    fake.add("people", {"handle": "p3", "gramps_id": "I0001", "gender": 0, "primary_name": {"first_name": "Ben", "surname_list": []}})
    assert guarded(tmp_path, monkeypatch, fake, RENAME, other) == 1
    assert fake.store["people"]["p3"]["primary_name"]["first_name"] == "Ben"


def test_a_person_is_told_once_about_an_id_that_several_ops_name(fake, tmp_path, monkeypatch):
    ops = [RENAME, {"op": "update_person", "key": "u2", "ruling": R, "person": "I0001", "set": {"gender": "M"}}]
    lost = [0]
    real = fake.request

    def second_put_is_busy(m, url, **kw):
        if m == "PUT" and url.endswith("/people/p1"):
            lost[0] += 1
            if lost[0] == 2:
                return BUSY
        return real(m, url, **kw)
    fake.request = second_put_is_busy
    assert guarded(tmp_path, monkeypatch, fake, *ops) == 1
    for h, gid in (("p1", "I0777"), ("p2", "I0001")):
        change(fake, "people", h, gramps_id=gid)
    assert guarded(tmp_path, monkeypatch, fake, *ops) == 1
    assert guarded(tmp_path, monkeypatch, fake, *ops) == 0  # a person looked, and runs the list again
    assert len(told(tmp_path)) == 1 and fake.store["people"]["p2"]["gender"] == 1


def test_a_key_that_ends_up_as_another_object_stops_the_op(fake, tmp_path, monkeypatch):
    fake.add("places", {"handle": "pl2", "name": {"value": "Shelbyville"}, "place_type": "City"})
    ops = [{"op": "add_place", "key": "np", "ruling": R, "name": "Shelbyville", "type": "City"},
           {"op": "update_place", "key": "up", "ruling": R, "place": "key:np", "set": {"private": True}}]
    answered_once(fake, "PUT", "/places/pl2", BUSY)
    assert guarded(tmp_path, monkeypatch, fake, *ops) == 1
    change(fake, "places", "pl2", name={"value": "Elsewhere"})  # so the add now makes a place of its own
    assert guarded(tmp_path, monkeypatch, fake, *ops) == 1
    assert [p for p, _ in told(tmp_path)] == ["/places/pl2"]
    assert not [o for o in fake.store["places"].values() if o.get("private")]


def test_a_delete_by_key_never_takes_another_object(fake):
    c = client(fake)
    c.meant[("d", "Note", "key:x")] = "n0"
    a = Applier(c, retries=1, retry_wait=0, keymap={"x": "n1"})
    res = a.run([{**DELETE_NOTE, "object": {"note": "key:x"}}])[0]
    assert res.status == "conflict" and "n1" in fake.store["notes"] and c.diverged == {("Note", "n0")}


def test_a_reference_that_did_not_move_is_named_once_and_stops_nothing(fake, tmp_path, monkeypatch):
    answered_once(fake, "PUT", "/people/p1", BUSY)
    assert guarded(tmp_path, monkeypatch, fake, RENAME, retries="3") == 0
    log = [e for p in tmp_path.glob("apply*.jsonl") for e in entries(p)]
    assert [(e["key"], e["cls"], e["ref"], e["handle"]) for e in log if e.get("event") == "named"] == [("u", "Person", "I0001", "p1")]
    assert guarded(tmp_path, monkeypatch, fake, RENAME) == 0 and told(tmp_path) == []


def test_a_list_that_wrote_nothing_yet_may_find_the_id_on_another_object(fake, tmp_path, monkeypatch):
    real = fake.request
    fake.request = lambda m, url, **kw: BUSY if m == "GET" and url.endswith("/people/p1") else real(m, url, **kw)
    assert guarded(tmp_path, monkeypatch, fake, RENAME) == 1
    fake.request = real
    for h, gid in (("p1", "I0777"), ("p2", "I0001")):
        change(fake, "people", h, gramps_id=gid)
    assert guarded(tmp_path, monkeypatch, fake, RENAME) == 0
    assert fake.store["people"]["p2"]["primary_name"]["first_name"] == "Zoe"


def test_a_merge_that_landed_still_skips_when_its_losers_id_was_given_away(fake, tmp_path, monkeypatch):
    for i in (1, 2):
        fake.add("events", {"handle": f"e{i}", "gramps_id": f"E000{i}", "type": "Census", "date": parse_date("1900")})
    merge = {"op": "merge_event", "key": "me", "ruling": R, "winner": "E0001", "loser": "E0002"}
    real = fake.request

    def merges(m, url, **kw):  # the part of the server the shared fake lacks
        if m == "POST" and url.endswith("/events/e1/merge/e2"):
            del fake.store["events"]["e2"]
            return Resp(200, [])
        return real(m, url, **kw)
    fake.request = merges
    answered_once(fake, "PUT", "/people/p1", BUSY)
    assert guarded(tmp_path, monkeypatch, fake, merge, RENAME) == 1
    assert "e2" not in fake.store["events"]
    fake.add("events", {"handle": "e3", "gramps_id": "E0002", "type": "Census", "date": parse_date("1910")})
    assert guarded(tmp_path, monkeypatch, fake, merge, RENAME) == 0
    assert "e3" in fake.store["events"] and told(tmp_path) == []


@pytest.mark.parametrize("answer", [BUSY, CUT_OFF])
@pytest.mark.parametrize("op,method,path,ns,handle,fields", [
    (DELETE_NOTE, "DELETE", "/notes/n1", "notes", "n1", {"text": {"string": "theirs"}}),
    (RENAME, "PUT", "/people/p1", "people", "p1", {"gender": 1})])
def test_a_busy_answer_is_busy_for_the_next_run_too(fake, tmp_path, monkeypatch, op, method, path, ns, handle, fields, answer):
    real, gone = fake.request, [False]

    def killed(m, url, **kw):  # right after the answer: the run never reads the object again
        if gone[0] and m == "GET" and url.endswith(path):
            raise requests.ConnectionError("killed")
        return real(m, url, **kw)
    fake.request = killed
    answered_once(fake, method, path, answer, then=lambda: gone.__setitem__(0, True))
    assert guarded(tmp_path, monkeypatch, fake, op) == 1
    logs = [e for p in tmp_path.glob("apply*.jsonl") for e in entries(p)]
    assert [e["busy"] for e in logs if e.get("method") == method and e["path"] == path] == [True]
    for p in tmp_path.glob("apply*.jsonl"):  # the run was killed: no line after the answer
        kept = p.read_text().splitlines()
        cut = next(i for i, x in enumerate(kept) if json.loads(x).get("method") == method and json.loads(x)["path"] == path)
        p.write_text("\n".join(kept[:cut + 1]) + "\n")
    gone[0] = False
    change(fake, ns, handle, **fields)
    before = copy.deepcopy(fake.store[ns][handle])
    assert guarded(tmp_path, monkeypatch, fake, op) == 1
    assert fake.store[ns].get(handle) == before


def test_a_refused_write_is_logged_as_no_busy_answer(fake, tmp_path):
    c = client(fake, log_path=str(tmp_path / "log.jsonl"))
    answered_once(fake, "PUT", "/people/p1", Resp(400, "no"))
    assert run(c, RENAME)[0].status == "error"
    assert [e["busy"] for e in entries(tmp_path / "log.jsonl") if e.get("method") == "PUT" and "/people/" in e["path"]] == [False]


def test_revert_counts_a_write_with_a_busy_answer_whatever_its_status(tmp_path):
    line = {"method": "PUT", "path": "/people/p1", "status": 400, "error": "X" * 500, "body": {}}
    (tmp_path / "l.jsonl").write_text("".join(json.dumps({**line, "busy": b}) + "\n" for b in (True, False)))
    assert [e["busy"] for e in revert.read_log(str(tmp_path / "l.jsonl"))] == [True]


def test_an_op_ahead_of_the_delete_does_not_write_over_the_edit_that_should_stop_it(fake, tmp_path, monkeypatch):
    answered_once(fake, "DELETE", "/notes/n1", BUSY)
    assert guarded(tmp_path, monkeypatch, fake, TO_DO, DELETE_NOTE) == 1
    change(fake, "notes", "n1", type="General")
    assert guarded(tmp_path, monkeypatch, fake, TO_DO, DELETE_NOTE) == 1
    assert fake.store["notes"]["n1"]["type"] == "General"
    assert told(tmp_path) == [("/notes/n1", "someone changed the object after an earlier try to write or delete it")]


@pytest.mark.parametrize("retries", ["1", "3"])
@pytest.mark.parametrize("lands", [None, False, True])
def test_the_lists_own_writes_ahead_of_a_repeated_delete_are_no_edit(fake, tmp_path, monkeypatch, lands, retries):
    """The second run writes the note again on its way to the delete: To Do, General, delete."""
    ops = [TO_DO, {**TO_DO, "key": "un2", "set": {"type": "General"}}, DELETE_NOTE]
    answered_once(fake, "DELETE", "/notes/n1", BUSY)
    assert guarded(tmp_path, monkeypatch, fake, *ops) == 1
    assert fake.store["notes"]["n1"]["type"] == "General"
    if lands is not None:  # and one of those writes gets no answer either
        answered_once(fake, "PUT", "/notes/n1", BUSY, lands=lands)
        assert guarded(tmp_path, monkeypatch, fake, *ops, retries=retries) == (1 if retries == "1" else 0)
    if "n1" in fake.store["notes"]:
        assert guarded(tmp_path, monkeypatch, fake, *ops) == 0
    assert "n1" not in fake.store["notes"] and told(tmp_path) == []


def test_a_delete_may_find_only_what_the_last_confirmed_write_of_the_list_left(fake):
    c = client(fake)
    state = c.tried_state("Note", c.get("Note", "n1"))
    c.doomed[("Note", "n1")] = ([state], frozenset({"d"}))
    c.update({**c.get("Note", "n1"), "_class": "Note", "type": "To Do"})
    assert c.doomed == {("Note", "n1"): ([{**state, "type": "To Do"}], {"d"})}


def test_a_dry_run_names_no_reference_in_the_log(fake, tmp_path):
    c = client(fake, dry_run=True, log_path=str(tmp_path / "log.jsonl"))
    assert run(c, RENAME)[0].status == "done"
    assert not [e for e in entries(tmp_path / "log.jsonl") if e.get("event") in ("named", "planned", "no-retry")]


# --- an op the run never came to ----------------------------------------------------------------------------------

def note_id_given_away(fake):
    change(fake, "notes", "n1", gramps_id="N0777")
    fake.add("notes", {"handle": "n2", "gramps_id": "N0001", "type": "Research", "text": {"string": "theirs"}})


@pytest.mark.parametrize("again", [False, True])
def test_a_delete_the_run_never_came_to_is_for_the_object_of_its_plan(fake, tmp_path, monkeypatch, capsys, again):
    answered_once(fake, "PUT", "/people/p1", BUSY)
    assert guarded(tmp_path, monkeypatch, fake, RENAME, DELETE_NOTE, planned=True) == 1
    note_id_given_away(fake)
    assert guarded(tmp_path, monkeypatch, fake, RENAME, DELETE_NOTE, planned=again) == 1
    assert {"n1", "n2"} <= set(fake.store["notes"]) and "names another Note than in an earlier try" in capsys.readouterr().out
    assert told(tmp_path) == [("/notes/n1", "N0001 named this object in an earlier try and names /notes/n2 now")]


def test_the_plan_of_a_run_that_wrote_nothing_binds_nothing(fake, tmp_path, monkeypatch):
    real = fake.request
    fake.request = lambda m, url, **kw: BUSY if m == "GET" and url.endswith("/people/p1") else real(m, url, **kw)
    assert guarded(tmp_path, monkeypatch, fake, RENAME, DELETE_NOTE, planned=True) == 1
    fake.request = real
    note_id_given_away(fake)
    assert guarded(tmp_path, monkeypatch, fake, RENAME, DELETE_NOTE, planned=True) == 0
    assert "n1" in fake.store["notes"] and "n2" not in fake.store["notes"] and told(tmp_path) == []


PLACE = {"op": "add_place", "key": "np", "ruling": R, "name": "Shelbyville", "type": "City"}
HIDE_PLACE = {"op": "update_place", "key": "up", "ruling": R, "place": "key:np", "set": {"private": True}}
SHELBYVILLE = {"handle": "pl2", "name": {"value": "Shelbyville"}, "place_type": "City"}


def test_a_key_the_plan_took_for_an_object_of_the_tree_is_not_another_one_later(fake, tmp_path, monkeypatch):
    fake.add("places", SHELBYVILLE)
    answered_once(fake, "PUT", "/people/p1", BUSY)
    assert guarded(tmp_path, monkeypatch, fake, PLACE, RENAME, HIDE_PLACE, planned=True) == 1
    change(fake, "places", "pl2", name={"value": "Elsewhere"})  # so the add now makes a place of its own
    assert guarded(tmp_path, monkeypatch, fake, PLACE, RENAME, HIDE_PLACE) == 1
    assert [p for p, _ in told(tmp_path)] == ["/places/pl2"]
    assert not [o for o in fake.store["places"].values() if o.get("private")]


@pytest.mark.parametrize("last", [HIDE_PLACE, {**DELETE_PLACE, "key": "dp", "place": "key:np"}])
@pytest.mark.parametrize("ops", [(PLACE, RENAME), (RENAME, PLACE)])
def test_a_key_the_plan_was_to_make_is_not_what_someone_made_since(fake, tmp_path, monkeypatch, ops, last):
    """Whether the add had landed, and a person put another place in its stead, or the run never came to it."""
    answered_once(fake, "PUT", "/people/p1", BUSY)
    assert guarded(tmp_path, monkeypatch, fake, *ops, last, planned=True) == 1
    ours = stable_handle("np")
    assert (fake.store["places"].pop(ours, None) is not None) is (ops[0] is PLACE)
    fake.add("places", SHELBYVILLE)
    before = copy.deepcopy(fake.store["places"])
    assert guarded(tmp_path, monkeypatch, fake, *ops, last) == 1
    assert fake.store["places"] == before
    assert told(tmp_path) == [(f"/places/{ours}", "key:np named this object in an earlier try and names /places/pl2 now")]


def test_a_key_the_list_made_and_still_has_stops_nothing(fake, tmp_path, monkeypatch):
    answered_once(fake, "PUT", "/people/p1", BUSY)
    assert guarded(tmp_path, monkeypatch, fake, PLACE, RENAME, HIDE_PLACE, planned=True) == 1
    assert guarded(tmp_path, monkeypatch, fake, PLACE, RENAME, HIDE_PLACE) == 0
    assert fake.store["places"][stable_handle("np")]["private"] is True and told(tmp_path) == []


# --- an ID that no object had -------------------------------------------------------------------------------------

@pytest.mark.parametrize("again", [False, True])
@pytest.mark.parametrize("op,ns,obj", [
    ({**DELETE_NOTE, "object": {"note": "N0009"}}, "notes", {"handle": "n9", "gramps_id": "N0009", "text": {"string": "theirs"}}),
    ({**DELETE_NOTE, "object": {"note": "key:old"}}, "notes", {"handle": stable_handle("old"), "text": {"string": "of another list"}}),
    ({**DELETE_PLACE, "place": "P0009"}, "places", {"handle": "pl9", "gramps_id": "P0009", "name": {"value": "Theirs"}})])
def test_an_id_the_plan_found_free_is_not_the_object_someone_gave_it_since(fake, tmp_path, monkeypatch, capsys, op, ns, obj, again):
    op, ref = {**op, "expect": "absent"}, op.get("place") or op["object"]["note"]
    answered_once(fake, "PUT", "/people/p1", BUSY)
    assert guarded(tmp_path, monkeypatch, fake, RENAME, op, planned=True) == 1
    fake.add(ns, dict(obj))
    assert guarded(tmp_path, monkeypatch, fake, RENAME, op, planned=again) == 1
    assert obj["handle"] in fake.store[ns] and "in an earlier try of this list and names" in capsys.readouterr().out
    assert told(tmp_path) == [(f"/{ns}/{obj['handle']}", f"{ref} named no object in an earlier try and names this one now")]
    assert guarded(tmp_path, monkeypatch, fake, RENAME, op) == 0  # a person looked, and runs the list again
    assert obj["handle"] not in fake.store[ns] and len(told(tmp_path)) == 1


def test_an_id_that_stays_free_stops_nothing(fake, tmp_path, monkeypatch):
    op = {**DELETE_NOTE, "object": {"note": "N0009"}, "expect": "absent"}
    answered_once(fake, "PUT", "/people/p1", BUSY)
    assert guarded(tmp_path, monkeypatch, fake, RENAME, op, planned=True) == 1
    assert guarded(tmp_path, monkeypatch, fake, RENAME, op) == 0 and told(tmp_path) == []


def test_an_id_an_op_found_free_without_a_plan_is_not_the_object_someone_gave_it_since(fake, tmp_path):
    op = {**DELETE_NOTE, "object": {"note": "N0009"}, "expect": "absent"}
    c = client(fake, log_path=str(tmp_path / "log.jsonl"))
    assert run(c, op)[0].status == "skip"
    assert [e["handle"] for e in entries(tmp_path / "log.jsonl") if e.get("event") == "named"] == [None]
    fake.add("notes", {"handle": "n9", "gramps_id": "N0009", "text": {"string": "theirs"}})
    again = client(fake)
    again.meant = c.meant
    assert run(again, op)[0].status == "conflict" and "n9" in fake.store["notes"] and again.diverged == {("Note", "n9")}


def test_an_id_that_a_later_op_of_the_list_takes_is_not_someone_elses(fake, tmp_path, monkeypatch):
    ops = [{**DELETE_NOTE, "object": {"person": "I0009"}, "expect": "absent"},
           {"op": "add_person", "key": "np", "ruling": R, "first_name": "Ida", "surname": "Newcomer", "gender": "F",
            "gramps_id": "I0009"}, RENAME]
    answered_once(fake, "PUT", "/people/p1", BUSY)
    assert guarded(tmp_path, monkeypatch, fake, *ops, planned=True) == 1
    assert guarded(tmp_path, monkeypatch, fake, *ops) == 0
    assert fake.store["people"][stable_handle("np")]["gramps_id"] == "I0009" and told(tmp_path) == []
    assert not [p for m, p in fake.calls if m == "DELETE" and p.endswith(stable_handle("np"))]


def test_an_op_key_that_never_created_the_object_does_not_authorize_a_free_id(fake, tmp_path, monkeypatch):
    """Another list creating N0009 with stable_handle('u') must not pass as created by this list's rename key:u."""
    fake.add("notes", {"handle": "n2", "gramps_id": "N0002", "text": {"string": "keep"}})
    ops = [RENAME, {**DELETE_NOTE, "key": "d1", "object": {"note": "N0009"}, "expect": "absent"},
           {**DELETE_NOTE, "key": "d2", "object": {"note": "N0002"}}]
    answered_once(fake, "PUT", "/people/p1", BUSY)
    assert guarded(tmp_path, monkeypatch, fake, *ops, planned=True) == 1
    fake.add("notes", {"handle": stable_handle("u"), "gramps_id": "N0009", "text": {"string": "other list"}})
    assert guarded(tmp_path, monkeypatch, fake, *ops) == 1
    assert "n2" in fake.store["notes"] and stable_handle("u") in fake.store["notes"]
    assert told(tmp_path) == [(f"/notes/{stable_handle('u')}", "N0009 named no object in an earlier try and names this one now")]


def test_created_by_run_requires_a_non_refused_create_matching_the_id(fake, tmp_path, monkeypatch):
    """Definitively refused POSTs and creates that got another gramps_id never authorize a different ID."""
    obj = {"_class": "Note", "handle": "h1"}
    assert attempts.created_by_run([{"method": "POST", "path": "/objects/", "status": 400, "busy": False, "body": [obj]}]) == {}
    assert attempts.created_by_run([{"method": "POST", "path": "/objects/", "status": 201, "gramps_id": "N0099", "body": [obj]}]) == {
        ("Note", "h1"): "N0099"}
    ops = [{**DELETE_NOTE, "object": {"note": "N0009"}, "expect": "absent"},
           {"op": "add_note", "key": "an", "ruling": R, "text": "hello", "attach": [{"person": "I0001"}], "gramps_id": "N0099"},
           RENAME]
    answered_once(fake, "PUT", "/people/p1", BUSY)
    assert guarded(tmp_path, monkeypatch, fake, *ops, planned=True) == 1
    # Even if the object created by this list somehow later acquired N0009 instead of its logged N0099, refuse
    fake.store["notes"][stable_handle("an")]["gramps_id"] = "N0009"
    assert guarded(tmp_path, monkeypatch, fake, *ops) == 1
    assert stable_handle("an") in fake.store["notes"] and told(tmp_path)


# --- an op that finds its change in place -------------------------------------------------------------------------

MALE = {"op": "update_person", "key": "g", "ruling": R, "person": "I0001", "set": {"gender": "M"}}
CHANGED = "someone changed the object after an earlier try to write or delete it"


@pytest.mark.parametrize("edited", [True, False])
def test_an_op_that_skips_does_not_take_another_field_for_its_own(fake, tmp_path, monkeypatch, edited):
    """The rename lands and is answered busy, a person sets the gender, and the run is killed as it reads the object."""
    real, seen = fake.request, {"put": False, "killed": False}

    def request(m, url, **kw):
        if m == "GET" and url.endswith("/people/p1") and seen["put"] and not seen["killed"]:
            seen["killed"] = True
            raise KeyboardInterrupt
        answer = real(m, url, **kw)
        if m == "PUT" and url.endswith("/people/p1") and not seen["put"]:
            seen["put"] = True
            if edited:
                change(fake, "people", "p1", gender=2)
            return BUSY
        return answer
    fake.request = request
    with pytest.raises(KeyboardInterrupt):
        guarded(tmp_path, monkeypatch, fake, RENAME, MALE)
    assert guarded(tmp_path, monkeypatch, fake, RENAME, MALE) == (1 if edited else 0)
    assert fake.store["people"]["p1"]["gender"] == (2 if edited else 1)
    assert told(tmp_path) == ([("/people/p1", CHANGED)] if edited else [])
    assert guarded(tmp_path, monkeypatch, fake, RENAME, MALE) == 0  # a person looked, and runs the list again
    assert fake.store["people"]["p1"]["gender"] == 1 and len(told(tmp_path)) == edited


@pytest.mark.parametrize("op", [RENAME, ASSOCIATE])
def test_an_edit_after_a_lost_answer_was_looked_up_is_a_conflict_in_the_same_run(fake, tmp_path, op):
    """Also of the one write for held associations. The look right after the busy answer finds the change in place."""
    c, real, n = client(fake, log_path=str(tmp_path / "log.jsonl")), fake.request, {"puts": 0, "gets": 0}

    def request(m, url, **kw):
        if m == "GET" and n["puts"] and url.endswith("/people/p1"):
            n["gets"] += 1
            if n["gets"] == 2:
                change(fake, "people", "p1", gender=2)
        answer = real(m, url, **kw)
        if m == "PUT":
            n["puts"] += 1
            return BUSY
        return answer
    fake.request = request
    res = run(c, op, retries=3)[0]
    assert res.status == "conflict" and "their change was kept" in res.actions[-1], res.actions
    assert n["puts"] == 1 and c.diverged == {("Person", "p1")} and no_retry(tmp_path) == [CHANGED]


def test_an_op_settles_only_what_it_was_itself_about(fake):
    c = client(fake)
    c.tried[("Person", "p1")] = ([c.tried_state("Person", c.get("Person", "p1"))], frozenset({"other"}))
    assert run(c, {**MALE, "person": "I0002"})[0].status == "done"
    assert ("Person", "p1") in c.tried


def test_a_skip_leaves_the_delete_after_it_only_what_the_skip_saw(fake, tmp_path):
    c = client(fake, log_path=str(tmp_path / "log.jsonl"))
    was = c.tried_state("Note", c.get("Note", "n1"))
    change(fake, "notes", "n1", type="To Do")
    c.tried[("Note", "n1")] = ([was, {**was, "type": "To Do"}], frozenset({"un"}))
    c.doomed[("Note", "n1")] = ([was, {**was, "type": "To Do"}], frozenset({"d"}))
    assert run(c, TO_DO)[0].status == "skip"
    assert not c.tried and c.doomed == {("Note", "n1"): ([{**was, "type": "To Do"}], {"d"})}
    del fake.store["notes"]["n1"]
    c.settle("d")
    assert not c.doomed
    assert [e["after"] for e in entries(tmp_path / "log.jsonl") if e.get("event") == "settled"] == [{**was, "type": "To Do"}, None]


@pytest.mark.parametrize("handle", ["p1", "p2"])
@pytest.mark.parametrize("edited", [True, False])
def test_a_merge_first_looks_at_what_an_earlier_try_left_in_doubt(fake, handle, edited):
    c, real, posts = client(fake), fake.request, []

    def request(m, url, **kw):  # the shared fake has no merge; the server's rewrites the winner
        if "/merge/" in url:
            posts.append(url)
            change(fake, "people", "p1", note_list=["n1"])
            return Resp(200, [])
        return real(m, url, **kw)
    fake.request = request
    c.tried[("Person", handle)] = ([c.tried_state("Person", c.get("Person", handle))], frozenset({"m"}))
    if edited:
        change(fake, "people", handle, gender=2)
        with pytest.raises(ApiError, match="their change was kept"):
            c.merge("Person", "p1", "p2")
        assert not posts and ("Person", "p2") not in c.deleted
    else:
        c.merge("Person", "p1", "p2")
        c.settle("m")
        assert len(posts) == 1 and not c.tried


# --- a write the server refused -----------------------------------------------------------------------------------

@pytest.mark.parametrize("answer", [Resp(400, "no"), Resp(302, "")])
def test_what_a_refused_write_held_is_not_the_lists_when_someone_else_writes_it(fake, tmp_path, monkeypatch, answer):
    ops = [TO_DO, {**TO_DO, "key": "un2", "set": {"type": "General"}}, DELETE_NOTE]
    answered_once(fake, "DELETE", "/notes/n1", BUSY)
    assert guarded(tmp_path, monkeypatch, fake, *ops) == 1
    answered_once(fake, "PUT", "/notes/n1", answer)
    assert guarded(tmp_path, monkeypatch, fake, *ops) == 1 and told(tmp_path) == []
    change(fake, "notes", "n1", type="To Do")  # a person, not the list
    assert guarded(tmp_path, monkeypatch, fake, *ops) == 1
    assert fake.store["notes"]["n1"]["type"] == "To Do" and told(tmp_path) == [("/notes/n1", CHANGED)]


@pytest.mark.parametrize("answer", [Resp(400, "no"), Resp(302, "")])
def test_a_refused_write_ahead_of_a_delete_is_forgotten_in_the_same_run(fake, answer):
    c = client(fake)
    was = c.tried_state("Note", c.get("Note", "n1"))
    c.doomed[("Note", "n1")] = ([was], frozenset({"d"}))
    answered_once(fake, "PUT", "/notes/n1", answer)
    assert run(c, TO_DO)[0].status == "error"
    assert not c.tried and not c.unconfirmed and c.doomed == {("Note", "n1"): ([was], {"d"})}


@pytest.mark.parametrize("log", ["apply[2].jsonl", "apply*.jsonl", "a?b.[x]"])
def test_a_log_name_is_no_pattern(fake, tmp_path, monkeypatch, log):
    answered_once(fake, "PUT", "/people/p1", BUSY)
    assert guarded(tmp_path, monkeypatch, fake, RENAME, log=log) == 1
    rename_by_hand(fake)
    assert guarded(tmp_path, monkeypatch, fake, RENAME, log=log) == 1
    assert fake.store["people"]["p1"]["primary_name"]["first_name"] == "Theirs"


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
    ("http://gw.example:80/x", "https://gw.example:443/x", True), ("https://gw.example/x", "https://gw.example:443/x", True),
    ("https://gw.example:443/x", "https://gw.example/x", True), ("http://gw.example/x", "http://gw.example:80/x", True),
    ("http://gw.example:80/x", "http://gw.example/x", True), ("http://gw.example/x", "https://gw.example:80/x", False),
    ("http://gw.example/x", "http://gw.example:443/x", False), ("ftp://gw.example/x", "ftp://gw.example:21/x", False),
    ("https://gw.example/x", "http://gw.example/x", False),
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
        os.mkfifo(tmp_path / "pipe")  # one the user owns, unlike /dev/null
        reader = os.open(tmp_path / "pipe", os.O_RDONLY | os.O_NONBLOCK)
        _write_json(str(tmp_path / "pipe"), [], [], "")
        os.close(reader)
        assert asked == []  # not a regular file: its mode is not ours to change
        _write_json(str(tmp_path / "born.json"), [], [], "")  # closed from the start, not only after the chmod
    finally:
        os.umask(old)
    assert [mode(tmp_path / n) for n in ("s.json.gz", "new.json", "old.json", "born.json")] == [0o600] * 4
    assert snapshot.load(str(tmp_path / "s.json.gz"))["tree"] == "tree-test"
    with pytest.raises(FileExistsError):
        snapshot.save(c, str(tmp_path / "s.json.gz"))


def test_the_json_result_leaves_the_mode_of_a_links_target_and_of_someone_elses_file(tmp_path, monkeypatch):
    shared, link = tmp_path / "shared.json", tmp_path / "link.json"
    shared.write_text("old")
    os.chmod(shared, 0o664)
    link.symlink_to(shared)
    _write_json(str(link), [], [], "")
    assert mode(shared) == 0o664 and json.loads(shared.read_text()) == []
    shared.write_text("old")
    monkeypatch.setattr(os, "geteuid", lambda: os.stat(shared).st_uid + 1)
    _write_json(str(shared), [], [], "")
    assert mode(shared) == 0o664 and json.loads(shared.read_text()) == []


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
