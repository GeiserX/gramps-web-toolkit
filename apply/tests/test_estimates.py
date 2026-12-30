"""estimates: the directs a load leaves without an act of their own, turned into the ops that date them."""
import copy

from gwt_check import selftest

from gwt_apply import estimates

CLASSES = {"Person": "people", "Family": "families", "Event": "events", "Place": "places", "Citation": "citations",
           "Source": "sources", "Media": "media", "Note": "notes", "Repository": "repositories", "Tag": "tags"}


def tree_without_grandfather_birth():
    """El abuelo (I0004) sin bautismo propio: su hijo nacio en 1870, asi que una regla puede acotarlo."""
    data = copy.deepcopy(selftest.clean_tree())
    gil = next(p for p in data["people"] if p["gramps_id"] == "I0004")
    gil["event_ref_list"] = [r for r in gil["event_ref_list"] if r["ref"] != "hE0004"]
    gil["birth_ref_index"] = -1
    return data


def test_a_direct_without_his_own_act_gets_an_estimated_date_op():
    data = tree_without_grandfather_birth()
    ops = estimates.ops(data, CLASSES, "I0001")
    births = [o for o in ops if o["person"] == "I0004" and o["vital"] == "birth"]
    assert births, ops
    op = births[0]
    assert op["op"] == "estimated_date" and op["way"] == "about"
    assert 1830 <= op["year"] <= 1856  # antes del hijo de 1870, con la regla escrita al lado
    assert op["rule"] and op["events"], op


def test_a_direct_with_his_own_dated_act_gets_nothing():
    ops = estimates.ops(selftest.clean_tree(), CLASSES, "I0001")
    assert [o for o in ops if o["person"] == "I0004" and o["vital"] == "birth"] == []


def test_a_person_nothing_can_name_is_left_out():
    data = tree_without_grandfather_birth()
    ops = estimates.ops(data, CLASSES, "I0001", ref_of=lambda gid: None)
    assert ops == []


def test_the_hook_says_so_when_the_report_modules_are_not_on_the_path(monkeypatch, capsys):
    # gwt-apply se puede usar solo: sin los modulos de informe la estimacion no corre, y lo dice
    import sys as _sys
    monkeypatch.setitem(_sys.modules, "gwt_estimated_years", None)
    from gwt_apply import cli
    import types
    planner = types.SimpleNamespace(pending={("Person", "hP1"): {"handle": "hP1", "gramps_id": "I9000001"}},
                                    deleted=set())
    snap = {"objects": {"Person": [{"handle": "hP1", "gramps_id": "I9000001"}]}}
    assert cli._estimate_ops(snap, planner, [{"op": "add_person", "key": "p1", "ruling": "r"}], "I0001") == []
    assert "not on this Python path" in capsys.readouterr().err
