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


class HistoryServer:
    """Answers the history as Gramps Web API 3.26 and 3.27 do: `page` turns paging on, a size below 1 is refused."""

    def __init__(self, rows):
        self.rows, self.calls, self.sent = rows, [], 0

    def get(self, path, params):
        assert path == "/transactions/history/"
        self.calls.append(params)
        assert params.get("page", 1) >= 1 and params.get("pagesize", 1) >= 1, "HTTP 422"
        rows = sorted(self.rows, key=lambda r: r["id"], reverse=params.get("sort") == "-id")
        if "page" in params:
            size = params.get("pagesize", 20)
            rows = rows[(params["page"] - 1) * size:params["page"] * size]
        self.sent += len(rows)
        return {}, rows


def _transactions(n):
    return [{"id": i, "timestamp": 1000.0 + i, "description": f"Edit {i}", "changes": [i]} for i in range(1, n + 1)]


def test_history_asks_for_one_page_of_the_newest_rows_only():
    c = HistoryServer(_transactions(50))
    assert [r["id"] for r in server.history(c, 3)] == [50, 49, 48]
    assert c.calls == [{"page": 1, "pagesize": 3, "sort": "-id"}]
    assert c.sent == 3  # not the 50 of the whole history


def test_history_limit_reaches_past_the_default_page_of_the_server():
    c = HistoryServer(_transactions(50))
    assert [r["id"] for r in server.history(c, 30)] == list(range(50, 20, -1))
    assert len(server.history(c)) == 20
    assert len(server.history(c, 80)) == 50


def test_history_of_a_server_that_ignores_paging_and_sort_is_the_same():
    rows = _transactions(50)
    ignores = Fake({"/transactions/history/": rows})
    assert server.history(ignores, 3) == server.history(HistoryServer(rows), 3)
    shuffled = Fake({"/transactions/history/": [rows[4], rows[49], rows[0], rows[48]]})
    assert [r["id"] for r in server.history(shuffled, 3)] == [50, 49, 5]


def test_history_puts_the_higher_id_first_when_two_transactions_share_a_time():
    rows = [{"id": i, "timestamp": 5.0} for i in (1, 2, 3)]
    for c in (Fake({"/transactions/history/": rows}), HistoryServer(rows)):
        assert [r["id"] for r in server.history(c, 2)] == [3, 2]


def test_history_limit_below_1_never_asks_for_a_page_the_server_refuses():
    c = HistoryServer(_transactions(5))
    assert server.history(c, 0) == []
    assert [r["id"] for r in server.history(c, -2)] == [5, 4, 3]  # a slice, as before
    assert all("page" not in params and "pagesize" not in params for params in c.calls)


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


def test_only_boolean_living_answers_are_cached():
    for invalid in ({}, {"living": None}, {"living": "false"}, {"living": 1}):
        cache = {}
        c = Fake({"/living/a": invalid})
        result = server.living_diff(c, [{"handle": "a", "gramps_id": "I1"}], {}, answers=cache)
        assert result["unknown"] == ["I1"] and result["pending"] == 1
        assert not cache and result["agree"] == 0


def test_answers_require_a_day_and_boolean_values(tmp_path):
    import pytest
    from gwt_check.tree import BadInput
    for text in ('{"answers": {}}', '{"date": "bad", "answers": {}}',
                 '{"date": "2020-01-01", "answers": {"I1": "false"}}',
                 '{"date": "2020-01-01", "answers": {"": false}}'):
        with pytest.raises(BadInput, match="must be an object"):
            _read(tmp_path, text)


def test_failed_save_keeps_previous_batch(tmp_path, monkeypatch):
    import pytest
    from gwt_check import cli
    from gwt_check.tree import BadInput
    path = tmp_path / "answers.json"
    cli._write_answers(path, {"I1": False})

    def interrupted(*args):
        raise OSError("interrupted")

    monkeypatch.setattr(cli.json, "dump", interrupted)
    with pytest.raises(BadInput, match="cannot write"):
        cli._write_answers(path, {"I2": True})
    assert cli._read_answers(path) == {"I1": False}


def test_living_refuses_a_dump_from_another_tree(monkeypatch, tmp_path, capsys):
    import json
    from gwt_check import cli, selftest
    client = Fake({})
    client.tree = "synthetic-a"
    monkeypatch.setattr(cli, "_client", lambda args: client)
    path = tmp_path / "dump.json"
    path.write_text(json.dumps({"tree": "synthetic-b", "objects": selftest.clean_tree()}))
    assert cli.main(["server", "living", str(path)]) == 2
    assert not client.calls and "connected tree" in capsys.readouterr().err


def test_negative_limit_never_starts_a_server_request(monkeypatch):
    import pytest
    from gwt_check import cli
    monkeypatch.setattr(cli, "_client", lambda args: None)
    for args in (["server", "living", "missing"], ["server", "history"], ["timeline", "a"]):
        with pytest.raises(SystemExit) as stop:
            cli.main([*args, "--limit", "-1"])
        assert stop.value.code == 2


def test_search_with_a_zero_limit_asks_the_server_nothing():
    class Never:
        def get(self, path, params):
            raise AssertionError("no request for an empty page")
    assert server.search(Never(), "q", limit=0) == []


def test_a_zero_limit_search_needs_no_login(monkeypatch, capsys):
    import json

    from gwt_check import cli
    from gwt_check.tree import BadInput

    def no_settings(args):
        raise BadInput("missing settings: GWT_URL")

    monkeypatch.setattr(cli, "_client", no_settings)
    assert cli.main(["server", "search", "q", "--limit", "0"]) == 0
    assert json.loads(capsys.readouterr().out) == []
    assert cli.main(["server", "search", "q", "--limit", "1"]) == 2  # a real search still needs the login
