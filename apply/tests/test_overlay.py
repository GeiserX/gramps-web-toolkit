"""--save-overlay: the tree as a dry run would leave it, for gwt-check to read. Invented tree and lists."""
import gzip
import json
import os
import subprocess
import sys

import pytest

from gwt_apply import cli, snapshot

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TREE = os.path.join(ROOT, "examples", "tree.json.gz")
GOOD = os.path.join(ROOT, "examples", "changes-fixed.jsonl")
CHECK = os.path.join(ROOT, "check", "gwt-check")

BAD = [  # a child born in 1850 to a father born in 1903
    {"op": "add_person", "key": "p-kid", "ruling": "R-9", "first_name": "Nino", "surname": "Ortega Sanz", "gender": "M"},
    {"op": "add_family", "key": "f-kid", "ruling": "R-9", "father": "I0008", "type": "Unmarried"},
    {"op": "add_event", "key": "e-kid-birth", "ruling": "R-9", "person": "key:p-kid", "type": "Birth", "date": "1850-03-01"},
    {"op": "link_child", "key": "l-kid", "ruling": "R-9", "family": "key:f-kid", "child": "key:p-kid"},
]


def overlay_of(tmp_path, ops_path):
    out = str(tmp_path / "after.json.gz")
    code = cli.main([ops_path, "--snapshot", TREE, "--save-overlay", out])
    return code, out


def check_new(overlay):
    r = subprocess.run([sys.executable, CHECK, "check", overlay, "--baseline", TREE], capture_output=True, text=True)
    return r.returncode, r.stdout


def write_list(tmp_path, ops):
    p = tmp_path / "bad.jsonl"
    p.write_text("\n".join(json.dumps(o) for o in ops), encoding="utf-8")
    return str(p)


def test_a_clean_list_leaves_no_new_finding(tmp_path):
    code, out = overlay_of(tmp_path, GOOD)
    assert code == 0
    rc, text = check_new(out)
    assert rc == 0 and "0 new finding" in text


def test_a_list_that_breaks_the_tree_shows_its_finding_before_anything_is_written(tmp_path):
    code, out = overlay_of(tmp_path, write_list(tmp_path, BAD))
    assert code == 0  # the dry run itself goes through: it is gwt-check that sees the problem
    rc, text = check_new(out)
    assert rc == 1 and "child-before-parent" in text and "1850-03-01" in text


def test_new_objects_get_stand_in_ids_and_the_snapshot_is_untouched(tmp_path):
    before = gzip.open(TREE, "rt").read()
    _, out = overlay_of(tmp_path, write_list(tmp_path, BAD))
    objs = json.load(gzip.open(out, "rt"))["objects"]
    new = [p for p in objs["Person"] if p["gramps_id"].startswith("I9")]
    assert len(new) == 1 and len(objs["Person"]) == 31
    assert gzip.open(TREE, "rt").read() == before


def test_a_removed_object_is_gone_and_members_get_their_family_links():
    snap = {"tree": "t", "objects": {"Person": [{"handle": "a", "gramps_id": "I1"}, {"handle": "b", "gramps_id": "I2"}],
                                      "Family": [], "Event": []}}
    fam = {"handle": "f", "gramps_id": "", "father_handle": "a", "child_ref_list": [{"ref": "b"}]}
    out = snapshot.overlay(snap, {("Family", "f"): fam}, {("Person", "b")})
    assert [p["handle"] for p in out["Person"]] == ["a"]
    assert out["Person"][0]["family_list"] == ["f"]
    assert out["Family"][0]["gramps_id"] == "F9000001"
    out = snapshot.overlay(snap, {("Family", "f"): fam}, set())
    assert {p["handle"]: p.get("parent_family_list") for p in out["Person"]}["b"] == ["f"]


@pytest.mark.parametrize("extra", [["--apply"], ["--verify"]])
def test_overlay_is_for_a_plain_dry_run_only(tmp_path, extra, capsys):
    with pytest.raises(SystemExit) as e:
        cli.main([GOOD, "--snapshot", TREE, "--save-overlay", str(tmp_path / "x.json.gz"), *extra])
    assert e.value.code == 2
    with pytest.raises(SystemExit):
        cli.main([GOOD, "--save-overlay", str(tmp_path / "y.json.gz")])


def test_an_overlay_never_overwrites_a_file(tmp_path):
    out = str(tmp_path / "after.json.gz")
    assert cli.main([GOOD, "--snapshot", TREE, "--save-overlay", out]) == 0
    assert cli.main([GOOD, "--snapshot", TREE, "--save-overlay", out]) == 2



def test_a_merge_the_dry_run_cannot_show_is_refused_not_written(tmp_path, capsys):
    # one couple entered twice, the child only in the loser: an overlay without F0002 would leave Cleo pointing at it
    from datetime import datetime, timezone
    name = lambda first: {"first_name": first, "surname_list": [{"surname": "Example", "primary": True}]}  # noqa: E731
    people = [{"handle": "ha", "gramps_id": "I0001", "gender": 1, "primary_name": name("Abel"), "family_list": ["f1", "f2"]},
              {"handle": "hb", "gramps_id": "I0002", "gender": 0, "primary_name": name("Bea"), "family_list": ["f1", "f2"]},
              {"handle": "hc", "gramps_id": "I0003", "gender": 0, "primary_name": name("Cleo"), "parent_family_list": ["f2"]}]
    families = [{"handle": "f1", "gramps_id": "F0001", "father_handle": "ha", "mother_handle": "hb", "child_ref_list": []},
                {"handle": "f2", "gramps_id": "F0002", "father_handle": "ha", "mother_handle": "hb",
                 "child_ref_list": [{"ref": "hc", "frel": "Birth", "mrel": "Birth"}]}]
    snap = str(tmp_path / "small.json.gz")
    now = datetime.now(timezone.utc)
    snapshot._write(snap, "t", now, {"Person": people, "Family": families}, now)
    ops = [{"op": "merge_family", "key": "mf", "ruling": "R-9", "winner": "F0001", "loser": "F0002",
            "reason": "one couple entered twice"}]
    out = tmp_path / "after.json.gz"
    code = cli.main([write_list(tmp_path, ops), "--snapshot", snap, "--save-overlay", str(out)])
    cap = capsys.readouterr()
    assert code == 2, cap.out + cap.err
    assert "overlay: the plan merges Family objects" in cap.err and not out.exists()

def test_overlay_refuses_unsimulated_merges_and_keeps_place_merges():
    snap = {"tree": "t", "objects": {"Family": [{"handle": "f1"}, {"handle": "f2"}], "Place": [{"handle": "p1"},
                                                                                              {"handle": "p2"}]}}
    with pytest.raises(ValueError, match="merges Family"):
        snapshot.overlay(snap, {}, {("Family", "f2")}, [("Family", "f1", "f2")])
    out = snapshot.overlay(snap, {}, {("Place", "p2")}, [("Place", "p1", "p2")])
    assert [p["handle"] for p in out["Place"]] == ["p1"]
