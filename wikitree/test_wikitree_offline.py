"""Offline tests: a fake transport and a fake clock, so no request leaves this machine. The payloads keep
the WikiTree API's shape with invented profiles. Run: cd wikitree && python3 -m pytest -q test_wikitree_offline.py"""
import io
import json
import urllib.error
import urllib.parse

import pytest

import wikitree as w


@pytest.fixture(autouse=True)
def reset_rate_limiter():
    w._last[0] = 0.0
    yield
    w._last[0] = 0.0


class FakeClock:
    """time.monotonic() advances only when time.sleep() moves it, so waits are asserted, not endured."""

    def __init__(self, start=1_000_000.0):
        self.now = start
        self.sleeps = []

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


def make_response(payload):
    return io.BytesIO(json.dumps(payload).encode())


def make_net(monkeypatch, clock, script):
    """Install a fake urlopen that plays the script: each step is a payload dict or an exception."""

    def fake_urlopen(req, timeout=None):
        step = script.pop(0)
        if isinstance(step, Exception):
            raise step
        return make_response(step)

    monkeypatch.setattr(w.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(w, "time", clock)
    return script


def http_error(code):
    return urllib.error.HTTPError(w.API, code, f"HTTP {code}", {}, None)


def test_search_builds_expected_params(monkeypatch):
    clock = FakeClock()
    make_net(monkeypatch, clock, [[{"matches": []}]])
    sent = {}

    def capture(req, timeout=None):
        sent["body"] = req.data.decode()
        sent["ua"] = req.headers.get("User-agent")
        return make_response([{"matches": []}])

    monkeypatch.setattr(w.urllib.request, "urlopen", capture)
    assert w.search_person(first="Ana", last="Zorvalo", birth_location="Murcia", birth_year=1810) == []
    params = dict(urllib.parse.parse_qsl(sent["body"]))
    assert params["appId"] == "gramps-web-toolkit"
    assert params["action"] == "searchPerson"
    assert params["FirstName"] == "Ana"
    assert params["LastName"] == "Zorvalo"
    assert params["BirthLocation"] == "Murcia"
    assert params["BirthDate"] == "1810" and "DateOfBirth" not in params
    assert params["limit"] == "20"
    assert params["fields"] == w.FIELDS
    assert sent["ua"] == w.UA


def test_search_drops_living_matches(monkeypatch):
    make_net(monkeypatch, FakeClock(), [[{"matches": [
        {"Name": "Zorvalo-1", "IsLiving": 0},
        {"Name": "Zorvalo-2", "IsLiving": 1},
        {"Name": "Zorvalo-3", "IsLiving": "1"},
        {"Name": "Zorvalo-4"},
        {"Name": "Zorvalo-5", "IsLiving": "0"},
        {"Name": "Zorvalo-6", "IsLiving": False},
        {"Name": "Zorvalo-7", "IsLiving": None},
    ]}]])
    names = [m["Name"] for m in w.search_person(last="Zorvalo")]
    assert names == ["Zorvalo-1", "Zorvalo-5", "Zorvalo-6"]


def test_get_person_returns_non_living(monkeypatch):
    person = {"Name": "Zorvalo-1", "LastNameAtBirth": "Zorvalo", "IsLiving": "0"}
    make_net(monkeypatch, FakeClock(), [[{"person": person}]])
    assert w.get_person("Zorvalo-1") == person


def test_get_person_drops_living_and_unknown(monkeypatch):
    net = make_net(monkeypatch, FakeClock(), [
        [{"person": {"Name": "Vivo-1", "IsLiving": "1"}}],
        [{"person": {"Name": "Vivo-2", "IsLiving": 1}}],
        [{"person": {"Name": "Vivo-3"}}],          # missing IsLiving counts as living
        [{"person": None}],                          # no person at all
    ])
    for key in ("Vivo-1", "Vivo-2", "Vivo-3", "Vivo-4"):
        assert w.get_person(key) is None
    assert net == []  # one request per lookup, no silent retries


def test_rate_limit_waits_two_seconds_between_requests(monkeypatch):
    clock = FakeClock()
    make_net(monkeypatch, clock, [[{"matches": []}], [{"matches": []}]])
    w._last[0] = clock.monotonic()  # a request has just happened
    w.search_person(last="Zorvalo")
    assert clock.sleeps and abs(clock.sleeps[0] - 2.0) < 1e-9
    w.search_person(last="Zorvalo")
    assert abs(clock.sleeps[1] - 2.0) < 1e-9


def test_http_429_stops_without_retry(monkeypatch):
    clock = FakeClock()
    script = make_net(monkeypatch, clock, [http_error(429), [{"matches": []}]])
    with pytest.raises(urllib.error.HTTPError):
        w.search_person(last="Zorvalo")
    assert len(script) == 1 and not clock.sleeps


def test_other_http_errors_raise_without_backoff(monkeypatch):
    clock = FakeClock()
    make_net(monkeypatch, clock, [http_error(500)])
    with pytest.raises(urllib.error.HTTPError):
        w.search_person(last="Zorvalo")
    assert clock.sleeps == []  # only the 2 s spacing could sleep, and no request preceded this one


def test_error_status_raises_instead_of_looking_like_no_results(monkeypatch):
    make_net(monkeypatch, FakeClock(), [[{"status": "Illegal key"}], [{"status": "Rate limited", "matches": []}]])
    with pytest.raises(w.WikiTreeError, match="Illegal key"):
        w.get_person("Zorvalo-1")
    with pytest.raises(w.WikiTreeError):
        w.search_person(last="Zorvalo")


def test_family_fields_are_requested_on_demand(monkeypatch):
    sent = {}

    def capture(req, timeout=None):
        sent["body"] = req.data.decode()
        return make_response([{"person": {"Name": "Z-1", "IsLiving": "0", "Father": 5, "Mother": 6}}])

    monkeypatch.setattr(w.urllib.request, "urlopen", capture)
    monkeypatch.setattr(w, "time", FakeClock())
    p = w.get_person("Z-1", fields=w.FIELDS_FAMILY)
    assert p["Father"] == 5 and "Father%2CMother" in sent["body"]


def test_numeric_status_and_living_flag(monkeypatch):
    person = {"Name": "Zorvalo-1", "IsLiving": 0}
    make_net(monkeypatch, FakeClock(), [[{"person": person, "status": 0}]])
    assert w.get_person("Zorvalo-1") == person   # integer IsLiving 0 is accepted as not-living
    assert w._check([{"status": 0}]) == {"status": 0}  # integer status 0 means success


@pytest.mark.parametrize("payload", [None, [], [{}], [{"matches": None}], [{"matches": [None]}]])
def test_unreadable_search_is_not_a_zero(monkeypatch, payload):
    make_net(monkeypatch, FakeClock(), [payload])
    with pytest.raises(w.WikiTreeError):
        w.search_person(last="Zorvalo")


def test_get_person_always_asks_for_is_living(monkeypatch):
    sent = []

    def capture(req, timeout=None):
        sent.append(dict(urllib.parse.parse_qsl(req.data.decode()))["fields"])
        return make_response([{"person": {"Name": "Z-1", "IsLiving": 0}}])

    monkeypatch.setattr(w.urllib.request, "urlopen", capture)
    monkeypatch.setattr(w, "time", FakeClock())
    assert w.get_person("Z-1", fields="Name,BirthDate") == {"Name": "Z-1", "IsLiving": 0}
    w.get_person("Z-1")
    assert sent == ["Name,BirthDate,IsLiving", w.FIELDS]


def test_get_person_drops_living_and_unknown_relatives(monkeypatch):
    person = {"Name": "Z-1", "IsLiving": 0, "Father": 5,
              "Children": {"7": {"Name": "Z-7", "IsLiving": 1}, "8": {"Name": "Z-8", "IsLiving": "0"},
                           "9": {"Name": "Z-9"}},
              "Parents": {"5": {"Name": "Z-5", "IsLiving": False}},
              "Spouses": [{"Name": "Z-3", "IsLiving": "1"}],
              "Siblings": []}
    make_net(monkeypatch, FakeClock(), [[{"person": person}], [{"person": dict(person, Siblings="Z-2")}]])
    got = w.get_person("Z-1", fields=w.FIELDS + ",Children,Parents,Spouses,Siblings")
    assert got["Children"] == {"8": {"Name": "Z-8", "IsLiving": "0"}}
    assert got["Parents"] == {"5": {"Name": "Z-5", "IsLiving": False}}
    assert got["Spouses"] == [] and got["Siblings"] == [] and got["Father"] == 5
    with pytest.raises(w.WikiTreeError):
        w.get_person("Z-1", fields="*")
