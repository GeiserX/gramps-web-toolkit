"""--until-done: the whole pass repeats until one writes nothing, then the list is verified."""
import json

import pytest

from fake_api import FakeGrampsWeb
from gwt_apply.cli import main
from test_reloop import OP, change_list, quiet, stale_after_put  # noqa: F401 - fixtures and helpers


@pytest.fixture
def fake():
    f = FakeGrampsWeb()
    f.add("people", {"handle": "anna", "gender": 0, "primary_name": {"first_name": "Anna", "surname_list": [{"surname": "Example", "primary": True}]}})
    return f


def test_a_late_readback_lands_on_a_later_pass_without_a_second_write(fake, tmp_path, capsys):
    # pass 1: the PUT goes through, its readback and both reloop reads still show the old object -> conflict.
    # pass 2: the live read finally shows the change, so the op is a skip, nothing is written again, 0 done stops it.
    state = stale_after_put(fake, 3)
    code = main([change_list(tmp_path), "--apply", "--retry-wait", "0", "--reloop", "2", "--reloop-wait", "0",
                 "--until-done"])
    out = capsys.readouterr().out
    assert code == 0, out
    assert "pass 1 of at most 30" in out and "pass 2 of at most 30" in out
    assert "pass 3 of at most 30" not in out
    assert "until-done: pass 2 wrote nothing; the list is as done as it gets" in out
    assert out.strip().splitlines()[-1] == "VERIFY: 1 of 1 op(s) in the tree"
    assert state["puts"] == 1


def test_the_batch_is_verified_at_the_end_even_without_reloop(fake, tmp_path, capsys):
    state = stale_after_put(fake, 1)  # one stale read: pass 1 errors on the readback, pass 2 reads it as landed
    code = main([change_list(tmp_path), "--apply", "--retry-wait", "0", "--until-done"])
    out = capsys.readouterr().out
    assert code == 0, out
    assert "until-done: pass 2 wrote nothing" in out
    assert "VERIFY: 1 of 1 op(s) in the tree" in out
    assert state["puts"] == 1


def test_the_cap_says_so_when_writes_still_land(fake, tmp_path, capsys):
    state = stale_after_put(fake, 0)  # the write confirms at once, so the pass ends done and the cap speaks
    code = main([change_list(tmp_path), "--apply", "--retry-wait", "0", "--until-done", "--until-done-max", "1"])
    out, err = capsys.readouterr()
    assert code == 0, out
    assert "pass 1 of at most 1" not in out  # a single pass needs no numbering
    assert "until-done: 1 pass(es) reached and writes still land; run the same command again to keep going" in err
    assert state["puts"] == 1


def test_a_list_already_in_the_tree_stops_after_one_pass(fake, tmp_path, capsys):
    # everything already applied: the first pass skips all and there is no second pass
    assert main([change_list(tmp_path), "--apply", "--retry-wait", "0"]) == 0
    capsys.readouterr()
    state = stale_after_put(fake, 0)
    code = main([change_list(tmp_path), "--apply", "--retry-wait", "0", "--until-done"])
    out = capsys.readouterr().out
    assert code == 0, out
    assert "pass 2" not in out  # the first pass is already the quiet one
    assert "until-done: pass 1 wrote nothing" in out
    assert state["puts"] == 0


def test_until_done_needs_apply_and_the_live_tree(fake, tmp_path, capsys):
    with pytest.raises(SystemExit):
        main([change_list(tmp_path), "--until-done"])
    assert "--until-done goes with --apply" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        main([change_list(tmp_path), "--apply", "--until-done", "--snapshot", "snap.json.gz"])
    assert "--until-done plans every pass on the live tree: no --snapshot" in capsys.readouterr().err
    with pytest.raises(SystemExit):
        main([change_list(tmp_path), "--apply", "--until-done-max", "5"])
    assert "--until-done-max counts the passes of --until-done" in capsys.readouterr().err


def _two_people_list(tmp_path):
    first = {"op": "update_person", "key": "u-bert", "ruling": "ruling-0001", "person": "I0002", "set": {"first_name": "Bert Jan"}}
    second = {"op": "update_person", "key": "u-anna", "ruling": "ruling-0001", "person": "I0001", "set": {"first_name": "Anna Maria"}}
    p = tmp_path / "two.jsonl"
    p.write_text(json.dumps(first) + "\n" + json.dumps(second) + "\n")
    return str(p)


def _count_gets(fake, handle):
    real, seen = fake.request, {"n": 0}

    def request(method, url, **kw):
        if method == "GET" and url.endswith(f"/api/people/{handle}"):
            seen["n"] += 1
        return real(method, url, **kw)
    fake.request = request
    return seen


