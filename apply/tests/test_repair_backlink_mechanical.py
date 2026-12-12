"""repair_child_backlink without a citation: a note that starts with the mechanical mark says where the link comes from.
Invented names."""
import copy

from test_repair_backlink import sample, state, run, _client  # noqa: F401
from gwt_apply import revert
from gwt_apply.ops import validate


def mech(op):
    op = {k: v for k, v in op.items() if k != "citation"}
    op["mechanical_reason"] = "the person already lists this family"
    return op


def test_without_a_citation_the_link_gets_a_mechanical_note_in_one_family_put(sample):
    f, op = sample
    op = mech(op)
    assert validate([op]) == []
    assert run(f, [op])[0].status == "done"
    assert f.writes()[-1] == ("PUT", "/api/families/fam")
    assert [w for w in f.writes() if w[1].startswith("/api/people")] == []
    ref = f.store["families"]["fam"]["child_ref_list"][0]
    assert ref["citation_list"] == [] and len(ref["note_list"]) == 1
    text = f.store["notes"][ref["note_list"][0]]["text"]["string"]
    assert text.startswith("mecánico:") and "already lists this family" in text


def test_a_dry_run_writes_nothing_and_a_rerun_and_verify_skip(sample):
    f, op = sample
    op = mech(op)
    before = state(f)
    assert run(f, [op], dry_run=True)[0].status == "done" and state(f) == before
    run(f, [op])
    writes = len(f.writes())
    assert run(f, [op])[0].status == "skip" and run(f, [op], verify=True)[0].status == "skip"
    assert len(f.writes()) == writes


def test_a_citation_and_a_reason_together_or_neither_are_refused(sample):
    f, op = sample
    assert validate([dict(op, mechanical_reason="x")])  # both
    bare = {k: v for k, v in op.items() if k != "citation"}
    assert validate([bare])  # neither
    assert validate([op]) == [] and validate([mech(op)]) == []


def test_an_existing_ref_with_other_relations_is_still_a_conflict(sample):
    f, op = sample
    f.store["families"]["fam"]["child_ref_list"] = [{"ref": "kid", "frel": "Adopted", "mrel": "Birth", "citation_list": []}]
    res = run(f, [mech(op)])[0]
    assert res.status == "conflict"
    assert f.writes() == []


def test_an_existing_ref_without_this_ops_note_is_a_conflict_not_a_skip(sample):
    f, op = sample
    f.store["families"]["fam"]["child_ref_list"] = [
        {"ref": "kid", "frel": op["frel"], "mrel": op["mrel"], "citation_list": [], "note_list": []}]
    res = run(f, [mech(op)])[0]
    assert res.status == "conflict" and f.writes() == []


def test_rerun_after_only_the_note_landed_reuses_the_note(sample):
    from gwt_apply.ops import stable_handle

    f, op = sample
    op = mech(op)
    handle = stable_handle(op["key"] + "#mechanical")
    f.add("notes", {"handle": handle, "text": {"string": "mecánico: " + op["mechanical_reason"]}})
    assert run(f, [dict(op, mechanical_reason="another reason")])[0].status == "conflict"
    assert not f.writes()
    assert run(f, [op])[0].status == "done"
    assert f.writes() == [("PUT", "/api/families/fam")]


def test_blank_provenance_is_refused(sample):
    _, op = sample
    assert validate([dict(op, citation="")])
    assert validate([dict(mech(op), mechanical_reason=None)])
