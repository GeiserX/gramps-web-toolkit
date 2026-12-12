"""Each tree rule on the invented fixture tree: a clean list, a list with findings, and nothing to check."""
import json
import os
import shutil

import pytest

from gwt_lint import cli
from gwt_lint import framework as F
from gwt_lint import rules_tree as T

HERE = os.path.dirname(os.path.abspath(__file__))
FIX = os.path.join(os.path.dirname(HERE), "fixtures", "tree")
TREE = os.path.join(FIX, "tree.json")
CONFIG = os.path.join(FIX, "lint.toml")


def lint(name, rule, *extra, config=CONFIG):
    """(exit, {code: [op keys]}, the rule's result) of one rule on one fixture list, read from --json."""
    args = [os.path.join(FIX, name), "--snapshot", TREE, "--rules", rule, "--json"] + list(extra)
    if config:
        args += ["--config", config]
    import io
    from contextlib import redirect_stdout
    out = io.StringIO()
    with redirect_stdout(out):
        code = cli.main(args)
    doc = json.loads(out.getvalue())
    res = doc["rules"][0]
    codes = {}
    for f in res["findings"]:
        codes.setdefault(f["code"], []).append(f.get("key", ""))
    return code, codes, res


RULES = ["scope", "protect", "living", "overlap", "weak", "count", "quarantine", "keys", "birth"]


@pytest.mark.parametrize("rule", RULES)
def test_clean_list_exits_0(rule):
    code, codes, _ = lint(f"{rule}-clean.jsonl", rule)
    assert (code, codes) == (0, {})


EXPECTED = {
    "scope": {"scope-out": ["e-hugo-res", "n-sara", "a-f5"], "scope-unknown": ["e-ghost"]},
    "protect": {"protect-event": ["e-nora-res"], "protect-date": ["u-nora-birth"], "protect-place": ["u-nora-place"],
                "protect-attach": ["n-nora"], "protect-link": ["l-nora"], "protect-text": ["n-elena"],
                "protect-update": ["u-nora-gender", "m-nora"]},
    "living": {"living-date": ["e-nora-res"], "living-place": ["e-nora-res"],
               "living-marriage": ["e-nora-marr", "e-nora-marr"], "living-quote": ["n-kit"],
               "living-id": ["n-ana-id"]},
    "overlap": {"overlap-open": ["n-elena-2"], "overlap-applied": ["u-luis-birth-again"]},
    "weak": {"weak-untagged": ["p-ana-3", "c-machine", "u-c1"], "weak-inert-tag": ["u-luis"]},
    "count": {"count-in-text": ["n-ana", "e-luis"]},
    "quarantine": {"quarantine-namesake": ["q-ana"], "quarantine-namesake-incomplete": ["q-luis"],
                   "quarantine-couple": ["q-f1"], "quarantine-couple-incomplete": ["q-f2"]},
    "keys": {"keys-reused": ["n-elena-1", "u-luis-birth"]},
    "birth": {"birth-second": ["b-ana-birth-2", "b-two-2"]},
}


@pytest.mark.parametrize("rule", RULES)
def test_finding_list_exits_1_with_each_code(rule):
    code, codes, _ = lint(f"{rule}-finding.jsonl", rule)
    assert code == 1
    assert codes == EXPECTED[rule]


@pytest.mark.parametrize("rule,why", [("scope", "no roots"), ("protect", "no protected people"),
                                      ("overlap", "no lists to compare with"), ("weak", "no weak tag")])
def test_unset_rule_has_nothing_to_check_and_exits_2(rule, why):
    code, codes, res = lint(f"{rule}-finding.jsonl", rule, config=None)
    assert (code, codes, res["status"]) == (2, {}, "nothing")
    assert why in res["reason"]


def test_a_root_the_snapshot_lacks_is_nothing_to_check():
    code, _, res = lint("scope-clean.jsonl", "scope", "--root", "I404")
    assert code == 2 and "I404 is not in the snapshot" in res["reason"]


def test_living_on_a_tree_without_people_is_nothing_to_check(tmp_path):
    empty = tmp_path / "empty.json"
    empty.write_text('{"objects": {"people": []}}')
    code = cli.main([os.path.join(FIX, "living-finding.jsonl"), "--snapshot", str(empty), "--rules", "living"])
    assert code == 2


def test_a_missing_open_folder_is_nothing_to_check(tmp_path):
    code, _, res = lint("overlap-finding.jsonl", "overlap", "--open", str(tmp_path / "nope"), config=None)
    assert code == 2 and "no folder" in res["reason"]


