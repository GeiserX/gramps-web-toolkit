"""Regressions: the Europeana key in error text, the Gazeta error box, a twice-decoded manifest address, and
two writers in one output folder. Offline."""
import argparse
import io
import os

import pytest
import requests

from gwt_fetch import cli, gazeta, iiif, net
from gwt_fetch.store import Store
from test_fetch import FakeClient, Resp, rows

KEY = "SENTINELKEY123"
ERROR_BOX = '<div class="mensajeError"><p>Los valores de b&amp;uacute;squeda enviados son incorrectos.</p></div>'


# ---------------------------------------------------------------- europeana key

class Session:
    """A requests session that answers every GET with one status, or raises."""

    def __init__(self, status=None, error=None):
        self.status, self.error, self.headers = status, error, {}

    def get(self, url, params=None, **kw):
        full = requests.Request("GET", url, params=params).prepare().url
        if self.error:
            raise self.error(f"HTTPSConnectionPool(host='api.europeana.eu', port=443): Max retries exceeded "
                             f"with url: {full.split('europeana.eu', 1)[1]} (Caused by NewConnectionError)")
        r = requests.Response()
        r.status_code, r.url, r.reason, r.raw = self.status, full, "No", io.BytesIO()
        return r


@pytest.mark.parametrize("session", [Session(404), Session(500), Session(error=requests.ConnectionError)],
                         ids=["404", "500", "connection"])
def test_europeana_error_never_prints_the_key(session, monkeypatch, capsys):
    monkeypatch.setenv("EUROPEANA_KEY", KEY)
    monkeypatch.setattr(net.time, "sleep", lambda s: None)
    real = net.Client
    monkeypatch.setattr(net, "Client", lambda delay: real(delay=0, retries=1, session=session))
    assert cli.main(["europeana", "Ferrol"]) == 2
    out, err = capsys.readouterr()
    assert KEY not in out + err
    assert "wskey=***" in err
    last = err.strip().splitlines()[-1]
    assert last.startswith("gwt-fetch: ") and ("404" in last or "500" in last or "ConnectionError" in last)


def test_redact_cuts_the_key_in_any_spelling(monkeypatch):
    monkeypatch.setenv("EUROPEANA_KEY", "k/e+y 12")
    assert cli.redact("for url: https://x/search.json?WSKEY=abc&query=x") == "for url: https://x/search.json?WSKEY=***&query=x"
    assert cli.redact("params {'wskey': 'k/e+y 12'}") == "params {'wskey': '***'}"
    assert cli.redact("sent k%2Fe%2By%2012 and k%2Fe%2By+12") == "sent *** and ***"
    monkeypatch.setenv("EUROPEANA_KEY", "ab")
    assert cli.redact("a table about absent pages") == "a table about absent pages"


# ---------------------------------------------------------------- gazeta

def gazeta_args(**kw):
    base = dict(action="search", text="x", title=None, date_from=None, date_to=None, gazette=None, limit=5)
    return argparse.Namespace(**{**base, **kw})


def test_gazeta_error_box_is_an_error_and_not_zero_results(capsys):
    client = FakeClient({gazeta.SEARCH: Resp(ERROR_BOX)})
    assert gazeta.run(gazeta_args(), client) == 2
    cap = capsys.readouterr()
    assert "refused" in cap.err and "result(s)" not in cap.err and cap.out == ""


@pytest.mark.parametrize("dates", [{"date_from": "1870"}, {"date_to": "09/02/1870"},
                                   {"date_from": "1871-01-01", "date_to": "1870-01-01"}])
def test_gazeta_refuses_a_date_the_form_would_quietly_drop(dates, capsys):
    client = FakeClient({gazeta.SEARCH: Resp("<html></html>")})
    assert gazeta.run(gazeta_args(**dates), client) == 2
    assert client.calls == []
    cap = capsys.readouterr()
    assert cap.out == "" and "result(s)" not in cap.err


def test_gazeta_search_with_good_dates_still_reports_its_rows(capsys):
    client = FakeClient({gazeta.SEARCH: Resp("<html>nada</html>")})
    assert gazeta.run(gazeta_args(date_from="1870-01-01", date_to="1870-12-31"), client) == 0
    assert "0 result(s)" in capsys.readouterr().err


