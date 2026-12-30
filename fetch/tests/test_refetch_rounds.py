"""refetch rounds: a second pass over the views that stayed refused, with a cap on each pass and a wait."""
import json

import pytest

from gwt_fetch import cli, refetch

PIL = pytest.importorskip("PIL")
from PIL import Image  # noqa: E402

REFUSAL = b"<html>429 Too Many Requests</html>"


class Answer:
    def __init__(self, body):
        self.content = body


class Source:
    """A source that answers a URL with the next body it was given, and keeps the last one for ever."""

    def __init__(self, answers):
        self.answers = {url: list(bodies) for url, bodies in answers.items()}
        self.asked = []

    def get(self, url):
        self.asked.append(url)
        queue = self.answers[url]
        return Answer(queue.pop(0) if len(queue) > 1 else queue[0])


def _view(tmp_path, name="ok.png", size=(600, 800)):
    path = tmp_path / name
    Image.new("RGB", size, "white").save(path)
    return path.read_bytes()


def _folder(tmp_path, files, urls):
    folder = tmp_path / "reg"
    folder.mkdir()
    rows = ["label\tfile\timage_url"]
    for name, body in files.items():
        (folder / name).write_bytes(body)
        rows.append(f"{name}\t{name}\t{urls.get(name, '')}")
    (folder / "manifest.tsv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    return folder


def test_a_second_round_asks_the_view_that_stayed_refused(tmp_path):
    view = _view(tmp_path)
    folder = _folder(tmp_path, {"0001.jpg": REFUSAL}, {"0001.jpg": "https://x/1"})
    source = Source({"https://x/1": [REFUSAL, view]})
    rows = refetch.refetch(folder, source, apply=True, max_views=5, rounds=2)
    assert len(source.asked) == 2  # una vez por vuelta
    assert rows[0]["outcome"] == "fetched" and rows[0]["round"] == "2"
    assert (folder / "0001.jpg").read_bytes() == view


def test_one_round_asks_once_and_says_the_view_is_still_refused(tmp_path):
    folder = _folder(tmp_path, {"0001.jpg": REFUSAL}, {"0001.jpg": "https://x/1"})
    source = Source({"https://x/1": [REFUSAL]})
    rows = refetch.refetch(folder, source, apply=True, max_views=5, rounds=1)
    assert len(source.asked) == 1
    assert rows[0]["outcome"] == "still refused after 1 round(s): the file was left as it was"
    assert (folder / "0001.jpg").read_bytes() == REFUSAL


def test_the_cap_is_one_pass_and_the_rest_waits_for_the_next_run(tmp_path):
    files = {f"000{i}.jpg": REFUSAL for i in range(1, 5)}
    urls = {name: f"https://x/{name}" for name in files}
    folder = _folder(tmp_path, files, urls)
    source = Source({url: [REFUSAL] for url in urls.values()})
    rows = refetch.refetch(folder, source, apply=True, max_views=2, rounds=2)
    assert len(source.asked) == 4  # dos por vuelta, no cuatro en la primera
    outcomes = {row["file"]: row["outcome"] for row in rows}
    assert outcomes["0001.jpg"].startswith("still refused after 2 round(s)")
    assert outcomes["0002.jpg"].startswith("still refused after 2 round(s)")
    assert outcomes["0003.jpg"] == "left for the next run (cap reached)"
    assert outcomes["0004.jpg"] == "left for the next run (cap reached)"


def test_the_round_wait_falls_between_two_rounds_only(tmp_path, monkeypatch):
    slept = []
    monkeypatch.setattr(refetch.time, "sleep", lambda seconds: slept.append(seconds))
    folder = _folder(tmp_path, {"0001.jpg": REFUSAL}, {"0001.jpg": "https://x/1"})
    source = Source({"https://x/1": [REFUSAL]})
    refetch.refetch(folder, source, apply=True, max_views=5, rounds=3, wait=0.0, round_wait=5.0)
    assert slept == [5.0, 5.0]  # tres vueltas, dos esperas


def test_the_wait_between_two_requests_is_still_the_old_one(tmp_path, monkeypatch):
    slept = []
    monkeypatch.setattr(refetch.time, "sleep", lambda seconds: slept.append(seconds))
    files = {"0001.jpg": REFUSAL, "0002.jpg": REFUSAL}
    urls = {name: f"https://x/{name}" for name in files}
    folder = _folder(tmp_path, files, urls)
    source = Source({url: [REFUSAL] for url in urls.values()})
    refetch.refetch(folder, source, apply=True, max_views=5, rounds=1, wait=2.0, round_wait=5.0)
    assert slept == [2.0]  # una sola vuelta: solo la espera entre las dos peticiones


def test_the_command_asks_twice_and_reports_the_round_it_used(tmp_path, capsys):
    view = _view(tmp_path)
    folder = _folder(tmp_path, {"0001.jpg": REFUSAL}, {"0001.jpg": "https://x/1"})
    source = Source({"https://x/1": [REFUSAL, view]})
    args = type("A", (), {"folder": str(folder), "max": 5, "wait": 0.0, "apply": True, "json": True,
                          "rounds": 2, "round_wait": 0.0})()
    assert refetch.run(args, source) == 0
    said = capsys.readouterr()
    data = json.loads(said.out)
    assert data[0]["round"] == "2" and data[0]["outcome"] == "fetched"
    assert "1 fetched" in said.err and "2 round(s)" in said.err


def test_the_table_carries_the_round_column(tmp_path, capsys):
    folder = _folder(tmp_path, {"0001.jpg": REFUSAL}, {"0001.jpg": "https://x/1"})
    source = Source({"https://x/1": [REFUSAL]})
    args = type("A", (), {"folder": str(folder), "max": 5, "wait": 0.0, "apply": False, "json": False,
                          "rounds": 1, "round_wait": 0.0})()
    assert refetch.run(args, source) == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].split("\t") == refetch.COLUMNS == ["file", "url", "round", "outcome"]
    assert lines[1].split("\t")[2] == "1"


def test_the_cli_takes_the_rounds(tmp_path, monkeypatch):
    from gwt_fetch import net

    view = _view(tmp_path)
    folder = _folder(tmp_path, {"0001.jpg": REFUSAL}, {"0001.jpg": "https://x/0001.jpg"})
    source = Source({"https://x/0001.jpg": [REFUSAL, view]})

    class Stub:
        def __init__(self, delay=1.0, **kw):
            seen["delay"] = delay

        def get(self, url):
            return source.get(url)

    seen = {}
    monkeypatch.setattr(net, "Client", Stub)
    assert cli.main(["refetch", "--folder", str(folder), "--apply", "--wait", "0",
                     "--rounds", "2", "--round-wait", "0"]) == 0
    assert len(source.asked) == 2 and (folder / "0001.jpg").read_bytes() == view
    assert seen["delay"] == 0.0  # la espera la pone el bucle, no el cliente