def test_scope_paths_name_the_blood_line():
    _, _, res = lint("scope-clean.jsonl", "scope")
    assert "I4 (Luis Prieto Gil): I1 > father I2 > child I4" in res["info"]
    assert "I11 (Mario Ruiz): I1 > child I6 > spouse I11" in res["info"]
    assert "key:p-new-son (Juan Vega Prieto): I1 > child key:p-new-son" in res["info"]


def _view(ops=()):
    return F.View(F.Tree.load(TREE), [dict(o, _line=1) for o in ops])


def _reach(view, root="hI1"):
    return T.Scope.reach(view, [root])[0]


def test_scope_goes_through_adoption_but_never_a_step_link():
    reach = _reach(_view())
    assert "hI9" in reach      # Adopted
    assert "hI8" not in reach  # Stepchild


def test_scope_reaches_collaterals_and_spouses_of_blood_only():
    reach = _reach(_view())
    assert {"hI2", "hI3", "hI4", "hI5", "hI6", "hI10", "hI11"} <= set(reach)
    assert not {"hI7", "hI13", "hI14", "hI12"} & set(reach)  # in-laws, the spouse's father, a DNA match


def test_scope_from_a_child_climbs_through_the_mother_too():
    reach = _reach(_view(), "hI10")
    assert {"hI6", "hI5", "hI1", "hI2"} <= set(reach)


def test_scope_counts_a_child_the_list_links():
    ops = [{"op": "add_person", "key": "kid", "first_name": "A", "surname": "B"},
           {"op": "link_child", "key": "l", "family": "F3", "child": "key:kid"}]
    assert "key:kid" in _reach(_view(ops))


def test_living_counts_a_dna_match_without_dates():
    ops = [{"op": "add_event", "key": "e", "person": "I12", "type": "Residence", "date": "2010-01-02"}]
    ctx = F.Context([dict(o, _line=1) for o in ops], F.Tree.load(TREE), {"living": {"this_year": 2026}})
    assert [f.code for f in T.Living().check(ctx)] == ["living-date"]


def test_living_lets_a_year_alone_through():
    ops = [{"op": "update_event", "key": "u", "event": "E101", "set": {"date": "1990"}}]
    ctx = F.Context([dict(o, _line=1) for o in ops], F.Tree.load(TREE), {"living": {"this_year": 2026}})
    assert T.Living().check(ctx) == []


def test_living_quote_on_an_existing_note_of_a_living_person():
    tree = F.Tree.load(TREE)
    tree.handles["Person"]["hI10"]["note_list"] = ["hN2"]
    ops = [{"op": "update_note", "key": "u", "note": "N2", "set": {"text": "She said “I was born at home”."},
            "expect": "Ana kept the family bible."}]
    ctx = F.Context([dict(o, _line=1) for o in ops], tree, {"living": {"this_year": 2026}})
    assert [f.code for f in T.Living().check(ctx)] == ["living-quote"]


def test_protect_text_needs_a_life_word_near_the_name():
    names = [("i10", "nora", {"ruiz", "vega"})]
    words = T._life_words(["en"])
    assert T._mentions("Nora Ruiz was born in 1990", names, words)
    assert not T._mentions("Nora Ruiz sent a letter", names, words)
    assert not T._mentions("Nora Ruiz sent a letter about the weather in spring, and much later someone was born",
                           names, words)
    assert T._mentions("I10 died", names, words)


def test_protect_text_reads_the_locale_tables():
    names = [("i10", "nora", {"ruiz"})]
    assert T._mentions("Nora Ruiz nació en la ciudad", names, T._life_words(["es"]))
    assert not T._mentions("Nora Ruiz nació en la ciudad", names, T._life_words(["en"]))


def test_protect_unknown_id_is_a_finding():
    ctx = F.Context([{"op": "add_tag", "key": "t", "_line": 1, "target": {"person": "I1"}, "name": "x"}],
                    F.Tree.load(TREE), {"protect": {"ids": ["I77"]}})
    assert [f.code for f in T.Protect().check(ctx)] == ["protect-unknown"]


def test_weak_child_ref_with_a_probable_mark_in_the_list_counts():
    ops = [{"op": "link_child", "key": "l", "family": "F3", "child": "I12", "probable": True, "probable_reason": "r"},
           {"op": "add_citation", "key": "c", "source": "S2", "page": "p", "confidence": 1,
            "attach": [{"child_ref": {"family": "F3", "child": "I12"}}]}]
    ctx = F.Context([dict(o, _line=1) for o in ops], F.Tree.load(TREE), {"weak": {"tag": "weak"}})
    assert T.Weak().check(ctx) == []


