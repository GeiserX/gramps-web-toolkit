"""If-Match on object PUTs: invented objects, an in-memory server."""

import json

import pytest
from fake_api import FakeGrampsWeb, Resp

from gwt_apply.client import Client, Retryable, Stale, _if_match
from gwt_apply.ops import Applier

PATH = "/api/events/event"


def setup(version="3.27.2", suffix="", log_path=None):
    f = FakeGrampsWeb()
    f.api_version, f.etag_suffix = version, suffix
    f.add("events", {"handle": "event", "gramps_id": "E0001", "type": "Birth", "description": "Example"})
    c = Client("https://gw.example", "u", "pw", tree="tree-test", dry_run=False, session=f, log_path=log_path)
    c.login()
    return f, c


def changed(c, **fields):
    obj = c.get_live("Event", "event")
    return {**obj, "_class": "Event", "type": "Baptism", **fields}


def puts(f):
    return [h for (method, path), h in zip(f.calls, f.headers) if (method, path) == ("PUT", PATH)]


def edit_right_before_put(f, times=1):
    """Another writer lands after the client's last read and before its PUT."""
    real, left = f.request, [times]

    def request(method, url, **kw):
        if method == "PUT" and left[0]:
            left[0] -= 1
            f.store["events"]["event"]["description"] = "another writer"
        return real(method, url, **kw)
    f.request = request


@pytest.mark.parametrize("suffix", ["", ":gzip", ":br"])
@pytest.mark.parametrize("version", ["3.26.0", "3.27.0", "3.27.1", "3.27.2", "4.0.0"])
def test_the_plain_get_etag_goes_back_as_if_match(version, suffix):
    f, c = setup(version, suffix)
    want = f'"{f._hash(f.store["events"]["event"])}"'
    c.update(changed(c))
    assert [h.get("If-Match") for h in puts(f)] == [want]
    assert f.store["events"]["event"]["type"] == "Baptism"


@pytest.mark.parametrize("etag, sent", [
    ('"abc"', '"abc"'), ('"abc:gzip"', '"abc"'), ('"abc:br"', '"abc"'), ('"abc:zstd"', '"abc"'),
    ('"abc:deflate"', '"abc"'), ('W/"abc:gzip"', 'W/"abc"'), ('W/"abc"', 'W/"abc"'), ("abc:gzip", "abc"),
    ('"abc:other"', '"abc:other"'), ('"a:gzip:b"', '"a:gzip:b"'), (None, None), ("", None),
])
def test_only_a_trailing_compression_suffix_is_removed(etag, sent):
    assert _if_match(etag) == sent


def test_two_updates_in_a_row_each_send_the_current_etag():
    f, c = setup()
    c.update(changed(c))
    c.update(changed(c, description="Second"))
    first, second = [h["If-Match"] for h in puts(f)]
    assert first != second and f.store["events"]["event"]["description"] == "Second"


def test_a_response_without_an_etag_is_updated_without_if_match():
    f, c = setup()
    real = f.request

    def request(method, url, **kw):
        r = real(method, url, **kw)
        r.headers.pop("ETag", None)
        return r
    f.request = request
    c.update(changed(c))
    assert "If-Match" not in puts(f)[0] and f.store["events"]["event"]["type"] == "Baptism"


@pytest.mark.parametrize("version", ["3.23.1", "3.25.3", "2.40.0", None])
def test_a_server_whose_etag_is_not_the_object_hash_gets_no_if_match(version):
    f, c = setup(version)
    c.update(changed(c))
    assert "If-Match" not in puts(f)[0] and f.store["events"]["event"]["type"] == "Baptism"


@pytest.mark.parametrize("answer", [Resp(403, {"error": "Forbidden"}), Resp(200, []), Resp(200, {"gramps_webapi": None})])
def test_an_unreadable_version_sends_no_if_match(answer):
    f, c = setup()
    real = f.request
    f.request = lambda method, url, **kw: answer if url.endswith("/metadata/") else real(method, url, **kw)
    c.update(changed(c))
    assert "If-Match" not in puts(f)[0]


def test_the_version_is_read_once_and_a_dry_run_never_asks():
    f, c = setup()
    c.update(changed(c))
    c.update(changed(c, description="Second"))
    assert f.calls.count(("GET", "/api/metadata/")) == 1
    f.calls.clear()
    c.dry_run = True
    c._conditional = None
    c.update(changed(c))
    assert ("GET", "/api/metadata/") not in f.calls


