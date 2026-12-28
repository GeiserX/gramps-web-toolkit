import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "apply"))
from gwt_apply.ops import validate
from gwt_check import bulk, cli
from gwt_check.tree import BadInput, load

TYPES = ("people", "families", "events", "places", "sources", "citations", "repositories", "media", "notes", "tags")


def dump(tmp_path, **objects):
    path = tmp_path / "d.json"
    path.write_text(json.dumps({"objects": {t: objects.get(t, []) for t in TYPES}}))
    return str(path)


def tagged(tmp_path):
    return dump(tmp_path, tags=[{"handle": "a", "name": "tanda-1"}, {"handle": "b", "name": "tanda-2"},
                                {"handle": "c", "name": "lote"}],
                people=[{"handle": "p", "gramps_id": "I1", "tag_list": ["a", "b"]}],
                notes=[{"handle": "n", "gramps_id": "N1", "tag_list": ["b", "c"]}])


def event(gid, year, modifier=0, quality=0, citations=(), month=0, day=0):
    return {"handle": gid, "gramps_id": gid, "type": "Birth", "citation_list": list(citations),
            "date": {"calendar": 0, "modifier": modifier, "quality": quality, "dateval": [day, month, year, False]}}


def test_merge_tags_every_object_once_and_deletes_the_old_tags(tmp_path):
    ops, trace = bulk.tag_changes(load(tagged(tmp_path)), ["tanda-1", "tanda-2", "lote"], "lote", "DEMO")
    assert not validate(ops), validate(ops)
    assert [(o["op"], o["name"]) for o in ops if o.get("target") == {"person": "I1"}] == [
        ("add_tag", "lote"), ("remove_tag", "tanda-1"), ("remove_tag", "tanda-2")]
    assert [o["op"] for o in ops if o.get("target") == {"note": "N1"}] == ["remove_tag"]
    assert [o["name"] for o in ops if o["op"] == "delete_tag"] == ["tanda-1", "tanda-2"]
    assert ("tanda-1", "lote", "person", "I1") in trace


def test_a_tag_the_dump_lacks_stops_everything(tmp_path):
    with pytest.raises(BadInput):
        bulk.tag_changes(load(tagged(tmp_path)), ["tanda-1", "typo"], None, "DEMO")


def test_the_command_writes_the_list_and_trace_and_never_overwrites(tmp_path, capsys):
    names, out, trace = tmp_path / "names", tmp_path / "out.jsonl", tmp_path / "trace.tsv"
    names.write_text("tanda-1\n")
    args = ["tags", "delete", tagged(tmp_path), "--from", str(names), "--out", str(out), "--trace", str(trace),
            "--ruling", "DEMO"]
    assert cli.main(args) == 0
    assert [json.loads(x)["op"] for x in out.read_text().splitlines()] == ["remove_tag", "delete_tag"]
    assert trace.read_text().splitlines()[1] == "tanda-1\t\tperson\tI1"
    assert cli.main(args) == 2
    assert cli.main(["tags", "merge", args[2], "--from", str(names), "--out", str(out), "--ruling", "DEMO"]) == 2
    capsys.readouterr()
    assert cli.main(["tags", "list", args[2]]) == 0
    assert "1\ttanda-1" in capsys.readouterr().out


def test_uncited_lists_dated_events_and_marks_only_what_it_can_write_back(tmp_path):
    path = dump(tmp_path, events=[event("E1", 1800, modifier=3), event("E2", 1801, quality=1),
                                  event("E3", 1802, citations=["c"]), event("E4", 0),
                                  event("E5", 1803, month=2, day=3)])
    rows = bulk.uncited(load(path))
    assert [(r["event"], r["date"], r["markable"]) for r in rows] == [
        ("E1", "about 1800", True), ("E2", "1801", False), ("E5", "1803-02-03", True)]
    ops = bulk.estimate_changes(rows, "Fecha estimada; origen DEMO.", "DEMO")
    assert not validate(ops), validate(ops)
    assert [o["set"]["date"] for o in ops if o["op"] == "update_event"] == ["estimated about 1800",
                                                                          "estimated 1803-02-03"]


def test_marking_needs_a_note(tmp_path, capsys):
    path = dump(tmp_path, events=[event("E1", 1800)])
    out = tmp_path / "o.jsonl"
    assert cli.main(["uncited", path, "--mark-estimated", str(out), "--ruling", "DEMO"]) == 2
    assert not out.exists()
    assert cli.main(["uncited", path, "--mark-estimated", str(out), "--note", "DEMO", "--ruling", "DEMO"]) == 0
    assert len(out.read_text().splitlines()) == 2
