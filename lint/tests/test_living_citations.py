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


def test_reused_snapshot_source_and_citation_keys_reach_existing_targets():
    t = tree()
    on_person(t)  # C1 (folio 3, source S1 "Parish book of Villaejemplo") cites living I10
    # add_source with S1's exact title reuses S1 -> transcript on key:s reaches I10 through C1
    ops_src = [{"op": "add_source", "key": "s", "title": "Parish book of Villaejemplo"},
               transcript({"source": "key:s"})]
    assert_reached(found(ops_src, t), "source key:s")
    # add_citation with S1 + "folio 3" reuses C1 -> transcript on key:c reaches I10 through C1
    ops_cit = [citation({"person": "I4"}, key="c", source="S1") | {"page": "folio 3"},
               transcript({"citation": "key:c"})]
    assert_reached(found(ops_cit, t), "citation key:c")
    # rerun of a previously-applied add_source / add_citation whose stable_handle is in the snapshot
    h_src, h_cit = stable_handle("old-s"), stable_handle("old-c")
    t.handles["Source"][h_src] = {"handle": h_src, "gramps_id": "S9", "title": "Old rerun source"}
    t.handles["Citation"][h_cit] = {"handle": h_cit, "gramps_id": "C9", "source_handle": h_src, "page": "p1"}
    t.handles["Person"]["hI10"]["citation_list"] = [h_cit]
    ops_rerun = [{"op": "add_source", "key": "old-s", "title": "Renamed title"},
                 transcript({"source": "key:old-s"})]
    assert_reached(found(ops_rerun, t), "source key:old-s")


def test_update_family_adding_living_parent_reaches_family_citations():
    t = tree()
    t.handles["Family"]["hF4"]["citation_list"] = ["hC1"]  # F4 has empty mother_handle in fixture
    upd = {"op": "update_family", "key": "uf", "family": "F4", "set": {"mother": "I10"}}
    assert_reached(found([upd, transcript({"citation": "C1"})], t), "citation C1")
    # Direct transcript on F4 also catches the added living parent
    got = found([upd, transcript({"family": "F4"})], t)
    assert [(c, k) for c, k, _ in got] == [("living-quote", "t")] and "I10 (Nora" in got[0][2]


def test_link_event_and_move_event_owners_reach_citation_quotes():
    # link_event: link living I10 to E41 (originally dead I4's event) as Witness
    ops_link = [{"op": "link_event", "key": "le", "person": "I10", "event": "E41", "role": "Witness"},
                citation({"event": "E41"}), transcript({"citation": "key:c"})]
    assert_reached(found(ops_link), "citation key:c")

    # move_event: citation on E41 itself reaches new living owner I10
    t = tree()
    t.handles["Event"]["hE41"]["citation_list"] = ["hC1"]
    mv = {"op": "move_event", "key": "mv", "event": "E41", "from": {"person": "I4"}, "to": {"person": "I10"}}
    got = found([mv, transcript({"citation": "C1"})], t)
    assert any(c == "living-quote" and k == "t" and "citation C1, which reaches I10" in m for c, k, m in got)

    # move_event: citation carried on the moved EventRef itself reaches new living owner I10
    t2 = tree()
    t2.handles["Person"]["hI4"]["event_ref_list"][0]["citation_list"] = ["hC1"]  # ref to hE41
    got2 = found([mv, transcript({"citation": "C1"})], t2)
    assert any(c == "living-quote" and k == "t" and "citation C1, which reaches I10" in m for c, k, m in got2)


