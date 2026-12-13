"""Fixes from the second CodeRabbit review of PR 297: the lint judges keyed retries the way gwt-apply applies them."""
import json

from gwt_apply.ops import stable_handle
from gwt_lint import rules_tree as T
from test_rules_tree import TREE, _lint_tree


def _tree(tmp_path, family=None, event=None, link=True):
    """The fixture tree, plus a family (key, father, mother) or a Birth (key, person) an earlier run made."""
    with open(TREE, encoding="utf-8") as fh:
        data = json.load(fh)
    if family:
        key, father, mother = family
        data["objects"]["families"].append({"handle": stable_handle(key), "gramps_id": "F20", "father_handle": father,
                                            "mother_handle": mother, "child_ref_list": [], "event_ref_list": []})
    if event:
        key, gid = event
        h = stable_handle(key)
        data["objects"]["events"].append({"handle": h, "gramps_id": "E900", "type": "Birth",
                                          "date": T.read_date("1902")})
        if link:
            next(p for p in data["objects"]["people"] if p["gramps_id"] == gid)["event_ref_list"].append(
                {"ref": h, "role": "Primary"})
    path = tmp_path / "tree.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return str(path)


def _list(tmp_path, *ops):
    f = tmp_path / "list.jsonl"
    f.write_text("\n".join(json.dumps({"ruling": "R-9", **o}) for o in ops) + "\n", encoding="utf-8")
    return str(f)


def test_a_family_an_earlier_run_of_the_list_made_is_not_its_own_duplicate(tmp_path):
    op = {"op": "add_family", "key": "f-made", "father": "I11", "mother": "I6"}
    tree = _tree(tmp_path, family=("f-made", "hI2", "hI3"))  # F1 is I2 + I3 already; the made one is F20
    assert _lint_tree(_list(tmp_path, dict(op, father="I2", mother="I3")), tree, "quarantine") == (0, {})
    # another key for the same couple is still a duplicate of both
    code, codes = _lint_tree(_list(tmp_path, dict(op, key="f-other", father="I2", mother="I3")), tree, "quarantine")
    assert codes == {"quarantine-couple": ["f-other"]}, codes


def test_new_couple_of_reads_a_family_an_earlier_list_made_by_its_key(tmp_path):
    tree = _tree(tmp_path, family=("old-family", "hI11", "hI6"))  # F3 is I11 + I6 too
    op = {"op": "add_family", "key": "f-new", "father": "I11", "mother": "I6", "allow_new_couple": True,
          "new_couple_reason": "A second marriage.", "new_couple_of": ["key:old-family"]}
    assert _lint_tree(_list(tmp_path, op), tree, "quarantine") == (0, {})
    code, codes = _lint_tree(_list(tmp_path, dict(op, new_couple_of=["key:no-such-family"])), tree, "quarantine")
    assert codes == {"quarantine-couple-incomplete": ["f-new"]}, codes


def test_a_stored_birth_the_person_does_not_link_yet_counts_as_a_second_birth(tmp_path):
    op = {"op": "add_event", "key": "b-made", "type": "Birth", "person": "I1", "date": "1902"}
    assert _lint_tree(_list(tmp_path, op), _tree(tmp_path, event=("b-made", "I1")), "birth") == (0, {})
    code, codes = _lint_tree(_list(tmp_path, op), _tree(tmp_path, event=("b-made", "I1"), link=False), "birth")
    assert codes == {"birth-second": ["b-made"]}, codes
    # same date as I1's Birth: gwt-apply links the stored event as it is, so that is still a second Birth
    same = dict(op, date="1900-05-01", place="P1")
    code, codes = _lint_tree(_list(tmp_path, same), _tree(tmp_path, event=("b-made", "I1"), link=False), "birth")
    assert codes == {"birth-second": ["b-made"]}, codes


def test_the_birth_mutant_fires_when_the_first_birth_has_no_date(tmp_path):
    import io
    from contextlib import redirect_stdout
    from gwt_lint import cli
    from test_rules_tree import CONFIG
    with open(TREE, encoding="utf-8") as fh:
        data = json.load(fh)
    for e in data["objects"]["events"]:
        if e["type"] == "Birth":
            e["date"] = T.read_date(None)
    tree = tmp_path / "tree.json"
    tree.write_text(json.dumps(data), encoding="utf-8")
    out = io.StringIO()
    with redirect_stdout(out):
        code = cli.main([_list(tmp_path, {"op": "add_tag", "key": "t", "name": "x", "target": {"person": "I1"}}),
                         "--snapshot", str(tree), "--rules", "birth", "--prove", "--config", CONFIG])
    assert code == 0, out.getvalue()
