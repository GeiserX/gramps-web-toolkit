"""The living rule through citations and sources, on the invented fixture tree: I10 Nora may be living (child of F3,
event E101); I4 Luis, F1 and their events are of people who died."""
import json
import os

import pytest

from gwt_apply.ops import stable_handle, validate
from gwt_lint import cli
from gwt_lint import framework as F
from gwt_lint import rules_tree as T

TREE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fixtures", "tree", "tree.json")
SECTION = {"living": {"this_year": 2026}}


def tree():
    return F.Tree.load(TREE)


def found(ops, t=None):
    ops = [dict({"ruling": "R-1"}, **o) for o in ops]
    assert validate(ops) == []  # only lists gwt-apply takes: a refused one never reaches the rule
    ctx = F.Context([dict(o, _line=n) for n, o in enumerate(ops, 1)], t or tree(), SECTION)
    return [(f.code, f.key, f.message) for f in T.Living().check(ctx)]


def transcript(*attach, key="t"):
    return {"op": "add_transcription", "key": key, "text": "Nora wrote this line.", "margin_reading": "no margin",
            "attach": list(attach)}


def citation(*attach, key="c", source="S1"):
    return {"op": "add_citation", "key": key, "source": source, "page": "folio 9", "attach": list(attach)}


def assert_reached(got, via, key="t"):
    assert [(c, k) for c, k, _ in got] == [("living-quote", key)]
    assert got[0][2].startswith(f"a quotation attached to {via}, which reaches I10 (Nora")


CHILD_LINK = {"child_ref": {"family": "F3", "child": "I10"}}
NEW_FAMILY = {"op": "add_family", "key": "f", "father": "I10", "mother": "I14"}
NEW_EVENT = {"op": "add_event", "key": "e", "person": "I10", "type": "Occupation", "date": "2015"}


@pytest.mark.parametrize("target,before", [
    ({"person": "I10"}, []), ({"event": "E101"}, []), (CHILD_LINK, []), ({"event": "key:e"}, [NEW_EVENT]),
    ({"family": "key:f"}, [NEW_FAMILY])])
def test_new_citation_that_reaches_a_living_person(target, before):
    assert_reached(found(before + [citation(target), transcript({"citation": "key:c"})]), "citation key:c")


@pytest.mark.parametrize("target", [{"person": "I4"}, {"event": "E41"}, {"family": "F1"}, {"event": "EM1"},
                                    {"child_ref": {"family": "F1", "child": "I4"}}])
def test_new_citation_that_reaches_only_the_dead_is_clean(target):
    ops = [citation(target), transcript({"citation": "key:c"}), transcript({"source": "S1"}, key="t2")]
    assert found(ops) == []


def _family_of(t):
    """F4 with Nora as a spouse, so its citations and events reach her."""
    t.handles["Family"]["hF4"]["mother_handle"] = "hI10"
    return t.handles["Family"]["hF4"]


def on_person(t):
    t.handles["Person"]["hI10"]["citation_list"] = ["hC1"]


def on_event(t):
    t.handles["Event"]["hE101"]["citation_list"] = ["hC1"]


def on_event_link(t):
    t.handles["Person"]["hI10"]["event_ref_list"][0]["citation_list"] = ["hC1"]


def on_family(t):
    _family_of(t)["citation_list"] = ["hC1"]


def on_family_event(t):
    _family_of(t)["event_ref_list"] = [{"ref": "hEM1", "role": "Family"}]
    t.handles["Event"]["hEM1"]["citation_list"] = ["hC1"]


def on_child_link(t):
    t.handles["Family"]["hF3"]["child_ref_list"][0]["citation_list"] = ["hC1"]


@pytest.mark.parametrize("cite", [on_person, on_event, on_event_link, on_family, on_family_event, on_child_link])
@pytest.mark.parametrize("target,via", [({"citation": "C1"}, "citation C1"), ({"source": "S1"}, "source S1")])
def test_snapshot_citation_that_reaches_a_living_person(cite, target, via):
    t = tree()
    cite(t)
    assert_reached(found([transcript(target)], t), via)


def test_snapshot_citation_that_reaches_only_the_dead_is_clean():
    t = tree()
    t.handles["Person"]["hI4"]["citation_list"] = ["hC1"]
    t.handles["Event"]["hE41"]["citation_list"] = ["hC1"]
    t.handles["Family"]["hF1"]["child_ref_list"][1]["citation_list"] = ["hC1"]
    on_person(t)
    t.handles["Person"]["hI10"]["citation_list"] = ["hC2"]  # Nora is cited too, by another source
    assert found([transcript({"citation": "C1"}, {"source": "S1"})], t) == []


