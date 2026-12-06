"""set_vital_pointer points birth_ref_index or death_ref_index at an event the person already lists as Primary.
Every name here is invented."""

import pytest

from fake_api import FakeGrampsWeb
from gwt_apply.client import Client
from gwt_apply.ops import Applier, validate

R = "ruling-0001"


@pytest.fixture
def fake():
    f = FakeGrampsWeb()
    f.add("events", {"handle": "eb", "type": "Birth"})  # E0001
    f.add("events", {"handle": "ed", "type": "Death"})  # E0002
    f.add("people", {"handle": "anna", "gender": 0, "primary_name": {
        "first_name": "Anna", "surname_list": [{"surname": "Example", "primary": True}]}})  # I0001
    f.store["people"]["anna"]["event_ref_list"] = [
        {"ref": "ed", "role": "Primary"}, {"ref": "eb", "role": "Primary"}]
    f.store["people"]["anna"]["birth_ref_index"] = -1
    f.store["people"]["anna"]["death_ref_index"] = -1
    return f


def run(fake, ops, *, dry_run=False, verify=False):
    c = Client("https://gw.example", "u", "pw", tree="tree-test", dry_run=dry_run or verify, session=fake)
    c.login()
    return Applier(c, retries=3, retry_wait=0, verify=verify).run(ops)


OP = {"op": "set_vital_pointer", "key": "v", "ruling": R, "person": "I0001", "vital": "birth", "event": "E0001"}


def test_a_birth_pointer_of_minus_one_is_set_to_the_listed_event_and_nothing_else_changes(fake):
    res = run(fake, [OP])[0]
    assert res.status == "done", res.actions
    p = fake.store["people"]["anna"]
    assert p["birth_ref_index"] == 1 and p["death_ref_index"] == -1
    assert len(p["event_ref_list"]) == 2


def test_a_dry_run_writes_nothing(fake):
    assert run(fake, [OP], dry_run=True)[0].status == "done"
    assert fake.writes() == []


def test_a_pointer_already_there_is_a_skip(fake):
    fake.store["people"]["anna"]["birth_ref_index"] = 1
    assert run(fake, [OP])[0].status == "skip"
    assert fake.writes() == []


def test_an_event_of_the_other_type_is_a_conflict(fake):
    res = run(fake, [dict(OP, event="E0002")])[0]
    assert res.status == "conflict" and "not a Birth" in res.actions[-1], res.actions


def test_an_event_the_person_does_not_list_is_a_conflict_and_nothing_is_added(fake):
    fake.store["people"]["anna"]["event_ref_list"] = [{"ref": "ed", "role": "Primary"}]
    res = run(fake, [OP])[0]
    assert res.status == "conflict" and "adds nothing" in res.actions[-1], res.actions
    assert fake.writes() == []


def test_an_event_listed_in_another_role_is_a_conflict(fake):
    fake.store["people"]["anna"]["event_ref_list"][1]["role"] = "Witness"
    res = run(fake, [OP])[0]
    assert res.status == "conflict" and "Primary" in res.actions[-1], res.actions


def test_an_event_listed_twice_is_a_conflict(fake):
    fake.store["people"]["anna"]["event_ref_list"].append({"ref": "eb", "role": "Primary"})
    res = run(fake, [OP])[0]
    assert res.status == "conflict" and "2 times" in res.actions[-1], res.actions


def test_vital_is_birth_or_death():
    assert validate([dict(OP, vital="baptism")])
    assert not validate([OP, dict(OP, key="w", vital="death", event="E0002")])
