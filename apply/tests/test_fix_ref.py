"""fix_ref takes a dangling reference (a handle no object has any more) off a target. Every name here is invented."""

import pytest

from fake_api import FakeGrampsWeb
from gwt_apply.client import Client
from gwt_apply.ops import Applier, validate

R = "ruling-0001"
GONE = "gone0000000000000000000000000001"


@pytest.fixture
def fake():
    f = FakeGrampsWeb()
    f.add("people", {"handle": "anna", "gender": 0, "primary_name": {
        "first_name": "Anna", "surname_list": [{"surname": "Example", "primary": True}]}})  # I0001
    f.add("notes", {"handle": "n1", "type": "Research", "format": 0, "text": {"string": "on Anna", "tags": []}})  # N0001
    f.store["people"]["anna"]["note_list"] = ["n1", GONE]  # the second note was deleted, its reference stayed
    return f


def run(fake, ops, *, dry_run=False, verify=False):
    c = Client("https://gw.example", "u", "pw", tree="tree-test", dry_run=dry_run or verify, session=fake)
    c.login()
    return Applier(c, retries=3, retry_wait=0, verify=verify).run(ops)


FIX = {"op": "fix_ref", "key": "f", "ruling": R, "target": {"person": "I0001"}, "list": "note_list", "handle": GONE}


def test_a_dangling_handle_is_taken_off_and_the_live_note_stays(fake):
    res = run(fake, [FIX])[0]
    assert res.status == "done", res.actions
    assert fake.store["people"]["anna"]["note_list"] == ["n1"]


def test_a_dry_run_writes_nothing(fake):
    assert run(fake, [FIX], dry_run=True)[0].status == "done"
    assert fake.writes() == []


def test_a_handle_whose_object_is_in_the_tree_is_a_conflict_that_points_to_detach(fake):
    res = run(fake, [dict(FIX, handle="n1")])[0]
    assert res.status == "conflict" and "use detach" in res.actions[-1], res.actions
    assert fake.store["people"]["anna"]["note_list"] == ["n1", GONE]


def test_a_handle_the_target_lacks_is_a_conflict_unless_expect_absent(fake):
    other = dict(FIX, handle="gone0000000000000000000000000002")
    assert run(fake, [other], dry_run=True)[0].status == "conflict"
    assert run(fake, [dict(other, expect="absent")], dry_run=True)[0].status == "skip"
    assert run(fake, [other], verify=True)[0].status == "skip"


def test_the_list_must_be_one_that_holds_references(fake):
    errors = validate([dict(FIX, list="event_ref_list")])
    assert errors
    assert not validate([FIX])


def test_a_target_that_cannot_hold_the_list_is_refused():
    assert validate([dict(FIX, target={"source": "S0001"}, list="citation_list")])
    assert not validate([dict(FIX, target={"source": "S0001"}, list="note_list")])