def test_weak_child_ref_without_a_mark_needs_the_tag():
    ops = [{"op": "add_citation", "key": "c", "source": "S1", "page": "p", "confidence": 0,
            "attach": [{"child_ref": {"family": "F2", "child": "I6"}}]}]
    ctx = F.Context([dict(o, _line=1) for o in ops], F.Tree.load(TREE), {"weak": {"tag": "weak"}})
    assert [f.code for f in T.Weak().check(ctx)] == ["weak-untagged"]


def test_weak_tag_on_a_probable_link_is_not_inert():
    ops = [{"op": "link_child", "key": "l", "family": "F3", "child": "I12", "probable": True, "probable_reason": "r",
            "tag": "weak"}, {"op": "link_child", "key": "m", "family": "F3", "child": "I4", "tag": "weak"}]
    ctx = F.Context([dict(o, _line=1) for o in ops], F.Tree.load(TREE), {"weak": {"tag": "weak"}})
    assert [(f.code, f.key) for f in T.Weak().check(ctx)] == [("weak-inert-tag", "m")]


def test_count_ignores_a_year_next_to_the_tree():
    ctx = F.Context([{"op": "add_note", "key": "n", "_line": 1, "text": "Added to the tree in 1998.",
                      "attach": [{"person": "I1"}]}], F.Tree.load(TREE), {})
    assert T.Count().check(ctx) == []


def test_count_words_come_from_the_config():
    op = {"op": "add_note", "key": "n", "_line": 1, "text": "The database holds 12 Prietos.", "attach": [{"person": "I1"}]}
    tree = F.Tree.load(TREE)
    assert T.Count().check(F.Context([op], tree, {})) == []
    assert [f.code for f in T.Count().check(F.Context([op], tree, {"count": {"words": ["database"]}}))] == \
        ["count-in-text"]


def test_overlap_skips_the_list_itself_in_the_open_folder(tmp_path):
    shutil.copy(os.path.join(FIX, "overlap-finding.jsonl"), tmp_path / "mine.jsonl")
    code = cli.main([str(tmp_path / "mine.jsonl"), "--snapshot", TREE, "--rules", "overlap", "--open", str(tmp_path)])
    assert code == 0


def test_overlap_ignores_shared_places_and_sources(tmp_path):
    (tmp_path / "other.jsonl").write_text(json.dumps(
        {"op": "add_citation", "key": "c", "source": "S1", "page": "x", "attach": [{"place": "P1"}]}) + "\n")
    ctx = F.Context([{"op": "add_event", "key": "e", "_line": 1, "person": "I4", "type": "Residence",
                      "place": "P1"}], F.Tree.load(TREE), {"overlap": {"open": str(tmp_path)}})
    assert T.Overlap().check(ctx) == []


def test_namesakes_an_op_says_it_is_not_are_not_touched(tmp_path):
    # namesake_of and new_couple_of name the people and families the new object is NOT, often outside scope
    ops = [{"op": "add_person", "key": "p", "first_name": "Hugo", "surname": "Vega", "allow_namesake": True,
            "namesake_reason": "another man of the same name", "namesake_of": ["I7"], "tag": "weak"},
           {"op": "link_child", "key": "l", "family": "F1", "child": "key:p"},
           {"op": "add_family", "key": "f", "father": "key:p", "allow_new_couple": True,
            "new_couple_reason": "a second marriage", "new_couple_of": ["F5"]}]
    tree = F.Tree.load(TREE)
    ctx = F.Context([dict(o, _line=1) for o in ops], tree, {"scope": {"roots": ["I1"]}})
    assert [f for f in T.Scope().check(ctx) if isinstance(f, F.Finding)] == []
    (tmp_path / "other.jsonl").write_text(json.dumps(
        {"op": "add_note", "key": "n", "text": "x", "attach": [{"person": "I7"}, {"family": "F5"}]}) + "\n")
    ctx = F.Context([dict(o, _line=1) for o in ops], tree, {"overlap": {"open": str(tmp_path)}})
    assert T.Overlap().check(ctx) == []


def test_living_judges_an_event_moved_onto_someone_who_may_be_living():
    # E81 is a birth on 1925-05-01 at P1; moving it onto I10 (born 1990, no death) puts that date and place on her
    ops = [{"op": "move_event", "key": "mv", "event": "E81", "from": {"person": "I8"}, "to": {"person": "I10"}},
           {"op": "move_event", "key": "mv-ok", "event": "E82", "from": {"person": "I8"}, "to": {"person": "I4"}}]
    ctx = F.Context([dict(o, _line=1) for o in ops], F.Tree.load(TREE), {"living": {"this_year": 2026}})
    found = T.Living().check(ctx)
    assert [(f.code, f.key) for f in found] == [("living-date", "mv"), ("living-place", "mv")]
    # the message says the date and place as a person reads them, not as the snapshot stores them
    assert "exact date 1925-05-01 for I10" in found[0].message and "place P1 for I10" in found[1].message


