import json
import os

from gwt_check.cli import main
from gwt_check.person import find, show
from gwt_check.tree import load

TREE = os.path.join(os.path.dirname(__file__), "..", "..", "examples", "tree.json.gz")


def test_find_folds_accents_and_case():
    ids = {r["id"] for r in find(load(TREE), "TOMAS ORTEGA")}
    assert ids == {"I0008"}


def test_find_by_surname_lists_every_bearer_sorted():
    rows = find(load(TREE), "ortega")
    assert len(rows) >= 8
    assert all("Ortega" in r["name"] for r in rows)


def test_find_by_gramps_id_and_limit():
    assert [r["id"] for r in find(load(TREE), "I0002")] == ["I0002"]
    assert len(find(load(TREE), "ortega", limit=3)) == 3


def test_find_with_no_match_is_empty_and_exits_1(capsys):
    assert find(load(TREE), "zzzz") == []
    assert main(["find", "zzzz", TREE]) == 1


def test_show_has_parents_spouse_children_and_events():
    r = show(load(TREE), "I0002")
    assert r["name"] == "Mateo Ortega Ruiz"
    assert [(f["father"]["id"], f["mother"]["id"]) for f in r["parents"]] == [("I0004", "I0005")]
    assert any(c["id"] == "I0001" for f in r["families"] for c in f["children"])
    assert {"Birth"} <= {e["type"] for e in r["events"]}


def test_show_unknown_id_is_none_and_exits_1():
    assert show(load(TREE), "I9999") is None
    assert main(["show", "I9999", TREE]) == 1


def test_json_output_parses(capsys):
    assert main(["show", "I0001", TREE, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["id"] == "I0001"
    assert main(["find", "Ortega", TREE, "--json", "--limit", "2"]) == 0
    assert len(json.loads(capsys.readouterr().out)) == 2