# ---------------------------------------------------------------- iiif

@pytest.mark.parametrize("name", ["manifest", "iiif-content", "manifestUrl"])
def test_a_manifest_address_in_a_viewer_link_is_decoded_once(name):
    manifest = "https://m.example/iiif/a%2Fb/manifest?next=1%262"
    viewer = "https://viewer.example/x?" + requests.compat.urlencode({name: manifest})
    assert iiif.resolve(viewer, FakeClient({}))[0] == manifest


# ---------------------------------------------------------------- store

def parts(folder):
    return [p.name for p in folder.iterdir() if p.name.endswith(".part")]


def test_a_file_another_run_finished_meanwhile_is_never_replaced(tmp_path):
    ours, theirs = Store(tmp_path), Store(tmp_path)

    def chunks():
        yield b"ours"
        theirs.write("0001_a", [b"theirs"], "image/jpeg", "a", "http://i/1", "http://m")

    final = ours.write("0001_a", chunks(), "image/jpeg", "a", "http://i/1", "http://m")
    assert final.read_bytes() == b"theirs"
    assert [r["file"] for r in rows(tmp_path / "manifest.tsv")] == ["0001_a.jpg"]
    assert parts(tmp_path) == []


def test_each_write_has_its_own_part_file_that_is_not_a_finished_scan(tmp_path):
    store, seen = Store(tmp_path), []

    def chunks():
        yield b"one"
        seen.extend(parts(tmp_path))
        assert store.find("0001_a") is None

    store.write("0001_a", chunks(), "image/jpeg", "a", "http://i/1", "http://m")
    assert len(seen) == 1 and seen[0] != "0001_a.jpg.part"
    assert parts(tmp_path) == []


def test_a_write_that_fails_leaves_no_part_file(tmp_path):
    store = Store(tmp_path)

    def chunks():
        yield b"half"
        raise OSError("connection cut")

    with pytest.raises(OSError):
        store.write("0001_a", chunks(), "image/jpeg", "a", "http://i/1", "http://m")
    assert [p.name for p in tmp_path.iterdir()] == []


def test_a_saved_file_keeps_the_mode_of_an_ordinary_new_file(tmp_path):
    plain = tmp_path / "plain"
    plain.write_bytes(b"x")
    saved = Store(tmp_path).write("0001_a", [b"one"], "image/jpeg", "a", "http://i/1", "http://m")
    assert oct(saved.stat().st_mode) == oct(plain.stat().st_mode)


def test_the_header_is_written_once_and_rows_wait_for_the_lock(tmp_path):
    fcntl = pytest.importorskip("fcntl")
    first, second = Store(tmp_path), Store(tmp_path)  # both opened before the manifest exists
    first.write("0001_a", [b"one"], "image/jpeg", "a", "http://i/1", "http://m")
    second.write("0002_b", [b"two"], "image/jpeg", "b", "http://i/2", "http://m")
    assert (tmp_path / "manifest.tsv").read_text().count("file\tlabel") == 1
    assert [r["file"] for r in rows(tmp_path / "manifest.tsv")] == ["0001_a.jpg", "0002_b.jpg"]
    other = os.open(tmp_path, os.O_RDONLY)
    try:
        with first._lock():
            with pytest.raises(BlockingIOError):
                fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)  # released when the block ends
    finally:
        os.close(other)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["0001_a.jpg", "0002_b.jpg", "manifest.tsv"]


# ---------------------------------------------------------------- leads

def test_french_names_with_the_oe_ligature_are_read_whole():
    from gwt_fetch import leads
    text = "ref: SYN-A/001\ndate: 1719-05-09\nparrain Paul Lecœur, marraine Anne Œuvrard Delta"
    assert [(r["name"], r["role"]) for r in leads.extract(text)] == [
        ("Paul Lecœur", "godparent"), ("Anne Œuvrard Delta", "godparent")]
    found = leads.match_names(leads.extract(text), ["Lecœur|Lecoeur"])
    assert [r["match"] for r in found] == ["posible coincidencia", ""]
