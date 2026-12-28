"""Fixes from the second CodeRabbit review of PR 297."""
import json

import pytest

from fake_api import FakeGrampsWeb
from gwt_apply.cli import main
from test_reloop import OP, change_list, quiet  # noqa: F401 - fixtures and helpers


@pytest.fixture
def fake():
    f = FakeGrampsWeb()
    f.add("people", {"handle": "anna", "gender": 0, "primary_name": {"first_name": "Anna", "surname_list": [{"surname": "Example", "primary": True}]}})
    return f


def test_a_lost_put_that_reads_back_a_third_value_ends_until_done(fake, tmp_path, capsys):
    # anna's PUT loses its answer and someone else's edit is what the reconciliation reads: neither what we had nor
    # what we sent. Another pass would read that value and overwrite it, so --until-done stops and says so.
    real, puts = fake.request, []

    def request(method, url, **kw):
        if method == "PUT" and url.endswith("/api/people/anna"):
            puts.append(1)
            try:
                return real(method, url, **kw)
            finally:  # another editor's change lands before anything reads anna again
                fake.store["people"]["anna"]["primary_name"]["first_name"] = "Annette"
        return real(method, url, **kw)
    fake.request = request
    fake.drop_after = ("PUT", "/api/people/anna")
    code = main([change_list(tmp_path), "--apply", "--retry-wait", "0", "--until-done"])
    out, err = capsys.readouterr()
    assert code == 1, out
    assert len(puts) == 1
    assert fake.store["people"]["anna"]["primary_name"]["first_name"] == "Annette"
    assert "pass 2 of at most" not in out
    assert "until-done: pass 1 read a write that differs from both" in out


def test_a_spouse_unlink_whose_family_readback_stays_stale_gets_its_note_on_the_next_pass(fake, tmp_path, capsys):
    # only the family names rick. The family PUT lands, but every readback in pass 1 still shows him, so the op stops
    # before its reason note. Pass 2 is a new Applier: it finds no link on either side and must still owe the note.
    from test_apply import _spouse_op, _spouses
    from test_reloop import stale_after_put
    _spouses(fake)
    fake.store["people"]["rick"]["family_list"] = []
    state = stale_after_put(fake, 4, ns="families", handle="fam")
    p = tmp_path / "spouse.jsonl"
    p.write_text(json.dumps(_spouse_op()) + "\n")
    code = main([str(p), "--apply", "--retry-wait", "0", "--until-done"])
    out = capsys.readouterr().out
    assert code == 0, out
    assert state["puts"] == 1
    assert not fake.store["families"]["fam"].get("father_handle")
    notes = [fake.store["notes"][h]["text"]["string"] for h in fake.store["people"]["rick"].get("note_list") or []]
    assert notes == ["[unlinked as spouse from Family F0001] the marriage entry names another husband"], out
    assert out.strip().splitlines()[-1] == "VERIFY: 1 of 1 op(s) in the tree"


@pytest.mark.parametrize("options", [{}, {"expect": "absent"}], ids=["default", "absent"])
def test_the_final_verification_does_not_pass_a_spouse_unlink_that_still_owes_its_note(fake, tmp_path, capsys, options):
    # Even when the link was optional, this pass removed it and still owes the reason.
    # Without that history, the final verification would accept the now absent link.
    from test_apply import _spouse_op, _spouses
    from test_reloop import stale_after_put
    _spouses(fake)
    fake.store["people"]["rick"]["family_list"] = []
    stale_after_put(fake, 4, ns="families", handle="fam")
    p = tmp_path / "spouse.jsonl"
    p.write_text(json.dumps(_spouse_op(**options)) + "\n")
    code = main([str(p), "--apply", "--retry-wait", "0", "--until-done", "--until-done-max", "1"])
    out = capsys.readouterr().out
    assert code == 1, out
    assert not fake.store["people"]["rick"].get("note_list")
    assert "VERIFY: 0 of 1 op(s) in the tree" in out, out


