"""gwt-fetch tiles: the three pieces a route uses — the limits, the turn, the cache — from invented fixtures."""
import argparse
import json

import pytest

from gwt_fetch import tiles

Image = pytest.importorskip("PIL.Image")


class Answer:
    def __init__(self, status=200, body=b"", etag="", ctype="application/json"):
        self.status_code = status
        self.content = body
        self.headers = {"Content-Type": ctype}
        if etag:
            self.headers["ETag"] = etag

    def raise_for_status(self):
        if self.status_code >= 400:
            raise IOError(f"HTTP {self.status_code}")


class Fake:
    """A client that answers from a table and remembers what it was asked for."""

    def __init__(self, pages):
        self.pages = dict(pages)
        self.asked = []

    def get(self, url, **kw):
        self.asked.append((url, dict(kw.get("headers") or {})))
        return self.pages.get(url, Answer(404, b"", ctype="text/html"))

    def json(self, url, **kw):
        answer = self.get(url, **kw)
        answer.raise_for_status()
        return json.loads(answer.content)

    def text(self, url, **kw):
        answer = self.get(url, **kw)
        answer.raise_for_status()
        return answer.content.decode("utf-8")


def test_a_box_the_service_cannot_serve_at_once_is_asked_for_in_pieces():
    route = tiles.IiifRoute("https://example.org/iiif/demo",
                            {"width": 4000, "height": 3000, "maxArea": 1_000_000})
    pieces = route.requests((0, 0, 4000, 3000))
    assert len(pieces) >= 12
    assert sum(w * h for _, _, w, h in pieces) == 4000 * 3000
    for _, _, w, h in pieces:
        assert w * h <= 1_000_000


def test_a_box_that_fits_is_asked_for_as_it_is():
    route = tiles.IiifRoute("https://example.org/iiif/demo",
                            {"width": 4000, "height": 3000, "maxArea": 1_000_000})
    assert route.requests((10, 20, 500, 400)) == [(10, 20, 500, 400)]
    assert tiles.IiifRoute("https://example.org/iiif/demo",
                           {"width": 4000, "height": 3000}).requests((0, 0, 4000, 3000)) == [(0, 0, 4000, 3000)]


def test_a_page_the_server_holds_turned_comes_back_upright_through_the_route():
    upright = Image.new("RGB", (120, 80), "white")
    upright.paste("black", (0, 0, 30, 20))
    route = tiles.Ad37Route("/tmp/demo", {"width": 120, "height": 80, "tile": 100, "format": "png",
                                          "rotation": 90})
    assert route.transform == {"rotation": 90, "mirror": False}
    turned, record = route.upright(upright.rotate(-90, expand=True))
    assert turned.tobytes() == upright.tobytes()
    assert record == {"rotation": 90, "mirror": False}


def test_a_route_that_declares_nothing_leaves_the_image_alone():
    upright = Image.new("RGB", (40, 30), "white")
    route = tiles.IiifRoute("https://example.org/iiif/demo", {"width": 40, "height": 30})
    assert route.transform == {}
    same, record = route.upright(upright)
    assert same is upright and record == {}


def test_the_manifest_and_the_info_json_are_read_once_through_the_cache(tmp_path):
    from gwt_fetch.tile_cache import Cache

    manifest = {"sequences": [{"canvases": [{
        "@id": "https://example.org/iiif/demo/canvas/1",
        "images": [{"resource": {"@id": "https://example.org/iiif/demo/full/max/0/default.jpg",
                                 "service": {"@id": "https://example.org/iiif/demo",
                                             "profile": "http://iiif.io/api/image/2/level2.json"}}}]}]}]}
    info = {"width": 1000, "height": 800}
    client = Fake({"https://example.org/iiif/demo/manifest.json":
                   Answer(200, json.dumps(manifest).encode(), '"m1"'),
                   "https://example.org/iiif/demo/info.json": Answer(200, json.dumps(info).encode(), '"i1"')})
    rows = [{"name": "demo", "host": "example.org", "kind": "iiif",
             "pattern": "https://example.org/iiif/{ark}/manifest.json"}]
    cache = Cache(tmp_path)
    first = tiles.route_for("https://example.org/iiif/demo/manifest.json", client, rows, cache)
    assert first.size == (1000, 800)
    assert len(client.asked) == 2  # the manifest and the info.json
    second = tiles.route_for("https://example.org/iiif/demo/manifest.json", client, rows, cache)
    assert second.size == (1000, 800)
    assert len(client.asked) == 2  # the copies answered


def test_without_a_cache_every_call_asks_again():
    info = {"width": 1000, "height": 800}
    client = Fake({"https://example.org/iiif/demo/info.json": Answer(200, json.dumps(info).encode())})
    rows = [{"name": "demo", "host": "example.org", "kind": "iiif",
             "pattern": "https://example.org/iiif/{id}/info.json"}]
    for _ in range(2):
        tiles.route_for("https://example.org/iiif/demo/info.json", client, rows)
    assert len(client.asked) == 2


def test_detecting_a_series_through_the_cache_asks_once(tmp_path):
    from gwt_fetch.tile_cache import Cache

    base = "https://example.org/fondos/pdf.raw?page=55"
    info = {"width": 1200, "height": 900}
    client = Fake({tiles.info_url(base): Answer(200, json.dumps(info).encode(), '"v1"')})
    rows = [{"name": "series", "host": "example.org", "kind": "detect",
             "pattern": "https://example.org/fondos/pdf.raw"}]
    cache = Cache(tmp_path)
    first = tiles.route_for(base, client, rows, cache)
    second = tiles.route_for(base, client, rows, cache)
    assert isinstance(first, tiles.IiifRoute) and isinstance(second, tiles.IiifRoute)
    assert len(client.asked) == 1


def test_the_command_says_the_requests_a_box_costs_and_the_turn_of_the_page(tmp_path, capsys):
    base = "https://example.org/fondos/pdf.raw?page=55"
    info = {"width": 4000, "height": 3000, "maxArea": 1_000_000, "rotation": 90}
    client = Fake({tiles.info_url(base): Answer(200, json.dumps(info).encode())})
    (tmp_path / "series.json").write_text(json.dumps({
        "name": "series", "host": "example.org", "kind": "detect",
        "pattern": "https://example.org/fondos/pdf.raw"}), encoding="utf-8")
    args = argparse.Namespace(url=base, box="0,0,4000,3000", level=None, probe=False, catalogue=tmp_path,
                              cache=None)
    assert tiles.run(args, client) == 0
    out = capsys.readouterr().out
    assert "turned 90 degrees clockwise" in out
    assert "the service allows less than this box at once: 12 request(s)" in out
    assert out.count("https://example.org/fondos/pdf.raw?page=55/0,0,") >= 1


def test_the_command_keeps_the_documents_when_given_a_folder(tmp_path):
    base = "https://example.org/fondos/pdf.raw?page=55"
    client = Fake({tiles.info_url(base): Answer(200, json.dumps({"width": 1200, "height": 900}).encode(), '"v1"')})
    (tmp_path / "series.json").write_text(json.dumps({
        "name": "series", "host": "example.org", "kind": "detect",
        "pattern": "https://example.org/fondos/pdf.raw"}), encoding="utf-8")
    for _ in range(2):
        args = argparse.Namespace(url=base, box=None, level=None, probe=False, catalogue=tmp_path,
                                  cache=tmp_path / "cache")
        assert tiles.run(args, client) == 0
    assert len(client.asked) == 1  # the second run read the copy the first one kept
