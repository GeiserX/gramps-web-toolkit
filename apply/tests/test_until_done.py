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
