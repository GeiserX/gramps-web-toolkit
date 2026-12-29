"""Gramps Web renders its own text for a date with values; the readback compares what a date means."""
import copy

import pytest
from fake_api import FakeGrampsWeb
from gwt_apply.client import ApiError, Client
from gwt_apply.dates import empty_date, parse_date

STRUCTURED = ["est bef 1717", "abt 1801-05", "bet 1790 and 1795", "julian 1700-02-11", "1822-03-04"]


def rendered(date, text="antes de 1717", **changes):
    """The date as the server gives it back, display text and derived fields included."""
    back = {k: copy.deepcopy(v) for k, v in date.items() if k not in ("_class", "newyear")}
    return {**back, "text": text, "sortval": 987654, "year": 1717, "newyear": 0, "format": None, **changes}


def bare(date):
    """The date with only the fields its writer has to send."""
    return {k: v for k, v in date.items() if k not in ("text", "sortval", "newyear")}


def state(date):
    return Client._update_state({"handle": "e1", "date": date})


@pytest.mark.parametrize("words", STRUCTURED)
@pytest.mark.parametrize("sent", [lambda d: d, bare], ids=["whole", "bare"])
def test_a_structured_date_matches_its_rendered_readback(words, sent):
    date = parse_date(words)
    assert state(rendered(date)) == state(sent(date))


@pytest.mark.parametrize("changes", [
    {"dateval": [0, 0, 1718, False]}, {"dateval": [0, 2, 1717, False]}, {"dateval": [0, 0, 1717, True]},
    {"modifier": 2}, {"quality": 2}, {"calendar": 1}, {"newyear": 2}, {"format": 3}, {"unexpected": 1},
], ids=lambda c: "-".join(map(str, c)))
def test_a_changed_structured_date_is_a_mismatch(changes):
    date = parse_date("est bef 1717")
    assert state(rendered(date, **changes)) != state(date)


def test_the_text_of_a_text_only_date_must_match():
    date = parse_date("text: the winter of the flood")
    assert state(rendered(date, date["text"])) == state(date)
    assert state(rendered(date, "the winter of the frost")) != state(date)
    assert state(rendered(date, "")) != state(date)


def test_the_text_of_a_date_without_values_must_match():
    assert state(rendered(empty_date(), "", year=0, sortval=0)) == state(empty_date())
    assert state(rendered(empty_date(), "about harvest time")) != state(empty_date())


PLACES = {  # where a date sits below the top of an object
    "event": lambda d: {"date": d},
    "citation": lambda d: {"page": "f. 3", "date": d},
    "primary name": lambda d: {"primary_name": {"first_name": "Ilda", "date": d}},
    "alternate name": lambda d: {"alternate_names": [{"first_name": "Ilda", "date": d}]},
    "place name": lambda d: {"alt_names": [{"value": "Quarvo", "date": d}]},
    "place reference": lambda d: {"placeref_list": [{"ref": "p1", "date": d}]},
    "address": lambda d: {"address_list": [{"city": "Quarvo", "date": d}]},
    "inside a media reference": lambda d: {"media_list": [{"ref": "m1", "attribute_list": [{"value": "x", "date": d}]}]},
    "inside a child reference": lambda d: {"child_ref_list": [{"ref": "c1", "note_list": [], "extra": {"date": d}}]},
}


@pytest.mark.parametrize("where", sorted(PLACES))
def test_a_nested_date_is_compared_the_same_way(where):
    put, date = PLACES[where], parse_date("est bef 1717")
    sent = Client._update_state(put(date))
    assert Client._update_state(put(rendered(date))) == sent
    assert Client._update_state(put(rendered(date, dateval=[0, 0, 1718, False]))) != sent


@pytest.mark.parametrize("key", ["alternate_names", "alt_names", "placeref_list"])
def test_an_empty_date_on_a_reference_is_still_no_date(key):
    missing = Client._update_state({key: [{"value": "x"}]})
    for empty in (None, empty_date(), rendered(empty_date(), "", year=0, sortval=0)):
        assert Client._update_state({key: [{"value": "x", "date": empty}]}) == missing
    for full in (parse_date("1850"), parse_date("text: harvest"), rendered(empty_date(), "harvest")):
        assert Client._update_state({key: [{"value": "x", "date": full}]}) != missing


def test_comparing_changes_neither_object_and_gives_the_same_state_twice():
    obj = {"handle": "e1", "date": rendered(parse_date("est bef 1717"))}
    kept = copy.deepcopy(obj)
    once = Client._update_state(obj)
    assert obj == kept
    assert Client._update_state(once) == once  # a state goes to the log and is read back from it


@pytest.mark.parametrize("year,lands", [(1717, True), (1718, False)])
def test_an_update_with_a_rendered_date_is_verified(tmp_path, year, lands):
    fake = FakeGrampsWeb()
    fake.add("events", {"handle": "e1", "type": "Birth", "date": parse_date("1700")})
    real = fake.request

    def request(method, url, **kw):
        out = real(method, url, **kw)
        if method == "PUT":
            event = fake.store["events"]["e1"]
            event["date"] = rendered(event["date"], dateval=[0, 0, year, False])
        return out
    fake.request = request
    client = Client("https://gw.example", "u", "pw", tree="tree-test", dry_run=False, session=fake,
                    log_path=str(tmp_path / "log.jsonl"))
    client.login()
    event = client.get_live("Event", "e1")
    event.update(_class="Event", date=parse_date("est bef 1717"))
    if lands:
        client.update(event)
        assert len(fake.writes()) == 1
    else:
        with pytest.raises(ApiError, match="readback differs"):
            client.update(event)


def test_revert_covers_ignores_server_rendered_date_text():
    from gwt_apply.revert import _same
    written = {
        "_class": "Event", "handle": "h1", "gramps_id": "E0001", "type": "Birth",
        "date": {"_class": "Date", "calendar": 0, "modifier": 1, "quality": 1, "dateval": [0, 0, 1717, False], "text": ""},
    }
    live = {
        "_class": "Event", "handle": "h1", "gramps_id": "E0001", "type": "Birth",
        "date": {"_class": "Date", "calendar": 0, "modifier": 1, "quality": 1, "dateval": [0, 0, 1717, False],
                 "text": "est before 1717", "sortval": 2348200, "newyear": 0},
    }
    assert _same(live, written)
    edited = {**live, "date": {**live["date"], "dateval": [0, 0, 1718, False]}}
    assert not _same(edited, written)