def test_living_judges_the_type_of_a_moved_event():
    # EM1 is a marriage: moving it onto someone who may be living is a marriage of theirs
    ops = [{"op": "move_event", "key": "mv", "event": "EM1", "from": {"family": "F1"}, "to": {"person": "I10"}}]
    ctx = F.Context([dict(o, _line=1) for o in ops], F.Tree.load(TREE), {"living": {"this_year": 2026}})
    assert "living-marriage" in [f.code for f in T.Living().check(ctx)]


def test_living_quote_reads_a_transcription_as_a_quotation():
    ops = [{"op": "add_transcription", "key": "t", "text": "Born at home.", "margin_reading": "none",
            "attach": [{"person": "I12"}]}]
    ctx = F.Context([dict(o, _line=1) for o in ops], F.Tree.load(TREE), {"living": {"this_year": 2026}})
    assert [f.code for f in T.Living().check(ctx)] == ["living-quote"]


def test_a_source_title_is_new_text():
    ops = [{"op": "add_source", "key": "s", "title": "Census sheet of DNI 12345678Z"}]
    ctx = F.Context([dict(o, _line=1) for o in ops], F.Tree.load(TREE), {"living": {"this_year": 2026}})
    assert [f.code for f in T.Living().check(ctx)] == ["living-id"]


def test_weak_an_update_citation_tag_tags_nothing_so_it_is_no_weak_tag():
    # update_citation makes no object, so its own tag lands nowhere: the lowered citation still needs an add_tag
    ops = [{"op": "update_citation", "key": "u", "citation": "C1", "set": {"confidence": 0}, "tag": "weak"}]
    ctx = F.Context([dict(o, _line=1) for o in ops], F.Tree.load(TREE), {"weak": {"tag": ["weak"]}})
    assert sorted(f.code for f in T.Weak().check(ctx)) == ["weak-inert-tag", "weak-untagged"]


def test_weak_reads_a_snapshot_tag_whose_name_holds_a_weak_tag():
    # C2 carries the snapshot's weak tag; renamed r7-Weak it still counts for the weak tag "weak"
    tree = F.Tree.load(TREE)
    tree.tag_names["htagweak"] = "r7-Weak"
    ops = [{"op": "update_citation", "key": "u", "citation": "C2", "set": {"confidence": 0}}]
    ctx = F.Context([dict(o, _line=1) for o in ops], tree, {"weak": {"tag": ["weak"]}})
    assert T.Weak().check(ctx) == []


def test_weak_reads_confidence_the_way_gwt_apply_stores_it():
    # gwt-apply accepts 1.0 and true and stores int(...) = 1
    ops = [{"op": "update_citation", "key": k, "citation": "C1", "set": {"confidence": v}}
           for k, v in (("u-float", 1.0), ("u-true", True), ("u-high", 3.0))]
    ctx = F.Context([dict(o, _line=1) for o in ops], F.Tree.load(TREE), {"weak": {"tag": ["weak"]}})
    assert [(f.code, f.key) for f in T.Weak().check(ctx)] == [("weak-untagged", "u-float"), ("weak-untagged", "u-true")]


def test_weak_counts_any_tag_whose_name_holds_a_weak_tag_like_gwt_report():
    ops = [{"op": "add_person", "key": "p", "first_name": "Hugo", "surname": "Vega", "allow_namesake": True,
            "namesake_reason": "r", "tag": "r7-Weak"},
           {"op": "add_person", "key": "q", "first_name": "Ana", "surname": "Vega", "allow_namesake": True,
            "namesake_reason": "r", "tag": "hipótesis"}]
    ctx = F.Context([dict(o, _line=1) for o in ops], F.Tree.load(TREE), {"weak": {"tag": ["weak", "hipotesis"]}})
    assert T.Weak().check(ctx) == []


def test_every_free_text_field_gwt_apply_takes_is_read():
    # an identity number in a citation page or a media description is as public as one in a note
    ops = [{"op": "add_citation", "key": "c", "source": "S1", "page": "Census 2020, sheet 4, DNI 12345678Z",
            "attach": [{"person": "I10"}]},
           {"op": "add_media", "key": "m", "file": "a.jpg", "path": "a.jpg", "desc": "ID card 12345678Z",
            "attach": [{"person": "I10"}]},
           {"op": "update_citation", "key": "u", "citation": "C1", "set": {"page": "DNI 12345678Z"},
            "expect": "old page"},
           {"op": "update_media", "key": "um", "media": "O1", "set": {"desc": "ID card 12345678Z"}}]
    ctx = F.Context([dict(o, _line=1) for o in ops], F.Tree.load(TREE), {"living": {"this_year": 2026}})
    assert [(f.code, f.key) for f in T.Living().check(ctx)] == [("living-id", "c"), ("living-id", "m"),
                                                                 ("living-id", "u"), ("living-id", "um")]