def test_an_update_whose_answer_was_lost_is_counted_once_it_reads_back(fake, tmp_path, capsys):
    fake.drop_after = ("PUT", "/api/people/anna")  # the PUT lands, its answer is lost; the retry finds it in place
    assert main([change_list(tmp_path), "--apply", "--retry-wait", "0"]) == 0
    out = capsys.readouterr().out
    assert "answer lost: 1" in out, out
    assert "TALLY: update 1 Person" in out, out
    assert fake.store["people"]["anna"]["primary_name"]["first_name"] == "Anna Maria"


def test_a_create_whose_answer_was_lost_is_counted_once(fake, tmp_path, capsys):
    p = tmp_path / "add.jsonl"
    p.write_text(json.dumps({"op": "add_person", "key": "p-new", "ruling": "ruling-0001", "first_name": "Berta",
                             "surname": "Example", "gender": "F"}) + "\n")
    fake.drop_after = ("POST", "/api/objects/", 1)  # after the lock note: the person's create lands, answer lost
    assert main([str(p), "--apply", "--retry-wait", "0"]) == 0
    out = capsys.readouterr().out
    assert "answer lost: 1" in out, out
    assert "TALLY: create 1 Person" in out, out


def test_a_lost_answer_the_retry_writes_again_is_counted_once(fake, tmp_path, capsys):
    # the lost PUT did not land (the server refused it after the drop): the retry writes it, and only that counts
    real = fake.request
    state = {"n": 0}

    def request(method, url, **kw):
        if method == "PUT" and url.endswith("/api/people/anna") and state["n"] == 0:
            state["n"] += 1
            import requests
            raise requests.ConnectionError("dropped before the server saw it")
        return real(method, url, **kw)
    fake.request = request
    assert main([change_list(tmp_path), "--apply", "--retry-wait", "0"]) == 0
    out = capsys.readouterr().out
    assert "TALLY: update 1 Person" in out, out


def test_a_held_association_whose_answer_was_lost_is_counted(fake, tmp_path, capsys):
    fake.add("people", {"handle": "bert", "gender": 1, "primary_name": {"first_name": "Bert", "surname_list": [{"surname": "Example", "primary": True}]}})
    p = tmp_path / "assoc.jsonl"
    p.write_text(json.dumps({"op": "add_association", "key": "a1", "ruling": "ruling-0001", "person": "I0002",
                             "target": "I0001", "relation": "DNA"}) + "\n")
    fake.drop_after = ("PUT", "/api/people/bert")
    assert main([str(p), "--apply", "--retry-wait", "0"]) == 0
    out = capsys.readouterr().out
    assert len(fake.store["people"]["bert"]["person_ref_list"]) == 1
    assert "TALLY: update 1 Person" in out, out


def test_a_merge_whose_answer_was_lost_is_counted_once():
    from gwt_apply.client import Client
    from gwt_apply.ops import Applier
    from test_apply import MergingFake, R
    fake = MergingFake()
    fake.add("people", {"handle": "anna", "gender": 0, "primary_name": {"first_name": "Anna", "surname_list": [{"surname": "Example", "primary": True}]}})
    fake.add("people", {"handle": "anna2", "gender": 0, "primary_name": {"first_name": "Ana", "surname_list": [{"surname": "Example", "primary": True}]}})
    fake.drop_after = ("POST", "/api/people/anna/merge/")
    client = Client("https://gw.example", "u", "s3cret-pw", tree="tree-test", dry_run=False, session=fake)
    client.login()
    applier = Applier(client, retries=3, retry_wait=0)
    res = applier.run([{"op": "merge_person", "key": "mp", "ruling": R, "winner": "I0001", "loser": "I0002"}])
    assert res[0].status == "done" and res[0].answer_lost, res[0].actions
    assert applier.tally["merge"] == {"Person": 1} and applier.tally["delete"] == {"Person": 1}, applier.tally


def test_a_stand_in_id_never_repeats_an_id_the_snapshot_already_has():
    from gwt_apply import snapshot
    snap = {"tree": "t", "objects": {"Person": [{"handle": "a", "gramps_id": "I9000001"}], "Family": []}}
    out = snapshot.overlay(snap, {("Person", "n1"): {"handle": "n1", "gramps_id": ""},
                                  ("Person", "n2"): {"handle": "n2", "gramps_id": ""}}, set())
    ids = sorted(p["gramps_id"] for p in out["Person"])
    assert ids == ["I9000001", "I9000002", "I9000003"], ids