def test_new_source_reaches_through_its_new_citation():
    ops = [{"op": "add_source", "key": "s", "title": "Letters"}, citation({"person": "I10"}, source="key:s"),
           transcript({"source": "key:s"})]
    assert_reached(found(ops), "source key:s")


def test_a_quoting_note_counts_and_a_plain_one_does_not():
    note = {"op": "add_note", "key": "t", "attach": [{"citation": "key:c"}]}
    cit = citation({"person": "I10"})
    assert_reached(found([cit, dict(note, text="She says «I was born at home».")]), "citation key:c")
    assert found([cit, dict(note, text="She names the house she was born in.")]) == []


def test_an_id_number_on_a_citation_is_reported():
    note = {"op": "add_note", "key": "t", "text": "DNI 12345678Z", "attach": [{"citation": "key:c"}]}
    assert [c for c, _, _ in found([citation({"person": "I10"}), note])] == ["living-id"]


def test_one_finding_when_the_note_also_hangs_on_the_person():
    got = found([citation({"person": "I10"}), transcript({"citation": "key:c"}, {"person": "I10"})])
    assert [c for c, _, _ in got] == ["living-quote"] and got[0][2].startswith("a quotation attached to I10")


@pytest.mark.parametrize("op", [
    {"op": "attach_existing", "key": "a", "object": {"citation": "C1"}, "attach": [{"person": "I10"}]},
    {"op": "repair_child_backlink", "key": "a", "family": "F3", "child": "I10", "frel": "Birth", "mrel": "Birth",
     "citation": "C1"}])
def test_an_existing_citation_the_list_links_to_a_living_person(op):
    assert_reached(found([op, transcript({"citation": "C1"})]), "citation C1")


def test_a_citation_the_list_moves_to_another_source():
    t = tree()
    on_person(t)
    op = {"op": "update_citation", "key": "u", "citation": "C1", "set": {"source": "S2"}, "expect_source": "S1"}
    assert_reached(found([op, transcript({"source": "S2"})], t), "source S2")


def test_a_citation_an_earlier_list_made_is_found_by_its_key():
    t = tree()
    h = stable_handle("old")
    t.handles["Citation"][h] = {"handle": h, "gramps_id": "C9", "source_handle": "hS1"}
    t.handles["Person"]["hI10"]["citation_list"] = [h]
    assert_reached(found([transcript({"citation": "key:old"})], t), "citation key:old")


@pytest.mark.parametrize("cls,handle,via", [("Citation", "hC1", "citation C1"), ("Source", "hS1", "source S1")])
def test_a_quotation_written_into_a_note_a_citation_or_source_carries(cls, handle, via):
    t = tree()
    on_person(t)
    t.handles[cls][handle]["note_list"] = ["hN2"]
    op = {"op": "update_note", "key": "t", "note": "N2", "expect": "Ana kept the family bible.",
          "set": {"text": "She says «I was born at home»."}}
    assert_reached(found([op], t), via)


def test_a_quotation_written_into_a_note_a_family_carries():
    t = tree()
    _family_of(t)["note_list"] = ["hN2"]
    op = {"op": "update_note", "key": "t", "note": "N2", "expect": "Ana kept the family bible.",
          "set": {"text": "They say «we were married at home»."}}
    assert [(c, m[:29]) for c, _, m in found([op], t)] == [("living-quote", "a quotation attached to I10 (")]


@pytest.mark.parametrize("person,code", [("I10", 1), ("I4", 0)])
def test_the_command_exits_1_only_for_the_living(tmp_path, capsys, person, code):
    ops = [dict(o, ruling="R-1") for o in (citation({"person": person}), transcript({"citation": "key:c"}))]
    lst, cfg = tmp_path / "list.jsonl", tmp_path / "lint.toml"
    lst.write_text("\n".join(map(json.dumps, ops)))
    cfg.write_text("[living]\nthis_year = 2026\n")
    assert cli.main([str(lst), "--snapshot", TREE, "--config", str(cfg), "--rules", "living"]) == code
    assert ("citation key:c, which reaches I10" in capsys.readouterr().out) == bool(code)