def test_update_note_checks_effective_transcript_type():
    t = tree()
    on_person(t)
    t.handles["Citation"]["hC1"]["note_list"] = ["hN2"]
    # 1. Plain-text update that sets set.type = "Transcript"
    op_set = {"op": "update_note", "key": "t", "note": "N2", "expect": "Ana kept the family bible.",
              "set": {"text": "Plain summary without quotation marks.", "type": "Transcript"}}
    assert_reached(found([op_set], t), "citation C1")

    # 2. Type-only update changing an existing note to Transcript
    op_type_only = {"op": "update_note", "key": "t", "note": "N2", "set": {"type": "Transcript"}}
    assert_reached(found([op_type_only], t), "citation C1")

    # 3. Plain-text edit to an existing stored Transcript note (without set.type)
    t_tr = tree()
    on_person(t_tr)
    t_tr.handles["Citation"]["hC1"]["note_list"] = ["hN2"]
    t_tr.handles["Note"]["hN2"]["type"] = "Transcript"
    op_keep = {"op": "update_note", "key": "t", "note": "N2", "expect": "Ana kept the family bible.",
               "set": {"text": "Plain summary without quotation marks."}}
    assert_reached(found([op_keep], t_tr), "citation C1")

    # 4. Explicit change away from Transcript clears the transcript trigger (when text has no quote)
    op_clear = {"op": "update_note", "key": "t", "note": "N2", "expect": "Ana kept the family bible.",
                "set": {"text": "Plain summary without quotation marks.", "type": "General"}}
    assert found([op_clear], t_tr) == []


def test_earlier_list_keys_on_citation_owners_reach_living_people():
    t = tree()
    h_p = stable_handle("old-person")
    t.handles["Person"][h_p] = {
        "handle": h_p, "gramps_id": "I99", "event_ref_list": [], "family_list": [],
        "parent_family_list": [], "person_ref_list": [], "tag_list": [],
        "primary_name": {"first_name": "Clara", "surname_list": [{"surname": "Example"}]},
    }
    t.gids["Person"]["I99"] = h_p
    got = found([citation({"person": "key:old-person"}), transcript({"citation": "key:c"})], t)
    assert [(c, k) for c, k, _ in got] == [("living-quote", "t")]
    assert "which reaches I99 (Clara Example)" in got[0][2]

    # Also through an earlier-list child_ref owner
    h_f = stable_handle("old-fam")
    t.handles["Family"][h_f] = {"handle": h_f, "gramps_id": "F99", "father_handle": "hI4", "mother_handle": None,
                                "child_ref_list": [{"ref": h_p, "frel": "Birth", "mrel": "Birth"}],
                                "event_ref_list": [], "tag_list": []}
    t.gids["Family"]["F99"] = h_f
    got_cr = found([citation({"child_ref": {"family": "key:old-fam", "child": "key:old-person"}}),
                    transcript({"citation": "key:c"})], t)
    assert [(c, k) for c, k, _ in got_cr] == [("living-quote", "t")]


def test_update_note_follows_attachments_added_by_the_same_list():
    t = tree()
    on_person(t)
    # 1. attach_existing puts N2 on C1, then update_note puts a quotation in N2
    ops_att = [
        {"op": "attach_existing", "key": "a", "object": {"note": "N2"}, "attach": [{"citation": "C1"}]},
        {"op": "update_note", "key": "t", "note": "N2", "expect": "Ana kept the family bible.",
         "set": {"text": "She says «I was born at home»."}},
    ]
    assert_reached(found(ops_att, t), "citation C1")

    # 2. add_note creates a plain note on C1, then update_note changes it into a quotation
    ops_new = [
        {"op": "add_note", "key": "n", "text": "Plain summary.", "attach": [{"citation": "C1"}]},
        {"op": "update_note", "key": "t", "note": "key:n", "expect": "Plain summary.",
         "set": {"text": "She says «I was born at home»."}},
    ]
    assert_reached(found(ops_new, t), "citation C1")


def test_adopt_event_owner_reaches_citation_quotes():
    # an event the writer left with no owner becomes the living I10's: a citation on it reaches him
    t = tree()
    t.handles["Event"]["hE41"]["citation_list"] = ["hC1"]
    ad = {"op": "adopt_event", "key": "ad", "event": "E41", "person": "I10"}
    got = found([ad, transcript({"citation": "C1"})], t)
    assert any(c == "living-quote" and k == "t" and "citation C1, which reaches I10" in m for c, k, m in got)
