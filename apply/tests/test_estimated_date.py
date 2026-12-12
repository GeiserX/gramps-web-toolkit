"""estimated_date: a year a rule estimated, written as an estimate on a deceased person's empty birth or death.
Invented people."""
import pytest

from test_ops_new import fake, run, state, roundtrip  # noqa: F401
from gwt_apply.ops import validate, ESTIMATED_MARK

R = "estimate-ruling-1"


def op(**kw):
    base = {"op": "estimated_date", "key": "est-1", "ruling": R, "person": "I0001", "vital": "birth",
            "way": "about", "year": 1850, "rule": "child-25", "events": "E0007, E0009"}
    base.update(kw)
    return base


def person(fake):
    return fake.store["people"]["anna"]


def event_of(fake, index):
    p = person(fake)
    return fake.store["events"][p["event_ref_list"][index]["ref"]]


def test_a_person_without_a_birth_gets_a_linked_estimated_event_and_a_note(fake, tmp_path):
    o = op(year=1850)
    roundtrip(fake, tmp_path, [o])
    assert run(fake, [o])[0].status == "done"
    ev = event_of(fake, -1)
    assert ev["type"] == "Birth" and ev["citation_list"] == []
    date = ev["date"]
    assert (date["modifier"], date["quality"], date["dateval"][:3]) == (3, 1, [0, 0, 1850])
    assert person(fake)["birth_ref_index"] == len(person(fake)["event_ref_list"]) - 1
    text = fake.store["notes"][ev["note_list"][0]]["text"]["string"]
    assert text == f"{ESTIMATED_MARK} regla child-25, eventos E0007, E0009"


def test_the_way_sets_the_modifier(fake):
    run(fake, [op(way="before", year=1790)])
    assert event_of(fake, -1)["date"]["modifier"] == 1
    run(fake, [op(key="est-2", vital="death", way="after", year=1812)])
    assert event_of(fake, -1)["date"]["modifier"] == 2 and event_of(fake, -1)["type"] == "Death"


def test_an_empty_birth_event_is_filled_not_duplicated(fake, tmp_path):
    fake.add("events", {"handle": "evb", "type": "Birth"})
    person(fake)["event_ref_list"] = [{"ref": "evb", "role": "Primary"}]
    person(fake)["birth_ref_index"] = 0
    roundtrip(fake, tmp_path, [op()])
    run(fake, [op()])
    assert len(person(fake)["event_ref_list"]) == 1
    assert fake.store["events"]["evb"]["date"]["quality"] == 1 and len(fake.store["events"]["evb"]["note_list"]) == 1


def test_a_vital_event_with_any_date_is_never_overwritten(fake):
    fake.add("events", {"handle": "evb", "type": "Birth", "date": {"_class": "Date", "calendar": 0, "modifier": 0,
                                                                  "quality": 0, "dateval": [0, 0, 1851, False],
                                                                  "text": "", "sortval": 0, "newyear": 0}})
    person(fake)["event_ref_list"] = [{"ref": "evb", "role": "Primary"}]
    before = state(fake)
    res = run(fake, [op()])[0]
    assert res.status == "skip" and state(fake) == before


def test_a_rerun_and_verify_write_nothing(fake):
    run(fake, [op()])
    writes = len(fake.writes())
    assert run(fake, [op()])[0].status == "skip" and run(fake, [op()], verify=True)[0].status == "skip"
    assert len(fake.writes()) == writes


def test_a_private_person_is_a_conflict(fake):
    person(fake)["private"] = True
    before = state(fake)
    assert run(fake, [op()])[0].status == "conflict" and state(fake) == before


def test_a_year_after_1900_needs_a_death_burial_or_cremation(fake):
    before = state(fake)
    assert run(fake, [op(year=1920)])[0].status == "conflict" and state(fake) == before
    fake.add("events", {"handle": "evd", "type": "Burial"})
    person(fake)["event_ref_list"] = [{"ref": "evd", "role": "Witness"}]
    assert run(fake, [op(year=1920)])[0].status == "conflict"
    assert not fake.writes()
    person(fake)["event_ref_list"] = [{"ref": "evd", "role": "Primary"}]
    assert run(fake, [op(year=1920)])[0].status == "done"