def test_a_later_pass_does_not_read_again_the_ops_the_pass_before_confirmed(fake, tmp_path, capsys):
    # op 1 (bert) is confirmed in pass 1; op 2 (anna) stops it on a stale readback. Pass 2 starts at anna: bert is
    # read in pass 1 and once more in the final verification, never in pass 2.
    fake.add("people", {"handle": "bert", "gender": 1, "primary_name": {"first_name": "Bert", "surname_list": [{"surname": "Example", "primary": True}]}})
    state = stale_after_put(fake, 1)
    bert = _count_gets(fake, "bert")
    code = main([_two_people_list(tmp_path), "--apply", "--retry-wait", "0", "--until-done"])
    out = capsys.readouterr().out
    assert code == 0, out
    assert "until-done: pass 2 wrote nothing" in out
    assert out.strip().splitlines()[-1] == "VERIFY: 2 of 2 op(s) in the tree"
    assert state["puts"] == 1
    assert fake.store["people"]["bert"]["primary_name"]["first_name"] == "Bert Jan"
    assert bert["n"] == 4, bert  # pass 1: read, live recheck, readback; then the final verification: one read


def test_the_key_map_of_a_pass_carries_over_to_the_next(fake, tmp_path, capsys):
    # pass 2 does not read the first ops again, but a later op can name one by key: the map of pass 1 is the start of pass 2
    from gwt_apply.ops import Applier
    real_run, calls = Applier.run, []

    def run(self, ops, resume=0):
        before = dict(self.keymap)
        out = real_run(self, ops, resume)
        calls.append((resume, before, dict(self.keymap)))
        return out
    Applier.run = run
    try:
        fake.add("people", {"handle": "bert", "gender": 1, "primary_name": {"first_name": "Bert", "surname_list": [{"surname": "Example", "primary": True}]}})
        stale_after_put(fake, 1)
        real_init = Applier.__init__

        def init(self, *a, **kw):
            real_init(self, *a, **kw)
            if not kw.get("keymap") and not calls:
                self.keymap["marker"] = "handle-from-pass-1"
        Applier.__init__ = init
        main([_two_people_list(tmp_path), "--apply", "--retry-wait", "0", "--until-done"])
    finally:
        Applier.run, Applier.__init__ = real_run, real_init
    capsys.readouterr()
    assert calls[0][0] == 0 and calls[1][0] == 2
    assert calls[1][1].get("marker") == "handle-from-pass-1"


def test_the_next_pass_starts_at_the_op_that_stopped_the_one_before(fake, tmp_path, capsys):
    # the stale reads outlast pass 1: anna stops it with bert confirmed, so pass 2 starts at op 2 (index 1)
    from gwt_apply.ops import Applier
    real_run, starts = Applier.run, []

    def run(self, ops, resume=0):
        starts.append(resume)
        return real_run(self, ops, resume)
    Applier.run = run
    try:
        fake.add("people", {"handle": "bert", "gender": 1, "primary_name": {"first_name": "Bert", "surname_list": [{"surname": "Example", "primary": True}]}})
        stale_after_put(fake, 6)
        code = main([_two_people_list(tmp_path), "--apply", "--retry-wait", "0", "--until-done"])
    finally:
        Applier.run = real_run
    out = capsys.readouterr().out
    assert code == 0, out
    assert starts[:2] == [0, 1], starts


def test_a_skip_that_carries_a_reason_is_not_a_confirmation():
    from gwt_apply.cli import _confirmed_prefix
    from gwt_apply.ops import Result
    ok = Result("a", "update_person", "r1", "done")
    held = Result("b", "update_person", "r1", "skip", reasons=["differs: Person x first_name a != b"])
    assert _confirmed_prefix([ok, Result("c", "update_person", "r1", "skip"), held, ok]) == 2
    assert _confirmed_prefix([ok, Result("c", "update_person", "r1", "error")]) == 1
    assert _confirmed_prefix([]) == 0


def test_a_list_with_a_merge_keeps_whole_passes():
    from gwt_apply.cli import _resumable
    assert _resumable([{"op": "update_person", "key": "u"}])
    assert not _resumable([{"op": "update_person", "key": "u"}, {"op": "merge_person", "key": "m", "loser": "I0002", "winner": "I0001"}])


def _bert(fake):
    fake.add("people", {"handle": "bert", "gender": 1, "primary_name": {"first_name": "Bert", "surname_list": [{"surname": "Example", "primary": True}]}})


def test_a_held_association_before_the_stop_is_written_once_and_verified(fake, tmp_path, capsys):
    # the association is held, written when pass 1 ends, and confirmed there; anna stops the pass; pass 2 starts at anna
    from gwt_apply.ops import Applier
    _bert(fake)
    assoc = {"op": "add_association", "key": "a1", "ruling": "ruling-0001", "person": "I0002", "target": "I0001", "relation": "DNA"}
    anna = {"op": "update_person", "key": "u-anna", "ruling": "ruling-0001", "person": "I0001", "set": {"first_name": "Anna Maria"}}
    p = tmp_path / "held.jsonl"
    p.write_text(json.dumps(assoc) + "\n" + json.dumps(anna) + "\n")
    state = stale_after_put(fake, 6)
    real_run, starts = Applier.run, []

    def run(self, ops, resume=0):
        starts.append(resume)
        return real_run(self, ops, resume)
    Applier.run = run
    try:
        code = main([str(p), "--apply", "--retry-wait", "0", "--until-done"])
    finally:
        Applier.run = real_run
    out = capsys.readouterr().out
    assert code == 0, out
    assert starts[:2] == [0, 1], starts
    assert len(fake.store["people"]["bert"]["person_ref_list"]) == 1
    assert out.strip().splitlines()[-1] == "VERIFY: 2 of 2 op(s) in the tree"


