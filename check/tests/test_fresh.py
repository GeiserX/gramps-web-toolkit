import json

from gwt_check import cli, server


def dump(tmp_path, read_started):
    path = tmp_path / "d.json"
    path.write_text(json.dumps({"tree": "t", "read_started": read_started, "objects": {t: [] for t in ("people", "families", "events", "places", "sources", "citations", "repositories", "media", "notes", "tags")}}))
    return str(path)


class Fake:
    tree = "t"

    def __init__(self, stamps):
        self.stamps = stamps

    def get(self, path, params):
        return {}, [{"id": n, "timestamp": s} for n, s in enumerate(self.stamps, 1)]


def test_newer_write_is_the_latest_transaction_after_the_read():
    assert server.newer_write(Fake([100, 300]), 200)["id"] == 2
    assert server.newer_write(Fake([100]), 200) is None


def test_check_says_the_date_of_the_dump(tmp_path, capsys):
    cli.main(["check", dump(tmp_path, 1000)])
    assert "gwt-check: dump read 1970-01-01" in capsys.readouterr().err


def test_fresh_refuses_a_dump_older_than_the_last_write(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(cli, "_client", lambda args: Fake([2000]))
    assert cli.main(["check", dump(tmp_path, 1000), "--fresh"]) == 2
    out = capsys.readouterr()
    assert "written after this dump was read (transaction 1" in out.err
    assert out.out == ""


def test_fresh_accepts_a_dump_read_after_the_last_write(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(cli, "_client", lambda args: Fake([500]))
    assert cli.main(["check", dump(tmp_path, 1000), "--fresh"]) == 0


def test_fresh_without_a_dump_is_refused(capsys):
    assert cli.main(["check", "--fresh"]) == 2
    assert "--fresh checks a saved dump" in capsys.readouterr().err
