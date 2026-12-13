"""Edge-case tests for gwt_connections: cycles, implex, unknown root, components, sourcing paths.

The checker is read-only and counts-first; these tests pin the semantics the tree
cleanup will rely on. Where a semantic is a deliberate choice (first parent pair
wins, KeyError on unknown root inside check()), the test says PIN so a future
change is made on purpose, never silently.
"""
import pytest

from gwt_connections import check


def person(handle, gid, first="N", surname="S"):
    return dict(handle=handle, gramps_id=gid,
                primary_name=dict(first_name=first, surname_list=[dict(surname=surname)]))


def fam(gid, fa=None, mo=None, children=(), cited=True):
    return dict(gramps_id=gid, father_handle=fa, mother_handle=mo,
                child_ref_list=[dict(ref=c, citation_list=["x"] if cited else []) for c in children])


def test_cycle_in_parents_terminates():
    # A is child of B and B is child of A: the ancestor walk must not loop.
    d = dict(ppl=[person("a", "P1"), person("b", "P2")],
             fam=[fam("F1", fa="b", children=["a"]),
                  fam("F2", fa="a", children=["b"])])
    r = check(d, "P1")
    # Ahnentafel dedupe: B is reached again via A but the longer number loses; each gap counted once.
    assert r["ancestor_gaps_by_generation"] == {0: 1, 1: 1}
    assert sorted(r["nearest_gaps"]) == [(0, "P1"), (1, "P2")]


def test_implex_counts_shared_ancestor_once():
    # Pedigree collapse: G is grandfather on both sides. He ends one branch, so a naive
    # walk counts his missing parents twice; the dedupe must count him once.
    d = dict(ppl=[person(h, g) for h, g in [("r", "P1"), ("f", "P2"), ("m", "P3"),
                                            ("g", "P4"), ("h", "P5"), ("k", "P6")]],
             fam=[fam("F1", fa="f", mo="m", children=["r"]),
                  fam("F2", fa="g", mo="h", children=["f"]),
                  fam("F3", fa="g", mo="k", children=["m"])])
    r = check(d, "P1")
    assert r["ancestor_gaps_by_generation"] == {2: 3}          # G, H, K once each
    assert sorted(r["nearest_gaps"]) == [(2, "P4"), (2, "P5"), (2, "P6")]
    assert r["linked"] == 6 and r["unlinked"] == 0


def test_unknown_root_is_a_key_error_pin():
    # PIN: check() raises KeyError on an unknown root; the gwt-kinship CLI is the
    # layer that turns it into a clean usage error. If check() learns to raise a
    # nicer error, update this pin deliberately.
    d = dict(ppl=[person("a", "P1")], fam=[])
    with pytest.raises(KeyError):
        check(d, "NOEXISTE")


def test_components_sorted_and_truncated():
    # Root group of 3; two islands (3 and 1 people). Components come big first and
    # respect max_listed.
    d = dict(ppl=[person(h, g) for h, g in [("r", "P1"), ("f", "P2"), ("m", "P3"),
                                            ("x", "P4"), ("y", "P5"), ("z", "P6"),
                                            ("solo", "P7")]],
             fam=[fam("F1", fa="f", mo="m", children=["r"]),
                  fam("F2", fa="x", mo="y", children=["z"])])
    r = check(d, "P1")
    assert r["linked"] == 3 and r["unlinked"] == 4
    assert r["components"] == [3, 1]
    assert check(d, "P1", max_listed=1)["components"] == [3]
    # names stay private on request: samples truncate too
    r2 = check(d, "P1", max_listed=1)
    assert len(r2["unsourced_sample"]) <= 1 and len(r2["homonym_sample"]) <= 1