def test_a_list_with_a_merge_runs_whole_passes_in_a_real_run(fake, tmp_path, capsys):
    from gwt_apply.ops import Applier
    from test_apply import _two_repos
    _bert(fake)
    _two_repos(fake)
    ops = _two_people_list(tmp_path)
    merge = {"op": "merge_repository", "key": "m", "ruling": "ruling-0001", "winner": "R0001", "loser": "R0002", "reason": "same archive"}
    with open(ops, "a") as f:
        f.write(json.dumps(merge) + "\n")
    stale_after_put(fake, 6)
    real_run, starts = Applier.run, []

    def run(self, ops, resume=0):
        starts.append(resume)
        return real_run(self, ops, resume)
    Applier.run = run
    try:
        code = main([ops, "--apply", "--retry-wait", "0", "--until-done"])
    finally:
        Applier.run = real_run
    out = capsys.readouterr().out
    assert code == 0, out
    assert len(starts) >= 3 and set(starts[:-1]) == {0}, starts  # the last call is the final verification


def test_ops_not_read_again_stay_out_of_the_noop_count(fake, tmp_path, capsys):
    _bert(fake)
    stale_after_put(fake, 1)
    assert main([_two_people_list(tmp_path), "--apply", "--retry-wait", "0", "--until-done"]) == 0
    out = capsys.readouterr().out
    assert "[skip] u-bert (update_person" in out
    noop = [line for line in out.splitlines() if line.startswith("NOOP:")]
    assert noop and noop[0].startswith("NOOP: 0 of 0 skip(s)"), noop  # the last pass read nothing: both ops were confirmed before


def test_an_unconfirmed_first_write_does_not_end_the_passes_before_the_rest_of_the_list(fake, tmp_path, capsys):
    # anna's PUT lands, but all four readbacks still show her old name: the op is an error and the pass stops before
    # bert. The pass wrote nothing it could confirm, yet it is no quiet pass: the next one finds anna done, writes bert
    _bert(fake)
    first = {"op": "update_person", "key": "u-anna", "ruling": "ruling-0001", "person": "I0001", "set": {"first_name": "Anna Maria"}}
    second = {"op": "update_person", "key": "u-bert", "ruling": "ruling-0001", "person": "I0002", "set": {"first_name": "Bert Jan"}}
    p = tmp_path / "anna-first.jsonl"
    p.write_text(json.dumps(first) + "\n" + json.dumps(second) + "\n")
    state = stale_after_put(fake, 4)
    code = main([str(p), "--apply", "--retry-wait", "0", "--until-done"])
    out = capsys.readouterr().out
    assert code == 0, out
    assert "until-done: pass 1 could not confirm 1 write(s); the next pass reads them again" in out
    assert fake.store["people"]["bert"]["primary_name"]["first_name"] == "Bert Jan"
    assert out.strip().splitlines()[-1] == "VERIFY: 2 of 2 op(s) in the tree"
    assert state["puts"] == 1


def test_the_tally_counts_every_pass_and_never_a_refused_write(fake, tmp_path, capsys):
    stale_after_put(fake, 1)  # both updates confirm in pass 1; pass 2 only resumes them as skips
    _bert(fake)
    p = tmp_path / "bert.jsonl"
    p.write_text(json.dumps({"op": "update_person", "key": "u-bert", "ruling": "ruling-0001", "person": "I0002",
                             "set": {"first_name": "Bert Jan"}}) + "\n" + json.dumps(OP) + "\n")
    assert main([str(p), "--apply", "--retry-wait", "0", "--until-done"]) == 0
    out = capsys.readouterr().out
    assert "pass 2 of at most 30" in out
    assert "TALLY: update 2 Person" in out  # what pass 1 wrote still counts once pass 2 reports it as resumed
    real = fake.request

    def refuse(method, url, **kw):
        if method == "PUT" and url.endswith("/api/people/anna"):
            from fake_api import Resp
            return Resp(500, {"message": "server error"})
        return real(method, url, **kw)
    fake.request = refuse
    again = tmp_path / "again.jsonl"
    again.write_text(json.dumps(dict(OP, key="u-anna-2", set={"first_name": "Annie"})) + "\n")
    assert main([str(again), "--apply", "--retry-wait", "0"]) == 1
    assert "TALLY: nothing" in capsys.readouterr().out  # the refused PUT changed nothing
