"""--save-overlay: the tree as a dry run would leave it, for gwt-check to read. Invented tree and lists."""
import copy
import gzip
import json
import os
import subprocess
import sys
import types

import pytest

from gwt_apply import cli, snapshot

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TREE = os.path.join(ROOT, "examples", "tree.json.gz")
GOOD = os.path.join(ROOT, "examples", "changes-fixed.jsonl")
CHECK = os.path.join(ROOT, "check", "gwt-check")

BAD = [  # a child born in 1850 to a father born in 1903
    {"op": "add_person", "key": "p-kid", "ruling": "R-9", "first_name": "Nino", "surname": "Jalmor Jalvex", "gender": "M"},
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


def _snapshot():
    return json.load(gzip.open(TREE, "rt"))


def _citation(handle="hC9001"):
    return {"handle": handle, "gramps_id": None, "source_handle": "hS0001", "page": "f. 9", "confidence": 2,
            "date": {"_class": "Date", "dateval": [0, 0, 0, False], "modifier": 0, "text": "", "year": 0},
            "attribute_list": [], "media_list": [], "note_list": []}


def test_a_plan_that_leaves_a_citation_attached_to_nothing_is_refused():
    # el caso que la puerta existe para parar: el acta entra en el arbol y ninguna ficha la muestra
    planner = types.SimpleNamespace(pending={("Citation", "hC9001"): _citation()}, deleted=set())
    problems = cli._loose_in_plan(_snapshot(), planner)
    assert any("orphan-citation" in p for p in problems), problems
    assert any("nothing refers to it" in p for p in problems), problems


def test_a_plan_that_attaches_what_it_creates_is_not_refused():
    snap = _snapshot()
    person = copy.deepcopy(snap["objects"]["Person"][0])
    person["citation_list"] = list(person.get("citation_list") or []) + ["hC9001"]
    planner = types.SimpleNamespace(pending={("Citation", "hC9001"): _citation(),
                                             ("Person", person["handle"]): person}, deleted=set())
    assert cli._loose_in_plan(snap, planner) == []


def test_the_gate_says_so_when_the_check_package_is_not_on_the_path(monkeypatch, capsys):
    # gwt-apply se puede usar solo: sin el paquete de chequeo la puerta no corre, y lo dice en voz alta
    monkeypatch.setitem(sys.modules, "gwt_check", None)
    planner = types.SimpleNamespace(pending={}, deleted=set())
    assert cli._loose_in_plan(_snapshot(), planner) == []
    assert "not on this Python path" in capsys.readouterr().err