def test_a_read_with_backlinks_does_not_replace_the_etag():
    f, c = setup()
    obj = c.get_live("Event", "event")
    kept = c._etags[("Event", "event")]
    c.get_live("Event", "event", backlinks=True)
    assert c._etags[("Event", "event")] == kept == f'"{f._hash(f.store["events"]["event"])}"'
    c.update({**obj, "_class": "Event", "type": "Baptism"})
    assert puts(f)[0]["If-Match"] == kept


def test_a_write_in_between_is_a_named_conflict_and_is_kept(tmp_path):
    f, c = setup(log_path=str(tmp_path / "log.jsonl"))
    obj = changed(c)
    edit_right_before_put(f)
    with pytest.raises(Stale, match=r"update Event E0001: someone else changed it .*HTTP 412") as err:
        c.update(obj)
    assert err.value.status == 412 and not isinstance(err.value, Retryable)
    assert len(puts(f)) == 1
    assert f.store["events"]["event"]["description"] == "another writer"
    assert f.store["events"]["event"]["type"] == "Birth"
    assert not c.unconfirmed and not c.unknown_write and not c.written  # refused: nothing is in doubt
    lines = [json.loads(x) for x in (tmp_path / "log.jsonl").read_text().splitlines()]
    last = [x for x in lines if "method" in x][-1]
    assert (last["method"], last["status"]) == ("PUT", 412)
    assert lines[-1]["event"] == "no-retry"  # gwt-run must not write over the other change


def test_an_op_refused_with_412_is_not_tried_again():
    f, c = setup()
    edit_right_before_put(f)  # only the first PUT meets another writer: a second try would go through
    op = {"op": "update_event", "key": "e", "ruling": "R-1", "event": "E0001", "set": {"description": "Ours"}}
    res = Applier(c, retries=3, retry_wait=0).run([op])[0]
    assert res.status == "conflict" and "someone else changed it" in res.actions[-1], res.actions
    assert len(puts(f)) == 1 and f.store["events"]["event"]["description"] == "another writer"


def test_a_412_refusal_ends_until_done_without_overwriting_other_writer(tmp_path, monkeypatch, capsys):
    from gwt_apply import cli

    f = FakeGrampsWeb()
    f.api_version = "3.27.2"
    f.add("events", {"handle": "ev1", "gramps_id": "E0001", "type": "Birth", "description": "First"})
    f.add("events", {"handle": "ev2", "gramps_id": "E0002", "type": "Death", "description": "Second"})
    real, left = f.request, [1]

    def request(method, url, **kw):
        if method == "PUT" and url.endswith("/api/events/ev2") and left[0]:
            left[0] -= 1
            f.store["events"]["ev2"]["description"] = "another writer"
        return real(method, url, **kw)

    f.request = request
    monkeypatch.setenv("GWT_URL", "https://gw.example")
    monkeypatch.setenv("GWT_USERNAME", "u")
    monkeypatch.setenv("GWT_PASSWORD", "pw")
    monkeypatch.setenv("GWT_TREE", "tree-test")
    real_init = Client.__init__
    monkeypatch.setattr(cli.Client, "__init__", lambda self, url, user, pw, tree=None, dry_run=True, **kw:
                        real_init(self, url, user, pw, tree=tree, dry_run=dry_run, **{**kw, "session": f}))
    lst = tmp_path / "list.jsonl"
    out_json = tmp_path / "out.json"
    lst.write_text("\n".join(json.dumps(op) for op in [
        {"op": "update_event", "key": "e1", "ruling": "R-1", "event": "E0001", "set": {"description": "Updated 1"}},
        {"op": "update_event", "key": "e2", "ruling": "R-1", "event": "E0002", "set": {"description": "Ours 2"}},
    ]) + "\n")
    code = cli.main([str(lst), "--apply", "--retry-wait", "0", "--until-done", "--json", str(out_json),
                     "--log", str(tmp_path / "apply.jsonl")])
    out = capsys.readouterr().out
    assert code == 1, out
    assert "pass 2 of at most" not in out
    assert f.store["events"]["ev1"]["description"] == "Updated 1"
    assert f.store["events"]["ev2"]["description"] == "another writer"
    ev2_puts = [h for (m, p), h in zip(f.calls, f.headers) if (m, p) == ("PUT", "/api/events/ev2")]
    assert len(ev2_puts) == 1
    rows = json.loads(out_json.read_text())
    assert [r["status"] for r in rows] == ["done", "conflict"]


def test_the_readback_still_checks_a_conditional_put():
    f, c = setup()
    real = f.request

    def request(method, url, **kw):
        r = real(method, url, **kw)
        if method == "PUT":
            f.store["events"]["event"]["description"] = "unexpected"
        return r
    f.request = request
    with pytest.raises(Exception, match="readback differs"):
        c.update(changed(c))
    assert puts(f)[0]["If-Match"]
