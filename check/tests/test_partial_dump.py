"""gwt-check dump --only/--since: a partial dump. Every id and year is invented."""
import json

from gwt_check.cli import main


def full():
    person = lambda h, pid, parents, fams, events=(), change=10: {  # noqa: E731
        "handle": h, "gramps_id": pid, "change": change, "parent_family_list": parents, "family_list": fams,
        "event_ref_list": [{"ref": e} for e in events]}
    objects = {t: [] for t in ("people", "families", "events", "places", "citations", "sources", "media", "notes",
                               "repositories", "tags")}
    objects["people"] = [person("pa", "I1", [], ["f1"]), person("ch", "I2", ["f1"], ["f2"], ["e1"]),
                         person("gc", "I3", ["f2"], []), person("x", "I4", [], [], change=2_000_000_000)]
    objects["families"] = [{"handle": "f1", "gramps_id": "F1", "father_handle": "pa", "mother_handle": None,
                            "child_ref_list": [{"ref": "ch"}]},
                           {"handle": "f2", "gramps_id": "F2", "father_handle": "ch", "mother_handle": None,
                            "child_ref_list": [{"ref": "gc"}]}]
    objects["events"] = [{"handle": "e1", "gramps_id": "E1", "citation_list": ["c1"]},
                         {"handle": "e2", "gramps_id": "E2", "citation_list": []}]
    objects["citations"] = [{"handle": "c1", "gramps_id": "C1", "source_handle": "s1"}]
    objects["sources"] = [{"handle": "s1", "gramps_id": "S1"}]
    return {"objects": objects}


def cut(tmp_path, *flags):
    src, out = tmp_path / "full.json", tmp_path / "part.json"
    src.write_text(json.dumps(full()))
    code = main(["dump", str(out), "--input", str(src), *flags])
    data = json.loads(out.read_text()) if out.exists() else None
    return code, data, out


def ids(data, kind):
    return sorted(o["gramps_id"] for o in data["objects"][kind])


def test_only_takes_the_family_and_what_it_cites(tmp_path):
    code, data, _ = cut(tmp_path, "--only", "I1")
    assert code == 0
    assert ids(data, "people") == ["I1", "I2"]          # not the grandchild: members' other families stay out
    assert ids(data, "families") == ["F1"]
    assert (ids(data, "events"), ids(data, "citations"), ids(data, "sources")) == (["E1"], ["C1"], ["S1"])
    assert data["partial"] == {"only": ["I1"], "since": None}


def test_since_takes_what_changed(tmp_path):
    _, data, _ = cut(tmp_path, "--since", "2020-01-01")
    assert ids(data, "people") == ["I4"]


def test_check_refuses_a_partial_dump(tmp_path, capsys):
    _, _, out = cut(tmp_path, "--only", "I1")
    assert main(["check", str(out)]) == 2
    assert "partial dump" in capsys.readouterr().err


def test_bad_requests_exit_2(tmp_path):
    for flags in (["--only", "I99"], ["--since", "ayer"], []):
        assert cut(tmp_path, *flags)[0] == 2
