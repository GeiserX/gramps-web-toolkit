"""`adopt_event`: an event the tree already has and nobody owns is given an owner, keeping its Gramps ID."""
import pytest

from fake_api import FakeGrampsWeb
from gwt_apply.ops import validate
from test_apply import R, run


@pytest.fixture
def fake():
    f = FakeGrampsWeb()
    ref = lambda h, role="Primary": {"ref": h, "role": role, "citation_list": [], "note_list": [], "private": False}
    # E3392 is the orphan a writer leaves behind; E0001 is Bob's birth and has an owner already
    f.add("events", {"handle": "ev-orph", "gramps_id": "E3392", "type": "Birth"})
    f.add("events", {"handle": "ev-marr", "gramps_id": "E3393", "type": "Marriage"})
    f.add("events", {"handle": "ev-b", "gramps_id": "E0001", "type": "Birth"})
    f.add("people", {"handle": "anna", "gramps_id": "I0001", "gender": 0,
                     "primary_name": {"first_name": "Anna", "surname_list": [{"surname": "Example", "primary": True}]}})
    f.add("people", {"handle": "bob", "gramps_id": "I0002", "gender": 1, "primary_name": {"first_name": "Bob"},
                     "event_ref_list": [ref("ev-b")], "birth_ref_index": 0, "death_ref_index": -1})
    f.add("families", {"handle": "fam1", "gramps_id": "F0001", "father_handle": "bob"})
    return f


def adopt(event, who, key="ad", **extra):
    return [{"op": "adopt_event", "key": key, "ruling": R, "event": event, **who, **extra}]


def test_adopt_event_gives_an_orphan_event_an_owner_and_keeps_its_gramps_id(fake):
    ops = adopt("E3392", {"person": "I0001"})
    assert run(fake, ops, dry_run=True)[0].status == "done" and fake.writes() == []
    res = run(fake, ops)[0]
    assert res.status == "done", res.actions
    anna = fake.store["people"]["anna"]
    assert [(r["ref"], r["role"]) for r in anna["event_ref_list"]] == [("ev-orph", "Primary")]
    assert anna["birth_ref_index"] == 0  # the pointer follows the birth it just adopted
    assert fake.store["events"]["ev-orph"]["gramps_id"] == "E3392"  # the event keeps its id, and is not rewritten
    assert [c for c in fake.writes() if c[0] == "PUT"] == [("PUT", "/api/people/anna")]
    assert [c for c in fake.writes() if c[0] in ("POST", "DELETE")] == []


def test_adopt_event_works_on_a_family_with_the_family_role(fake):
    res = run(fake, adopt("E3393", {"family": "F0001"}))[0]
    assert res.status == "done", res.actions
    fam = fake.store["families"]["fam1"]
    assert [(r["ref"], r["role"]) for r in fam["event_ref_list"]] == [("ev-marr", "Family")]
    assert [c for c in fake.writes() if c[0] == "PUT"] == [("PUT", "/api/families/fam1")]


def test_adopt_event_refuses_an_event_that_already_has_an_owner(fake):
    res = run(fake, adopt("E0001", {"person": "I0001"}))[0]  # Bob's birth, and Anna is not to take it
    assert res.status == "conflict" and "already on Person I0002" in res.actions[-1], res.actions
    assert "move_event or unlink_event" in res.actions[-1]
    assert fake.writes() == []


def test_adopt_event_skips_when_the_owner_already_has_it_in_that_role(fake):
    assert run(fake, adopt("E3392", {"person": "I0001"}))[0].status == "done"
    before = len(fake.writes())
    res = run(fake, adopt("E3392", {"person": "I0001"}, key="ad2"))[0]
    assert res.status == "skip" and "already has Event E3392 as Primary" in res.actions[-1], res.actions
    assert fake.writes()[before:] == []


def test_adopt_event_refuses_a_second_primary_birth(fake):
    res = run(fake, adopt("E3392", {"person": "I0002"}))[0]  # Bob already has a Primary birth
    assert res.status == "conflict" and "already has a Primary Birth" in res.actions[-1], res.actions
    assert fake.writes() == []


def test_adopt_event_needs_one_owner_and_the_role_that_owns(fake):
    errors = validate([{"op": "adopt_event", "key": "a", "ruling": R, "event": "E3392"}])
    assert any("exactly one of person or family" in e for e in errors), errors
    errors = validate([{"op": "adopt_event", "key": "a", "ruling": R, "event": "E3392",
                        "person": "I0001", "family": "F0001"}])
    assert any("exactly one of person or family" in e for e in errors), errors
    errors = validate([{"op": "adopt_event", "key": "a", "ruling": R, "event": "E3392",
                        "person": "I0001", "role": "Witness"}])
    assert any("is a role for link_event" in e for e in errors), errors
    errors = validate([{"op": "adopt_event", "key": "a", "ruling": R, "event": "E3392",
                        "family": "F0001", "role": "Primary"}])
    assert any("is a role for link_event" in e for e in errors), errors
    assert validate([{"op": "adopt_event", "key": "a", "ruling": R, "event": "E3392", "person": "I0001"}]) == []
