"""--summary: plain lines for a list, from invented ops."""
import io
import json
import os
from contextlib import redirect_stderr, redirect_stdout

from gwt_lint import cli

from gwt_lint.summary import summarize

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

OPS = [
    {"op": "add_person", "key": "a"}, {"op": "add_person", "key": "b"},
    {"op": "add_event", "key": "c"}, {"op": "link_child", "key": "d"},
    {"op": "update_event", "key": "e"},
]


def test_counts_and_plural_in_both_languages():
    assert summarize(OPS, "en") == ["Adds: 2 people, 1 event.", "Changes: 1 event.", "Links: 1 child.", "5 ops."]
    assert summarize(OPS, "es")[0] == "Añade: 2 personas, 1 evento."


def test_merges_and_removals_are_named_and_warned():
    ops = [{"op": "merge_person", "key": "m", "winner": "I0001", "loser": "I0002"},
           {"op": "delete", "key": "x", "target": "E0009"}]
    lines = summarize(ops, "en")
    assert "Merged: I0002 into I0001." in lines
    assert any(l.startswith("Removed: delete E0009") for l in lines)
    assert lines[-1].startswith("Check the removals and merges")
    assert not any(l.startswith("Check") for l in summarize(OPS, "en"))


def test_an_empty_list_and_an_unknown_op():
    assert summarize([], "en") == ["Nothing to do."]
    assert summarize([{"op": "frobnicate"}], "en")[0] == "Other: 1 frobnicate."


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = cli.main(argv)
    return code, out.getvalue(), err.getvalue()


def test_cli_summary_needs_only_the_list():
    path = os.path.join(ROOT, "examples", "changes-fixed.jsonl")
    code, out, _ = run(["--summary", path])
    assert code == 0 and out.splitlines()[0] == "Adds: 1 source, 2 people, 1 family, 1 event, 1 citation, 1 note."
    code, out, _ = run(["--summary", path, "--lang", "es", "--json"])
    assert code == 0 and json.loads(out)["summary"][0].startswith("Añade")
    code, _, err = run(["--summary"])
    assert code == 2 and "give a LIST" in err


def test_a_list_gwt_apply_would_refuse_is_not_summarised(tmp_path):
    path = tmp_path / "bad.jsonl"
    path.write_text(json.dumps({"op": "add_person", "key": "a"}), encoding="utf-8")
    code, out, err = run(["--summary", str(path)])
    assert code == 2 and not out and "would refuse" in err


def test_an_unknown_language_is_refused():
    code, _, err = run(["--summary", os.path.join(ROOT, "examples", "changes-fixed.jsonl"), "--lang", "fr"])
    assert code == 2 and "--lang is one of" in err


def test_summary_warns_about_each_removal_by_its_actual_reference():
    for op, ref in [({"op": "unlink_event", "event": "E1", "from": {"person": "I1"}}, "E1"),
                    ({"op": "unlink_spouse", "spouse": "I2", "family": "F1"}, "I2"),
                    ({"op": "delete_place", "place": "P1"}, "P1"),
                    ({"op": "delete", "object": {"note": "N1"}}, "N1")]:
        lines = summarize([op])
        assert lines[0].startswith("Removes:")
        assert ref in lines[1] and op["op"] in lines[1]
        assert lines[-1].startswith("Check the removals")


def test_attach_existing_is_named_by_the_object_it_attaches():
    ops = [{"op": "attach_existing", "key": "a", "object": {"note": "N1"}, "target": {"person": "I1"}},
           {"op": "attach_existing", "key": "b", "object": {"media": "O1"}, "target": {"person": "I1"}},
           {"op": "link_event", "key": "c"}]
    assert summarize(ops, "en")[0] == "Links: 1 note, 1 media item, 1 event."
    assert summarize(ops, "es")[0] == "Enlaza: 1 nota, 1 imagen, 1 evento."
