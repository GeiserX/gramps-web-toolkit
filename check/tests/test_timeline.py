"""The timeline report, against a fake client: invented data, no network."""
from gwt_check import timeline


class Fake:
    def get(self, path, params):
        self.seen = (path, params)
        return {}, [{"gramps_id": "E1", "type": "Birth", "role": "Primary", "date": "1850", "description": "private text",
                     "place": {"name": "x"}, "person": {"gramps_id": "I1", "name": "x"}}]


def test_rows_carry_ids_type_role_and_date_never_text():
    c = Fake()
    rows = timeline.timeline(c, ["h1", "h2"])
    assert rows == [{"person": "I1", "event": "E1", "type": "Birth", "role": "Primary", "date": "1850"}]
    assert c.seen == ("/timelines/people/", {"handles": "h1,h2", "page": 1, "pagesize": 200, "discard_empty": "false"})


def test_limit_caps_the_rows():
    class Many(Fake):
        def get(self, path, params):
            return {}, [{"gramps_id": f"E{i}", "person": {"gramps_id": "I1"}} for i in range(5)]
    assert len(timeline.timeline(Many(), ["h"], limit=2)) == 2


def test_timeline_turns_server_errors_into_exit_2(monkeypatch, capsys):
    from gwt_check import cli
    from gwt_check.client import ApiError

    class Down:
        def get(self, path, params):
            raise ApiError("HTTP 404")

    monkeypatch.setattr(cli, "_client", lambda args: Down())
    assert cli.main(["timeline", "a"]) == 2
    assert "HTTP 404" in capsys.readouterr().err


def test_a_zero_limit_asks_the_server_nothing():
    class Never:
        def get(self, path, params):
            raise AssertionError("no request for an empty page")
    assert timeline.timeline(Never(), ["h"], limit=0) == []


def test_a_zero_limit_timeline_needs_no_login(monkeypatch, capsys):
    import json

    from gwt_check import cli
    from gwt_check.tree import BadInput

    def no_settings(args):
        raise BadInput("missing settings: GWT_URL")

    monkeypatch.setattr(cli, "_client", no_settings)
    assert cli.main(["timeline", "a", "--limit", "0"]) == 0
    assert json.loads(capsys.readouterr().out) == []
    assert cli.main(["timeline", "a", "--limit", "1"]) == 2  # a real timeline still needs the login
