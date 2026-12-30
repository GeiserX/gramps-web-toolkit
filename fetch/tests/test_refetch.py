"""refetch: ask again for a refused view, never write a refusal over a view, and stop at the cap."""
import json

import pytest

from gwt_fetch import cli, refetch

PIL = pytest.importorskip("PIL")
from PIL import Image  # noqa: E402


class Answer:
    def __init__(self, body):
        self.content = body


class Fake:
    """A source that answers with what it was told to, and counts the requests."""

    def __init__(self, bodies):
        self.bodies = bodies
        self.asked = []

    def get(self, url):
        self.asked.append(url)
        return Answer(self.bodies[url])


def _view_bytes(tmp_path, name="ok.png", size=(600, 800)):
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


def test_a_refused_view_is_asked_again_and_written_when_a_view_arrives(tmp_path):
    view = _view_bytes(tmp_path)
    folder = _folder(tmp_path, {"0001.jpg": b"<html>403 Forbidden</html>"}, {"0001.jpg": "https://x/1"})
    client = Fake({"https://x/1": view})
    rows = refetch.refetch(folder, client, apply=True, max_views=5)
    assert rows[0]["outcome"] == "fetched"
    assert (folder / "0001.jpg").read_bytes() == view


def test_a_refusal_is_never_written_over_the_file(tmp_path):
    folder = _folder(tmp_path, {"0001.jpg": b"<html>403 Forbidden</html>"}, {"0001.jpg": "https://x/1"})
    client = Fake({"https://x/1": b"<html>429 Too Many Requests</html>"})
    rows = refetch.refetch(folder, client, apply=True, max_views=5)
    assert rows[0]["outcome"].startswith("still refused")
    assert (folder / "0001.jpg").read_bytes() == b"<html>403 Forbidden</html>"


def test_a_dry_run_asks_and_writes_nothing(tmp_path):
    view = _view_bytes(tmp_path)
    folder = _folder(tmp_path, {"0001.jpg": b"403 Forbidden"}, {"0001.jpg": "https://x/1"})
    client = Fake({"https://x/1": view})
    rows = refetch.refetch(folder, client, apply=False, max_views=5)
    assert rows[0]["outcome"] == "would fetch (dry run)"
    assert (folder / "0001.jpg").read_bytes() == b"403 Forbidden"


def test_the_cap_stops_the_run_and_says_so(tmp_path):
    view = _view_bytes(tmp_path)
    files = {f"000{i}.jpg": b"<html>403</html>" for i in range(1, 5)}
    urls = {name: f"https://x/{name}" for name in files}
    folder = _folder(tmp_path, files, urls)
    client = Fake({url: view for url in urls.values()})
    rows = refetch.refetch(folder, client, apply=True, max_views=2)
    assert len(client.asked) == 2
    assert sum(1 for row in rows if row["outcome"].startswith("left for the next run")) == 2


def test_a_challenge_image_is_a_refusal_and_a_real_view_is_not(tmp_path):
    challenge = tmp_path / "c.png"
    Image.new("1", (256, 256)).save(challenge)
    assert refetch.looks_like_a_refusal(challenge.read_bytes()) is True
    assert refetch.looks_like_a_refusal(_view_bytes(tmp_path)) is False
    assert refetch.looks_like_a_refusal(b"") is True


def test_a_folder_without_a_manifest_is_refused(tmp_path, capsys):
    folder = tmp_path / "empty"
    folder.mkdir()
    args = type("A", (), {"folder": str(folder), "max": 5, "wait": 0.0, "apply": False, "json": False})()
    assert refetch.run(args, Fake({})) == 2
    assert "manifest.tsv" in capsys.readouterr().err


def test_a_body_that_is_neither_text_nor_an_image_is_a_refusal():
    """PIL cannot open it and it is not text: nothing a reader could use, so it is not a view."""
    assert refetch.looks_like_a_refusal(b"\x89PNG\r\n\x1a\n" + b"\x00" * 64) is True


def test_the_command_does_not_put_the_wait_on_the_client_as_well(tmp_path, monkeypatch):
    """--wait spaces the requests from the loop; a client built with the same delay would wait twice."""
    from gwt_fetch import net

    view = _view_bytes(tmp_path)
    folder = _folder(tmp_path, {"0001.jpg": b"<html>403</html>"}, {"0001.jpg": "https://x/0001.jpg"})
    seen = {}

    class Stub:
        def __init__(self, delay=1.0, **kw):
            seen["delay"] = delay

        def get(self, url):
            return Answer(view)

    monkeypatch.setattr(net, "Client", Stub)
    assert cli.main(["refetch", "--folder", str(folder), "--wait", "2"]) == 0
    assert seen["delay"] == 0.0