def test_no_field_gwt_apply_takes_is_forgotten():
    # a field gwt-apply adds is either read as free text or named as a label or ID; neither means lint is blind to it
    from gwt_apply.ops import NOT_TEXT, SPECS
    for op, (required, optional) in SPECS.items():
        for f in sorted((required | optional) - NOT_TEXT):
            assert f in F.TEXT_FIELDS.get(op, ()) or f in F.LABELS, (op, f)


@pytest.mark.parametrize("text", ["Hans Baumann had 3 sons.", "Lived at Treeside 12 with her aunt.",
                                  "Arboleda 4, the family farm.", "Baptised 12-03-1850; the tree gives the same day.",
                                  "Felled trees on folio 23 of the survey."])
def test_count_matches_whole_words_and_bare_numbers_only(text):
    # a surname or place that starts with a tree word, a plural, or a date split into digits is not a count
    ctx = F.Context([{"op": "add_note", "key": "n", "_line": 1, "text": text, "attach": [{"person": "I1"}]}],
                    F.Tree.load(TREE), {})
    assert T.Count().check(ctx) == []


def test_count_quotes_the_words_that_fired():
    text = "Seen in the parish book. Today the tree has 12 people named Vega, all from the same village."
    ctx = F.Context([{"op": "add_note", "key": "n", "_line": 1, "text": text, "attach": [{"person": "I1"}]}],
                    F.Tree.load(TREE), {})
    [f] = T.Count().check(ctx)
    assert "'tree has 12'" in f.message


@pytest.mark.parametrize("text,codes", [
    ("DNA match; her online tree is called «Gil Family Tree».", []),
    ("She wrote to us: «my mother was born in the old mill».", ["living-quote"]),
    ("She wrote to us: «born in the mill».", ["living-quote"]),
])
def test_living_quote_wants_a_quotation_not_a_title(text, codes):
    # « » also mark titles and names in Spanish and French; a short quoted title is not a quotation
    ops = [{"op": "add_note", "key": "n", "text": text, "attach": [{"person": "I12"}]}]
    ctx = F.Context([dict(o, _line=1) for o in ops], F.Tree.load(TREE), {"living": {"this_year": 2026}})
    assert [f.code for f in T.Living().check(ctx)] == codes


def test_living_quote_reads_a_transcript_note_as_a_quotation():
    ops = [{"op": "add_note", "key": "n", "type": "Transcript", "text": "Born at home.", "attach": [{"person": "I12"}]}]
    ctx = F.Context([dict(o, _line=1) for o in ops], F.Tree.load(TREE), {"living": {"this_year": 2026}})
    assert [f.code for f in T.Living().check(ctx)] == ["living-quote"]


def test_protect_catches_a_protected_person_merged_away_as_the_loser():
    ops = [{"op": "merge_person", "key": "m", "_line": 1, "winner": "I8", "loser": "I10", "reason": "same woman"}]
    ctx = F.Context(ops, F.Tree.load(TREE), {"protect": {"ids": ["I10"]}})
    assert [f.code for f in T.Protect().check(ctx)] == ["protect-update"]


def test_overlap_reads_the_media_an_update_names(tmp_path):
    (tmp_path / "other.jsonl").write_text(json.dumps(
        {"op": "add_tag", "key": "t", "target": {"media": "O1"}, "name": "checked"}) + "\n")
    ctx = F.Context([{"op": "update_media", "key": "um", "_line": 1, "media": "O1", "set": {"desc": "x"}}],
                    F.Tree.load(TREE), {"overlap": {"open": str(tmp_path)}})
    assert [f.code for f in T.Overlap().check(ctx)] == ["overlap-open"]


def test_weak_child_ref_with_a_probable_note_in_the_list_counts():
    ops = [{"op": "add_note", "key": "n", "text": "[probable] Only a later census suggests it.",
            "attach": [{"child_ref": {"family": "F2", "child": "I6"}}]},
           {"op": "add_citation", "key": "c", "source": "S1", "page": "p", "confidence": 0,
            "attach": [{"child_ref": {"family": "F2", "child": "I6"}}]}]
    ctx = F.Context([dict(o, _line=1) for o in ops], F.Tree.load(TREE), {"weak": {"tag": "weak"}})
    assert T.Weak().check(ctx) == []