def test_unsourced_link_rescued_by_sourced_birth_event():
    # child_ref without citation counts as unsourced UNLESS the child has a cited
    # Birth/Baptism/Christening event (the events side-channel).
    d = dict(ppl=[person("a", "P1"), person("b", "P2"), person("c", "P3")],
             fam=[fam("F1", fa="b", children=["a", "c"], cited=False)])
    events = {"ev": [["e1", "Birth", 2], ["e2", "Birth", 0]],
              "pe": [["a", ["e1"]], ["c", ["e2"]]]}
    r = check(d, "P1", events=events)
    # a is rescued by its cited birth; c's birth has 0 citations, so its link still counts.
    assert r["unsourced_links"] == 1
    assert r["unsourced_sample"] == [("F1", "P3")]
    # without the events argument both links count
    assert check(d, "P1")["unsourced_links"] == 2


def test_homonyms_only_when_someone_is_unlinked():
    # Two linked namesakes are not a cleanup lead: homonyms only fire when at
    # least one of the group is unlinked. Empty names never form a group.
    d = dict(ppl=[person("a", "P1", "Juan", "X"), person("b", "P2", "Juan", "X"),
                  person("c", "P3", "Juan", "X"),
                  dict(handle="noname", gramps_id="P9", primary_name={})],
             fam=[fam("F1", fa="a", mo="b", children=[])])
    r = check(d, "P1")
    assert r["homonym_groups"] == 1
    assert r["homonym_sample"] == [("juan x", ["P1", "P2", "P3"])]


def test_first_parent_pair_wins_pin():
    # PIN: with two parent families (multi-filiación), the gap walk follows only the
    # FIRST pair; the second pair still links the person in the graph but its
    # ancestors' gaps are not walked. Shortest/first path is the documented choice.
    d = dict(ppl=[person(h, g) for h, g in [("r", "P1"), ("f1", "P2"), ("m1", "P3"),
                                            ("f2", "P4"), ("m2", "P5"), ("gf2", "P6")]],
             fam=[fam("F1", fa="f1", mo="m1", children=["r"]),
                  fam("F2", fa="f2", mo="m2", children=["r"]),
                  fam("F3", fa="gf2", children=["f2"])])
    r = check(d, "P1")
    # f1 and m1 end the walked branch at generation 1; f2's line is never walked,
    # so gf2's missing parents (generation 2) do not appear.
    assert r["ancestor_gaps_by_generation"] == {1: 2}
    assert sorted(r["nearest_gaps"]) == [(1, "P2"), (1, "P3")]
    assert r["linked"] == 6  # the second pair still counts as connected


def test_implex_unequal_depth_counts_at_shortest_generation():
    # The walk re-processes an ancestor when a strictly shorter Ahnentafel number is found,
    # moving its gap to the shortest generation. Here G is grandfather via F (gen 2) and
    # great-grandfather via M1 (gen 3); the deeper path is walked first, then corrected.
    d = dict(ppl=[person(h, g) for h, g in [("r", "P1"), ("f", "P2"), ("m", "P3"),
                                            ("g", "P4"), ("h", "P5"), ("m1", "P6"), ("m2", "P7")]],
             fam=[fam("F0", fa="f", mo="m", children=["r"]),
                  fam("F1", fa="g", mo="h", children=["f"]),
                  fam("F2", fa="m1", mo="m2", children=["m"]),
                  fam("F3", fa="g", children=["m1"])])
    r = check(d, "P1")
    assert r["ancestor_gaps_by_generation"] == {2: 4}
    assert sorted(r["nearest_gaps"]) == [(2, "P4"), (2, "P5"), (2, "P6"), (2, "P7")]


def test_homonyms_keep_non_latin_names_and_fold_accents():
    # Two Cyrillic namesakes, one unlinked, are a group; an accented and a plain spelling are one name.
    d = dict(ppl=[person("a", "P1"), person("b", "P2", "Лумова", "Квелин"), person("c", "P3", "Лумова", "Квелин"),
                  person("d", "P4", "Ángel", "X"), person("e", "P5", "Angel", "X")],
             fam=[fam("F1", fa="a", children=["b"])])
    r = check(d, "P1")
    assert r["homonym_sample"] == [("лумова квелин", ["P2", "P3"]), ("angel x", ["P4", "P5"])]
