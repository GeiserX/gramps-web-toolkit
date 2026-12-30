"""gwt-fetch tile_cache: a manifest kept between runs, from invented answers and a clock we move."""
import json
import time

import pytest

from gwt_fetch import tile_cache
from gwt_fetch.net import ArchiveRefused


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
    """A client that answers from a queue and remembers every request with the headers it carried."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.asked = []

    def get(self, url, **kw):
        self.asked.append((url, dict(kw.get("headers") or {})))
        return self.answers.pop(0) if self.answers else Answer(500)


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


URL = "https://example.org/iiif/book/manifest.json"


def test_a_fresh_copy_answers_without_a_request(tmp_path):
    clock = Clock()
    cache = tile_cache.Cache(tmp_path, max_age=60, clock=clock)
    client = Fake(Answer(200, b'{"a": 1}', '"v1"'))
    assert cache.get(client, URL) == '{"a": 1}'
    clock.now += 30
    assert cache.get(client, URL) == '{"a": 1}'
    assert len(client.asked) == 1


def test_a_stale_copy_is_asked_for_with_its_etag_and_a_304_keeps_it(tmp_path):
    clock = Clock()
    cache = tile_cache.Cache(tmp_path, max_age=60, clock=clock)
    client = Fake(Answer(200, b'{"a": 1}', '"v1"'), Answer(304))
    cache.get(client, URL)
    clock.now += 120
    assert cache.get(client, URL) == '{"a": 1}'
    assert client.asked[1] == (URL, {"If-None-Match": '"v1"'})
    clock.now += 30  # the 304 renewed the age, so the next read is free again
    assert cache.get(client, URL) == '{"a": 1}'
    assert len(client.asked) == 2


def test_a_new_etag_and_body_replace_the_copy(tmp_path):
    clock = Clock()
    cache = tile_cache.Cache(tmp_path, max_age=60, clock=clock)
    client = Fake(Answer(200, b'{"a": 1}', '"v1"'), Answer(200, b'{"a": 2}', '"v2"'))
    cache.get(client, URL)
    clock.now += 120
    assert cache.get(client, URL) == '{"a": 2}'
    assert cache.read(URL)["etag"] == '"v2"'


def test_a_refusal_is_raised_and_never_kept(tmp_path):
    clock = Clock()
    cache = tile_cache.Cache(tmp_path, max_age=60, clock=clock)
    client = Fake(Answer(200, b'{"a": 1}', '"v1"'), Answer(403))
    cache.get(client, URL)
    clock.now += 120
    with pytest.raises(ArchiveRefused, match="403"):
        cache.get(client, URL)
    assert cache.read(URL)["body"] == '{"a": 1}'


def test_two_addresses_are_two_copies(tmp_path):
    cache = tile_cache.Cache(tmp_path)
    client = Fake(Answer(200, b'{"a": 1}', '"v1"'), Answer(200, b'{"b": 2}', '"v2"'))
    assert cache.get(client, "https://example.org/a") == '{"a": 1}'
    assert cache.get(client, "https://example.org/b") == '{"b": 2}'
    assert cache.path("https://example.org/a") != cache.path("https://example.org/b")
    assert cache.path("https://example.org/a").is_file() and cache.path("https://example.org/b").is_file()


def test_a_copy_of_the_wrong_shape_is_ignored_and_asked_for_again(tmp_path):
    cache = tile_cache.Cache(tmp_path)
    path = cache.path(URL)
    path.parent.mkdir(parents=True, exist_ok=True)
    # a fresh copy of another address: taken as this one's, it would answer with the wrong document
    path.write_text(json.dumps({"url": "https://example.org/another", "body": '{"wrong": 1}',
                                "fetched_at": time.time()}), encoding="utf-8")
    client = Fake(Answer(200, b'{"a": 1}', '"v1"'))
    assert cache.get(client, URL) == '{"a": 1}'
    assert len(client.asked) == 1


def test_the_document_comes_back_parsed(tmp_path):
    cache = tile_cache.Cache(tmp_path)
    client = Fake(Answer(200, b'{"width": 1200}', '"v1"'))
    assert cache.json(client, "https://example.org/info.json") == {"width": 1200}
