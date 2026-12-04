"""The server helpers, against a fake client: invented people, no network."""
from gwt_check import server


class Fake:
    def __init__(self, answers):
        self.answers, self.calls = answers, []

    def get(self, path, params):
        self.calls.append((path, params))
        return {}, self.answers[path]


def test_history_is_newest_first_and_keeps_no_contents():
    rows = [{"id": 1, "timestamp": 1, "description": "old", "changes": [1]},
            {"id": 7, "timestamp": 9, "description": "Edit person", "changes": [1, 2], "connection": {"user": "u"}, "obj": {"x": 1}}]
    c = Fake({"/transactions/history/": rows})
    assert server.history(c, 1) == [{"id": 7, "timestamp": 9, "description": "Edit person", "user": "u", "changes": 2}]


def test_can_undo_only_asks():
    c = Fake({"/transactions/history/7/undo": {"conflicts": []}})
    assert server.can_undo(c, 7) == {"conflicts": []}
    assert [p for p, _ in c.calls] == ["/transactions/history/7/undo"]


def test_relation_single_and_all():
    c = Fake({"/relations/a/b": {"relationship_string": "father"},
              "/relations/a/b/all": [{"relationship_string": "father"}, {"relationship_string": "uncle"}]})
    assert server.relation(c, "a", "b") == "father"
    assert server.relation(c, "a", "b", all_paths=True) == ["father", "uncle"]
    assert server.relation(Fake({"/relations/a/c/all": [{}]}), "a", "c", all_paths=True) == []


def test_search_returns_no_text():
    c = Fake({"/search/": [{"object_type": "note", "object": {"handle": "h", "gramps_id": "N1", "text": "x"}, "score": 3}]})
    assert server.search(c, "q") == [{"type": "note", "handle": "h", "gramps_id": "N1", "score": 3}]


def test_living_diff_finds_the_server_only_case():
    people = [{"handle": "a", "gramps_id": "I1", "event_ref_list": []},
              {"handle": "b", "gramps_id": "I2", "event_ref_list": [{"ref": "d", "role": "Primary"}]}]
    events = {"d": {"type": "Death", "date": {"dateval": [0, 0, 1900, False]}}}
    c = Fake({"/living/a": {"living": True}, "/living/b": {"living": True}})
    r = server.living_diff(c, people, events, year=2026, workers=1)
    assert r["server_only"] == ["I2"] and r["agree"] == 1  # I1: undated, both say alive; I2: dead in 1900


def test_living_diff_asks_only_who_the_cache_lacks_and_reports_asked_and_pending():
    people = [{"handle": "a", "gramps_id": "I1", "event_ref_list": []},
              {"handle": "b", "gramps_id": "I2", "event_ref_list": []},
              {"handle": "c", "gramps_id": "I3", "event_ref_list": []}]
    cache = {"I2": True}
    c = Fake({"/living/a": {"living": True}, "/living/c": {"living": False}})
    r = server.living_diff(c, people, {}, year=2026, workers=1, answers=cache, limit=1)
    assert r["asked"] == 1 and r["pending"] == 1
    assert len(c.calls) == 1
    assert cache == {"I2": True, "I1": True}  # the new answer is merged into the caller's cache
    r = server.living_diff(c, people, {}, year=2026, workers=1, answers=cache)
    assert r["asked"] == 1 and r["pending"] == 0 and cache["I3"] is False


def test_cli_turns_a_server_error_into_a_message_and_exit_2(monkeypatch, capsys):
    from gwt_check import cli
    from gwt_check.client import ApiError

    class Down:
        def get(self, path, params):
            raise ApiError("GET /relations/a/b: HTTP 404")
    monkeypatch.setattr(cli, "_client", lambda args: Down())
    assert cli.main(["server", "relation", "a", "b"]) == 2
    assert "HTTP 404" in capsys.readouterr().err


def _read(tmp_path, text):
    from gwt_check import cli
    f = tmp_path / "answers.json"
    f.write_text(text, encoding="utf-8")
    return cli._read_answers(str(f))


def test_answers_file_that_is_not_json_is_a_bad_input(tmp_path):
    import pytest
    from gwt_check.tree import BadInput
    with pytest.raises(BadInput, match="not readable JSON"):
        _read(tmp_path, "{bad")


def test_answers_file_that_is_a_list_or_has_no_answers_object_is_a_bad_input(tmp_path):
    import pytest
    from gwt_check.tree import BadInput
    for text in ("[1, 2]", '{"I1": true}', '{"date": "2026-12-04", "answers": [1]}'):
        with pytest.raises(BadInput, match="must be an object"):
            _read(tmp_path, text)


def test_answers_file_of_another_day_warns_and_is_still_read(tmp_path, capsys):
    got = _read(tmp_path, '{"date": "2020-01-01", "answers": {"I1": true}}')
    assert got == {"I1": True}
    assert "started on 2020-01-01" in capsys.readouterr().err


def test_answers_file_of_today_does_not_warn_and_is_written_back_with_its_date(tmp_path, capsys):
    import json
    import time
    from gwt_check import cli
    today = time.strftime("%Y-%m-%d")
    f = tmp_path / "a.json"
    f.write_text(json.dumps({"date": today, "answers": {"I1": True}}), encoding="utf-8")
    answers = cli._read_answers(str(f))
    assert capsys.readouterr().err == ""
    answers["I2"] = False
    cli._write_answers(str(f), answers)
    assert json.loads(f.read_text(encoding="utf-8")) == {"date": today, "answers": {"I1": True, "I2": False}}


def test_a_failed_person_is_not_cached_and_every_batch_is_saved():
    people = [{"handle": h, "gramps_id": g, "event_ref_list": []} for h, g in (("a", "I1"), ("b", "I2"), ("c", "I3"))]
    saves = []
    c = Fake({"/living/a": {"living": True}, "/living/c": {"living": False}})  # /living/b raises KeyError
    cache = {}
    r = server.living_diff(c, people, {}, year=2026, workers=1, answers=cache, batch=2,
                           on_batch=lambda: saves.append(dict(cache)))
    assert r["unknown"] == ["I2"] and "I2" not in cache and r["pending"] == 1
    assert saves == [{"I1": True}, {"I1": True, "I3": False}]
