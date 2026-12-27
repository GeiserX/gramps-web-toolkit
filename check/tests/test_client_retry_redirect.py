"""A 429 wait and a redirect: what the client honours and what it never carries to another origin."""
import time
import urllib.request
from email.utils import formatdate

from gwt_check.client import _origin, _Redirect, _retry_after


def test_a_retry_after_in_seconds_is_honoured():
    assert _retry_after({"Retry-After": "7"}, 10) == 7


def test_a_retry_after_as_an_http_date_is_read_as_the_wait_it_names():
    when = formatdate(time.time() + 60, usegmt=True)
    got = _retry_after({"Retry-After": when}, 10)
    assert 0 <= got <= 60, "the wait is the time left, not the date"


def test_a_retry_after_already_past_asks_for_no_wait():
    when = formatdate(time.time() - 600, usegmt=True)
    assert _retry_after({"Retry-After": when}, 10) == 0


def test_anything_that_is_not_a_wait_leaves_the_backoff_alone():
    assert _retry_after({"Retry-After": "soon"}, 10) == 10
    assert _retry_after({"Retry-After": 5}, 10) == 10
    assert _retry_after({"Retry-After": "1" * 200}, 10) == 10
    assert _retry_after({}, 10) == 10


def test_a_wait_is_never_more_than_a_day():
    assert _retry_after({"Retry-After": "200000"}, 10) == 86400


def _redirect(from_url, to_url):
    req = urllib.request.Request(from_url, headers={"Authorization": "Bearer invented-token"})
    return _Redirect().redirect_request(req, None, 302, "", {}, to_url)


def test_a_redirect_inside_the_same_origin_keeps_the_token():
    target = _redirect("https://gw.example/api/people", "https://gw.example/api/people?page=2")
    assert target is not None
    assert target.get_header("Authorization") == "Bearer invented-token"


def test_a_redirect_to_another_origin_drops_the_token():
    for other in ("https://elsewhere.example/api/people", "http://gw.example/api/people"):
        target = _redirect("https://gw.example/api/people", other)
        assert target is not None
        assert target.get_header("Authorization") is None, other


def test_the_origin_is_scheme_host_and_port():
    assert _origin(urllib.request.Request("https://gw.example/x")) == ("https", "gw.example", 443)
    assert _origin(urllib.request.Request("http://gw.example/x")) == ("http", "gw.example", 80)
    assert _origin(urllib.request.Request("https://gw.example:8443/x")) == ("https", "gw.example", 8443)


def test_the_default_opener_stays_urlopen_so_a_caller_can_replace_it(monkeypatch):
    """The redirect guard is installed in urlopen itself, not in a private opener: a caller that replaces
    urllib.request.urlopen still decides what the client opens."""
    import urllib.request

    from gwt_check.client import Client

    sentinel = lambda *a, **k: None
    monkeypatch.setattr(urllib.request, "urlopen", sentinel)
    assert Client("https://gw.example", "u", "p").open is sentinel