def test_two_empty_primary_births_are_a_conflict(fake):
    for h in ("e1", "e2"):
        fake.add("events", {"handle": h, "type": "Birth"})
    person(fake)["event_ref_list"] = [{"ref": "e1", "role": "Primary"}, {"ref": "e2", "role": "Primary"}]
    assert run(fake, [op()])[0].status == "conflict"


def test_a_non_primary_birth_event_is_not_the_persons_own(fake):
    fake.add("events", {"handle": "e1", "type": "Birth"})
    person(fake)["event_ref_list"] = [{"ref": "e1", "role": "Witness"}]
    run(fake, [op()])
    assert fake.store["events"]["e1"].get("date") in (None, {}) or not fake.store["events"]["e1"]["date"].get("dateval", [0, 0, 0])[2]
    assert len(person(fake)["event_ref_list"]) == 2


@pytest.mark.parametrize("bad", [dict(vital="baptism"), dict(way="between"), dict(year=1850.5), dict(year=True),
                                 dict(year=999), dict(year=1951), dict(year="1850"), dict(rule=""), dict(events=" "),
                                 dict(vital=None)])
def test_a_bad_field_is_refused_before_anything_is_read(bad):
    assert validate([op(**bad)])


def test_a_good_op_validates_and_extra_fields_are_refused():
    assert validate([op()]) == []
    assert validate([op(month=3)]) and validate([op(date="1850")])


def test_an_existing_vital_pointer_is_kept_when_a_new_event_is_added(fake):
    fake.add("events", {"handle": "e1", "type": "Birth"})
    person(fake)["event_ref_list"] = [{"ref": "e1", "role": "Witness"}]
    person(fake)["birth_ref_index"] = 0
    assert run(fake, [op()])[0].status == "done"
    assert len(person(fake)["event_ref_list"]) == 2
    assert person(fake)["birth_ref_index"] == 0


def test_an_estimate_never_links_an_unrelated_event_with_the_same_key(fake):
    from gwt_apply.ops import stable_handle

    note = stable_handle(op()["key"] + "#estimated")
    fake.add("notes", {"handle": note, "text": {"string": f"{ESTIMATED_MARK} regla child-25, eventos E0007, E0009"}})
    fake.add("events", {"handle": stable_handle(op()["key"]), "type": "Residence", "note_list": [note]})
    assert run(fake, [op()])[0].status == "conflict"  # the note matches, the event does not
    assert not fake.writes()


@pytest.mark.parametrize("has_empty_birth", [False, True])
def test_a_note_left_by_an_earlier_try_with_another_rule_is_not_reused(fake, has_empty_birth):
    from gwt_apply.ops import stable_handle
    if has_empty_birth:
        fake.add("events", {"handle": "evb", "type": "Birth"})
        person(fake)["event_ref_list"] = [{"ref": "evb", "role": "Primary"}]
        person(fake)["birth_ref_index"] = 0
    note = stable_handle("est-1#estimated")
    old = f"{ESTIMATED_MARK} regla child-30, eventos E0007"
    fake.add("notes", {"handle": note, "type": "Research", "text": {"string": old, "tags": []}})
    before = state(fake)
    assert run(fake, [op()])[0].status == "conflict"
    assert state(fake) == before
    fake.store["notes"][note]["text"]["string"] = f"{ESTIMATED_MARK} regla child-25, eventos E0007, E0009"
    assert run(fake, [op()])[0].status == "done"  # the same estimate retried reuses its note
    ev = fake.store["events"]["evb"] if has_empty_birth else event_of(fake, -1)
    assert ev["note_list"] == [note] and ev["date"]["quality"] == 1