def test_overlap_ignores_list_keys_two_lists_both_use(tmp_path):
    # key:<name> refers to an object made inside each list, so the same key in two lists is two different objects
    def ops(key):
        return [{"op": "add_person", "key": "p-1", "first_name": "Eva", "surname": "Gil", "gender": "F"},
                {"op": "add_note", "key": key, "text": "Seen in a register.", "attach": [{"person": "key:p-1"}]}]
    (tmp_path / "other.jsonl").write_text("".join(json.dumps(o) + "\n" for o in ops("n-a")))
    ctx = F.Context([dict(o, _line=1) for o in ops("n-b")], F.Tree.load(TREE), {"overlap": {"open": str(tmp_path)}})
    assert T.Overlap().check(ctx) == []


def test_scope_path_of_a_blood_relative_married_to_another_stays_the_blood_one():
    reach = _reach(_view([{"op": "add_family", "key": "f", "father": "I4", "mother": "I6"}]))
    assert (reach["hI4"], reach["hI6"]) == ("I1 > father I2 > child I4", "I1 > child I6")


@pytest.mark.parametrize("op", ["merge_person", "merge_family", "merge_event", "merge_place", "merge_source",
                                "merge_citation", "merge_repository"])
def test_weak_tag_on_a_merge_lands_on_its_merge_note(op):
    # gwt-apply writes a note on the winner for every merge and gives that note the op's tags
    ops = [{"op": op, "key": "m", "winner": "X1", "loser": "X2", "reason": "the same one", "tag": "weak"}]
    ctx = F.Context([dict(o, _line=1) for o in ops], F.Tree.load(TREE), {"weak": {"tag": "weak"}})
    assert T.Weak().check(ctx) == []


@pytest.mark.parametrize("set_", [{"date": "1990-05-01"}, {"place": "P1"}, {"date": "1990-05-01", "place": "P1"},
                                  {"type": "Birth"}])
def test_protect_an_update_event_that_sets_what_the_event_has_is_no_change(set_):
    # E101, the protected I10's birth, is 1990-05-01 in P1: gwt-apply skips this op as a no-op
    ops = [{"op": "update_event", "key": "u", "event": "E101", "set": set_}]
    ctx = F.Context([dict(o, _line=1) for o in ops], F.Tree.load(TREE), {"protect": {"ids": ["I10"]}})
    assert T.Protect().check(ctx) == []


@pytest.mark.parametrize("set_,code", [({"date": "1990-05-01", "place": ""}, "protect-place"),
                                       ({"date": "1990", "place": "P1"}, "protect-date"),
                                       ({"date": "1990-05-01", "description": "born at home"}, "protect-event")])
def test_protect_an_update_event_is_judged_by_the_field_it_changes(set_, code):
    ops = [{"op": "update_event", "key": "u", "event": "E101", "set": set_}]
    ctx = F.Context([dict(o, _line=1) for o in ops], F.Tree.load(TREE), {"protect": {"ids": ["I10"]}})
    assert [f.code for f in T.Protect().check(ctx)] == [code]


@pytest.mark.parametrize("text", ["Acta 5, imágenes ya en el árbol.", "Folio 12, the tree gives the same day."])
def test_count_a_record_number_before_a_comma_is_no_count(text):
    # the number names the record; it counts nothing the tree holds
    ctx = F.Context([{"op": "add_note", "key": "n", "_line": 1, "text": text, "attach": [{"person": "I1"}]}],
                    F.Tree.load(TREE), {})
    assert T.Count().check(ctx) == []


def test_count_a_number_that_ends_a_sentence_still_counts():
    ctx = F.Context([{"op": "add_note", "key": "n", "_line": 1, "text": "People with this surname in the tree: 263.",
                      "attach": [{"person": "I1"}]}], F.Tree.load(TREE), {})
    assert [f.code for f in T.Count().check(ctx)] == ["count-in-text"]


def test_keys_prefix_is_checked_when_the_config_names_one(tmp_path):
    cfg = tmp_path / "lint.toml"
    cfg.write_text('[keys]\nprefix = "k-"\n')
    code, codes, _ = lint("keys-clean.jsonl", "keys", config=str(cfg))
    assert code == 1 and codes == {"keys-prefix": ["n-elena-1"]}


def test_keys_with_nothing_to_compare_is_nothing_to_check():
    code, _, res = lint("keys-clean.jsonl", "keys", config=None)
    assert code == 2 and res["status"] == "nothing"


def test_quarantine_mutant_skips_a_first_person_with_no_name():
    from types import SimpleNamespace
    people = {"h1": {"primary_name": {"first_name": "", "surname_list": [{"surname": ""}]}},
              "h2": {"primary_name": {"first_name": "Ana", "surname_list": [{"surname": "Prieto Gil"}]}}}
    m = T.Quarantine().mutate(SimpleNamespace(tree=SimpleNamespace(handles={"Person": people}), ops=[]))
    assert m.ops[-1]["first_name"] == "Ana" and m.ops[-1]["surname"] == "Prieto Gil"
    assert T.Quarantine().mutate(SimpleNamespace(tree=SimpleNamespace(handles={"Person": {"h1": people["h1"]}}), ops=[])) is None


def test_quarantine_still_flags_a_new_person_with_the_name_of_one_the_list_merges_away(tmp_path):
    """The rule reads the snapshot: a loser of merge_person in the same list is still 'known'. Say so with allow_namesake or link instead."""
    f = tmp_path / "merge-then-add.jsonl"
    f.write_text(json.dumps({"op": "merge_person", "key": "q-m", "ruling": "R-9", "winner": "I2", "loser": "I1"}) + "\n"
                 + json.dumps({"op": "add_person", "key": "q-again", "ruling": "R-9", "first_name": "Ana",
                               "surname": "Prieto Gil"}) + "\n")
    code, codes, _ = lint(str(f), "quarantine")
    assert code == 1 and codes == {"quarantine-namesake": ["q-again"]}


def test_keys_same_content_in_one_list_does_not_hide_a_conflict_in_another(tmp_path):
    op = {"op": "add_note", "key": "note", "text": "First", "attach": [{"person": "I1"}]}
    (tmp_path / "a.jsonl").write_text(json.dumps(op))
    (tmp_path / "b.jsonl").write_text(json.dumps(dict(op, text="Second")))
    ctx = F.Context([dict(op, _line=1)], F.Tree.load(TREE), {"keys": {"open": str(tmp_path)}})
    assert [f.code for f in T.Keys().check(ctx)] == ["keys-reused"]


def test_birth_counts_structured_primary_roles_and_ignores_new_witnesses():
    tree = F.Tree.load(TREE)
    p = tree.handles["Person"][tree.gids["Person"]["I1"]]
    for ref in p["event_ref_list"]:
        ref["role"] = {"string": "Primary"}
    ops = [{"op": "add_event", "key": role, "type": "Birth", "role": role, "person": "I1", "_line": i}
           for i, role in enumerate(("Witness", "Primary"), 1)]
    findings = T.Birth().check(F.Context(ops, tree, {}))
    assert [f.key for f in findings] == ["Primary"]


@pytest.mark.parametrize("op,code", [
    ({"op": "unlink_spouse", "spouse": "I10", "family": "F1"}, "protect-link"),
    ({"op": "repair_child_backlink", "child": "I10", "family": "F1"}, "protect-link"),
    ({"op": "unlink_event", "event": "E101", "from": {"person": "I10"}}, "protect-event"),
    ({"op": "move_event", "event": "E101", "from": {"person": "I10"}, "to": {"person": "I1"}}, "protect-event"),
])
def test_protect_checks_original_owner_and_family_links(op, code):
    ctx = F.Context([dict(op, key="edit", _line=1)], F.Tree.load(TREE), {"protect": {"ids": ["I10"]}})
    assert [f.code for f in T.Protect().check(ctx)] == [code]


def test_unlink_spouse_names_the_person_and_creates_a_note():
    op = {"op": "unlink_spouse", "family": "F1", "spouse": "I10", "reason": "Wrong family"}
    assert set(F.refs(op)) == {("Person", "I10"), ("Family", "F1")}
    assert F.creates(op)


def test_the_fixture_tree_is_what_its_generator_writes():
    # tree.json is generated: a rename made only in the JSON is undone by the next `python3 make_tree.py`
    import importlib.util
    spec = importlib.util.spec_from_file_location("make_tree", os.path.join(FIX, "make_tree.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    with open(TREE, encoding="utf-8") as fh:
        assert json.dumps(mod.build(), ensure_ascii=False, indent=1, sort_keys=True) + "\n" == fh.read()


def _tree_with(tmp_path, *people):
    """The fixture tree plus people an earlier run made: each gets the handle gwt-apply gives its key."""
    from gwt_apply.ops import stable_handle
    with open(TREE, encoding="utf-8") as fh:
        data = json.load(fh)
    for i, (key, first, surname) in enumerate(people):
        data["objects"]["people"].append({
            "handle": stable_handle(key), "gramps_id": f"I{20 + i}", "gender": 0, "event_ref_list": [],
            "family_list": [], "parent_family_list": [], "person_ref_list": [], "tag_list": [], "note_list": [],
            "primary_name": {"first_name": first, "surname_list": [{"surname": surname, "primary": True}]}})
    path = tmp_path / "tree.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return str(path)


def _lint_tree(list_path, tree, rule):
    import io
    from contextlib import redirect_stdout
    out = io.StringIO()
    with redirect_stdout(out):
        code = cli.main([list_path, "--snapshot", tree, "--rules", rule, "--json", "--config", CONFIG])
    res = json.loads(out.getvalue())["rules"][0]
    codes = {}
    for f in res["findings"]:
        codes.setdefault(f["code"], []).append(f.get("key", ""))
    return code, codes


def test_quarantine_does_not_flag_the_person_a_partial_apply_already_made(tmp_path):
    finding = os.path.join(FIX, "quarantine-finding.jsonl")
    _, codes = _lint_tree(finding, _tree_with(tmp_path, ("q-ana", "Ana", "Prieto Gil")), "quarantine")
    assert "q-ana" not in codes.get("quarantine-namesake", []), codes
    assert codes.get("quarantine-couple") == ["q-f1"]  # the rest of the list is still judged
    # the same key on someone else is not that retry: it is still a namesake
    _, codes = _lint_tree(finding, _tree_with(tmp_path, ("q-ana", "Otra", "Persona")), "quarantine")
    assert "q-ana" in codes.get("quarantine-namesake", []), codes


def test_quarantine_reads_namesake_of_by_a_key_an_earlier_list_made(tmp_path):
    f = tmp_path / "later.jsonl"
    f.write_text(json.dumps({"op": "add_person", "key": "q-luis-3", "ruling": "R-9", "first_name": "Bruno",
                             "surname": "Quarvo", "allow_namesake": True, "namesake_reason": "Another man.",
                             "namesake_of": ["key:old-person"]}) + "\n", encoding="utf-8")
    code, codes = _lint_tree(str(f), _tree_with(tmp_path, ("old-person", "Bruno", "Quarvo")), "quarantine")
    assert code == 0 and codes == {}, codes


def _birth_codes(tmp_path, ops):
    f = tmp_path / "births.jsonl"
    f.write_text("\n".join(json.dumps({"ruling": "R-9", **o}) for o in ops) + "\n", encoding="utf-8")
    return lint(str(f), "birth")[1]


def test_birth_is_not_second_when_gwt_apply_reuses_the_existing_one(tmp_path):
    # E11 is I1's Birth, 1900-05-01 at P1: the same type and date is reused, not added
    same = {"op": "add_event", "key": "b-again", "type": "Birth", "person": "I1", "date": "1900-05-01", "place": "P1"}
    assert _birth_codes(tmp_path, [same]) == {}
    assert _birth_codes(tmp_path, [dict(same, date="1901-05-01")]) == {"birth-second": ["b-again"]}


def test_birth_made_by_an_earlier_run_of_the_list_is_not_second(tmp_path):
    from gwt_apply.ops import stable_handle
    with open(TREE, encoding="utf-8") as fh:
        data = json.load(fh)
    h = stable_handle("b-made")
    # made by the key, then its date corrected by hand: gwt-apply still finds it by the key and skips the op
    data["objects"]["events"].append({"handle": h, "gramps_id": "E900", "type": "Birth", "date": T.read_date("1902"),
                                      "place": "hP1"})
    next(p for p in data["objects"]["people"] if p["gramps_id"] == "I1")["event_ref_list"].append(
        {"ref": h, "role": "Primary"})
    tree = tmp_path / "tree.json"
    tree.write_text(json.dumps(data), encoding="utf-8")
    f = tmp_path / "rerun.jsonl"
    f.write_text(json.dumps({"op": "add_event", "key": "b-made", "ruling": "R-9", "type": "Birth", "person": "I1",
                             "date": "1901"}) + "\n", encoding="utf-8")
    assert _lint_tree(str(f), str(tree), "birth") == (0, {})


def test_birth_after_the_list_unlinks_the_old_one_is_the_only_birth(tmp_path):
    new = {"op": "add_event", "key": "b-right", "type": "Birth", "person": "I1", "date": "1899-02-03"}
    for removal in ({"op": "unlink_event", "key": "u-e11", "event": "E11", "from": {"person": "I1"}},
                    {"op": "move_event", "key": "m-e11", "event": "E11", "from": {"person": "I1"}, "to": {"person": "I4"}},
                    {"op": "delete", "key": "d-e11", "object": {"event": "E11"}, "expect_unreferenced": True}):
        assert _birth_codes(tmp_path, [removal, new]) == {}, removal["op"]
        assert _birth_codes(tmp_path, [new, removal]) == {"birth-second": ["b-right"]}, removal["op"]
